"""Presentation-only mapping from preserved findings to a daily publication.

No function in this module changes evidence, source authority, or collection.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
import hashlib
from itertools import zip_longest
import json
import re
from typing import Any, Iterable

from .domain import Track
from .reports import shortlist
from .timekeeping import CENTRAL, display, local_day, now_utc, parse


EPOCH_DAY = date(2026, 1, 1)
SCHEMA = "czi.edition.v1"
PER_DESK = 40
NO_SUMMARY = "The source supplied no summary. Open the original filing for its full context."

BEAT_LABELS = {
    Track.OFFENSIVE: "Vulnerabilities",
    Track.SECURITY: "Threat Intelligence",
    Track.AGI: "AI & Models",
    Track.AI_SECURITY: "AI Security",
    Track.GITHUB: "Defensive Tools",
    Track.OSINT: "OSINT & Investigations",
    Track.EMERGING: "Emerging Technology",
}

BEAT_SLUGS = {
    Track.OFFENSIVE: "vulnerabilities",
    Track.SECURITY: "threat-intelligence",
    Track.AGI: "ai-models",
    Track.AI_SECURITY: "ai-security",
    Track.GITHUB: "defensive-tools",
    Track.OSINT: "osint-investigations",
    Track.EMERGING: "emerging-technology",
}

BEAT_ACCENTS = {
    Track.OFFENSIVE: "crimson",
    Track.SECURITY: "crimson",
    Track.AGI: "blue",
    Track.AI_SECURITY: "blue",
    Track.GITHUB: "gold",
    Track.OSINT: "gold",
    Track.EMERGING: "blue",
}


@dataclass(frozen=True)
class CziCover:
    accent: str
    monogram: str
    pattern: int
    serial: str
    watermark: str


@dataclass(frozen=True)
class CziStory:
    id: int
    title: str
    summary: str
    body: str
    body_kind: str
    source: str
    source_id: str
    url: str
    canonical_url: str
    published_at: str | None
    relevance_at: str
    relevance_basis: str
    category: str
    beat: str
    beat_slug: str
    subtrack: str
    finding_type: str
    severity: str
    evidence: str
    exploitation_status: str
    tags: tuple[str, ...]
    image_url: str | None
    urgent: bool
    urgency: int
    significance: int
    opportunity: int
    rationale: str
    saved: bool
    review: str
    first_seen_at: str
    last_seen_at: str
    material_at: str | None
    confidence: str
    defensive_actions: tuple[str, ...]
    metadata: dict[str, str]
    claims: tuple[dict[str, str], ...]
    read_minutes: int
    cover: CziCover

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "body": self.body,
            "bodyKind": self.body_kind,
            "source": self.source,
            "sourceId": self.source_id,
            "url": self.url,
            "canonicalUrl": self.canonical_url,
            "publishedAt": self.published_at,
            "relevanceAt": self.relevance_at,
            "relevanceBasis": self.relevance_basis,
            "category": self.category,
            "beat": self.beat,
            "beatSlug": self.beat_slug,
            "subtrack": self.subtrack,
            "findingType": self.finding_type,
            "severity": self.severity,
            "evidence": self.evidence,
            "exploitationStatus": self.exploitation_status,
            "tags": list(self.tags),
            "imageUrl": self.image_url,
            "urgent": self.urgent,
            "urgency": self.urgency,
            "significance": self.significance,
            "opportunity": self.opportunity,
            "rationale": self.rationale,
            "saved": self.saved,
            "review": self.review,
            "firstSeenAt": self.first_seen_at,
            "lastSeenAt": self.last_seen_at,
            "materialAt": self.material_at,
            "confidence": self.confidence,
            "defensiveActions": list(self.defensive_actions),
            "metadata": dict(self.metadata),
            "claims": list(self.claims),
            "readMinutes": self.read_minutes,
            "cover": {
                "accent": self.cover.accent,
                "monogram": self.cover.monogram,
                "pattern": self.cover.pattern,
                "serial": self.cover.serial,
                "watermark": self.cover.watermark,
            },
        }


@dataclass(frozen=True)
class CziWireItem:
    story_id: int
    at: str
    headline: str
    source: str
    urgent: bool

    def payload(self) -> dict[str, Any]:
        return {
            "storyId": self.story_id,
            "at": self.at,
            "headline": self.headline,
            "source": self.source,
            "urgent": self.urgent,
        }


@dataclass(frozen=True)
class CziBeat:
    slug: str
    label: str
    track: str
    pattern: str
    stories: tuple[CziStory, ...] = field(default_factory=tuple)

    def payload(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "label": self.label,
            "track": self.track,
            "pattern": self.pattern,
            "stories": [story.payload() for story in self.stories],
        }


@dataclass(frozen=True)
class CziEdition:
    schema: str
    generated_at: str
    day: str
    number: int
    label: str
    timezone: str
    lead: CziStory | None
    secondary: tuple[CziStory, ...]
    wire: tuple[CziWireItem, ...]
    brief: tuple[CziStory, ...]
    beats: tuple[CziBeat, ...]
    stories: tuple[CziStory, ...]
    breaking: tuple[CziStory, ...]
    source_status: str

    def payload(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "generatedAt": self.generated_at,
            "day": self.day,
            "number": self.number,
            "label": self.label,
            "timezone": self.timezone,
            "leadId": self.lead.id if self.lead else None,
            "secondaryIds": [story.id for story in self.secondary],
            "wire": [item.payload() for item in self.wire],
            "briefIds": [story.id for story in self.brief],
            "beats": [beat.payload() for beat in self.beats],
            "stories": [story.payload() for story in self.stories],
            "breakingIds": [story.id for story in self.breaking],
            "sourceStatus": self.source_status,
        }


def edition_number(day: date) -> int:
    return max(1, (day - EPOCH_DAY).days + 1)


def edition_label(moment: datetime) -> str:
    return "MORNING BRIEF" if moment.astimezone(CENTRAL).hour < 12 else "EVENING EDITION"


def relative_time(value: str | None, now: datetime | None = None) -> str:
    parsed = parse(value)
    current = now or now_utc()
    if parsed is None:
        return "DATE UNKNOWN"
    seconds = max(0, int((current - parsed).total_seconds()))
    if seconds < 60:
        return "JUST NOW"
    if seconds < 3600:
        return f"{seconds // 60}M AGO"
    if seconds < 86400:
        return f"{seconds // 3600}H AGO"
    if seconds < 7 * 86400:
        return f"{seconds // 86400}D AGO"
    return parsed.astimezone(CENTRAL).strftime("%b %d, %Y").upper()


def wire_time(value: str) -> str:
    parsed = parse(value)
    return parsed.astimezone(CENTRAL).strftime("%H:%M") if parsed else "--:--"


def _identifiers(obs: dict[str, Any]) -> tuple[str, ...]:
    values = [*obs.get("cve_ids", []), *obs.get("ghsa_ids", []), obs.get("arxiv_id", ""),
              obs.get("doi", ""), obs.get("release_tag", "")]
    return tuple(dict.fromkeys(str(value) for value in values if value))


def _monogram(obs: dict[str, Any], tags: tuple[str, ...]) -> str:
    if tags:
        value = tags[0]
        if value.startswith("CVE-"):
            return "CVE"
        if re.match(r"^\d{4}\.", value):
            return "arX"
        return re.sub(r"[^A-Za-z0-9]", "", value)[:3].upper() or "CZI"
    words = re.findall(r"[A-Za-z0-9]+", obs.get("publisher", "CyberZro"))
    return "".join(word[0] for word in words[:3]).upper() or "CZI"


def cover_spec(row: dict[str, Any]) -> CziCover:
    obs = row["observation"]
    identity = f"{row.get('event_key', '')}:{row['event_id']}:{obs.get('title', '')}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    track = Track(obs["track"])
    tags = _identifiers(obs)
    return CziCover(
        accent=BEAT_ACCENTS[track],
        monogram=_monogram(obs, tags),
        pattern=int(digest[:2], 16) % 4,
        serial=digest[:8].upper(),
        watermark=obs.get("publisher", "CyberZro").upper()[:36],
    )


def story_from_row(row: dict[str, Any]) -> CziStory:
    obs = row["observation"]
    track = Track(obs["track"])
    summary = obs.get("summary") or NO_SUMMARY
    words = len(re.findall(r"\S+", obs.get("title", "") + " " + summary))
    metadata = {str(key): str(value) for key, value in obs.get("metadata", {}).items()}
    claims = tuple({
        "statement": str(claim.get("statement", "")),
        "evidence": str(claim.get("evidence", "")),
        "qualifier": str(claim.get("qualifier", "")),
        "url": str(claim.get("url", "")),
    } for claim in obs.get("claims", []) if isinstance(claim, dict))
    image = obs.get("imageUrl") or obs.get("image_url") or metadata.get("imageUrl") or None
    return CziStory(
        id=int(row["event_id"]),
        title=obs["title"],
        summary=summary,
        body=summary,
        body_kind="source-summary",
        source=obs["publisher"],
        source_id=obs.get("source_id", ""),
        url=obs["original_url"],
        canonical_url=obs["canonical_url"],
        published_at=obs.get("published_at"),
        relevance_at=row["relevance_at"],
        relevance_basis=row["relevance_basis"],
        category=str(track),
        beat=BEAT_LABELS[track],
        beat_slug=BEAT_SLUGS[track],
        subtrack=obs.get("subtrack", ""),
        finding_type=obs.get("finding_type", "Article"),
        severity=obs.get("severity", "Unspecified"),
        evidence=str(obs.get("evidence", "UNVERIFIED")),
        exploitation_status=str(obs.get("exploitation_status", "Unknown")),
        tags=_identifiers(obs),
        image_url=str(image) if image else None,
        urgent=bool(row["urgent"]),
        urgency=int(row["urgency"]),
        significance=int(row["significance"]),
        opportunity=int(row["opportunity"]),
        rationale=row["rationale"],
        saved=bool(row.get("saved", 0)),
        review=row.get("review", "Unread"),
        first_seen_at=row["first_seen_at"],
        last_seen_at=row["last_seen_at"],
        material_at=row.get("material_at"),
        confidence=obs.get("confidence", "Source claim not independently corroborated."),
        defensive_actions=tuple(obs.get("defensive_actions", ())),
        metadata=metadata,
        claims=claims,
        read_minutes=max(1, min(12, (words + 179) // 180 + 1)),
        cover=cover_spec(row),
    )


def story_payload(store, event_id: int) -> dict[str, Any] | None:
    row = store.detail(event_id)
    if row is None:
        return None
    story = story_from_row(row)
    result = story.payload()
    result["tracks"] = list(row.get("tracks", []))
    result["tags"].extend(tag for tag in row.get("tags", []) if tag not in result["tags"])
    # Native private notes never cross the read-only browser boundary.
    result["citations"] = [{
        "publisher": citation.get("publisher", ""),
        "url": citation.get("original_url", ""),
        "claims": [{
            "statement": claim.get("statement", ""),
            "evidence": str(claim.get("evidence", "")),
            "qualifier": claim.get("qualifier", ""),
            "url": claim.get("url", ""),
        } for claim in citation.get("claims", [])],
    } for citation in row.get("citations", [])]
    result["revisions"] = [{
        "createdAt": revision["created_at"],
        "displayAt": display(revision["created_at"]),
        "reason": revision["reason"],
        "digest": revision["digest"],
    } for revision in row.get("revisions", [])]
    return result


def _unique(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    found: dict[int, dict[str, Any]] = {}
    for row in rows:
        found.setdefault(int(row["event_id"]), row)
    return list(found.values())


def build_edition(store, weights=(5, 3, 2), *, now: datetime | None = None) -> CziEdition:
    moment = now or now_utc()
    day = local_day(moment)
    with store.read() as db:
        ranked = shortlist(store, db, day, moment.isoformat().replace("+00:00", "Z"), weights)
        # Every KEV entry is urgent and there are over a thousand, so one shared limit would hide the other desks.
        desks = [store.query(db, track=track, qualifying=True, newest=True, limit=PER_DESK) for track in Track]
    fallback = [row for tier in zip_longest(*desks) for row in sorted(filter(None, tier), reverse=True, key=lambda row: (
        row["urgent"], sum(row[name] * weight for name, weight in
                           zip(("urgency", "significance", "opportunity"), weights)), row["relevance_at"]))]
    rows = _unique([*ranked, *fallback])
    stories = tuple(story_from_row(row) for row in rows)
    by_id = {story.id: story for story in stories}
    ordered = [by_id[int(row["event_id"])] for row in rows]
    lead = ordered[0] if ordered else None
    secondary = tuple(ordered[1:4])
    featured = {story.id for story in secondary}
    if lead:
        featured.add(lead.id)
    brief = tuple(sorted((story for story in ordered if story.id not in featured),
                         key=lambda story: (story.significance, story.urgency,
                                            story.relevance_at, story.id),
                         reverse=True)[:5])
    chronological = sorted(ordered, key=lambda story: (story.relevance_at, story.id), reverse=True)
    wire = tuple(CziWireItem(story.id, wire_time(story.relevance_at), story.title, story.source, story.urgent)
                 for story in chronological[:18])
    breaking = tuple(story for story in chronological if story.urgent)[:8]
    beats = []
    for index, track in enumerate(Track):
        group = tuple(story for story in chronological if story.category == str(track))
        if group:
            beats.append(CziBeat(BEAT_SLUGS[track], BEAT_LABELS[track], str(track),
                                 ("feature-rail", "photo-strip", "dispatch-ledger")[index % 3], group[:8]))
    health = store.health()
    latest = health.get("latest") or {}
    return CziEdition(
        schema=SCHEMA,
        generated_at=moment.isoformat().replace("+00:00", "Z"),
        day=day.isoformat(),
        number=edition_number(day),
        label=edition_label(moment),
        timezone="America/Chicago",
        lead=lead,
        secondary=secondary,
        wire=wire,
        brief=brief,
        beats=tuple(beats),
        stories=stories,
        breaking=breaking,
        source_status=str(latest.get("status", "cached")),
    )


def edition_json(store, weights=(5, 3, 2), *, now: datetime | None = None) -> bytes:
    edition = build_edition(store, weights, now=now)
    return (json.dumps(edition.payload(), ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
