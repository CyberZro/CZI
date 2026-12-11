"""Local editorial read model. The archived collection digest remains a separate record."""
from dataclasses import dataclass
from datetime import date, datetime
import json

from .domain import PRIORITY, Track
from .timekeeping import CENTRAL, civil_start, local_day, parse, stamp


@dataclass(frozen=True)
class Story:
    event_id: int
    headline: str
    section: str
    publisher: str
    summary: str
    relevant_at: str
    date_basis: str
    source_date: str
    evidence: str

    @classmethod
    def from_row(cls, row):
        observation = json.loads(row["payload"])
        return cls(row["event_id"], row["title"], row["dominant_track"], observation["publisher"],
                   observation["summary"], row["relevance_at"], row["relevance_basis"],
                   observation["source_date"] or "", row["evidence"])

    @property
    def dateline(self):
        if self.date_basis == "Catalog date (day precision)":
            return f"Catalog date {self.source_date}"
        moment = parse(self.relevant_at)
        when = moment.astimezone(CENTRAL).strftime("%b %d, %Y · %H:%M %Z") if moment else "unknown"
        return f"{self.date_basis} · {when}"


@dataclass(frozen=True)
class NewsPage:
    day: date | None
    lead: Story | None
    wire: tuple[Story, ...]
    next_cursor: tuple[str, int] | None


def news_page(store, now: datetime, *, section: Track | None = None, before=None, page_size=16):
    """Lead from the newest eligible Central day. The wire can continue into older coverage."""
    if not 1 <= page_size <= 60:
        raise ValueError("News page size must be between 1 and 60")
    query = """SELECT f.event_id, f.title, f.dominant_track, f.relevance_at, f.relevance_basis,
                      f.evidence, v.payload FROM findings f
               JOIN observation_versions v ON v.id=f.version_id
               WHERE f.qualifies=1 AND f.relevance_at<=?"""
    params = [stamp(now)]
    if section is not None:
        query += " AND EXISTS (SELECT 1 FROM event_tracks t WHERE t.event_id=f.event_id AND t.track=?)"
        params.append(section)
    newest = " ORDER BY f.relevance_at DESC, f.event_id DESC"
    with store.read() as db:
        db.execute("BEGIN")
        first = db.execute(query + newest + " LIMIT 1", params).fetchone()
        if not first:
            return NewsPage(None, None, (), None)
        day = local_day(parse(first["relevance_at"]))
        # Priority desks break significance ties. Evidence never enters this ranking.
        marks = ",".join("?" for _ in PRIORITY)
        lead_sql = query + " AND f.relevance_at>=? ORDER BY f.urgent DESC, f.significance DESC," + (
            f" (f.dominant_track IN ({marks})) DESC, f.urgency DESC, f.relevance_at DESC, f.event_id DESC LIMIT 1")
        row = db.execute(lead_sql, [*params, stamp(civil_start(day)), *PRIORITY]).fetchone()
        lead = Story.from_row(row)
        query += " AND f.event_id<>?"
        params.append(lead.event_id)
        if before is not None:
            query += " AND (f.relevance_at, f.event_id)<(?,?)"
            params.extend(before)
        rows = db.execute(query + newest + " LIMIT ?", [*params, page_size + 1]).fetchall()
        stories = tuple(Story.from_row(r) for r in rows[:page_size])
        cursor = (stories[-1].relevant_at, stories[-1].event_id) if len(rows) > page_size else None
        return NewsPage(day, None if before else lead, stories, cursor)
