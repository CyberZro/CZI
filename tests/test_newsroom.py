from dataclasses import replace
from datetime import UTC, date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from czi.adapters import arxiv, kev
from czi.domain import Track
from czi.newsroom import (
    EPOCH_DAY,
    NO_SUMMARY,
    build_edition,
    cover_spec,
    edition_json,
    edition_label,
    edition_number,
    story_from_row,
    story_payload,
)
from czi.sources import BY_ID
from czi.store import Database
from czi.timekeeping import stamp
from test_core import ATOM, NOW, paths_at, payload

KEV = BY_ID["cisa-kev"]


class NewsroomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.paths = paths_at(Path(self.tmp.name))
        self.db = Database(self.paths.database)

    def collect(self, observations, source=KEV):
        run = self.db.new_run("manual", None, "2026-12-03", stamp(NOW), (source,))
        self.db.start_source(run, source.id, stamp(NOW))
        self.db.finish_source(run, source, stamp(NOW), observations, "ok")
        self.db.finish_run(run, "complete", stamp(NOW))

    def observation(self, number=1234, title="Fixture vulnerability", day="2026-12-03"):
        return kev(KEV, payload(title=title, number=number, day=day), NOW).observations[0]

    def test_edition_number_and_labels_are_deterministic(self):
        self.assertEqual(EPOCH_DAY, date(2026, 1, 1))
        self.assertEqual(edition_number(date(2026, 1, 1)), 1)
        self.assertEqual(edition_number(date(2026, 12, 10)), 344)
        self.assertEqual(edition_number(date(2025, 12, 31)), 1)
        self.assertEqual(edition_label(datetime(2026, 12, 10, 16, 0, tzinfo=UTC)), "MORNING BRIEF")
        self.assertEqual(edition_label(datetime(2026, 12, 10, 20, 0, tzinfo=UTC)), "EVENING EDITION")

    def test_empty_edition_does_not_manufacture_coverage(self):
        edition = build_edition(self.db, now=NOW)
        self.assertIsNone(edition.lead)
        self.assertEqual(edition.stories, ())
        self.assertEqual(edition.secondary, ())
        self.assertEqual(edition.wire, ())
        self.assertEqual(edition.brief, ())
        self.assertEqual(edition.beats, ())
        payload_ = json.loads(edition_json(self.db, now=NOW))
        self.assertEqual(payload_["schema"], "czi.edition.v1")
        self.assertIsNone(payload_["leadId"])
        self.assertEqual(payload_["stories"], [])

    def test_field_mapping_cover_identity_and_missing_summary(self):
        self.collect((replace(self.observation(), summary=""),))
        row = self.db.list_findings()[0]
        story = story_from_row(row)
        self.assertEqual(story.id, row["event_id"])
        self.assertEqual(story.summary, NO_SUMMARY)
        self.assertEqual(story.body, NO_SUMMARY)
        self.assertEqual(story.body_kind, "source-summary")
        self.assertEqual(story.category, str(Track.OFFENSIVE))
        self.assertEqual(story.beat, "Vulnerabilities")
        self.assertEqual(story.beat_slug, "vulnerabilities")
        self.assertEqual(story.tags, ("CVE-2026-1234",))
        self.assertEqual(story.source, KEV.publisher)
        self.assertTrue(story.urgent)
        self.assertIsNone(story.image_url)
        self.assertEqual(story.cover, cover_spec(row))
        self.assertEqual(story.cover.accent, "crimson")
        self.assertEqual(story.cover.monogram, "CVE")
        self.assertIn(story.cover.pattern, range(4))
        self.assertEqual(len(story.cover.serial), 8)

    def test_lead_secondary_brief_and_wire_are_deduplicated(self):
        records = tuple(self.observation(number=2000 + index, title=f"Fixture filing {index}",
                                         day=f"2026-12-{3 if index < 2 else 2:02d}")
                        for index in range(6))
        self.collect(records)
        edition = build_edition(self.db, now=NOW)
        self.assertEqual(len(edition.stories), 6)
        self.assertIsNotNone(edition.lead)
        self.assertEqual(len(edition.secondary), 3)
        self.assertEqual(len(edition.brief), 2)
        selected = [edition.lead.id, *(story.id for story in edition.secondary), *(story.id for story in edition.brief)]
        self.assertEqual(len(selected), len(set(selected)))
        self.assertEqual(len(edition.wire), 6)
        by_id = {story.id: story for story in edition.stories}
        relevance = [(by_id[item.story_id].relevance_at, item.story_id) for item in edition.wire]
        self.assertEqual(relevance, sorted(relevance, reverse=True))
        self.assertTrue(all(item.story_id in by_id for item in edition.wire))
        self.assertTrue(all(beat.stories for beat in edition.beats))

    def test_kev_catalog_does_not_crowd_out_other_desks_or_the_live_wire(self):
        paper = BY_ID["arxiv-ai"]
        self.collect(arxiv(paper, ATOM.replace("2026-12-02T18", "2026-11-20T18").encode(), NOW).observations, paper)
        self.collect(tuple(kev(KEV, payload(number=1000 + i, day="2026-11-01"), NOW).observations[0] for i in range(260)))
        edition = build_edition(self.db, now=NOW)
        self.assertEqual({beat.track for beat in edition.beats}, {str(KEV.track), str(paper.track)})
        self.assertTrue(edition.lead.urgent)
        self.assertEqual(edition.secondary[0].source, paper.publisher)
        self.assertEqual(self.db.list_findings(limit=1)[0]["observation"]["source_id"], KEV.id)
        self.assertEqual(self.db.list_findings(limit=1, newest=True)[0]["observation"]["source_id"], paper.id)

    def test_story_payload_preserves_provenance_but_not_private_notes(self):
        self.collect((self.observation(),))
        event_id = self.db.list_findings()[0]["event_id"]
        self.db.set_state(event_id, stamp(NOW), saved=True, review="Reviewed", note="Private native note", tags=["desk"])
        result = story_payload(self.db, event_id)
        self.assertIsNotNone(result)
        self.assertNotIn("note", result)
        self.assertIn("desk", result["tags"])
        self.assertEqual(result["tracks"], [str(Track.OFFENSIVE)])
        self.assertEqual(result["citations"][0]["publisher"], KEV.publisher)
        self.assertEqual(result["revisions"][0]["reason"], "New source observation")
        self.assertIsNone(story_payload(self.db, 999999))
