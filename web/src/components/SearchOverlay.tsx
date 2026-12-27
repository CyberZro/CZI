import { useEffect, useRef } from "react";
import { relativeTime } from "../data";
import type { CziStory } from "../types";

interface SearchOverlayProps {
  open: boolean;
  query: string;
  results: CziStory[];
  activeIndex: number;
  onQuery: (value: string) => void;
  onActive: (index: number) => void;
  onClose: () => void;
  onOpenStory: (id: number) => void;
}

export function SearchOverlay({
  open,
  query,
  results,
  activeIndex,
  onQuery,
  onActive,
  onClose,
  onOpenStory,
}: SearchOverlayProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const frame = requestAnimationFrame(() => inputRef.current?.focus());
    return () => {
      cancelAnimationFrame(frame);
      document.body.style.overflow = previousOverflow;
      previous?.focus();
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function keydown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (results.length) onActive((activeIndex + 1) % results.length);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        if (results.length) onActive((activeIndex - 1 + results.length) % results.length);
        return;
      }
      if (event.key === "Enter" && results[activeIndex]) {
        event.preventDefault();
        onOpenStory(results[activeIndex].id);
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const focusable = Array.from(panelRef.current.querySelectorAll<HTMLElement>(
        "input, button, a[href], [tabindex]:not([tabindex='-1'])",
      )).filter((element) => !element.hasAttribute("disabled"));
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", keydown);
    return () => document.removeEventListener("keydown", keydown);
  }, [activeIndex, onActive, onClose, onOpenStory, open, results]);

  useEffect(() => {
    if (!open || !results[activeIndex]) return;
    document.getElementById(`czi-search-result-${results[activeIndex].id}`)?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, open, results]);

  if (!open) return null;
  const activeId = results[activeIndex] ? `czi-search-result-${results[activeIndex].id}` : undefined;
  return (
    <div className="czi-search-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <div
        className="czi-search-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="czi-search-title"
        ref={panelRef}
      >
        <div className="czi-search-panel__topline">
          <span id="czi-search-title">SEARCH THE LOCAL EDITION</span>
          <button type="button" onClick={onClose}>CLOSE <kbd>ESC</kbd></button>
        </div>
        <label className="czi-search-input">
          <span className="czi-visually-hidden">Search headlines, summaries, sources, beats, and identifiers</span>
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(event) => onQuery(event.target.value)}
            placeholder="Headline, source, CVE, beat…"
            autoComplete="off"
            spellCheck={false}
            role="combobox"
            aria-expanded="true"
            aria-controls="czi-search-results"
            aria-autocomplete="list"
            aria-activedescendant={activeId}
          />
        </label>
        <div className="czi-search-panel__context">
          <span>{query.trim() ? `${results.length} MATCHING SOURCE FILINGS` : "LATEST FILINGS IN THIS EDITION"}</span>
          <span>LOCAL INDEX · NO REMOTE SEARCH</span>
        </div>
        <div className="czi-search-results" id="czi-search-results" role="listbox" aria-label="Story results">
          {results.length ? results.map((story, index) => (
            <a
              id={`czi-search-result-${story.id}`}
              role="option"
              aria-selected={index === activeIndex}
              className={`czi-search-result ${index === activeIndex ? "is-active" : ""}`}
              href={`#/story/${story.id}`}
              key={story.id}
              onMouseEnter={() => onActive(index)}
              onClick={(event) => {
                event.preventDefault();
                onOpenStory(story.id);
              }}
            >
              <span className="czi-search-result__index">{String(index + 1).padStart(2, "0")}</span>
              <span className="czi-search-result__copy">
                <span className="czi-kicker">{story.urgent ? "BREAKING" : story.beat}</span>
                <strong>{story.title}</strong>
                <span className="czi-meta"><span>{story.source}</span><span>{relativeTime(story.relevanceAt)}</span></span>
              </span>
            </a>
          )) : (
            <div className="czi-search-empty">
              <h2>No filings match this search.</h2>
              <p>Try a publisher, CVE identifier, beat name, or fewer terms. The browser searches only stories present in the current local edition.</p>
            </div>
          )}
        </div>
        <div className="czi-search-panel__footer">
          <span><kbd>↑</kbd><kbd>↓</kbd> SELECT</span>
          <span><kbd>ENTER</kbd> OPEN READER</span>
          <span><kbd>ESC</kbd> RETURN TO EDITION</span>
        </div>
      </div>
    </div>
  );
}
