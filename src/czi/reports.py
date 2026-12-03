from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import stat

from . import NAME
from .config import atomic_bytes
from .domain import PRIORITY, Track, digest_json
from .editorial import opportunities, relationships
from .security import InputError, browser_link, citation, json_data, one_line
from .sources import SOURCES, Source
from .store import Database
from .timekeeping import civil_start, display, iso_day, stamp

MAX_IMPORT = 2 * 1024 * 1024
MAX_PERIOD = 32 * 1024 * 1024
_UNSAFE_MD = str.maketrans({ch: f"&#{ord(ch)};" for ch in "&<>[]()*_!#|\x60\\~"})


def _md(value) -> str:
    return one_line(value, limit=5000).translate(_UNSAFE_MD)


def _reference(value) -> str:
    link = citation(value)
    if not link:
        return "No valid HTTPS citation supplied."
    if not browser_link(link):
        return "External citation (not fetched) · " + _md(link)
    return "<" + link.replace("<", "%3C").replace(">", "%3E") + ">"


def _item(row: dict, extended: bool = False) -> list[str]:
    obs = row["observation"]
    result = [f"- **{_md(obs['title'])}** — {obs['evidence']} · {_md(obs['publisher'])} "
              f"· {row['relevance_basis']} · {display(row['relevance_at'])}",
              f"  {_reference(obs['original_url'])}"]
    if obs["summary"]:
        summary = obs["summary"] if extended else obs["summary"][:360]
        result.append(f"  {_md(summary)}")
    if extended:
        result.append(f"  Evidence scope: {_md(obs['confidence'])}")
        if obs["defensive_actions"]:
            result.append(f"  Defensive action: {_md(obs['defensive_actions'][0])}")
        result.append(f"  Editorial rationale: {row['rationale']}")
    return result


def shortlist(store: Database, db, day: date, until: str, weights) -> list[dict]:
    since = stamp(civil_start(day - timedelta(days=1)))
    criteria = dict(since=since, until=until, qualifying=True, weights=weights)
    ranked = store.query(db, **criteria, limit=25)
    # Ensure coverage of eligible subjects without manufacturing findings or hiding urgent ones.
    by_event = {row["event_id"]: row for row in ranked if row["urgent"]}
    for track in PRIORITY + tuple(t for t in Track if t not in PRIORITY):
        if len(by_event) >= 25:
            break
        for row in store.query(db, **criteria, track=track, limit=2):
            if len(by_event) < 25:
                by_event.setdefault(row["event_id"], row)
    for row in ranked:
        if len(by_event) == 25:
            break
        by_event.setdefault(row["event_id"], row)
    return sorted(by_event.values(), key=lambda row: (
        -row["urgent"], -sum(row[k] * v for k, v in zip(("urgency", "significance", "opportunity"), weights)),
        -int(row["relevance_at"].replace("-", "").replace(":", "").replace("T", "").replace("Z", "")),
        -row["event_id"]))


def save_digest(store: Database, db, *, day: date, when: str, run_id: int, status: str,
                enabled: tuple[Source, ...], weights) -> int:
    rows = shortlist(store, db, day, when, weights)
    health = [dict(r) for r in db.execute("""SELECT r.source_id, r.status, r.found, r.changed, r.cache_hits,
        r.http_status, (SELECT kind FROM source_errors WHERE run_id=r.run_id
        AND source_id=r.source_id ORDER BY id LIMIT 1) AS error FROM source_runs r
        WHERE run_id=? ORDER BY source_id""", (run_id,))]
    covered = {source.track for source in enabled if any(
        row["source_id"] == source.id and row["status"] == "ok" for row in health)}
    included = [r for r in rows if r["urgent"]]
    since = stamp(civil_start(day - timedelta(days=1)))
    out = [f"# {NAME} (CZI) — {day.isoformat()}",
           "", "**Collection digest · no independent deep analysis performed**",
           f"- Observation window: {display(since)} through {display(when)} (America/Chicago)",
           f"- Collection outcome: **{status}** across enabled sources",
           f"- Tracks with at least one successful source: {len(covered)} / {len(Track)}",
           "- Entries are selected from cached and current observations. A date of local discovery is not publication.",
           "- Scope is a bounded feed sample, not an exhaustive intelligence review.", "", "## Read First", ""]
    for row in rows[:3]:
        out.extend(_item(row))
    if not rows:
        out.append("No qualifying findings in this window.")
    previous = db.execute("""SELECT completed_at FROM collection_runs WHERE status='complete'
        AND local_day<? ORDER BY id DESC LIMIT 1""", (day.isoformat(),)).fetchone()
    if previous:
        touched = [r for r in rows if max(r["first_seen_at"], r["material_at"] or "") > previous[0]]
        out.extend(("", "## Delta Since the Previous Complete Briefing", "",
                    f"Previous complete collection: {display(previous[0])}. "
                    f"{len(touched)} shortlisted events were first seen or revised since then."))
        for row in touched[:5]:
            out.extend(_item(row))
    if included:
        out.extend(("", "## Urgent Alerts", ""))
        for row in included:
            out.extend(_item(row, True))
    for track in Track:
        out.extend(("", f"## {track}", ""))
        group = [r for r in rows if r["dominant_track"] == track]
        for row in group:
            out.extend(_item(row, track in PRIORITY))
        if not group:
            out.append("No qualifying entries selected." if track in covered else "No successful source coverage for this track.")
    out.extend(("", "## Cross-Disciplinary Intelligence", ""))
    pairs = relationships(rows)
    for pair in pairs:
        out.extend([f"- INFERRED · {_md(pair['identity'])}. {pair['basis']}.",
                    f"  {_reference(pair['left']['original_url'])} · {_reference(pair['right']['original_url'])}",
                    f"  {pair['implication']} {pair['uncertainty']} {pair['test']}"])
    if not pairs:
        out.append("No substantiated cross-disciplinary connection today.")
    out.extend(("", "## Research Opportunities", ""))
    for task in opportunities(rows):
        out.extend([f"- **{_md(task.headline)}** · {task.action}",
                    f"  Acceptance: {task.acceptance} {_reference(task.citation)}"])
    if not opportunities(rows):
        out.append("No source-linked follow-up selected.")
    out.extend(("", "## Corrections and Source Limitations", ""))
    corrected = [r for r in rows if r["material_at"] and since <= r["material_at"] <= when]
    for row in corrected:
        out.append(f"- Source revision recorded for {_md(row['title'])} at {display(row['material_at'])}.")
    if not corrected:
        out.append("- No material revisions among the selected items.")
    missing = [str(track) for track in Track if track not in covered]
    if missing:
        out.append("- Tracks without a successful source: " + ", ".join(missing))
    disabled = sorted({s.id for s in SOURCES} - {s.id for s in enabled})
    if disabled:
        out.append("- Inactive sources: " + ", ".join(disabled))
    out.extend(("", "## Collection and Report Health", ""))
    for row in health:
        suffix = f" ({row['error']})" if row["error"] else ""
        out.append(f"- {row['source_id']}: {row['status']}{suffix}; normalized {row['found']}, "
                   f"created or revised {row['changed']}; conditional cache hits {row['cache_hits']}.")
    # Clock-only changes, cache hits and finding counts for an unchanged digest are not new revisions.
    semantic = digest_json({"findings": [(r["event_id"], r["digest"], r["material_at"]) for r in rows],
                            "status": status, "health": [(r["source_id"], r["status"], r["error"]) for r in health],
                            "weights": weights})
    key = f"collection-digest:{day.isoformat()}:local-public-collection"
    return _append(db, key, day, "collection digest", "CZI public-source collection", when,
                   "\n".join(out).encode("utf-8") + b"\n", "markdown", status, semantic, run_id=run_id)


def _append(db, key, day, kind, provenance, when, body, format_, coverage, digest, *,
            run_id=None, original=None, parent_id=None, revision_provenance=None) -> int:
    db.execute("""INSERT INTO reports(report_key,report_day,kind,provenance,created_at) VALUES(?,?,?,?,?)
        ON CONFLICT(report_key) DO NOTHING""", (key, day.isoformat(), kind, provenance, when))
    family = db.execute("SELECT id FROM reports WHERE report_key=?", (key,)).fetchone()[0]
    same = db.execute("SELECT id FROM report_revisions WHERE report_id=? AND digest=?", (family, digest)).fetchone()
    if same:
        return same[0]
    if parent_id is None:
        previous = db.execute("SELECT max(id) FROM report_revisions WHERE report_id=?", (family,)).fetchone()[0]
    else:
        previous = parent_id
    return db.execute("""INSERT INTO report_revisions(report_id,parent_id,run_id,digest,format,coverage,created_at,
        provenance,body,original) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                      (family, previous, run_id, digest, format_, coverage, when,
                       revision_provenance or provenance, body, original)).lastrowid


def import_report(store: Database, path: Path, day: date, provenance: str, format_: str, when: str,
                  *, corrects: int | None = None) -> int:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_IMPORT:
            raise InputError("Report import requires a bounded regular file")
        raw = stream.read(MAX_IMPORT + 1)
    if not 0 < len(raw) <= MAX_IMPORT:
        raise InputError("Empty or oversized report")
    provenance = one_line(provenance, 200)
    if not provenance:
        raise InputError("Imported history requires an explicit provenance label")
    try:
        body = raw.decode("utf-8-sig")
    except UnicodeError as err:
        raise InputError("Report import supports UTF-8 only") from err
    if format_ == "json":
        supplied = json_data(raw)
        if (not isinstance(supplied, dict) or supplied.get("schema") != "czi.report.v1"
                or supplied.get("format") not in {"markdown", "text"}
                or iso_day(supplied.get("report_date")) != day or not isinstance(supplied.get("body"), str)):
            raise InputError("Invalid CZI report JSON schema or date")
        format_, body = supplied["format"], supplied["body"]
    if format_ not in {"markdown", "text"} or not body.strip() or "\x00" in body:
        raise InputError("Invalid report body or format")
    try:
        content = body.encode("utf-8")
    except UnicodeEncodeError as err:
        raise InputError("Report body contains invalid Unicode") from err
    digest = hashlib.sha256(raw).hexdigest()
    key = f"import:{day.isoformat()}:{digest_json(provenance)}"
    kind = "imported history"
    revision_provenance = provenance
    with store.write() as db:
        if corrects is not None:
            parent = db.execute("""SELECT r.report_key, r.report_day, r.kind, r.provenance
                FROM reports r JOIN report_revisions v ON v.report_id=r.id WHERE v.id=?""", (corrects,)).fetchone()
            if not parent or parent["report_day"] != day.isoformat():
                raise InputError("Correction needs an existing revision from the requested date")
            key, kind, provenance = parent["report_key"], parent["kind"], parent["provenance"]
            digest = digest_json({"source": revision_provenance, "raw": digest, "corrects": corrects})
        revision = _append(db, key, day, kind, provenance, when, content, format_,
                           "imported · claims unverified" if corrects is None else "owner correction · claims unverified",
                           digest, original=raw, parent_id=corrects, revision_provenance=revision_provenance)
        store.audit(db, when, "report-import", revision, "stored or already present")
        return revision


def archive(store: Database, *, month: str = "", limit: int = 1000) -> list[dict]:
    with store.read() as db:
        return [dict(x) for x in db.execute("""SELECT r.id AS family_id, r.report_day, r.kind, v.provenance,
            v.id, v.parent_id, v.coverage, v.format, v.created_at FROM reports r JOIN report_revisions v
            ON v.report_id=r.id WHERE r.report_day LIKE ? ORDER BY r.report_day DESC, v.id DESC LIMIT ?""",
                                            (month + "%", limit))]


def revision(store: Database, id_: int) -> dict:
    with store.read() as db:
        row = db.execute("""SELECT r.report_day,r.kind,v.provenance,v.id,v.parent_id,v.format,v.coverage,
            v.created_at,v.body,v.original FROM reports r JOIN report_revisions v ON v.report_id=r.id
            WHERE v.id=?""", (id_,)).fetchone()
    if not row:
        raise ValueError("Report revision does not exist")
    return dict(row)


def _packet(row: dict) -> dict:
    return {"schema": "czi.report.v1", "report_date": row["report_day"], "format": row["format"],
            "body": row["body"].decode("utf-8"), "provenance": row["provenance"], "coverage": row["coverage"],
            "revision": row["id"], "supersedes": row["parent_id"]}


def export_report(store: Database, id_: int, output: Path, mode: str) -> None:
    row = revision(store, id_)
    if mode == "json":
        data = (json.dumps(_packet(row), ensure_ascii=False, indent=2) + "\n").encode()
    else:
        data = row["original"] if mode == "original" and row["original"] is not None else row["body"]
    atomic_bytes(output, data, replace_existing=False)


def export_period(store: Database, start: date, end: date, output: Path) -> int:
    if end < start:
        raise ValueError("Invalid archive date range")
    packets, total = [], 0
    with store.read() as db:
        for row in db.execute("""SELECT r.report_day,v.* FROM reports r
            JOIN report_revisions v ON r.id=v.report_id
            WHERE report_day BETWEEN ? AND ? ORDER BY r.report_day,v.id""", (start.isoformat(), end.isoformat())):
            packet = _packet(dict(row))
            if row["original"] is not None:
                packet["original_utf8"] = row["original"].decode("utf-8")
            encoded = json.dumps(packet, ensure_ascii=False).encode()
            total += len(encoded)
            if total > MAX_PERIOD or len(packets) >= 5000:
                raise ValueError("Archive export limit exceeded. Export a smaller period.")
            packets.append(encoded)
    data = b'{"schema":"czi.archive.v1","reports":[\n' + b",\n".join(packets) + b"\n]}\n"
    atomic_bytes(output, data, replace_existing=False)
    return len(packets)


def trend_snapshot(store: Database, day: date, days: int) -> list[dict]:
    start, end = day - timedelta(days=days - 1), day + timedelta(days=1)
    start_at, end_at = stamp(civil_start(start)), stamp(civil_start(end))
    results = []
    with store.read() as db:
        counts = dict(db.execute("""SELECT t.track, count(*) FROM findings f JOIN event_tracks t
            ON t.event_id=f.event_id WHERE f.qualifies=1 AND f.relevance_at>=? AND f.relevance_at<? GROUP BY t.track""",
                                 (start_at, end_at)).fetchall())
        success = {s.id: set() for s in SOURCES}
        for row in db.execute("""SELECT r.local_day, s.source_id FROM source_runs s
            JOIN collection_runs r ON r.id=s.run_id
            WHERE s.status='ok' AND r.local_day>=? AND r.local_day<?""", (start.isoformat(), end.isoformat())):
            if row["source_id"] in success:
                success[row["source_id"]].add(row["local_day"])
        for track in Track:
            required = [success[s.id] for s in SOURCES if s.track == track and s.default_enabled]
            covered = len(set.intersection(*required)) if required else 0
            examples = store.query(db, track=track, since=start_at, until=end_at, qualifying=True, limit=2)
            results.append({"track": track, "start": str(start), "end": str(day), "days": days,
                            "covered": covered, "distinct": counts.get(track, 0), "examples": examples,
                            "confidence": "Limited sampling" if covered < days else "Descriptive only",
                            "limitation": "Coverage is successful built-in fetches, not source exhaustiveness.",
                            "counterevidence": "Contradictory events were not independently assessed.",
                            "relevance": "Use for research triage, not estimates of attack prevalence or impact.",
                            "test": "Compare equal-coverage windows and corroborate changes against primary records."})
    return results
