# CyberZro Intelligence 0.1.0 acceptance

## Native edition verification — Dec 27, 2026

This supersedes the native-rendering statements in the Dec 11 section below. That
handoff skipped its native tests, and its native window did not launch: `ui.py`
raised `NameError` while building the section bar. The fix and regression tests
are in this revision.

Observed in a Linux container with PySide6 6.12.1 and Qt offscreen: **63 tests
run, 63 passed, 0 skipped** on Python 3.13.18 and 3.14.6. The browser production
build reproduced the tracked `web/dist/` byte for byte, and `npm audit` reported
no known vulnerabilities.

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

The timer and service ran under an isolated `systemd --user` 255 manager with
fixture sources, shortened waits and a shifted clock. That covered retry after
a failed run, recovery at the next login, no second collection for a finished
day, collection when the DNS check never succeeds, and release of the start limit
by the next morning.

Not verified: live publisher collection, the timer on a real desktop, and a
physical KDE Plasma session on Wayland or X11.

Known issues: long headlines on the native Front Page and compact brief are cut
off at the column edge, and so is the header status at common window widths. The
story reader and the browser edition show headlines in full. A source URL selected
and copied by hand from the reader contains invisible line-break characters; use
COPY CITATION instead.

## Current editorial-redesign status — VERIFIED WITH LISTED LIMITS

**Dec 11, 2026, managed verification sandbox.** The React browser publication,
its production build and the Python backend/fixture suite passed the final gates
recorded below. This is a development-handoff result, not a production-readiness
or WCAG-conformance declaration. The native broadsheet's current rendering was
not exercised because PySide6 was unavailable; its four native smoke tests were
skipped. No publisher collection, target-workstation validation or public
deployment was performed.

Final environment: Node v20.20.2, npm 11.19.0, Python 3.12.12,
SQLite 3.40.1 with FTS5, Chromium and Python Playwright. Browser verification
used the read-only fixture bridge at `http://127.0.0.1:8765/` and the actual
production bundle. Axe-core existed only in the isolated verification runtime;
it is not a product dependency.

### Browser fixture provenance

The browser edition contained 12 records generated through the real CISA KEV
adapter and storage transaction path. They were verification fixtures, not
current cybersecurity reporting. Fixture source text was treated as untrusted
content. No live publisher success, independent technical verification or
operational detection is asserted.

### Final commands and observed results

The Python suite ran from the checkout root:

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

Observed result: **36 tests run; 32 passed; 4 skipped; OK**. All four skips were
native desktop smoke tests caused by unavailable PySide6. This result includes
backend, newsroom, bridge and other non-native tests; it is not current native
UI rendering verification.

The final browser build ran from the isolated runtime containing the final
source and lockfile. `npm run build` executes `tsc --noEmit && vite build`:

```sh
npm run build
```

Observed result:

```text
✓ 42 modules transformed.
dist/index.html                   0.95 kB │ gzip:  0.51 kB
dist/assets/index-7bEHWZ4G.css   58.59 kB │ gzip: 11.13 kB
dist/assets/index-BQ51wKVK.js   290.11 kB │ gzip: 89.65 kB
✓ built in 1.08s
```

The isolated verification runtime then ran its interaction, visual and
accessibility audit entry points with Python. The interaction report contains
**138 checks: 138 passed, 0 failed**. Coverage included masthead/beat navigation,
conditional Breaking Wire, story selection, keyboard search and navigation,
source-attributed reader routes, immutable revisions, save/share/citation
controls, reading progress, next-story navigation, saved reading, both themes,
reduced motion, sparse and empty editions, long headlines, broken images,
unavailable canvas recovery, the publication error boundary, loading/error
states, read-only Sync and blocked browser storage.

Dedicated final scenarios also verified:

- A genuine browser-offline reload controlled by the service worker restored
  one cached frontispiece with cache disclosure. Restoring the network and using
  manual Sync recovered the edition. The deliberate offline `/api/edition`
  failure was expected and was not service-worker cached.
- A delayed response for story 11 could not replace the active story 12 headline
  or immutable revision digests.
- Unsupported `czi.edition.v0` and `czi.story.v0` payloads produced explicit
  schema errors. Retrying valid responses restored the front page and reader;
  the story's source synopsis remained available during detail failure.
- Rendered standalone controls met the measured 32 px desktop and 44 px narrow
  layout minima. Field controls remained 48 px high. No horizontal overflow was
  introduced.
- At 390 px with reduced motion, the ticker showed exactly one complete urgent
  filing in a measured 45 px-high region rather than animating or compressing
  every urgent item. The Breaking Wire desk remains the route to the full set.

Deliberately induced 404, 503, offline, broken-image and error-boundary events
were classified separately from regressions. No unexpected page errors were
reported by the final interaction suite.

### Final viewport, canvas and performance measurements

| Case | Document width | Effective DPR | Canvas backing store | Allocated pixels | Animation-only FPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1440×900, requested DPR 1 | 1440 | 1.00 | 1440×854 | 1,229,760 | 57.1 |
| 1920×1080, requested DPR 1 | 1920 | 1.00 | 1800×961 | 1,729,800 | 57.0 |
| 390×844, requested DPR 1 | 390 | 1.00 | 390×279 | 108,810 | 62.2 |
| 768×1024, requested DPR 1 | 768 | 1.00 | 768×352 | 270,336 | 61.1 |
| 1440×900, requested DPR 3 | 1440 | 1.40 | 2011×1193 | 2,399,123 | 57.8 |

All five final cases reported no horizontal overflow, console errors, page
errors, HTTP error responses or request failures. Every case remained at or
below the DPR 2 ceiling and the 2,400,000-pixel backing-store cap. FPS values
are animation-counter samples from this host, not guaranteed or cross-device
performance results.

Final screenshots were directly inspected for the dark and light front pages,
reader, 390/768 px layouts, sparse edition, long headlines, broken-image cover,
reduced-motion mobile ticker, empty edition, error state and cached-offline
state. The reader capture began at the top; long headlines wrapped without
horizontal clipping; sparse selection and explicit recovery states remained
visible.

### Automated accessibility result and limits

Seven scenarios—dark front, light front, dark desktop reader, dark mobile front,
dark mobile long-headline reader, search dialog and empty edition—reported
**zero automated axe violations**. Axe marked color-contrast review incomplete
for respectively 48, 48, 5, 48, 5, 55 and 0 nodes. These incomplete items are
not counted as violations, but they prevent a claim of complete automated
contrast review or full WCAG certification. Canvas and deterministic cover views
received direct visual inspection.

Actual OS-level hidden-tab switching was not produced in headless or Xvfb
Chromium. The visibility handler was exercised with a controlled synthetic
`visibilitychange`; real background-tab lifecycle behavior remains unverified.
Offscreen intersection pausing, cleanup, reduced-motion static rendering and
canvas-unavailable fallback were covered by the browser checks.

### Current Python fixture benchmarks

| Measured case | Result |
| --- | ---: |
| Fresh fixture migration | 3.6 ms |
| Ingest 20,000 fixture events into SQLite | 3.60 s |
| Exact identifier search, median fixture query | 0.80 ms |
| Fixture database after ingest | 62,447,616 bytes |

These are development-host fixture timings. They do not measure live network
throughput, native rendering, target-workstation startup or production load.

### Remaining release gates

1. Install PySide6 Essentials and run the native broadsheet on the target
   workstation, including physical display scaling, keyboard navigation,
   Wayland/X11 behavior, native dialogs and source-refresh cancellation.
2. Exercise genuine OS-level foreground/background tab switching and confirm
   animation suspension and recovery on the intended browsers.
3. Complete manual accessibility review, including the axe-incomplete contrast
   nodes and any canvas-specific assistive-technology requirements.
4. Run authorized live source collection separately; fixture success does not
   establish publisher availability, feed correctness or current reporting.

## Historical baseline

This was the implemented and tested baseline, not a production-readiness
declaration. The supplied repository had only a README. No previous
prototype, historical archive, target workstation or official art was in
scope to inspect, import or modify.

### Coverage matrix (pre-redesign)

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

### Recorded verification (pre-redesign)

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
   Start the checkout offline and inspect the broadsheet Front Page, compact
   mode, keyboard navigation, Wayland, and X11 if used.
2. Run an authorized live refresh with normal routing and verify each
   published source in Source Health. Confirm the expected publisher
   throttles and a partial run without erasing the prior complete digest.
3. Verify a backup and restore in a separate XDG data directory before
   replacing any real profile. Only then choose whether to enable the
   optional app-open scheduler or user timer.
