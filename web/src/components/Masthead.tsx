import { editionDate } from "../data";
import type { CziEdition, CziLoadStatus, CziTheme } from "../types";

interface MastheadProps {
  edition: CziEdition | null;
  status: CziLoadStatus;
  fromCache: boolean;
  currentBeat: string;
  savedCount: number;
  theme: CziTheme;
  onTheme: () => void;
  onSearch: () => void;
  onSync: () => void;
}

export function Masthead({
  edition,
  status,
  fromCache,
  currentBeat,
  savedCount,
  theme,
  onTheme,
  onSearch,
  onSync,
}: MastheadProps) {
  const today = edition?.day ?? new Date().toISOString().slice(0, 10);
  const syncLabel = status === "loading"
    ? "READING LOCAL EDITION"
    : status === "offline" || fromCache
      ? "OFFLINE · LAST AVAILABLE EDITION"
      : status === "error"
        ? "LOCAL BRIDGE UNAVAILABLE"
        : "LOCAL EDITION · READ-ONLY BRIDGE";
  return (
    <header className="czi-masthead">
      <a className="czi-skip-link" href="#main-content" onClick={(event) => {
        event.preventDefault();
        const main = document.getElementById("main-content");
        main?.focus();
        main?.scrollIntoView({ block: "start" });
      }}>Skip to the edition</a>
      <div className="czi-edition-utility">
        <div className="czi-edition-utility__date">
          <span>{editionDate(today)}</span>
          <span>EDITION NO. {edition?.number ?? "—"}</span>
          <span>{edition?.label ?? "DAILY EDITION"}</span>
        </div>
        <div className="czi-edition-utility__status" role="status">
          <span className={`czi-live-dot ${status === "error" || fromCache ? "is-offline" : ""}`} aria-hidden="true" />
          <span>{syncLabel}</span>
        </div>
        <div className="czi-edition-utility__actions">
          <button type="button" onClick={onSearch} aria-keyshortcuts="Control+K Meta+K /">
            SEARCH <kbd>CTRL/⌘ K</kbd>
          </button>
          <a href="#/saved">SAVED READING <span aria-label={`${savedCount} saved stories`}>{savedCount}</span></a>
          <button type="button" onClick={onTheme} aria-pressed={theme === "light"}>
            {theme === "dark" ? "NEWSPRINT LIGHT" : "DARK BROADSHEET"}
          </button>
          <button type="button" onClick={onSync} disabled={status === "loading"}>
            {status === "loading" ? "SYNCING" : "SYNC EDITION"}
          </button>
        </div>
      </div>

      <a className="czi-wordmark" href="#/" aria-label="CZI Front Page">
        <span className="czi-wordmark__name">CYBERZRO INTELLIGENCE</span>
        <span className="czi-wordmark__edition">THE DAILY CYBERSECURITY, THREAT INTELLIGENCE &amp; AI-SECURITY PUBLICATION</span>
      </a>

      <nav className="czi-beat-strip" aria-label="Publication sections">
        <a href="#/" aria-current={currentBeat === "front" ? "page" : undefined}>FRONT PAGE</a>
        <a href="#/?beat=breaking" aria-current={currentBeat === "breaking" ? "page" : undefined}>BREAKING</a>
        {edition?.beats.map((beat) => (
          <a
            href={`#/?beat=${encodeURIComponent(beat.slug)}`}
            aria-current={currentBeat === beat.slug ? "page" : undefined}
            key={beat.slug}
          >
            {beat.label.toUpperCase()}
          </a>
        ))}
        <a href="#/wire" aria-current={currentBeat === "wire" ? "page" : undefined}>LIVE WIRE</a>
      </nav>
    </header>
  );
}
