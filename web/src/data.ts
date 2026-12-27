import type {
  CziBeat,
  CziClaim,
  CziEdition,
  CziStory,
  CziStoryDetail,
  CziTheme,
  CziWireItem,
} from "./types";

const EDITION_CACHE = "czi-edition-cache-v1";
const SAVED_KEY = "czi-saved-reading-v1";
const READ_KEY = "czi-read-stories-v1";
const THEME_KEY = "czi-theme";

function object(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function text(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function numeric(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function flag(value: unknown): boolean {
  return value === true;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function stringList(value: unknown): string[] {
  return list(value).filter((item): item is string => typeof item === "string");
}

function claims(value: unknown): CziClaim[] {
  return list(value).map((item) => {
    const claim = object(item);
    return {
      statement: text(claim.statement),
      evidence: text(claim.evidence, "UNVERIFIED"),
      qualifier: text(claim.qualifier),
      url: text(claim.url),
    };
  });
}

function normalizeStory(value: unknown): CziStory {
  const story = object(value);
  const cover = object(story.cover);
  const accent = cover.accent === "crimson" || cover.accent === "gold" ? cover.accent : "blue";
  const review = story.review === "Read" || story.review === "Reviewed" ? story.review : "Unread";
  const metadata: Record<string, string> = {};
  for (const [key, item] of Object.entries(object(story.metadata))) {
    if (typeof item === "string") metadata[key] = item;
  }
  return {
    id: Math.trunc(numeric(story.id, -1)),
    title: text(story.title, "Untitled source filing"),
    summary: text(story.summary, "The source supplied no summary. Open the original filing for its full context."),
    body: text(story.body, text(story.summary)),
    bodyKind: "source-summary",
    source: text(story.source, "Source unavailable"),
    sourceId: text(story.sourceId),
    url: text(story.url),
    canonicalUrl: text(story.canonicalUrl),
    publishedAt: typeof story.publishedAt === "string" ? story.publishedAt : null,
    relevanceAt: text(story.relevanceAt),
    relevanceBasis: text(story.relevanceBasis, "Local discovery"),
    category: text(story.category),
    beat: text(story.beat, "Intelligence"),
    beatSlug: text(story.beatSlug, "intelligence"),
    subtrack: text(story.subtrack),
    findingType: text(story.findingType, "Source filing"),
    severity: text(story.severity, "Unspecified"),
    evidence: text(story.evidence, "UNVERIFIED"),
    exploitationStatus: text(story.exploitationStatus, "Unknown"),
    tags: stringList(story.tags),
    imageUrl: typeof story.imageUrl === "string" && story.imageUrl ? story.imageUrl : null,
    urgent: flag(story.urgent),
    urgency: numeric(story.urgency),
    significance: numeric(story.significance),
    opportunity: numeric(story.opportunity),
    rationale: text(story.rationale),
    saved: flag(story.saved),
    review,
    firstSeenAt: text(story.firstSeenAt),
    lastSeenAt: text(story.lastSeenAt),
    materialAt: typeof story.materialAt === "string" ? story.materialAt : null,
    confidence: text(story.confidence, "Source claim not independently corroborated."),
    defensiveActions: stringList(story.defensiveActions),
    metadata,
    claims: claims(story.claims),
    readMinutes: Math.max(1, Math.trunc(numeric(story.readMinutes, 1))),
    cover: {
      accent,
      monogram: text(cover.monogram, "CZI").slice(0, 8),
      pattern: Math.abs(Math.trunc(numeric(cover.pattern))) % 4,
      serial: text(cover.serial, "CZI00000").slice(0, 16),
      watermark: text(cover.watermark, "CYBERZRO").slice(0, 40),
    },
  };
}

function normalizeWire(value: unknown, valid: Set<number>): CziWireItem[] {
  return list(value).map((item) => {
    const wire = object(item);
    return {
      storyId: Math.trunc(numeric(wire.storyId, -1)),
      at: text(wire.at, "--:--"),
      headline: text(wire.headline),
      source: text(wire.source),
      urgent: flag(wire.urgent),
    };
  }).filter((item) => valid.has(item.storyId));
}

function normalizeBeat(value: unknown, stories: Map<number, CziStory>): CziBeat {
  const beat = object(value);
  const pattern = beat.pattern === "photo-strip" || beat.pattern === "dispatch-ledger"
    ? beat.pattern
    : "feature-rail";
  return {
    slug: text(beat.slug, "intelligence"),
    label: text(beat.label, "Intelligence"),
    track: text(beat.track),
    pattern,
    stories: list(beat.stories)
      .map((item) => stories.get(Math.trunc(numeric(object(item).id, -1))))
      .filter((item): item is CziStory => Boolean(item)),
  };
}

export function normalizeEdition(value: unknown): CziEdition {
  const edition = object(value);
  if (edition.schema !== "czi.edition.v1") throw new Error("Unsupported CZI edition schema");
  const seen = new Set<number>();
  const stories = list(edition.stories).map(normalizeStory).filter((story) => {
    if (story.id <= 0 || !story.title || seen.has(story.id)) return false;
    seen.add(story.id);
    return true;
  });
  const byId = new Map(stories.map((story) => [story.id, story]));
  const ids = (input: unknown) => list(input)
    .map((item) => Math.trunc(numeric(item, -1)))
    .filter((id) => byId.has(id));
  const leadId = numeric(edition.leadId, -1);
  return {
    schema: "czi.edition.v1",
    generatedAt: text(edition.generatedAt),
    day: text(edition.day),
    number: Math.max(1, Math.trunc(numeric(edition.number, 1))),
    label: text(edition.label, "DAILY EDITION"),
    timezone: text(edition.timezone, "America/Chicago"),
    leadId: byId.has(leadId) ? leadId : stories[0]?.id ?? null,
    secondaryIds: ids(edition.secondaryIds),
    wire: normalizeWire(edition.wire, new Set(byId.keys())),
    briefIds: ids(edition.briefIds),
    beats: list(edition.beats).map((beat) => normalizeBeat(beat, byId)),
    stories,
    breakingIds: ids(edition.breakingIds),
    sourceStatus: text(edition.sourceStatus, "cached"),
  };
}

async function responseJson(response: Response): Promise<unknown> {
  if (!response.ok) throw new Error(`CZI local bridge returned HTTP ${response.status}`);
  return response.json() as Promise<unknown>;
}

export async function loadEdition(): Promise<{ edition: CziEdition; lastSynced: string }> {
  const response = await fetch("/api/edition", { cache: "no-store", headers: { Accept: "application/json" } });
  const edition = normalizeEdition(await responseJson(response));
  const lastSynced = new Date().toISOString();
  try {
    localStorage.setItem(EDITION_CACHE, JSON.stringify(edition));
    localStorage.setItem("czi-last-sync", lastSynced);
  } catch {
    // A live edition remains usable if browser storage is unavailable.
  }
  return { edition, lastSynced };
}

export function readCachedEdition(): { edition: CziEdition; lastSynced: string } | null {
  try {
    const raw = localStorage.getItem(EDITION_CACHE);
    if (!raw) return null;
    return {
      edition: normalizeEdition(JSON.parse(raw)),
      lastSynced: localStorage.getItem("czi-last-sync") || "",
    };
  } catch {
    return null;
  }
}

export async function loadStory(id: number): Promise<CziStoryDetail> {
  const response = await fetch(`/api/story?id=${id}`, { cache: "no-store", headers: { Accept: "application/json" } });
  const envelope = object(await responseJson(response));
  if (envelope.schema !== "czi.story.v1") throw new Error("Unsupported CZI story schema");
  const detail = object(envelope.story);
  const story = normalizeStory(detail);
  return {
    ...story,
    tracks: stringList(detail.tracks),
    citations: list(detail.citations).map((item) => {
      const citation = object(item);
      return { publisher: text(citation.publisher), url: text(citation.url), claims: claims(citation.claims) };
    }),
    revisions: list(detail.revisions).map((item) => {
      const revision = object(item);
      return {
        createdAt: text(revision.createdAt),
        displayAt: text(revision.displayAt, "Unknown"),
        reason: text(revision.reason, "Source revision"),
        digest: text(revision.digest),
      };
    }),
  };
}

function storedIds(key: string): Set<number> {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(key) || "[]");
    return new Set(list(raw).filter((item): item is number => typeof item === "number" && Number.isSafeInteger(item) && item > 0).slice(0, 5000));
  } catch {
    return new Set();
  }
}

function writeIds(key: string, ids: Set<number>): void {
  try {
    localStorage.setItem(key, JSON.stringify([...ids].slice(-5000)));
  } catch {
    // The current in-memory state still updates when storage is blocked.
  }
}

export function savedIds(): Set<number> {
  return storedIds(SAVED_KEY);
}

export function readIds(): Set<number> {
  return storedIds(READ_KEY);
}

export function setSaved(id: number, saved: boolean, current = savedIds()): Set<number> {
  const ids = new Set(current);
  if (saved) ids.add(id);
  else ids.delete(id);
  writeIds(SAVED_KEY, ids);
  return ids;
}

export function setRead(id: number, current = readIds()): Set<number> {
  const ids = new Set(current);
  ids.add(id);
  writeIds(READ_KEY, ids);
  return ids;
}

export function applyLocalState(edition: CziEdition, saved: Set<number>, read: Set<number>): CziEdition {
  const stories = edition.stories.map((story) => ({
    ...story,
    saved: saved.has(story.id),
    review: read.has(story.id) && story.review === "Unread" ? "Read" as const : story.review,
  }));
  const byId = new Map(stories.map((story) => [story.id, story]));
  return {
    ...edition,
    stories,
    beats: edition.beats.map((beat) => ({
      ...beat,
      stories: beat.stories.map((story) => byId.get(story.id) ?? story),
    })),
  };
}

export function initialTheme(): CziTheme {
  try {
    return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function saveTheme(theme: CziTheme): void {
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Theme still applies for this session.
  }
}

export function safeSourceUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function relativeTime(value: string, now = Date.now()): string {
  const time = Date.parse(value);
  if (!Number.isFinite(time)) return "DATE UNKNOWN";
  const seconds = Math.max(0, Math.floor((now - time) / 1000));
  if (seconds < 60) return "JUST NOW";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}M AGO`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}H AGO`;
  if (seconds < 604800) return `${Math.floor(seconds / 86400)}D AGO`;
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "2-digit", year: "numeric", timeZone: "America/Chicago" })
    .format(time).toUpperCase();
}

export function displayDate(value: string): string {
  const time = Date.parse(value);
  if (!Number.isFinite(time)) return "UNKNOWN DATE";
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
    timeZone: "America/Chicago", timeZoneName: "short",
  }).format(time).toUpperCase();
}

export function editionDate(day: string): string {
  const time = Date.parse(`${day}T12:00:00-06:00`);
  if (!Number.isFinite(time)) return day.toUpperCase();
  return new Intl.DateTimeFormat("en-US", {
    weekday: "long", month: "long", day: "numeric", year: "numeric", timeZone: "America/Chicago",
  }).format(time).toUpperCase();
}

export function searchStories(edition: CziEdition, query: string): CziStory[] {
  const terms = query.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean).slice(0, 12);
  const chronological = [...edition.stories].sort((a, b) => b.relevanceAt.localeCompare(a.relevanceAt) || b.id - a.id);
  if (!terms.length) return chronological.slice(0, 30);
  return chronological.filter((story) => {
    const material = [story.title, story.summary, story.source, story.beat, story.subtrack,
      story.evidence, ...story.tags].join(" ").toLocaleLowerCase();
    return terms.every((term) => material.includes(term));
  }).slice(0, 50);
}

export function storyById(edition: CziEdition | null, id: number | null): CziStory | null {
  return edition?.stories.find((story) => story.id === id) ?? null;
}

export function followingStories(edition: CziEdition, id: number): CziStory[] {
  const index = edition.stories.findIndex((story) => story.id === id);
  return index < 0 ? edition.stories.slice(0, 4) : edition.stories.slice(index + 1, index + 5);
}
