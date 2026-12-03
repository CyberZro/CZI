# CyberZro Intelligence 0.1.0 acceptance

This is the implemented and tested baseline, not a production-readiness
declaration. The supplied repository had only a README. No previous
prototype, historical archive, target workstation or official art was in
scope to inspect, import or modify.

## Coverage matrix

| Handoff area | Status | Evidence and limits |
| --- | --- | --- |
| Native foundation, offline startup, product identity | TESTED | `cli.py`, `config.py`, `store.py` and `ui.py`. Offscreen startup, settings, sixteen views, seven tracks and local files. |
| Secure source collection | TESTED with fixtures | `sources.py`, `adapters.py`, `http_client.py`. Official endpoint documentation/metadata inspected. No blanket live success is asserted. Bellingcat stays off pending validation. NVD, vendor feeds, additional research publishers and security-advisory catalogs are not enabled. |
| Evidence and dates | TESTED | Separate event, publication, update, local discovery and material timestamps. All five evidence values supported. KEV designation requires the registry-bound CISA adapter. Independent vulnerability mechanism, affected version research, CVSS, attribution and replication are not inferred. |
| Identity, corrections and source links | TESTED | Canonical CVE/arXiv/repo/release/URL identities, multi-track membership and immutable versions. Secondary stories with no strong shared ID are not automatically merged. Same-identity support and revision history are visible. No general event graph. |
| Dashboard, Read First, alerts, search, notes and compact view | TESTED offscreen | Persisted fixtures drive the views. All five emerging subtracks classified and filterable. Table search, saved status, review and notes exercised. Physical scaling, tray support, system browser handoff, notification delivery and KDE behavior are not verified. |
| Editorial priorities and research opportunities | IMPLEMENTED and partly TESTED | `editorial.py`. Separately weighted urgency, significance and opportunity. Non-executable, source-linked follow-up suggestions with acceptance criteria. No guarantee of a daily quota or independent technical analysis. |
| Briefings, deltas, historical archive and recovery | TESTED with fixtures | `reports.py`. Source coverage, previous complete briefing delta when available, digest revisions, exact imports, corrections, month view, single and period export, backup integrity. Production restore on the target workstation was not performed. |
| Cross-disciplinary connections | IMPLEMENTED, conservative | Structured cross-source identifier match only. Otherwise the digest says that no connection is substantiated. General causal inference is not implemented. |
| 7- and 30-day patterns | TESTED with limited fixture history | Distinct observed events, per-track coverage/dates, citations, limits and a validation test. Insufficient coverage is labeled, contradictory evidence is not independently assessed, and no prevalence inference is made. |
| GitHub Radar | TESTED with fixtures | Published release, date, repo, license and maintenance metadata for a curated defensive watchlist. No source audit, commit-history discovery, manual project installation or assessment of supported platforms and dependencies. |
| 09:30 America/Chicago scheduling | TESTED in logic and database | Spring/fall DST, shared locking and slot idempotency. Application-open opt-in. `systemd --user` artifacts are IMPLEMENTED but deployment and live catch-up were not performed. |
| Optional LLM, private Pages and Plasma QML widget | PROPOSED/deferred | Architectural boundaries only. No inference network, Page synchronization or plasmoid shipped. Compact mode is a native Qt window. |
| Final hardening and rollback | TESTED within fixture scope | Triple pass described in [security review](SECURITY.md). [Operations](OPERATION.md) documents install, restore and removal. Target installation, notification behavior and full performance/recovery exercises are release gates. |

## Recorded verification

Run from the checkout root. Commands do not activate collection or contact
publishers. The second command requires PySide6 and a usable Qt offscreen
platform plugin. No app profile is used by fixtures.

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 -B -m unittest discover -s tests -p test_ui.py -v
```

**Dec 3, 2026, managed Debian 13.** Python 3.12.14, SQLite 3.53.1/FTS5.
The offline suite passed 22 core tests and skipped the three Qt-only entries.
The separate workspace virtual environment with PySide6 Essentials and
Qt 6.10.2 passed all three offscreen tests. The sandbox reported an
unwritable Fontconfig cache and offscreen window-raise limitations. These
did not fail the tests.

| Measured case | Result |
| --- | --- |
| Fresh fixture migration | 10.1 ms |
| Ingest 20,000 synthetic events into SQLite | 5.86 s |
| Exact identifier search, median of seven fixture queries | 0.94 ms |
| Main fixture database after ingest | 62,447,616 bytes |
| Offscreen first show and event processing | 352–639 ms including a 50 ms fixture wait |

These are development-host timings. Network throughput, process memory,
hardware scaling, tray rendering and Garuda/Plasma startup have not been
benchmarked. The Qt suite opens a roughly 228 KB report but does not
measure rendering latency in isolation.

## Target workstation go/no-go

1. Confirm the installed Python, SQLite, Qt and Plasma versions on Garuda.
   Start the checkout offline and inspect dashboard, compact mode, keyboard
   navigation, Wayland, and X11 if used.
2. Run an authorized live refresh with normal routing and verify each
   published source in Source Health. Confirm the expected publisher
   throttles and a partial run without erasing the prior complete digest.
3. Verify a backup and restore in a separate XDG data directory before
   replacing any real profile. Only then choose whether to enable the
   optional app-open scheduler or user timer.
