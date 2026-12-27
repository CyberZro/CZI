import type { ReactNode } from "react";
import { relativeTime } from "../data";
import type { CziStory } from "../types";
import { StoryVisual } from "./EditorialCover";

export function storyHref(id: number): string {
  return `#/story/${id}`;
}

export function Kicker({ story, lead = false }: { story: CziStory; lead?: boolean }) {
  const label = story.urgent ? "BREAKING" : lead ? "LEAD DISPATCH" : story.beat;
  return (
    <div className={`czi-kicker ${story.urgent ? "czi-kicker--crimson" : lead ? "czi-kicker--gold" : ""}`.trim()}>
      {label}{story.subtrack ? ` // ${story.subtrack}` : ""}
    </div>
  );
}

export function StoryMeta({ story, long = false }: { story: CziStory; long?: boolean }) {
  return (
    <div className="czi-meta">
      <span>{story.source}</span>
      <span>{relativeTime(story.relevanceAt)}</span>
      <span>{story.readMinutes} MIN READ</span>
      {long ? <span>{story.evidence}</span> : null}
    </div>
  );
}

export function Headline({ story, as = "h2", className = "" }: {
  story: CziStory;
  as?: "h1" | "h2" | "h3";
  className?: string;
}) {
  const Tag = as;
  return (
    <Tag className={`czi-headline ${className}`.trim()}>
      <a href={storyHref(story.id)}>{story.title}</a>
    </Tag>
  );
}

export function HeroStory({ story }: { story: CziStory }) {
  return (
    <article className="czi-lead" data-story-id={story.id}>
      <Kicker story={story} lead />
      <a href={storyHref(story.id)} className="czi-visual-link" aria-label={`Read ${story.title}`}>
        <StoryVisual story={story} className="czi-cover--hero" eager />
      </a>
      <Headline story={story} as="h1" className="czi-headline--hero" />
      <p className="czi-deck">{story.summary}</p>
      <StoryMeta story={story} long />
    </article>
  );
}

export function SecondaryStory({ story }: { story: CziStory }) {
  return (
    <article className="czi-secondary-story" data-story-id={story.id}>
      <a href={storyHref(story.id)} className="czi-visual-link" aria-label={`Read ${story.title}`}>
        <StoryVisual story={story} className="czi-cover--thumb" />
      </a>
      <Kicker story={story} />
      <Headline story={story} as="h3" className="czi-headline--secondary" />
      <p className="czi-summary">{story.summary}</p>
      <StoryMeta story={story} />
    </article>
  );
}

export function WireStory({ story, at }: { story: CziStory; at: string }) {
  return (
    <article className="czi-wire-story" data-story-id={story.id}>
      <div className="czi-wire-story__meta">
        <time dateTime={story.relevanceAt}>{at}</time>
        <span>{story.source}</span>
      </div>
      <Headline story={story} as="h3" className="czi-headline--wire" />
    </article>
  );
}

export function BriefStory({ story, index }: { story: CziStory; index: number }) {
  return (
    <article className="czi-brief-story" data-story-id={story.id}>
      <span className="czi-brief-story__number" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
      <div>
        <Headline story={story} as="h3" className="czi-headline--brief" />
        <div className="czi-meta">
          <span>{story.beat}</span><span>{story.source}</span><span>{relativeTime(story.relevanceAt)}</span>
        </div>
      </div>
    </article>
  );
}

export function FeatureStory({ story, rail }: { story: CziStory; rail?: ReactNode }) {
  return (
    <div className="czi-feature-rail">
      <article className="czi-feature-lead" data-story-id={story.id}>
        <a href={storyHref(story.id)} className="czi-visual-link" aria-label={`Read ${story.title}`}>
          <StoryVisual story={story} className="czi-cover--feature" />
        </a>
      </article>
      <div className="czi-feature-rail__copy">
        <article>
          <Kicker story={story} />
          <Headline story={story} as="h3" className="czi-headline--feature" />
          <p className="czi-summary">{story.summary}</p>
          <StoryMeta story={story} />
        </article>
        {rail}
      </div>
    </div>
  );
}

export function VisualStory({ story }: { story: CziStory }) {
  return (
    <article className="czi-visual-story" data-story-id={story.id}>
      <a href={storyHref(story.id)} className="czi-visual-link" aria-label={`Read ${story.title}`}>
        <StoryVisual story={story} className="czi-cover--strip" />
      </a>
      <Kicker story={story} />
      <Headline story={story} as="h3" className="czi-headline--strip" />
      <StoryMeta story={story} />
    </article>
  );
}

export function LedgerStory({ story, compact = false }: { story: CziStory; compact?: boolean }) {
  return (
    <article className="czi-ledger-story" data-story-id={story.id}>
      <Kicker story={story} />
      <Headline story={story} as="h3" className="czi-headline--ledger" />
      {compact ? null : <p className="czi-summary">{story.summary}</p>}
      <StoryMeta story={story} />
    </article>
  );
}
