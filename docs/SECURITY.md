# CyberZro Intelligence threat model and security review

## Scope and trust

Assets include the user's notes, reports, bookmarks, evidence history and
workstation execution authority. Untrusted inputs include publisher bytes,
DNS, redirects, protocol metadata, imported text, and links selected from a
finding. CZI trusts its installed source, the owner's XDG settings and
permissions, the OS resolver, OS TLS roots and SQLite. It does not try to
isolate itself from another process with the same local UID or a privileged
local compromise.

The optional browser publication adds a loopback HTTP boundary. It is limited to
read-only health, edition and story endpoints; validates loopback `Host` and
allowed local `Origin` values; rejects mutation methods, malformed IDs and static
traversal; and omits native private notes from story payloads. Its static shell
uses CSP, `nosniff`, no-referrer and cross-origin isolation headers. The service
worker never intercepts `/api/`. These are implemented controls, not a claim that
the redesigned bridge or browser interface has passed its pending runtime suite.

| Failure or abuse | Controls exercised or inspected | Residual risk |
| --- | --- | --- |
| Unexpected network access or rebinding | Exact allowlist before DNS and every hop, rejection of mixed private/public answers, pinned first public numeric endpoint with independent TLS hostname validation. No implicit proxy fallback. | A compromised publisher, DNS/route infrastructure or trusted CA remains a risk. A proxy-only workstation will report source policy failure. |
| Malformed/slow/oversized responses | Bounded request/hop/body/wire budgets, one timed platform DNS worker, cancellation checkpoints, identity transfer coding, rejection of unsafe framing, no automatic retries. | A platform DNS call may continue after CZI stops waiting. No transport guarantee beyond this reader's observed scope. |
| DTD/entity expansion, malformed JSON, script or prompt injection | Expat rejects DTDs and external entities. The parser caps hierarchy and bytes. JSON rejects duplicate/non-finite literals. The GUI uses literal text and has no HTML engine, plugin calls or model execution. | External texts can still mislead human readers. CZI does not certify incident or model claims from a synopsis. |
| Link and export injection | Credential-free HTTPS syntax, known publisher allowlist for opening, explicit system browser handoff. External citations can be copied but are not fetched. Archive imports are bounded UTF-8 regular files, never extracted, and displayed as text. Outputs are explicit and no-clobber. | The user's browser can follow its own redirects. External Markdown renderers can interpret original imported Markdown. |
| Poisoned/stale cache or conflicting advisories | Conditional validation, seven-day cache eligibility, parsed-format gating, versioned evidence and durable health. Known-exploited designation is CISA-specific. Source confidence is visible. | The cache and SQLite DB are not authenticated against the owning UID. The baseline is not a multi-vendor corroboration service. |
| Local corruption or interrupted write | Owner-only dirs/files, WAL, foreign keys, bounded transactions, immutable revisions, check/backup, one collection lease and atomic report publication. | SQLite is not encrypted, not tamper-evident against a local writer, and not a substitute for a verified backup. No snapshot covers SQLite and preferences together. |
| Dependency or artifact substitution | Native runtime uses Qt; official Arch option and checkout verification. The optional browser adds declared npm build/interface dependencies. No account tokens, cloud model or shell execution path in the application. | The owner must validate target Qt/Python/npm packages and protect the checkout/install. There was no supply-chain audit of Qt, browser packages or source-owned apps. |

## Findings from the three passes

**Technical.** The first fixture run exposed a mismatch between indexed search
and the fallback. Substring matching allowed a query token such as OR to
match inside another word. Both engines now use bounded literal tokens. Words
of three or more letters also match the start of a longer word, ranked below
whole-word matches. Shorter words and numbers match only exactly, so OR does
not find Oracle and one CVE ID does not find another.
The offscreen worker exercise also exposed a test harness stall with
`QTest.qWait` while driving the Python worker. The harness now gives the
worker time and pumps events separately. Transactional source ingestion,
rollback, report provenance and separate date fields were rechecked.

**Adversarial.** The transport review identified that default Python SSL
context construction can honor `SSLKEYLOGFILE`. CZI uses a verified client
context and loads OS roots without enabling key logging. Bare GitHub HTTP 403
now stops remaining watchlist requests with a short cooldown. Invalid
collector citations cannot trigger follow-on requests. XML/HTML handling,
rate behavior, pinned transport, archive path handling and data-state
separation are exercised by the local fixture suite.

**Acceptance.** An immutable report family is not a single overwriteable
document. Import provenance is attached to each revision, including owner
corrections, and prior bytes remain exportable. Coverage and cache status are
reported separately from research confidence. Presentation was exercised with
native Qt offscreen on Debian, not on the owner's KDE compositor. See
[acceptance and verification results](ACCEPTANCE.md).
