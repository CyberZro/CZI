import { useEffect, useMemo, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import type { CziEdition, CziStory } from "../types";
import { SovereignField } from "./SovereignField";
import { StoryMeta, storyHref } from "./Story";

type FrontispieceProps = {
  edition: CziEdition;
  lead: CziStory;
  related?: ReactNode;
};

export function Frontispiece({ edition, lead, related }: FrontispieceProps) {
  const fieldStories = useMemo(() => edition.stories.slice(0, 24), [edition.stories]);
  const [selectedId, setSelectedId] = useState(lead.id);
  const selectedIndex = Math.max(0, fieldStories.findIndex((story) => story.id === selectedId));
  const selected = fieldStories[selectedIndex] ?? lead;

  useEffect(() => {
    if (!fieldStories.some((story) => story.id === selectedId)) setSelectedId(lead.id);
  }, [fieldStories, lead.id, selectedId]);

  const selectOffset = (offset: number) => {
    if (!fieldStories.length) return;
    const next = (selectedIndex + offset + fieldStories.length) % fieldStories.length;
    const story = fieldStories[next];
    if (story) setSelectedId(story.id);
  };

  const keyboard = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      selectOffset(-1);
    } else if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      selectOffset(1);
    } else if (event.key === "Home") {
      event.preventDefault();
      const first = fieldStories[0];
      if (first) setSelectedId(first.id);
    } else if (event.key === "End") {
      event.preventDefault();
      const last = fieldStories[fieldStories.length - 1];
      if (last) setSelectedId(last.id);
    }
  };

  return (
    <section className="cz-frontispiece" aria-labelledby="cz-frontispiece-title">
      <SovereignField stories={fieldStories} activeId={selected.id} onSelect={setSelectedId} />
      <div className="cz-frontispiece__topline">
        <span>CZ / SOVEREIGN SIGNAL TABLE</span>
        <span>EDITION {String(edition.number).padStart(3, "0")} · {edition.day}</span>
        <span>{fieldStories.length} OF {edition.stories.length} FILINGS PLOTTED</span>
      </div>

      <div className="cz-frontispiece__composition">
        <div className="cz-frontispiece__lead">
          <div className={`cz-frontispiece__kicker ${lead.urgent ? "is-urgent" : ""}`}>
            {lead.urgent ? "BREAKING DISPATCH" : "LEAD DISPATCH"} / {lead.beat}
          </div>
          <h1 id="cz-frontispiece-title"><a href={storyHref(lead.id)}>{lead.title}</a></h1>
          <p className="cz-frontispiece__deck">{lead.summary}</p>
          <StoryMeta story={lead} long />
          <a className="cz-frontispiece__action" href={storyHref(lead.id)}>
            <span>READ THE LEAD SOURCE SYNOPSIS</span><span aria-hidden="true">↗</span>
          </a>
          {related}
        </div>

        <div className="cz-frontispiece__console" onKeyDown={keyboard}>
          <div className="cz-frontispiece__selection" aria-live="polite" aria-atomic="true">
            <span className="cz-frontispiece__selection-label">PLOT SELECTION / CZ-{String(selected.id).padStart(4, "0")}</span>
            <strong>{selected.title}</strong>
            <span>{selected.source} · {selected.evidence} · {selected.beat}</span>
          </div>
          <div className="cz-frontispiece__controls" role="group" aria-label="Signal table controls">
            <button type="button" onClick={() => selectOffset(-1)} disabled={fieldStories.length < 2} aria-label="Select previous source filing">
              <span aria-hidden="true">←</span> PREVIOUS
            </button>
            <a href={storyHref(selected.id)}>OPEN SELECTED <span aria-hidden="true">↗</span></a>
            <button type="button" onClick={() => selectOffset(1)} disabled={fieldStories.length < 2} aria-label="Select next source filing">
              NEXT <span aria-hidden="true">→</span>
            </button>
          </div>
          <p className="cz-frontispiece__instructions">MOVE POINTER TO BEND THE FIELD · SELECT A NODE · ARROW KEYS CHANGE SELECTION</p>
        </div>
      </div>
      <div className="cz-frontispiece__footline" aria-hidden="true">
        <span>OBSERVE / ATTRIBUTE / DEFEND</span>
        <span>SCROLL FOR THE SECOND FRONT ↓</span>
      </div>
    </section>
  );
}
