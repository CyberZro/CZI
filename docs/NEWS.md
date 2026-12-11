# CZI Daily Edition

CZI opens as a native Linux newsreader. A headline opens the local story. Readers can inspect its source, open the publisher explicitly, or expand their private saved status and notes. Front page, Sections, Search, Saved and Archive are primary navigation. The More menu holds collection health, research tools and settings.

## Editorial selection

The live front page and each of the seven section pages read the existing SQLite evidence store through `news.news_page`. No additional service or migration is required. Each request reads a consistent SQLite snapshot and returns one optional lead, a wire of stories and a continuation cursor.

1. Filter to qualifying events visible by the request time. Section filters use all event memberships.
2. Find the newest eligible Chicago civil day. If it is earlier than today, print that date and identify cached coverage. An empty database shows the first-collection action.
3. Select one lead from that day, ordered by urgent designation, significance, priority desk membership of the representative record, urgency, relevant time and event ID.
4. Retrieve the remaining events in descending relevant time, then event ID. Each front page shows at most sixteen wire entries in addition to the lead. Earlier headlines use the last timestamp and ID as a cursor. The wire can extend into previous days.
5. Date labels disclose the basis stored by the collector. A date-only catalog addition has no invented wall-clock time. The date of a local observation is labeled explicitly. An event with several track memberships has one placement per page.

The full source synopsis is available in the reader when supplied. Headline-only items stay short. The source's original link and evidence scope travel with the story. Rendering escapes public text, creates internal links from numeric event IDs, and reuses the existing confirmation before external navigation.

## Time and history

The front page is a live projection. Source changes can move a story within it. Archive opens the existing immutable, dated collection digests, which retain their own shortlist, provenance, coverage and revision history. Archived digests are distinct from exact snapshots of front-page placement. The optional 09:30 America/Chicago collection still uses the existing opt-in scheduler.

## Acceptance

Check an empty profile, a stale cached edition, a one-story issue, tied timestamps across pages and a cross-listed story. Follow a section headline into the reader, save a note, return to that section, and inspect the saved entry. A source failure should leave prior stories readable. Plain text, title-only records, catalog dates and the original publisher confirmation retain their existing trust boundaries.
