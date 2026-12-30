"""Transactional store. Create a separate SQLite connection per operation/thread."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
from typing import Iterable
import unicodedata

from .config import private_file
from .domain import Evidence, Exploitation, Observation, Track, publisher_changed
from .editorial import assess
from .schema import FTS, MIGRATIONS, SCHEMA_VERSION
from .security import InputError, citation, one_line
from .sources import BY_ID, SOURCES, Source
from .timekeeping import civil_start, iso_day, stamp

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_PAPER_UPDATE = re.compile(r"v(?:[2-9]|[1-9][0-9]+)$", re.ASCII)
# Outcomes that leave a scheduled day open for another attempt.
_UNFINISHED = "('failed','cancelled','interrupted','report failed')"


def _search_token(value: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", value.casefold())
                   if unicodedata.category(ch) != "Mn")


def _by_prefix(term: str) -> bool:
    """Short words such as AI or OR would match too much, and CVE-2026-1234 must not find CVE-2026-12345."""
    return len(term) > 2 and not term.isdigit()


def _token_match(content: str, wanted: str) -> int:
    """2 when every term is a whole word, 1 when some only start one, 0 otherwise."""
    found, terms = set(_TOKEN.findall(_search_token(content))), wanted.split()
    if found.issuperset(terms):
        return 2
    return int(all(term in found or (_by_prefix(term) and any(word.startswith(term) for word in found))
                   for term in terms))


class Database:
    def __init__(self, path: Path, *, fts: bool = True):
        self.path = path
        private_file(path)
        with closing(self._connect()) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                raise ValueError("Database schema is newer than this CZI version")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            with db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise ValueError("Database schema is newer than this CZI version")
                for target in range(version + 1, SCHEMA_VERSION + 1):
                    for sql in MIGRATIONS[target]:
                        db.execute(sql)
                    db.execute(f"PRAGMA user_version={target}")
                self.fts = bool(db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE name='findings_fts' AND type='table'").fetchone())
                if fts and not self.fts:
                    try:
                        db.execute(FTS[0])
                    except sqlite3.OperationalError as err:
                        if "no such module: fts5" not in str(err).lower():
                            raise
                    else:
                        for sql in FTS[1:]:
                            db.execute(sql)
                        db.execute("INSERT INTO findings_fts(findings_fts) VALUES('rebuild')")
                        self.fts = True
                db.executemany("""INSERT INTO sources VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name, publisher=excluded.publisher,
                    track=excluded.track, endpoint=excluded.endpoint, adapter=excluded.adapter,
                    priority=excluded.priority, confidence=excluded.confidence
                    WHERE name<>excluded.name OR publisher<>excluded.publisher OR track<>excluded.track
                    OR endpoint<>excluded.endpoint OR adapter<>excluded.adapter OR priority<>excluded.priority
                    OR confidence<>excluded.confidence""",
                               ((s.id, s.name, s.publisher, s.track, s.urls[0], s.adapter, s.priority, s.confidence)
                                for s in SOURCES))

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=2.5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def read(self):
        with closing(self._connect()) as db:
            db.execute("PRAGMA query_only=ON")
            yield db

    @contextmanager
    def write(self):
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    def integrity(self) -> tuple[str, ...]:
        with self.read() as db:
            return tuple(row[0] for row in db.execute("PRAGMA quick_check")) + tuple(
                "Foreign key violation in " + row[0] for row in db.execute("PRAGMA foreign_key_check"))

    def backup(self, target: Path) -> None:
        stage = None
        try:
            with NamedTemporaryFile(dir=target.parent, prefix=".czi-backup-", delete=False) as out:
                stage = Path(out.name)
            with self.read() as src, closing(sqlite3.connect(stage)) as dst:
                src.backup(dst, pages=256)
                dst.execute("PRAGMA journal_mode=DELETE")
                if [row[0] for row in dst.execute("PRAGMA integrity_check")] != ["ok"]:
                    raise ValueError("SQLite backup failed integrity check")
                if dst.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("SQLite backup has invalid foreign keys")
            with stage.open("rb") as out:
                os.fsync(out.fileno())
            os.link(stage, target, follow_symlinks=False)
            fd = os.open(target.parent, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            if stage is not None:
                stage.unlink(missing_ok=True)

    def new_run(self, trigger: str, slot: str | None, local_date: str, started: str,
                sources: tuple[Source, ...]) -> int | None:
        """The caller holds the cross-process collection lease."""
        with self.write() as db:
            db.execute("""UPDATE source_runs SET completed_at=?, status='interrupted'
                WHERE status IN ('pending','running') AND run_id IN
                    (SELECT id FROM collection_runs WHERE status='running')""", (started,))
            db.execute("""UPDATE collection_runs SET completed_at=?, status='interrupted'
                WHERE status='running'""", (started,))
            # Only a run that collected and reported something consumes its day. Publisher backoff is enforced separately.
            db.execute(f"""UPDATE collection_runs SET scheduled_day=NULL
                WHERE scheduled_day=? AND status IN {_UNFINISHED}""", (slot,))
            if slot is not None and db.execute(
                    "SELECT 1 FROM collection_runs WHERE scheduled_day=?", (slot,)).fetchone():
                return None
            cur = db.execute("""INSERT INTO collection_runs(trigger,scheduled_day,local_day,started_at,status,
                requested_sources) VALUES(?,?,?,?,'running',?)""", (trigger, slot, local_date, started, len(sources)))
            db.executemany("INSERT INTO source_runs(run_id,source_id,status) VALUES(?,?,'pending')",
                           ((cur.lastrowid, source.id) for source in sources))
            return cur.lastrowid

    def attempted(self, slot: str, *, retry_before: str = "") -> bool:
        """Whether the slot is taken. An unsuccessful attempt last active before retry_before no longer counts."""
        with self.read() as db:
            return db.execute(f"""SELECT 1 FROM collection_runs WHERE scheduled_day=? AND NOT
                ((status='running' OR status IN {_UNFINISHED})
                 AND coalesce(completed_at, started_at)<?)""", (slot, retry_before)).fetchone() is not None

    def start_source(self, run_id: int, source_id: str, started: str) -> None:
        with self.write() as db:
            # A run can try a source twice. Its recorded errors describe the latest attempt.
            db.execute("DELETE FROM source_errors WHERE run_id=? AND source_id=?", (run_id, source_id))
            db.execute("""UPDATE source_runs SET status='running', started_at=? WHERE run_id=? AND source_id=?""",
                       (started, run_id, source_id))

    def finish_source(self, run_id: int, source: Source, at: str, observations: Iterable[Observation],
                      status: str, issues=(), *, http_status=None, retry_at=None, cache_hits=0) -> tuple[int, int]:
        with self.write() as db:
            if not db.execute("""SELECT 1 FROM source_runs WHERE run_id=? AND source_id=?
                    AND status='running'""", (run_id, source.id)).fetchone():
                raise ValueError("Source outcome must follow a started attempt")
            found, changed = 0, 0
            for obs in observations:
                found += 1
                changed += self._record(db, source, obs, at)
            self._record_issues(db, run_id, source.id, issues)
            db.execute("""UPDATE source_runs SET status=?, completed_at=?, found=?, changed=?,
                http_status=?, retry_at=?, cache_hits=? WHERE run_id=? AND source_id=?""",
                       (status, at, found, changed, http_status, retry_at, cache_hits, run_id, source.id))
            return found, changed

    @staticmethod
    def _record_issues(db, run_id, source_id, issues):
        db.executemany("""INSERT INTO source_errors(run_id,source_id,kind,message,http_status)
            VALUES(?,?,?,?,?)""", ((run_id, source_id, err.kind, one_line(str(err), 500), err.status)
                                   for err in issues))

    def finish_run(self, run_id: int, status: str, at: str, report_factory=None) -> int | None:
        """Report publication and run completion are committed or rolled back together."""
        with self.write() as db:
            report_id = report_factory(db) if report_factory else None
            db.execute("""UPDATE collection_runs SET status=?, completed_at=?, report_id=?
                WHERE id=? AND status='running'""", (status, at, report_id, run_id))
            db.execute("""UPDATE source_runs SET status='not attempted' WHERE run_id=?
                AND status='pending'""", (run_id,))
            self.audit(db, at, "collection", run_id, status)
            return report_id

    @staticmethod
    def audit(db, at: str, action: str, target: int | None, outcome: str) -> None:
        db.execute("INSERT INTO audit_events(created_at,action,target_id,outcome) VALUES(?,?,?,?)",
                   (at, action, target, outcome))

    def _record(self, db, source: Source, obs: Observation, at: str) -> bool:
        if (BY_ID.get(source.id) != source or source.id != obs.source_id or source.track != obs.track
                or source.publisher != obs.publisher or not obs.event_key or len(obs.event_key) > 2200
                or not obs.title or len(obs.title) > 600 or not citation(obs.original_url)
                or not citation(obs.canonical_url)):
            raise InputError("Observation violated registry or identity policy")
        if (obs.exploitation_status != Exploitation.UNKNOWN
                and (source.id != "cisa-kev" or obs.exploitation_status != Exploitation.KEV
                     or obs.evidence != Evidence.VERIFIED or obs.cve_ids != (obs.source_record_id,))):
            raise InputError("Evidence policy refused the exploitation designation")
        old = db.execute("""SELECT o.id, o.event_id, v.id AS version_id, v.digest, v.payload
            FROM source_observations o JOIN observation_versions v ON v.observation_id=o.id
            WHERE o.source_id=? AND o.source_record_id=? ORDER BY v.id DESC LIMIT 1""",
                         (obs.source_id, obs.source_record_id)).fetchone()
        if old:
            obs_id, event_id = old["id"], old["event_id"]
            db.execute("""UPDATE source_observations SET last_seen_at=?, source_updated_at=? WHERE id=?""",
                       (at, obs.updated_at, obs_id))
        else:
            event_id = db.execute("""INSERT INTO events(event_key,first_seen_at,last_seen_at) VALUES(?,?,?)
                ON CONFLICT(event_key) DO UPDATE SET last_seen_at=excluded.last_seen_at RETURNING id""",
                                  (obs.event_key, at, at)).fetchone()[0]
            obs_id = db.execute("""INSERT INTO source_observations(event_id,source_id,source_record_id,first_seen_at,
                last_seen_at,source_updated_at) VALUES(?,?,?,?,?,?)""",
                                (event_id, obs.source_id, obs.source_record_id, at, at, obs.updated_at)).lastrowid
        digest = obs.digest()
        db.execute("UPDATE events SET last_seen_at=? WHERE id=?", (at, event_id))
        if old and old["digest"] == digest:
            return False
        payload = json.dumps(obs.payload(), ensure_ascii=True)
        revised = old is not None and publisher_changed(json.loads(old["payload"]), json.loads(payload))
        version = db.execute("""INSERT INTO observation_versions(observation_id,digest,collected_at,payload)
            VALUES(?,?,?,?)""", (obs_id, digest, at, payload)).lastrowid
        db.execute("INSERT OR IGNORE INTO event_tracks(event_id,track) VALUES(?,?)", (event_id, obs.track))
        db.execute("""INSERT INTO event_revisions(event_id,previous_version_id,version_id,created_at,reason)
            VALUES(?,?,?,?,?)""", (event_id, old["version_id"] if old else None, version, at,
                                   "Material source revision" if revised else
                                   "Link or CZI presentation update" if old else "New source observation"))
        db.executemany("INSERT INTO claims(version_id,statement,evidence,qualifier,citation_url) VALUES(?,?,?,?,?)",
                       ((version, claim.statement, claim.evidence, claim.qualifier, claim.url)
                        for claim in obs.claims if citation(claim.url)))
        if revised:
            # An event shows one source's text, so another source's edit must not mark that text as revised.
            db.execute("""UPDATE events SET material_at=? WHERE id=? AND ?=(SELECT o.id FROM source_observations o
                JOIN sources s ON s.id=o.source_id WHERE o.event_id=events.id
                ORDER BY s.priority DESC, o.id ASC LIMIT 1)""", (at, event_id, obs_id))
        self._project(db, event_id)
        return revised or old is None

    @staticmethod
    def _project(db, event_id: int) -> None:
        row = db.execute("""SELECT v.id, v.payload, e.first_seen_at, e.material_at
            FROM events e JOIN source_observations o ON o.event_id=e.id JOIN sources s ON s.id=o.source_id
            JOIN observation_versions v ON v.id=(SELECT id FROM observation_versions
                WHERE observation_id=o.id ORDER BY id DESC LIMIT 1)
            WHERE e.id=? ORDER BY s.priority DESC, o.id ASC LIMIT 1""", (event_id,)).fetchone()
        data = json.loads(row["payload"])
        data["claims"] = ()
        data["track"] = Track(data["track"])
        data["exploitation_status"] = Exploitation(data["exploitation_status"])
        obs = Observation(**data)
        score = assess(obs)
        day = iso_day(obs.source_date)
        if row["material_at"]:
            relevant, basis = row["material_at"], "Locally observed material source revision"
        elif day:
            relevant, basis = stamp(civil_start(day)), "Catalog date (day precision)"
        elif obs.arxiv_id and _PAPER_UPDATE.fullmatch(obs.source_version) and obs.updated_at:
            relevant, basis = obs.updated_at, "Publisher-reported paper version update"
        elif obs.published_at:
            relevant, basis = obs.published_at, "Source publication timestamp"
        else:
            relevant, basis = row["first_seen_at"], "Local discovery only; publication unknown"
        identifiers = " ".join([*obs.cve_ids, *obs.ghsa_ids, obs.arxiv_id, obs.doi, obs.repo_id, obs.release_tag])
        db.execute("""INSERT INTO findings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(event_id) DO UPDATE SET version_id=excluded.version_id, title=excluded.title,
            summary=excluded.summary, identifiers=excluded.identifiers, dominant_track=excluded.dominant_track,
            subtrack=excluded.subtrack,
            evidence=excluded.evidence, urgent=excluded.urgent, urgency=excluded.urgency,
            significance=excluded.significance, opportunity=excluded.opportunity, rationale=excluded.rationale,
            qualifies=excluded.qualifies, relevance_at=excluded.relevance_at, relevance_basis=excluded.relevance_basis""",
                   (event_id, row["id"], obs.title, obs.summary, identifiers, obs.track, obs.subtrack, obs.evidence,
                    int(obs.exploitation_status == Exploitation.KEV), score.urgency, score.significance,
                    score.opportunity, score.rationale, int(score.qualifies), relevant, basis))

    def list_findings(self, **kwargs) -> list[dict]:
        with self.read() as db:
            return self.query(db, **kwargs)

    def query(self, db, *, track: Track | None = None, text: str = "", saved=False, urgent=False,
              evidence: str = "", subtrack: str = "",
              since: str | None = None, until: str | None = None, qualifying=False,
              material=False, event_id: int | None = None, weights=(5, 3, 2), limit=150, offset=0,
              newest=False) -> list[dict]:
        params, where, order, ordering = [], [], [], []
        joins = ""
        tokens = _TOKEN.findall(text[:160])[:12]
        if text.strip() and not tokens:
            return []
        if tokens and self.fts:
            joins = " JOIN findings_fts ON findings_fts.rowid=f.event_id "
            where.append("findings_fts MATCH ?")
            params.append(" AND ".join(f'"{token}"' + "*" * _by_prefix(_search_token(token)) for token in tokens))
            order.append("f.event_id IN (SELECT rowid FROM findings_fts WHERE findings_fts MATCH ?) DESC")
            ordering.append(" AND ".join(f'"{token}"' for token in tokens))
        elif tokens:
            db.create_function("czi_token_match", 2, _token_match, deterministic=True)
            matched = "czi_token_match(f.title || ' ' || f.summary || ' ' || f.identifiers, ?)"
            where.append(matched)
            order.append(matched + " DESC")
            params.append(" ".join(_search_token(term) for term in tokens))
            ordering.append(params[-1])
        if track:
            where.append("EXISTS(SELECT 1 FROM event_tracks t WHERE t.event_id=f.event_id AND t.track=?)")
            params.append(track)
        if saved:
            where.append("u.saved=1")
        if evidence:
            where.append("f.evidence=?")
            params.append(evidence)
        if subtrack:
            where.append("f.subtrack=?")
            params.append(subtrack)
        if urgent:
            where.append("f.urgent=1")
        if material:
            where.append("e.material_at IS NOT NULL")
        if qualifying:
            where.append("f.qualifies=1")
        if since:
            where.append("f.relevance_at>=?")
            params.append(since)
        if until:
            where.append("f.relevance_at<=?")
            params.append(until)
        if event_id is not None:
            where.append("e.id=?")
            params.append(event_id)
        clauses = (" WHERE " + " AND ".join(where)) if where else ""
        if not newest:
            order.append("f.urgent DESC, (f.urgency*?+f.significance*?+f.opportunity*?) DESC")
            ordering.extend(weights)
        order.append("f.relevance_at DESC, f.event_id DESC")
        cursor = db.execute("""SELECT f.*, e.event_key, e.first_seen_at, e.last_seen_at, e.material_at,
            v.payload, v.digest, coalesce(u.saved,0) AS saved, coalesce(u.review,'Unread') AS review
            FROM findings f JOIN events e ON e.id=f.event_id JOIN observation_versions v ON v.id=f.version_id
            LEFT JOIN user_state u ON u.event_id=f.event_id """ + joins + clauses +
                            " ORDER BY " + ", ".join(order) + " LIMIT ? OFFSET ?",
                            [*params, *ordering, min(1000, max(1, limit)), max(0, offset)])
        rows = []
        for item in cursor:
            row = dict(item)
            row["observation"] = json.loads(row.pop("payload"))
            rows.append(row)
        return rows

    def detail(self, event_id: int) -> dict | None:
        with self.read() as db:
            rows = self.query(db, event_id=event_id)
            if not rows:
                return None
            row = rows[0]
            row["tracks"] = [x[0] for x in db.execute(
                "SELECT track FROM event_tracks WHERE event_id=? ORDER BY track", (event_id,))]
            row["citations"] = [json.loads(x["payload"]) for x in db.execute("""SELECT v.payload
                FROM source_observations o JOIN observation_versions v ON v.id=(SELECT id
                    FROM observation_versions WHERE observation_id=o.id ORDER BY id DESC LIMIT 1)
                WHERE o.event_id=? ORDER BY o.source_id LIMIT 40""", (event_id,))]
            row["revisions"] = [dict(x) for x in db.execute("""SELECT r.created_at, r.reason, v.digest,
                v.payload, prior.payload AS previous_payload FROM event_revisions r
                JOIN observation_versions v ON v.id=r.version_id
                LEFT JOIN observation_versions prior ON prior.id=r.previous_version_id
                WHERE r.event_id=? ORDER BY r.id DESC LIMIT 30""", (event_id,))]
            state = db.execute("SELECT note,tags FROM user_state WHERE event_id=?", (event_id,)).fetchone()
            row["note"], row["tags"] = (state["note"], json.loads(state["tags"])) if state else ("", [])
            return row

    def set_state(self, event_id: int, at: str, *, saved: bool, review: str, note: str, tags: list[str]) -> None:
        if len(note) > 16000 or review not in {"Unread", "Read", "Reviewed"}:
            raise ValueError("Note exceeds 16,000 characters or review state is invalid")
        tags = list(dict.fromkeys(value for item in tags[:30] if (value := one_line(item, 48))))
        # Disallow terminal controls even when notes are exported manually in the future.
        clean_note = "".join(c for c in note if c in "\n\t" or ord(c) >= 32 and ord(c) != 127)
        with self.write() as db:
            db.execute("""INSERT INTO user_state(event_id,saved,review,note,tags,updated_at) VALUES(?,?,?,?,?,?)
                ON CONFLICT(event_id) DO UPDATE SET saved=excluded.saved,review=excluded.review,
                note=excluded.note,tags=excluded.tags,updated_at=excluded.updated_at""",
                       (event_id, int(saved), review, clean_note, json.dumps(tags), at))
            self.audit(db, at, "user-state", event_id, "saved")

    def health(self) -> dict:
        with self.read() as db:
            latest = db.execute("SELECT * FROM collection_runs ORDER BY id DESC LIMIT 1").fetchone()
            success = db.execute("""SELECT completed_at,report_id,requested_sources FROM collection_runs
                WHERE status='complete' ORDER BY id DESC LIMIT 1""").fetchone()
            source_rows = db.execute("""SELECT s.*, r.status, r.started_at, r.completed_at, r.found, r.changed,
                r.http_status, r.retry_at, r.cache_hits,
                (SELECT max(completed_at) FROM source_runs WHERE source_id=s.id AND status='ok') AS last_success,
                (SELECT max(completed_at) FROM source_runs WHERE source_id=s.id AND changed>0) AS last_change,
                (SELECT message FROM source_errors WHERE run_id=r.run_id AND source_id=s.id ORDER BY id LIMIT 1) AS error,
                (SELECT kind FROM source_errors WHERE run_id=r.run_id AND source_id=s.id ORDER BY id LIMIT 1) AS error_kind
                FROM sources s LEFT JOIN source_runs r ON r.source_id=s.id AND r.run_id=(
                    SELECT max(run_id) FROM source_runs WHERE source_id=s.id
                    AND status NOT IN ('pending','not attempted')) ORDER BY priority DESC,s.id""")
            return {"latest": dict(latest) if latest else None, "last_success": dict(success) if success else None,
                    "sources": [dict(row) for row in source_rows]}

    def backoff(self, source_id: str, at: str) -> str | None:
        with self.read() as db:
            return db.execute("SELECT max(retry_at) FROM source_runs WHERE source_id=? AND retry_at>?",
                              (source_id, at)).fetchone()[0]
