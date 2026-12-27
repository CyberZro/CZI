import { displayDate, relativeTime } from "../data";
import type { CziEdition, CziStory } from "../types";
import { StoryVisual } from "./EditorialCover";
import { Headline, Kicker, StoryMeta, storyHref } from "./Story";

function wireClock(value: string): string {
  const time = Date.parse(value);
  if (!Number.isFinite(time)) return "--:--";
  return new Intl.DateTimeFormat("en-US", {
    hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "America/Chicago",
  }).format(time);
}

function IndexHeader({ kicker, title, copy }: { kicker: string; title: string; copy: string }) {
  return (
    <header className="czi-index-header">
      <span className="czi-kicker czi-kicker--gold">{kicker}</span>
      <h1>{title}</h1>
      <p>{copy}</p>
    </header>
  );
}

function RuledIndex({ stories, onRemove }: { stories: CziStory[]; onRemove?: (id: number) => void }) {
  return (
    <div className="czi-ruled-index">
      {stories.map((story, index) => (
        <article className="czi-index-story" key={story.id} data-story-id={story.id}>
          <span className="czi-index-story__number" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
          <a href={storyHref(story.id)} className="czi-index-story__visual" aria-label={`Read ${story.title}`}>
            <StoryVisual story={story} className="czi-cover--index" />
          </a>
          <div className="czi-index-story__copy">
            <Kicker story={story} />
            <Headline story={story} as="h2" className="czi-headline--index" />
            <p>{story.summary}</p>
            <StoryMeta story={story} long />
          </div>
          {onRemove ? (
            <button className="czi-index-story__remove" type="button" onClick={() => onRemove(story.id)}>
              REMOVE FROM SAVED
            </button>
          ) : null}
        </article>
      ))}
    </div>
  );
}

export function BeatView({ edition, slug }: { edition: CziEdition; slug: string }) {
  const breaking = slug === "breaking";
  const beat = edition.beats.find((item) => item.slug === slug);
  const stories = breaking
    ? edition.breakingIds.map((id) => edition.stories.find((story) => story.id === id)).filter((story): story is CziStory => Boolean(story))
    : beat?.stories ?? [];
  const title = breaking ? "Breaking Wire" : beat?.label ?? "Unknown Desk";
  return (
    <div className="czi-index-page">
      <IndexHeader
        kicker={breaking ? "URGENT SOURCE FILINGS" : "CZI BEAT DESK"}
        title={title}
        copy={breaking
          ? "Urgency is an editorial signal, not proof of exploitation. Open each filing for its evidence class and source qualification."
          : beat
            ? `The ${beat.label.toLowerCase()} desk, drawn from source records in the current local edition.`
            : "This desk is not present in the current local edition. Empty desks are not filled with fabricated coverage."}
      />
      {stories.length ? <RuledIndex stories={stories} /> : (
        <div className="czi-inline-empty">
          <h2>No filings on this desk.</h2>
          <p>The edition may be sparse, sources may not have supplied matching records, or this beat may not exist.</p>
          <a className="czi-text-link" href="#/">RETURN TO THE FRONT PAGE</a>
        </div>
      )}
    </div>
  );
}

export function SavedView({ stories, unavailableIds, archiveStatus, onRetry, onRemove }: {
  stories: CziStory[];
  unavailableIds: number[];
  archiveStatus: "idle" | "loading" | "ready" | "error";
  onRetry: () => void;
  onRemove: (id: number) => void;
}) {
  return (
    <div className="czi-index-page">
      <IndexHeader
        kicker="YOUR LOCAL READING FILE"
        title="Saved Reading List"
        copy="Saved in this browser on this device. The read-only bridge does not mutate native CZI reading state or synchronize across devices."
      />
      {archiveStatus === "loading" ? (
        <p className="czi-saved-notice" role="status">RETRIEVING SAVED SOURCE FILINGS BEYOND THE CURRENT EDITION…</p>
      ) : null}
      {archiveStatus === "error" ? (
        <div className="czi-saved-notice czi-saved-notice--error" role="alert">
          <span>{unavailableIds.length} saved source {unavailableIds.length === 1 ? "filing is" : "filings are"} unavailable. The saved IDs remain in this browser.</span>
          <button type="button" onClick={onRetry}>RETRY READ</button>
        </div>
      ) : null}
      {stories.length ? <RuledIndex stories={stories} onRemove={onRemove} /> : null}
      {unavailableIds.length ? (
        <section className="czi-saved-unavailable" aria-label="Unavailable saved source filings">
          {unavailableIds.map((id) => (
            <article key={id}>
              <div>
                <span className="czi-kicker">SAVED SOURCE FILING · {id}</span>
                <h2>Source record unavailable.</h2>
                <p>No substitute story has been displayed. Retry the local read or remove this saved ID.</p>
              </div>
              <button className="czi-index-story__remove" type="button" onClick={() => onRemove(id)}>REMOVE FROM SAVED</button>
            </article>
          ))}
        </section>
      ) : null}
      {!stories.length && !unavailableIds.length && (archiveStatus === "ready" || archiveStatus === "error") ? (
        <div className="czi-inline-empty">
          <h2>Your reading list is open.</h2>
          <p>Save a story from its full reader. It will appear here without requiring an account or a remote service.</p>
          <a className="czi-text-link" href="#/">BROWSE THE FRONT PAGE</a>
        </div>
      ) : null}
    </div>
  );
}

export function WireView({ edition }: { edition: CziEdition }) {
  const stories = [...edition.stories].sort((a, b) => b.relevanceAt.localeCompare(a.relevanceAt) || b.id - a.id);
  return (
    <div className="czi-wire-page">
      <IndexHeader
        kicker="LATEST DISPATCHES / CHRONOLOGICAL"
        title="Live Intelligence Wire"
        copy="Every filing in the current local edition, ordered by its editorial relevance timestamp. Refreshing the edition reads SQLite; it does not contact sources."
      />
      <div className="czi-wire-page__status">
        <span><span className="czi-live-dot" aria-hidden="true" />LOCAL EDITION READER</span>
        <span>GENERATED {displayDate(edition.generatedAt)}</span>
      </div>
      {stories.length ? (
        <div className="czi-wire-ledger">
          {stories.map((story) => (
            <article key={story.id} data-story-id={story.id}>
              <time dateTime={story.relevanceAt}>{wireClock(story.relevanceAt)}</time>
              <div className="czi-wire-ledger__copy">
                <div className="czi-meta"><span>{story.urgent ? "BREAKING" : story.beat}</span><span>{story.source}</span></div>
                <h2><a href={storyHref(story.id)}>{story.title}</a></h2>
              </div>
              <span className="czi-wire-ledger__relative">{relativeTime(story.relevanceAt)}</span>
            </article>
          ))}
        </div>
      ) : (
        <div className="czi-inline-empty"><h2>The wire has no filings.</h2><p>Sync after the native application has collected enabled sources.</p></div>
      )}
    </div>
  );
}

export function NotFoundView() {
  return (
    <div className="czi-index-page czi-not-found">
      <IndexHeader
        kicker="EDITION ROUTING / 404"
        title="This page is not in today’s edition."
        copy="The address does not identify a CZI front page, desk, live wire, saved reading list, or source synopsis."
      />
      <a className="czi-text-link" href="#/">RETURN TO THE FRONT PAGE</a>
    </div>
  );
}
