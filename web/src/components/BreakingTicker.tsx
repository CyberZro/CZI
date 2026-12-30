import { relativeTime } from "../data";
import type { CziEdition } from "../types";
import { storyHref } from "./Story";

export function BreakingTicker({ edition }: { edition: CziEdition | null }) {
  if (!edition?.breakingIds.length) return null;
  const byId = new Map(edition.stories.map((story) => [story.id, story]));
  const stories = edition.breakingIds.map((id) => byId.get(id)).filter((story) => story !== undefined).slice(0, 6);
  if (!stories.length) return null;
  return (
    <aside className="czi-breaking-ticker" aria-label="Breaking wire">
      <a className="czi-breaking-ticker__label" href="#/?beat=breaking">BREAKING WIRE</a>
      <div className="czi-breaking-ticker__viewport">
        <div className="czi-breaking-ticker__track">
          {stories.map((story) => (
            <span className="czi-breaking-ticker__item" key={story.id}>
              <span>{relativeTime(story.relevanceAt)}</span>
              <a href={storyHref(story.id)}>{story.title}</a>
              <span>{story.source}</span>
            </span>
          ))}
          {stories.map((story) => (
            <span className="czi-breaking-ticker__item" key={`duplicate-${story.id}`} aria-hidden="true">
              <span>{relativeTime(story.relevanceAt)}</span>
              <a href={storyHref(story.id)} tabIndex={-1}>{story.title}</a>
              <span>{story.source}</span>
            </span>
          ))}
        </div>
      </div>
      <span className="czi-breaking-ticker__count">{stories.length} URGENT FILINGS</span>
    </aside>
  );
}
