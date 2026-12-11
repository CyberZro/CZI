from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from czi.adapters import kev
from czi.domain import Track
from czi.news import news_page
from czi.store import Database
from test_core import AT, DAY, KEV, NOW, paths_at, payload


class NewsEditionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Database(paths_at(Path(temp.name)).database)

    def collect(self, days):
        run = self.store.new_run("manual", None, str(DAY), AT, (KEV,))
        self.store.start_source(run, KEV.id, AT)
        rows = [kev(KEV, payload(number=2000+i, day=d), NOW).observations[0]
                for i, d in enumerate(days)]
        self.store.finish_source(run, KEV, AT, rows, "ok")
        self.store.finish_run(run, "complete", AT)

    def test_cached_date_and_stable_paging_for_tied_times(self):
        self.collect(["2026-12-01"] * 4 + ["2026-11-30"])
        first = news_page(self.store, NOW, page_size=2)
        self.assertEqual(str(first.day), "2026-12-01")
        self.assertEqual(first.lead.dateline, "Catalog date 2026-12-01")
        next_page = news_page(self.store, NOW, before=first.next_cursor, page_size=2)
        self.assertIsNone(next_page.lead)
        self.assertIsNone(next_page.next_cursor)
        items = (first.lead, *first.wire, *next_page.wire)
        self.assertEqual(len({s.event_id for s in items}), 5)
        self.assertEqual(items[-1].source_date, "2026-11-30")
        self.assertEqual(news_page(self.store, NOW, section=Track.AGI).wire, ())

    def test_cross_listed_story_and_newest_day_lead(self):
        self.collect(["2026-12-02", "2026-12-03"])
        with self.store.write() as db:
            old, new = [row[0] for row in db.execute("SELECT event_id FROM findings ORDER BY relevance_at")]
            db.execute("UPDATE findings SET significance=10 WHERE event_id=?", (old,))
            db.execute("INSERT INTO event_tracks VALUES(?,?)", (new, Track.OSINT))
        front = news_page(self.store, NOW)
        self.assertEqual(front.lead.event_id, new)
        self.assertEqual([s.event_id for s in front.wire], [old])
        self.assertEqual(news_page(self.store, NOW, section=Track.OSINT).lead.event_id, new)
