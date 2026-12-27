export type CziAccent = "crimson" | "blue" | "gold";
export type CziTheme = "dark" | "light";
export type CzFieldRenderState = "poster" | "live" | "static" | "unavailable";
export type CziBeatPattern = "feature-rail" | "photo-strip" | "dispatch-ledger";

export interface CziCover {
  accent: CziAccent;
  monogram: string;
  pattern: number;
  serial: string;
  watermark: string;
}

export interface CziClaim {
  statement: string;
  evidence: string;
  qualifier: string;
  url: string;
}

export interface CziStory {
  id: number;
  title: string;
  summary: string;
  body: string;
  bodyKind: "source-summary";
  source: string;
  sourceId: string;
  url: string;
  canonicalUrl: string;
  publishedAt: string | null;
  relevanceAt: string;
  relevanceBasis: string;
  category: string;
  beat: string;
  beatSlug: string;
  subtrack: string;
  findingType: string;
  severity: string;
  evidence: string;
  exploitationStatus: string;
  tags: string[];
  imageUrl: string | null;
  urgent: boolean;
  urgency: number;
  significance: number;
  opportunity: number;
  rationale: string;
  saved: boolean;
  review: "Unread" | "Read" | "Reviewed";
  firstSeenAt: string;
  lastSeenAt: string;
  materialAt: string | null;
  confidence: string;
  defensiveActions: string[];
  metadata: Record<string, string>;
  claims: CziClaim[];
  readMinutes: number;
  cover: CziCover;
}

export interface CziWireItem {
  storyId: number;
  at: string;
  headline: string;
  source: string;
  urgent: boolean;
}

export interface CziBeat {
  slug: string;
  label: string;
  track: string;
  pattern: CziBeatPattern;
  stories: CziStory[];
}

export interface CziEdition {
  schema: "czi.edition.v1";
  generatedAt: string;
  day: string;
  number: number;
  label: string;
  timezone: string;
  leadId: number | null;
  secondaryIds: number[];
  wire: CziWireItem[];
  briefIds: number[];
  beats: CziBeat[];
  stories: CziStory[];
  breakingIds: number[];
  sourceStatus: string;
}

export interface CziCitation {
  publisher: string;
  url: string;
  claims: CziClaim[];
}

export interface CziRevision {
  createdAt: string;
  displayAt: string;
  reason: string;
  digest: string;
}

export interface CziStoryDetail extends CziStory {
  tracks: string[];
  citations: CziCitation[];
  revisions: CziRevision[];
}

export type CziLoadStatus = "loading" | "ready" | "error" | "offline";

export interface CziEditionState {
  status: CziLoadStatus;
  edition: CziEdition | null;
  error: string;
  fromCache: boolean;
  lastSynced: string;
  retryCount: number;
}

export interface CziReaderState {
  storyId: number | null;
  progress: number;
  saved: boolean;
  nextIds: number[];
  detailStatus: CziLoadStatus;
  detail: CziStoryDetail | null;
}

export interface CziSearchState {
  open: boolean;
  query: string;
  results: CziStory[];
  activeIndex: number;
}

export type CziRoute =
  | { name: "front"; beat: string; query: string }
  | { name: "story"; id: number }
  | { name: "saved" }
  | { name: "wire" }
  | { name: "not-found" };
