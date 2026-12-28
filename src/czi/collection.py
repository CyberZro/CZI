from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
import base64
import binascii
import fcntl
from hashlib import sha256
import json
import logging
from pathlib import Path
import sqlite3
from threading import Event
from time import monotonic
from typing import Callable

from . import adapters
from .config import Paths, Preferences, atomic_bytes, private_file
from .http_client import FetchError, HTTPClient, Response
from .reports import save_digest
from .security import InputError
from .sources import enabled_sources, Source
from .store import Database
from .timekeeping import due_day, local_day, now_utc, stamp

LOG = logging.getLogger(__name__)
_MAX_CACHE = 6 * 1024 * 1024


@contextmanager
def collection_lock(path: Path):
    private_file(path)
    with path.open("rb+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            try:
                yield True
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True)
class Cached:
    etag: str
    modified: str
    data: bytes


class Cache:
    def __init__(self, directory: Path):
        self.directory = directory

    def _key(self, url: str) -> Path:
        return self.directory / (sha256(url.encode()).hexdigest() + ".json")

    def get(self, url: str, limit: int) -> Cached | None:
        path = self._key(url)
        try:
            path.lstat()
            private_file(path)
            with path.open("rb") as src:
                raw = src.read(_MAX_CACHE + 1)
            if len(raw) > _MAX_CACHE:
                return None
            row = json.loads(raw)
            data = base64.b64decode(row["data"], validate=True)
            if not 0 < len(data) <= limit:
                return None
            if (not isinstance(row["etag"], str) or not isinstance(row["modified"], str)
                    or row["at"] < stamp(now_utc() - timedelta(days=7))):
                return None
            return Cached(row["etag"], row["modified"], data)
        except (OSError, ValueError, RecursionError, KeyError, TypeError, binascii.Error):
            return None

    def put(self, url: str, entry: Cached) -> None:
        if not (entry.etag or entry.modified):
            self._key(url).unlink(missing_ok=True)
            return
        value = json.dumps({"etag": entry.etag, "modified": entry.modified, "at": stamp(now_utc()),
                            "data": base64.b64encode(entry.data).decode("ascii")}).encode("ascii")
        atomic_bytes(self._key(url), value, replace_existing=True)

    def prune(self):
        entries = sorted((p for p in self.directory.glob("*.json")
                          if len(p.stem) == 64 and all(c in "0123456789abcdef" for c in p.stem)),
                         key=lambda p: p.lstat().st_mtime, reverse=True)
        size = 0
        for pos, path in enumerate(entries):
            size += path.lstat().st_size
            if pos >= 64 or size > 32 * 1024 * 1024:
                path.unlink(missing_ok=True)


class SourceSession:
    def __init__(self, source: Source, http: HTTPClient, cache: Cache, cancel: Event, limit_at: float):
        self.source, self.http, self.cache, self.cancel, self.limit_at = source, http, cache, cancel, limit_at
        self.requests = self.hits = 0
        self.status: int | None = None
        self.retry: str | None = None
        self.pending: dict[str, Cached] = {}

    def fetch(self, url: str) -> bytes:
        if self.cancel.is_set():
            raise FetchError("cancelled", "Collection cancelled")
        if monotonic() >= self.limit_at or self.requests >= self.source.budget:
            raise FetchError("budget", "Collection request or time budget exhausted")
        if not self.source.allows(url):
            raise FetchError("policy", "Adapter requested an unapproved URL")
        if self.source.adapter == "arxiv" and self.cancel.wait(3.1):
            raise FetchError("cancelled", "Collection cancelled")
        self.requests += 1
        cached = self.cache.get(url, self.source.max_bytes)
        outcome: Response = self.http.get(url, allowed=self.source.allows, max_bytes=self.source.max_bytes,
                                          cancel=self.cancel, etag=cached.etag if cached else "",
                                          modified=cached.modified if cached else "")
        self.status = outcome.status
        if outcome.retry_at:
            self.retry = max(outcome.retry_at, self.retry or "")
        if outcome.status == 304:
            if not cached:
                raise FetchError("protocol", "Publisher returned 304 without a usable local cache", status=304)
            self.hits += 1
            self.pending[url] = Cached(outcome.etag or cached.etag, outcome.modified or cached.modified, cached.data)
            return cached.data
        self.pending[url] = Cached(outcome.etag, outcome.modified, outcome.data)
        return outcome.data

    def save_cache(self) -> None:
        for url, entry in self.pending.items():
            self.cache.put(url, entry)


@dataclass(frozen=True)
class RunResult:
    status: str
    run_id: int | None = None
    report_id: int | None = None
    sources: tuple[tuple[str, str, int, str], ...] = ()


def refresh(paths: Paths, store: Database, prefs: Preferences, *, trigger: str = "manual",
            cancel: Event | None = None, progress: Callable[[str], None] = lambda _: None,
            http: HTTPClient | None = None, clock=now_utc) -> RunResult:
    if prefs.offline:
        return RunResult("offline mode")
    enabled = enabled_sources(prefs.disabled_sources, prefs.optional_sources)
    if not enabled:
        return RunResult("no enabled sources")
    cancel = cancel or Event()
    with collection_lock(paths.lock) as claimed:
        if not claimed:
            return RunResult("collection already running")
        started = clock()
        slot = due_day(started, timer_catchup=trigger == "timer") if trigger != "manual" else None
        if trigger != "manual" and slot is None:
            return RunResult("not due")
        client = http if http is not None else HTTPClient()
        run_id = store.new_run(trigger, str(slot) if slot else None, str(local_day(started)), stamp(started), enabled)
        if run_id is None:
            return RunResult("scheduled slot already attempted")
        cache, results, unreachable = Cache(paths.cache), {}, set()
        limit_at = monotonic() + 115.0

        def attempts():
            yield from enabled
            # A run at wake or login can start before the network is up. Once a source answers, retry the ones it missed.
            if any(state in {"ok", "partial"} for _, state, _, _ in results.values()):
                yield from [source for source in enabled if source.id in unreachable]

        for source in attempts():
            if cancel.is_set():
                break
            progress(f"Collecting {source.name}")
            attempted = stamp(clock())
            store.start_source(run_id, source.id, attempted)
            session = SourceSession(source, client, cache, cancel, limit_at)
            observations, issues = (), ()
            try:
                if (pause := store.backoff(source.id, attempted)):
                    raise FetchError("rate", "Publisher backoff is still active", retry_at=pause)
                batch = adapters.collect(source, session.fetch, clock())
                observations, issues = batch.observations, batch.issues
                status = "partial" if issues else "ok"
            except FetchError as err:
                status, issues = ("cancelled" if err.kind == "cancelled" else "failed"), (err,)
                if err.kind in {"dns", "network", "timeout"}:
                    unreachable.add(source.id)
            except InputError as err:
                status, issues = "failed", (FetchError("format", str(err)),)
            if cancel.is_set() and status in {"ok", "partial"}:
                status, observations = "cancelled", ()
                issues = (FetchError("cancelled", "Collection cancelled before committing source"),)
            retries = [e.retry_at for e in issues if e.retry_at]
            retry_at = max([session.retry or "", *retries]) or None
            http_status = next((e.status for e in issues if e.status is not None), session.status)
            completed = stamp(clock())
            try:
                count, _ = store.finish_source(run_id, source, completed, observations, status, issues,
                                               http_status=http_status, retry_at=retry_at, cache_hits=session.hits)
            except InputError:
                status, count = "failed", 0
                issues = (FetchError("policy", "Normalized observations were rejected; source transaction rolled back"),)
                store.finish_source(run_id, source, completed, (), status, issues, http_status=http_status)
            results[source.id] = (source.id, status, count, str(issues[0]) if issues else "")
            if status == "ok":
                try:
                    session.save_cache()
                    cache.prune()
                except OSError:
                    LOG.warning("Disposable HTTP cache could not be written")
        outcomes = tuple(results.values())
        status = ("cancelled" if cancel.is_set() else "complete" if all(r[1] == "ok" for r in outcomes)
                  else "partial" if any(r[1] == "ok" or r[2] for r in outcomes) else "failed")
        when = stamp(clock())
        report = None
        if status in {"complete", "partial"}:
            progress("Writing collection digest")

            def report(db):
                return save_digest(store, db, day=local_day(started), when=when, run_id=run_id, status=status,
                                   enabled=enabled, weights=prefs.weights)
        try:
            revision = store.finish_run(run_id, status, when, report)
        except (sqlite3.Error, ValueError, OSError):
            if report is None:
                raise
            status, revision = "report failed", store.finish_run(run_id, "report failed", when)
            LOG.warning("Report could not be committed; earlier revisions remain unchanged")
        return RunResult(status, run_id, revision, outcomes)
