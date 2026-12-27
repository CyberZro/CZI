# CyberZro Intelligence architecture and source policy

## ADR-001 · native reader, local evidence

**Accepted.** Use Python and Qt Widgets on Linux, SQLite for durable data,
and a stdlib-only collection core. Qt model/view, a bounded page size and a
worker QThread keep collection independent of the GUI. Replacing the native
reader with a browser-only shell would discard the existing desktop interaction
model. A service database would make an offline workspace depend on a network
or daemon. ADR-002 therefore adds a constrained browser projection without
replacing this native foundation.

```text
Approved publisher metadata ── exact request policy ── bounded HTTPS
    │                                                        │
    │                                     disposable XDG cache (validators)
    ▼
Format adapter ── typed observation + claim ── SQLite source transaction
                                                   │
     canonical event / track memberships ◀── immutable source versions
                │                                  │
                ▼                                  ▼
     searchable current projection           audit and run health
                │                                  │
       Qt / headless CLI ◀── immutable digest + archival revisions
```

| Component | Responsibilities and boundaries |
| --- | --- |
| `domain.py`, `editorial.py`, `timekeeping.py` | Taxonomy, evidence, separate ranking axes, civil-time calculations. Editorial scores never set evidence. |
| `sources.py`, `adapters.py` | Fixed request identities, per-source budgets and typed normalization. No links in responses influence the fetch graph outside the bounded HN item ID grammar. |
| `http_client.py`, `security.py` | Public endpoint and redirect validation, DNS pinning, TLS, wire/format limits and inert content projections. |
| `collection.py` | Cross-process lease, manual or daily slot, isolated source transactions, conditional caching and outcome accounting. |
| `schema.py`, `store.py` | Migrations, canonical events, observation history, evidence, search projection, review state and verified backup. |
| `reports.py` | Source-linked briefings, report revisions and provenance, exact original imports, distinct-event coverage summaries. |
| `newsroom.py` | Shared deterministic edition selection, chronological wire projection, source-summary readers and SHA-256-derived editorial cover specifications. Empty beats remain empty. |
| `ui*.py`, `cli.py` | Native broadsheet, full-page reader and explicit user actions. Offline is supported. There is no source-specific parsing in the GUI. |
| `web_bridge.py`, `web/` | Optional loopback browser publication. React and Vite are build/interface dependencies; Python remains the owner of SQLite and collection. |

## ADR-002 · optional read-only browser publication

**Accepted.** Provide the same publication in a browser while retaining the
native PySide6 application. `czi web` serves the built `web/dist/` shell and
three read-only endpoints: `GET /api/health`, `GET /api/edition`, and
`GET /api/story?id=<positive integer>`. The server binds to `127.0.0.1`, checks
loopback `Host` and allowed development/preview `Origin` values, rejects
mutations and traversal, and never starts collection.

The browser uses hash-addressable front, beat, search, saved, wire and story
routes. Successful edition reads may be cached for explicit offline recovery;
the service worker does not intercept or cache `/api/` responses. Browser
saved/read/theme state is local to that browser. Native private notes are not
serialized into browser payloads, and browser actions cannot mutate native
SQLite state. Source synopses remain source synopses: the interface does not
manufacture article bodies or substitute demonstration stories for missing data.

Node.js is a browser build/development dependency only. No always-on service,
remote account, cloud synchronization, telemetry or automatic publisher
collection is introduced. The optional browser shell is supported from a
checkout, which tracks the generated `web/dist/`, and from the documented
profile install, which copies it beside the package. The Python distribution
does not include it.

## Data and timing

- `events.event_key` is deterministic within a stable identity namespace.
  CISA CVE IDs, arXiv IDs without versions, GitHub numeric repository/release
  IDs and canonical URLs are supported. Untrusted text mentioning a CVE
  does not merge it into a CISA event. Title similarity is not used.
- Each source record has independent first/last-seen and publisher update
  times. `observation_versions`, `event_revisions` and `claims` preserve the
  source changes and citation scope. Event track memberships retain cross
  listings even though the current view chooses one representative source.
- `findings` stores the query projection. FTS5 triggers maintain its index.
  A bounded token query falls back to a slower SQLite scan if FTS5 is not
  available. Bookmarks, review state, tags and notes are independent of
  evidence refreshes.
- The run/source/error tables distinguish attempts, accepted source records,
  partial failures, publisher backoff and last success. Cached bodies are
  refreshed only after a successful format pass. A later failure cannot
  delete previous versions or advance the last complete run.
- Instants are UTC. Central time is rendered with `zoneinfo` and
  `America/Chicago`. Date-only KEV additions remain date-only evidence.
  For ordering in a date-range query, the application uses the Chicago
  civil-day start and labels that precision. It does not represent that as
  a disclosure or exploitation time.
- Digest keys are Central date, report kind and collection provenance. A
  semantic fingerprint prevents duplicate revisions for unchanged input.
  New coverage or material changes create linked immutable revisions.
  An import's original bytes and revision-specific provenance are retained.
- Post-run digest publication and run completion share one transaction.
  Partial collection can be read, but the tray's Today's Briefing favors a
  complete revision. Historical coverage is bounded by retained successful
  source-days and does not establish real-world prevalence.

## Bundled registry

| Track | Bounded source policy | Evidence limit |
| --- | --- | --- |
| Offensive Security | [Official CISA KEV mirror](https://github.com/cisagov/kev-data) | Verified presence in the catalog, government-designated exploitation. No claim about exploitation time or CZI reproduction. |
| Security Intelligence | [SANS ISC title-only diary feed](https://isc.sans.edu/xml.html) | Observed diary item. No fetched article or independent attribution. |
| Superintelligence / AGI | [arXiv Atom query](https://info.arxiv.org/help/api/user-manual.html) for cs.AI / cs.LG | Observed author-reported metadata, not independent replication. |
| AI Engineering / AI Security | arXiv cs.CR query with model/agent-security terms | Preliminary preprints. No model execution. |
| GitHub Radar | [REST release metadata](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) for Sigma, Velociraptor and osquery | Verified published release only. No code, dependencies, binaries or exploit repositories are fetched. |
| OSINT / Investigations | arXiv provenance and digital-forensics query. Bellingcat RSS ships disabled pending endpoint validation. | Public research discovery. No individual monitoring, identity enrichment or active investigation. |
| Hacker News / Emerging Technology | [Official Y Combinator Firebase API](https://github.com/HackerNews/API), first five IDs each from top/new/best | Headline classification of a bounded community sample. Linked articles are not fetched. No technical claim is promoted. |

Catalog bodies, feed excerpts and descriptions are not a license to
redistribute full articles. Persist limited metadata with attribution and
do not re-publish collected reports without reviewing the original terms.
Fixed arXiv requests are spaced by at least 3.1 seconds. An HTTP 429,
applicable Retry-After, or exhausted GitHub budget pauses rather than
changing identities. A non-allowlisted destination, source migration,
publisher restriction or invalid payload is a source failure. No alternate
network path is used.

## Optional phase boundaries

The baseline does not run local inference, fetch PDFs, access Pages, ingest
customer evidence or register a service. A later Plasma 6 QML widget should
receive only a versioned, owner-readable projection of headline IDs,
headline text, urgent count and timestamp. It must read no unrestricted
SQLite data. A local model integration should accept explicitly selected
read-only evidence, return untrusted proposed claims with citations, and
never execute tools or change evidence authority. Native Plasma behavior
and a restricted interface need their own tests before shipping.
