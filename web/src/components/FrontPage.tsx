import type { CziBeat, CziEdition, CziStory } from "../types";
import { storyById } from "../data";
import {
  BriefStory,
  FeatureStory,
  LedgerStory,
  SecondaryStory,
  VisualStory,
  WireStory,
  storyHref,
} from "./Story";
import { Frontispiece } from "./Frontispiece";

function RelatedCoverage({ edition, lead }: { edition: CziEdition; lead: CziStory }) {
  const excluded = new Set([lead.id, ...edition.secondaryIds]);
  const related = edition.stories
    .filter((story) => story.category === lead.category && !excluded.has(story.id))
    .slice(0, 3);
  if (!related.length) return null;
  return (
    <section className="czi-related" aria-labelledby="related-coverage-title">
      <h2 id="related-coverage-title">RELATED COVERAGE / SAME BEAT</h2>
      <ul>
        {related.map((story) => (
          <li key={story.id}><a href={storyHref(story.id)}>{story.title}</a></li>
        ))}
      </ul>
    </section>
  );
}

function WireRail({ edition }: { edition: CziEdition }) {
  const items = edition.wire.slice(0, 10);
  return (
    <details className="czi-wire-rail" open>
      <summary>
        <span>
          <span className="czi-section-label">LIVE INTELLIGENCE WIRE</span>
          <span className="czi-section-subtitle">AUTO-REFRESH 5 MIN · CHRONOLOGICAL · AMERICA/CHICAGO</span>
        </span>
        <span className="czi-wire-rail__pulse" aria-hidden="true" />
      </summary>
      <div className="czi-wire-rail__body">
        {items.length ? items.map((item) => {
          const story = storyById(edition, item.storyId);
          return story ? <WireStory story={story} at={item.at} key={item.storyId} /> : null;
        }) : <p className="czi-empty-copy">No source filings are available for this wire.</p>}
        <a className="czi-text-link czi-wire-rail__all" href="#/wire">OPEN THE FULL LIVE WIRE</a>
      </div>
    </details>
  );
}

function DailyBrief({ edition }: { edition: CziEdition }) {
  const stories = edition.briefIds
    .map((id) => storyById(edition, id))
    .filter((story): story is CziStory => Boolean(story));
  if (!stories.length) return null;
  return (
    <section className="czi-brief-band" aria-labelledby="daily-brief-title">
      <div className="czi-brief-band__heading">
        <span className="czi-kicker czi-kicker--gold">CYBERZRO / EDITORS’ SPOTLIGHT</span>
        <h2 id="daily-brief-title">The Daily Brief</h2>
        <p>Source-linked filings selected for editorial significance, urgency, and defensive relevance.</p>
      </div>
      <div className="czi-brief-band__list">
        {stories.map((story, index) => <BriefStory story={story} index={index} key={story.id} />)}
      </div>
    </section>
  );
}

function BeatHeading({ beat }: { beat: CziBeat }) {
  return (
    <div className="czi-beat-heading">
      <div>
        <span className="czi-kicker">DESK / {beat.track.toUpperCase()}</span>
        <h2><a href={`#/?beat=${encodeURIComponent(beat.slug)}`}>{beat.label}</a></h2>
      </div>
      <a className="czi-text-link" href={`#/?beat=${encodeURIComponent(beat.slug)}`}>VIEW THE DESK</a>
    </div>
  );
}

function BeatSection({ beat }: { beat: CziBeat }) {
  const [first, ...rest] = beat.stories;
  if (!first) return null;
  let content;
  if (beat.pattern === "feature-rail") {
    const rail = rest.length ? (
      <div className="czi-feature-rail__list">
        {rest.slice(0, 3).map((story) => <LedgerStory story={story} compact key={story.id} />)}
      </div>
    ) : null;
    content = <FeatureStory story={first} rail={rail} />;
  } else if (beat.pattern === "photo-strip") {
    content = (
      <>
        <div className="czi-photo-strip">
          {beat.stories.slice(0, 4).map((story) => <VisualStory story={story} key={story.id} />)}
        </div>
        {beat.stories.length > 4 ? (
          <div className="czi-ledger czi-ledger--remainder">
            {beat.stories.slice(4).map((story) => <LedgerStory story={story} compact key={story.id} />)}
          </div>
        ) : null}
      </>
    );
  } else {
    content = (
      <div className="czi-ledger">
        {beat.stories.map((story) => <LedgerStory story={story} key={story.id} />)}
      </div>
    );
  }
  return (
    <section className={`czi-beat-section czi-beat-section--${beat.pattern}`} aria-labelledby={`beat-${beat.slug}`}>
      <div id={`beat-${beat.slug}`} className="czi-anchor-target"><BeatHeading beat={beat} /></div>
      {content}
    </section>
  );
}

export function FrontPage({ edition }: { edition: CziEdition }) {
  const lead = storyById(edition, edition.leadId);
  if (!lead) return null;
  const secondary = edition.secondaryIds
    .map((id) => storyById(edition, id))
    .filter((story): story is CziStory => Boolean(story));
  const featured = new Set([lead.id, ...secondary.map((story) => story.id)]);
  const beatSections = edition.beats.map((beat) => ({
    ...beat,
    stories: beat.stories.filter((story) => !featured.has(story.id)),
  })).filter((beat) => beat.stories.length > 0);
  return (
    <div className="czi-front-page czi-front-page--sovereign">
      <Frontispiece
        edition={edition}
        lead={lead}
        related={<RelatedCoverage edition={edition} lead={lead} />}
      />
      <section
        id="second-front"
        className={`cz-second-front ${secondary.length ? "" : "cz-second-front--wire-only"}`.trim()}
        aria-label="The second front and chronological live wire"
      >
        {secondary.length ? (
          <section className="cz-second-front__stories" aria-labelledby="top-stories-title">
            <div className="czi-section-heading">
              <span className="czi-section-label" id="top-stories-title">TOP STORIES</span>
              <span className="czi-section-subtitle">THE SECOND FRONT</span>
            </div>
            <div className="cz-second-front__story-grid">
              {secondary.map((story) => <SecondaryStory story={story} key={story.id} />)}
            </div>
          </section>
        ) : null}
        <WireRail edition={edition} />
      </section>
      <DailyBrief edition={edition} />
      <div className="czi-beat-sections">
        {beatSections.map((beat) => <BeatSection beat={beat} key={beat.slug} />)}
      </div>
      <section className="czi-colophon" aria-labelledby="edition-standard-title">
        <span className="czi-kicker czi-kicker--gold">THE CZI EDITORIAL STANDARD</span>
        <h2 id="edition-standard-title">Evidence stays attached to the story.</h2>
        <p>CZI distinguishes editorial ranking from source authority. Every synopsis retains its publisher, evidence class, source filing, and revision history where available.</p>
        <a className="czi-text-link" href={storyHref(lead.id)}>READ THE LEAD SOURCE SYNOPSIS</a>
      </section>
    </div>
  );
}
