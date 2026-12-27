import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  applyLocalState,
  followingStories,
  initialTheme,
  loadEdition,
  loadStory,
  readCachedEdition,
  readIds,
  savedIds,
  saveTheme,
  searchStories,
  setRead,
  setSaved,
  storyById,
} from "./data";
import type {
  CziEditionState,
  CziReaderState,
  CziRoute,
  CziSearchState,
  CziStory,
  CziStoryDetail,
  CziTheme,
} from "./types";
import { Masthead } from "./components/Masthead";
import { BreakingTicker } from "./components/BreakingTicker";
import { FrontPage } from "./components/FrontPage";
import { Reader } from "./components/Reader";
import { SearchOverlay } from "./components/SearchOverlay";
import { BeatView, NotFoundView, SavedView, WireView } from "./components/IndexViews";
import {
  EditionSkeleton,
  EditionUnavailable,
  EmptyEdition,
  OfflineNotice,
  ReaderSkeleton,
} from "./components/States";

function parseRoute(): CziRoute {
  const raw = window.location.hash.startsWith("#") ? window.location.hash.slice(1) : window.location.hash;
  let url: URL;
  try {
    url = new URL(raw || "/", "https://czi.local");
  } catch {
    return { name: "not-found" };
  }
  if (url.pathname === "/") {
    return { name: "front", beat: url.searchParams.get("beat")?.trim() ?? "", query: url.searchParams.get("q") ?? "" };
  }
  if (url.pathname === "/saved") return { name: "saved" };
  if (url.pathname === "/wire") return { name: "wire" };
  const story = /^\/story\/([1-9]\d*)$/.exec(url.pathname);
  if (story) {
    const id = Number(story[1]);
    if (Number.isSafeInteger(id)) return { name: "story", id };
  }
  return { name: "not-found" };
}

function queryFromHash(): string {
  const raw = window.location.hash.startsWith("#") ? window.location.hash.slice(1) : window.location.hash;
  try {
    return new URL(raw || "/", "https://czi.local").searchParams.get("q") ?? "";
  } catch {
    return "";
  }
}

function replaceQuery(value: string): void {
  const raw = window.location.hash.startsWith("#") ? window.location.hash.slice(1) : window.location.hash;
  const url = new URL(raw || "/", "https://czi.local");
  if (value) url.searchParams.set("q", value);
  else url.searchParams.delete("q");
  window.history.replaceState(window.history.state, "", `#${url.pathname}${url.search}`);
}

function initialEditionState(): CziEditionState {
  const cached = readCachedEdition();
  return {
    status: "loading",
    edition: cached ? applyLocalState(cached.edition, savedIds(), readIds()) : null,
    error: "",
    fromCache: Boolean(cached),
    lastSynced: cached?.lastSynced ?? "",
    retryCount: 0,
  };
}

function editableTarget(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && Boolean(target.closest("input, textarea, select, [contenteditable='true']"));
}

export default function App() {
  const [route, setRoute] = useState<CziRoute>(parseRoute);
  const [editionState, setEditionState] = useState<CziEditionState>(initialEditionState);
  const [readerState, setReaderState] = useState<CziReaderState>({
    storyId: null,
    progress: 0,
    saved: false,
    nextIds: [],
    detailStatus: "loading",
    detail: null,
  });
  const [readerError, setReaderError] = useState("");
  const [searchState, setSearchState] = useState<CziSearchState>(() => ({
    open: Boolean(queryFromHash()),
    query: queryFromHash(),
    results: [],
    activeIndex: 0,
  }));
  const [theme, setTheme] = useState<CziTheme>(initialTheme);
  const [saved, setSavedState] = useState<Set<number>>(savedIds);
  const [read, setReadState] = useState<Set<number>>(readIds);
  const [savedArchive, setSavedArchive] = useState<CziStory[]>([]);
  const [savedUnavailable, setSavedUnavailable] = useState<number[]>([]);
  const [savedArchiveStatus, setSavedArchiveStatus] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const syncSequence = useRef(0);
  const readerSequence = useRef(0);
  const savedSequence = useRef(0);
  const scrollPositions = useRef(new Map<string, number>());
  const activeHash = useRef(window.location.hash || "#/");
  const lastEditionHash = useRef("#/");

  const refreshEdition = useCallback(async () => {
    const sequence = ++syncSequence.current;
    setEditionState((current) => ({ ...current, status: "loading", error: "" }));
    try {
      const result = await loadEdition();
      if (sequence !== syncSequence.current) return;
      setEditionState({
        status: "ready",
        edition: applyLocalState(result.edition, savedIds(), readIds()),
        error: "",
        fromCache: false,
        lastSynced: result.lastSynced,
        retryCount: 0,
      });
    } catch (error) {
      if (sequence !== syncSequence.current) return;
      const message = error instanceof Error ? error.message : "The local edition request failed.";
      const cached = readCachedEdition();
      setEditionState((current) => {
        const edition = current.edition ?? cached?.edition ?? null;
        return {
          status: edition ? "offline" : "error",
          edition: edition ? applyLocalState(edition, savedIds(), readIds()) : null,
          error: message,
          fromCache: current.edition ? current.fromCache : Boolean(cached),
          lastSynced: current.edition ? current.lastSynced : cached?.lastSynced ?? "",
          retryCount: current.retryCount + 1,
        };
      });
    }
  }, []);

  useEffect(() => {
    if (!window.location.hash) window.history.replaceState(null, "", "#/");
    void refreshEdition();
    const interval = window.setInterval(() => {
      if (document.visibilityState === "visible") void refreshEdition();
    }, 300_000);
    const online = () => void refreshEdition();
    const offline = () => setEditionState((current) => ({ ...current, status: current.edition ? "offline" : "error" }));
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
    };
  }, [refreshEdition]);

  useEffect(() => {
    const changed = () => {
      setRoute(parseRoute());
      const query = queryFromHash();
      setSearchState((current) => ({
        ...current,
        open: Boolean(query),
        query,
        activeIndex: 0,
      }));
    };
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    document.querySelector<HTMLMetaElement>("meta[name='theme-color']")?.setAttribute("content", theme === "dark" ? "#08090C" : "#F7F5F0");
    saveTheme(theme);
  }, [theme]);

  useEffect(() => {
    setEditionState((current) => current.edition
      ? { ...current, edition: applyLocalState(current.edition, saved, read) }
      : current);
  }, [saved, read]);

  const edition = editionState.edition;

  useEffect(() => {
    if (!searchState.open) return;
    const results = edition ? searchStories(edition, searchState.query) : [];
    setSearchState((current) => ({
      ...current,
      results,
      activeIndex: Math.min(current.activeIndex, Math.max(0, results.length - 1)),
    }));
  }, [edition, searchState.open, searchState.query]);

  const openSearch = useCallback(() => {
    setSearchState((current) => ({ ...current, open: true, activeIndex: 0 }));
  }, []);

  const closeSearch = useCallback(() => {
    replaceQuery("");
    setRoute(parseRoute());
    setSearchState((current) => ({ ...current, open: false, query: "", results: [], activeIndex: 0 }));
  }, []);

  const updateSearch = useCallback((query: string) => {
    replaceQuery(query);
    setRoute(parseRoute());
    setSearchState((current) => ({
      ...current,
      open: true,
      query,
      results: edition ? searchStories(edition, query) : [],
      activeIndex: 0,
    }));
  }, [edition]);

  const openSearchStory = useCallback((id: number) => {
    closeSearch();
    window.location.hash = `#/story/${id}`;
  }, [closeSearch]);

  const setActiveSearch = useCallback((activeIndex: number) => {
    setSearchState((current) => ({ ...current, activeIndex }));
  }, []);

  const toggleSaved = useCallback((id: number) => {
    const next = setSaved(id, !saved.has(id), saved);
    setSavedState(next);
    setReaderState((reader) => reader.storyId === id ? { ...reader, saved: next.has(id) } : reader);
  }, [saved]);

  const refreshSavedArchive = useCallback(() => {
    if (!edition) return;
    const missing = [...saved]
      .filter((id) => !storyById(edition, id))
      .sort((a, b) => b - a);
    const sequence = ++savedSequence.current;
    setSavedArchive([]);
    setSavedUnavailable([]);
    if (!missing.length) {
      setSavedArchiveStatus("ready");
      return;
    }
    setSavedArchiveStatus("loading");
    void (async () => {
      const recovered: CziStory[] = [];
      const unavailable: number[] = [];
      let cursor = 0;
      const worker = async () => {
        while (cursor < missing.length) {
          const id = missing[cursor];
          cursor += 1;
          try {
            recovered.push(await loadStory(id));
          } catch {
            unavailable.push(id);
          }
        }
      };
      await Promise.all(Array.from({ length: Math.min(6, missing.length) }, () => worker()));
      if (sequence !== savedSequence.current) return;
      setSavedArchive(recovered);
      setSavedUnavailable(unavailable);
      setSavedArchiveStatus(unavailable.length ? "error" : "ready");
    })();
  }, [edition, saved]);

  useEffect(() => {
    if (route.name !== "saved" || !edition) return;
    refreshSavedArchive();
    return () => {
      savedSequence.current += 1;
    };
  }, [edition, refreshSavedArchive, route.name]);

  const loadReader = useCallback((id: number) => {
    const sequence = ++readerSequence.current;
    setReaderError("");
    setReaderState((current) => ({
      storyId: id,
      progress: 0,
      saved: savedIds().has(id),
      nextIds: current.nextIds,
      detailStatus: "loading",
      detail: null,
    }));
    void loadStory(id).then((detail: CziStoryDetail) => {
      if (sequence !== readerSequence.current) return;
      setReadState((current) => current.has(id) ? current : setRead(id, current));
      setReaderState((current) => current.storyId === id
        ? { ...current, detailStatus: "ready", detail }
        : current);
    }).catch((error: unknown) => {
      if (sequence !== readerSequence.current) return;
      setReaderError(error instanceof Error ? error.message : "The source record could not be read.");
      setReaderState((current) => current.storyId === id
        ? { ...current, detailStatus: "error", detail: null }
        : current);
    });
  }, []);

  const routeStoryId = route.name === "story" ? route.id : null;
  const routeViewKey = route.name === "story"
    ? `story:${route.id}`
    : route.name === "front"
      ? `front:${route.beat}`
      : route.name;
  useEffect(() => {
    if (routeStoryId === null) {
      readerSequence.current += 1;
      setReaderState((current) => ({ ...current, storyId: null, progress: 0, detail: null, detailStatus: "loading" }));
      setReaderError("");
      return;
    }
    loadReader(routeStoryId);
  }, [loadReader, routeStoryId]);

  useEffect(() => {
    if (!edition || routeStoryId === null) return;
    const nextIds = followingStories(edition, routeStoryId).map((story) => story.id);
    setReaderState((current) => current.storyId === routeStoryId ? { ...current, nextIds } : current);
  }, [edition, routeStoryId]);

  const backToEdition = useCallback(() => {
    window.location.hash = lastEditionHash.current || "#/";
  }, []);

  useEffect(() => {
    if ("scrollRestoration" in window.history) window.history.scrollRestoration = "manual";
    const remember = () => scrollPositions.current.set(activeHash.current, window.scrollY);
    window.addEventListener("scroll", remember, { passive: true });
    return () => window.removeEventListener("scroll", remember);
  }, []);

  useEffect(() => {
    const nextHash = window.location.hash || "#/";
    if (route.name !== "story") lastEditionHash.current = nextHash;
    const restore = route.name === "story" ? 0 : scrollPositions.current.get(nextHash) ?? 0;
    const frame = requestAnimationFrame(() => {
      window.scrollTo(0, restore);
      activeHash.current = nextHash;
    });
    return () => cancelAnimationFrame(frame);
  }, [routeViewKey]);

  useEffect(() => {
    if (route.name !== "story") return;
    let frame = 0;
    const update = () => {
      frame = 0;
      const available = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const progress = Math.min(100, Math.max(0, window.scrollY / available * 100));
      setReaderState((current) => ({ ...current, progress }));
    };
    const scrolled = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", scrolled, { passive: true });
    window.addEventListener("resize", scrolled);
    return () => {
      if (frame) cancelAnimationFrame(frame);
      window.removeEventListener("scroll", scrolled);
      window.removeEventListener("resize", scrolled);
    };
  }, [routeViewKey]);

  useEffect(() => {
    const keyboard = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openSearch();
        return;
      }
      if (event.key === "/" && !editableTarget(event.target) && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        openSearch();
        return;
      }
      if (event.key === "Escape" && !searchState.open && route.name === "story") {
        event.preventDefault();
        backToEdition();
        return;
      }
      if (searchState.open || editableTarget(event.target) || !edition || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key.toLowerCase() !== "j" && event.key.toLowerCase() !== "k") return;
      const stories = edition.stories;
      if (!stories.length) return;
      let index = route.name === "story" ? stories.findIndex((story) => story.id === route.id) : -1;
      if (index < 0) index = event.key.toLowerCase() === "j" ? -1 : 0;
      const offset = event.key.toLowerCase() === "j" ? 1 : -1;
      const target = stories[Math.min(stories.length - 1, Math.max(0, index + offset))];
      if (target && target.id !== (route.name === "story" ? route.id : null)) {
        event.preventDefault();
        window.location.hash = `#/story/${target.id}`;
      }
    };
    document.addEventListener("keydown", keyboard);
    return () => document.removeEventListener("keydown", keyboard);
  }, [backToEdition, edition, openSearch, route, searchState.open]);

  const currentStory = route.name === "story"
    ? storyById(edition, route.id) ?? (readerState.detail?.id === route.id ? readerState.detail : null)
    : null;
  const nextStories = useMemo(() => {
    if (!edition || route.name !== "story") return [];
    return readerState.nextIds.map((id) => storyById(edition, id)).filter((story) => story !== null);
  }, [edition, readerState.nextIds, route]);
  const savedStories = useMemo(() => {
    const byId = new Map<number, CziStory>();
    for (const story of [...savedArchive, ...(edition?.stories ?? [])]) {
      if (saved.has(story.id)) byId.set(story.id, story);
    }
    return [...byId.values()].sort((a, b) => b.relevanceAt.localeCompare(a.relevanceAt));
  }, [edition, saved, savedArchive]);
  const currentBeat = route.name === "wire" ? "wire" : route.name === "front" ? route.beat || "front" : "";

  let content;
  if (!edition && editionState.status === "loading") {
    content = <EditionSkeleton />;
  } else if (!edition) {
    content = <EditionUnavailable error={editionState.error || "The local bridge did not return an edition."} onRetry={() => void refreshEdition()} />;
  } else if (!edition.stories.length && (route.name === "front" || route.name === "wire")) {
    content = <EmptyEdition onSync={() => void refreshEdition()} />;
  } else if (route.name === "story") {
    if (currentStory) {
      content = (
        <Reader
          key={currentStory.id}
          story={currentStory}
          detail={readerState.detail?.id === currentStory.id ? readerState.detail : null}
          detailStatus={readerState.detailStatus}
          detailError={readerError}
          progress={readerState.progress}
          saved={saved.has(currentStory.id)}
          nextStories={nextStories}
          onToggleSaved={() => toggleSaved(currentStory.id)}
          onBack={backToEdition}
          onRetryDetail={() => loadReader(currentStory.id)}
        />
      );
    } else if (readerState.detailStatus === "loading") {
      content = <ReaderSkeleton />;
    } else {
      content = (
        <section className="czi-unavailable">
          <span className="czi-kicker czi-kicker--crimson">SOURCE RECORD UNAVAILABLE</span>
          <h1>This story is not in the local edition.</h1>
          <p>{readerError || "The requested source filing could not be found."} No substitute article has been displayed.</p>
          <button type="button" className="czi-primary-action" onClick={backToEdition}>RETURN TO THE EDITION</button>
        </section>
      );
    }
  } else if (route.name === "saved") {
    content = (
      <SavedView
        stories={savedStories}
        unavailableIds={savedUnavailable}
        archiveStatus={savedArchiveStatus}
        onRetry={refreshSavedArchive}
        onRemove={toggleSaved}
      />
    );
  } else if (route.name === "wire") {
    content = <WireView edition={edition} />;
  } else if (route.name === "front" && route.beat) {
    content = <BeatView edition={edition} slug={route.beat} />;
  } else if (route.name === "front") {
    content = <FrontPage edition={edition} />;
  } else {
    content = <NotFoundView />;
  }

  return (
    <>
      <Masthead
        edition={edition}
        status={editionState.status}
        fromCache={editionState.fromCache}
        currentBeat={currentBeat}
        savedCount={saved.size}
        theme={theme}
        onTheme={() => setTheme((current) => current === "dark" ? "light" : "dark")}
        onSearch={openSearch}
        onSync={() => void refreshEdition()}
      />
      <BreakingTicker edition={edition} />
      {editionState.status === "offline" ? (
        <OfflineNotice fromCache={editionState.fromCache} lastSynced={editionState.lastSynced} />
      ) : null}
      <main id="main-content" className="czi-main" tabIndex={-1}>{content}</main>
      <footer className="czi-footer">
        <div><strong>CYBERZRO INTELLIGENCE</strong><span>LOCAL-FIRST · SOURCE-ATTRIBUTED · DEFENSE-ORIENTED</span></div>
        <nav aria-label="Publication footer"><a href="#/">FRONT PAGE</a><a href="#/wire">LIVE WIRE</a><a href="#/saved">SAVED READING</a></nav>
        <p>The browser edition reads the local CZI store through a loopback-only bridge. It does not collect sources, alter native notes, or claim to republish full articles.</p>
      </footer>
      <SearchOverlay
        open={searchState.open}
        query={searchState.query}
        results={searchState.results}
        activeIndex={searchState.activeIndex}
        onQuery={updateSearch}
        onActive={setActiveSearch}
        onClose={closeSearch}
        onOpenStory={openSearchStory}
      />
    </>
  );
}
