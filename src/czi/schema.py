"""Versioned, transaction-scoped SQLite schema."""

SCHEMA_VERSION = 1

MIGRATIONS = {
    1: (
        """CREATE TABLE sources(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, publisher TEXT NOT NULL, track TEXT NOT NULL,
            endpoint TEXT NOT NULL, adapter TEXT NOT NULL, priority INTEGER NOT NULL, confidence TEXT NOT NULL)""",
        """CREATE TABLE collection_runs(
            id INTEGER PRIMARY KEY, trigger TEXT NOT NULL, scheduled_day TEXT UNIQUE, local_day TEXT NOT NULL,
            started_at TEXT NOT NULL, completed_at TEXT, status TEXT NOT NULL, report_id INTEGER,
            requested_sources INTEGER NOT NULL)""",
        """CREATE TABLE source_runs(
            run_id INTEGER REFERENCES collection_runs(id), source_id TEXT REFERENCES sources(id),
            started_at TEXT, completed_at TEXT, status TEXT NOT NULL, found INTEGER NOT NULL DEFAULT 0,
            changed INTEGER NOT NULL DEFAULT 0, http_status INTEGER, retry_at TEXT, cache_hits INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(run_id, source_id))""",
        """CREATE TABLE source_errors(
            id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, source_id TEXT NOT NULL,
            kind TEXT NOT NULL, message TEXT NOT NULL, http_status INTEGER,
            FOREIGN KEY(run_id, source_id) REFERENCES source_runs(run_id, source_id))""",
        """CREATE TABLE events(
            id INTEGER PRIMARY KEY, event_key TEXT NOT NULL UNIQUE, first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL, material_at TEXT)""",
        """CREATE TABLE event_tracks(
            event_id INTEGER REFERENCES events(id), track TEXT NOT NULL, PRIMARY KEY(event_id, track))""",
        """CREATE TABLE source_observations(
            id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id),
            source_id TEXT NOT NULL REFERENCES sources(id), source_record_id TEXT NOT NULL,
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, source_updated_at TEXT,
            UNIQUE(source_id, source_record_id))""",
        """CREATE TABLE observation_versions(
            id INTEGER PRIMARY KEY, observation_id INTEGER NOT NULL REFERENCES source_observations(id),
            digest TEXT NOT NULL, collected_at TEXT NOT NULL, payload TEXT NOT NULL)""",
        """CREATE TABLE event_revisions(
            id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id),
            previous_version_id INTEGER REFERENCES observation_versions(id),
            version_id INTEGER NOT NULL REFERENCES observation_versions(id), created_at TEXT NOT NULL, reason TEXT NOT NULL)""",
        """CREATE TABLE claims(
            id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES observation_versions(id),
            statement TEXT NOT NULL, evidence TEXT NOT NULL, qualifier TEXT NOT NULL, citation_url TEXT NOT NULL)""",
        """CREATE TABLE findings(
            event_id INTEGER PRIMARY KEY REFERENCES events(id),
            version_id INTEGER NOT NULL REFERENCES observation_versions(id),
            title TEXT NOT NULL, summary TEXT NOT NULL, identifiers TEXT NOT NULL, dominant_track TEXT NOT NULL,
            subtrack TEXT NOT NULL,
            evidence TEXT NOT NULL, urgent INTEGER NOT NULL, urgency INTEGER NOT NULL, significance INTEGER NOT NULL,
            opportunity INTEGER NOT NULL, rationale TEXT NOT NULL, qualifies INTEGER NOT NULL,
            relevance_at TEXT NOT NULL, relevance_basis TEXT NOT NULL)""",
        """CREATE TABLE user_state(
            event_id INTEGER PRIMARY KEY REFERENCES events(id), saved INTEGER NOT NULL DEFAULT 0,
            review TEXT NOT NULL DEFAULT 'Unread', note TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL, CHECK(review IN ('Unread','Read','Reviewed')))""",
        """CREATE TABLE reports(
            id INTEGER PRIMARY KEY, report_key TEXT NOT NULL UNIQUE, report_day TEXT NOT NULL,
            kind TEXT NOT NULL, provenance TEXT NOT NULL, created_at TEXT NOT NULL)""",
        """CREATE TABLE report_revisions(
            id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL REFERENCES reports(id),
            parent_id INTEGER REFERENCES report_revisions(id), run_id INTEGER REFERENCES collection_runs(id),
            digest TEXT NOT NULL, format TEXT NOT NULL, coverage TEXT NOT NULL, created_at TEXT NOT NULL,
            provenance TEXT NOT NULL,
            body BLOB NOT NULL, original BLOB, UNIQUE(report_id, digest))""",
        """CREATE TABLE audit_events(
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, action TEXT NOT NULL, target_id INTEGER, outcome TEXT NOT NULL)""",
        "CREATE INDEX ix_obs_event ON source_observations(event_id)",
        "CREATE INDEX ix_obs_versions ON observation_versions(observation_id,id DESC)",
        "CREATE INDEX ix_event_material ON events(material_at DESC)",
        "CREATE INDEX ix_event_tracks ON event_tracks(track,event_id)",
        "CREATE INDEX ix_source_history ON source_runs(source_id,run_id DESC)",
        "CREATE INDEX ix_collection_day ON collection_runs(local_day,status)",
        "CREATE INDEX ix_report_day ON reports(report_day DESC)",
        "CREATE INDEX ix_findings_relevance ON findings(relevance_at DESC)",
        "CREATE INDEX ix_findings_urgent ON findings(urgent,relevance_at DESC)",
        """CREATE TRIGGER reports_immutable_update BEFORE UPDATE ON report_revisions
            BEGIN SELECT RAISE(ABORT, 'Report revisions are immutable'); END""",
        """CREATE TRIGGER reports_immutable_delete BEFORE DELETE ON report_revisions
            BEGIN SELECT RAISE(ABORT, 'Report revisions are immutable'); END""",
        """CREATE TRIGGER obs_immutable_update BEFORE UPDATE ON observation_versions
            BEGIN SELECT RAISE(ABORT, 'Observation versions are immutable'); END""",
        """CREATE TRIGGER obs_immutable_delete BEFORE DELETE ON observation_versions
            BEGIN SELECT RAISE(ABORT, 'Observation versions are immutable'); END""",
    ),
}

FTS = (
    """CREATE VIRTUAL TABLE findings_fts USING fts5(title, summary, identifiers,
        content='findings', content_rowid='event_id', tokenize='unicode61 remove_diacritics 2')""",
    """CREATE TRIGGER fts_insert AFTER INSERT ON findings BEGIN
        INSERT INTO findings_fts(rowid,title,summary,identifiers)
        VALUES(new.event_id,new.title,new.summary,new.identifiers);
        END""",
    """CREATE TRIGGER fts_remove AFTER DELETE ON findings BEGIN
        INSERT INTO findings_fts(findings_fts,rowid,title,summary,identifiers)
        VALUES('delete',old.event_id,old.title,old.summary,old.identifiers);
        END""",
    """CREATE TRIGGER fts_revise AFTER UPDATE OF title,summary,identifiers ON findings BEGIN
        INSERT INTO findings_fts(findings_fts,rowid,title,summary,identifiers)
        VALUES('delete',old.event_id,old.title,old.summary,old.identifiers);
        INSERT INTO findings_fts(rowid,title,summary,identifiers)
        VALUES(new.event_id,new.title,new.summary,new.identifiers);
        END""",
)
