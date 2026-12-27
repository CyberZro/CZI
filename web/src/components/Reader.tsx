import { useState } from "react";
import { displayDate, safeSourceUrl } from "../data";
import type { CziLoadStatus, CziStory, CziStoryDetail } from "../types";
import { StoryVisual } from "./EditorialCover";
import { Kicker, LedgerStory, StoryMeta } from "./Story";

interface ReaderProps {
  story: CziStory;
  detail: CziStoryDetail | null;
  detailStatus: CziLoadStatus;
  detailError: string;
  progress: number;
  saved: boolean;
  nextStories: CziStory[];
  onToggleSaved: () => void;
  onBack: () => void;
  onRetryDetail: () => void;
}

function SourceLink({ url, children, className = "" }: {
  url: string | null;
  children: string;
  className?: string;
}) {
  if (!url) return <span className={className}>{children} · URL UNAVAILABLE</span>;
  return <a className={className} href={url} target="_blank" rel="noreferrer noopener">{children}</a>;
}

export function Reader({
  story,
  detail,
  detailStatus,
  detailError,
  progress,
  saved,
  nextStories,
  onToggleSaved,
  onBack,
  onRetryDetail,
}: ReaderProps) {
  const [actionStatus, setActionStatus] = useState("");
  const [failedImage, setFailedImage] = useState("");
  const article = detail ?? story;
  const sourceUrl = safeSourceUrl(article.canonicalUrl) ?? safeSourceUrl(article.url);
  const sourceImage = article.imageUrl ? safeSourceUrl(article.imageUrl) : null;
  const imageKey = sourceImage ? `${article.id}:${sourceImage}` : "";
  const paragraphs = article.body.split(/\n{2,}/).map((part) => part.trim()).filter(Boolean);
  const claims = article.claims.filter((claim) => claim.statement).slice(0, 5);
  const progressValue = Math.round(Math.min(100, Math.max(0, progress)));

  async function shareStory() {
    const url = window.location.href;
    try {
      if (navigator.share) {
        await navigator.share({ title: article.title, text: article.summary, url });
        setActionStatus("Share sheet opened.");
        return;
      }
      await navigator.clipboard.writeText(url);
      setActionStatus("Reader address copied.");
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        setActionStatus("Sharing cancelled.");
      } else {
        setActionStatus("Sharing is unavailable. Copy the reader address from your browser.");
      }
    }
  }

  async function copyCitation() {
    const citation = `${article.title} — ${article.source}. ${sourceUrl ?? "Original source URL unavailable."}`;
    try {
      await navigator.clipboard.writeText(citation);
      setActionStatus("Source citation copied.");
    } catch {
      setActionStatus("Citation copy is unavailable in this browser context.");
    }
  }

  return (
    <div className="czi-reader-view">
      <div
        className="czi-reading-progress"
        role="progressbar"
        aria-label="Reading progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progressValue}
      >
        <span style={{ transform: `scaleX(${progressValue / 100})` }} />
      </div>
      <div className="czi-reader-toolbar">
        <button type="button" onClick={onBack}>← BACK TO EDITION</button>
        <span>J / K TO MOVE BETWEEN STORIES</span>
        <div>
          <button type="button" onClick={onToggleSaved} aria-pressed={saved}>
            {saved ? "SAVED TO READING LIST" : "SAVE TO READING LIST"}
          </button>
          <button type="button" onClick={shareStory}>SHARE</button>
        </div>
      </div>
      <p className="czi-action-status" role="status" aria-live="polite">{actionStatus}</p>

      <article className="czi-reader" data-body-kind={article.bodyKind}>
        <header className="czi-reader__header">
          <Kicker story={article} lead={article.urgent} />
          <h1>{article.title}</h1>
          <p className="czi-reader__deck">{article.summary}</p>
          <div className="czi-reader__byline">
            <span>CZI SOURCE DESK / {article.source}</span>
            <span>{displayDate(article.relevanceAt)}</span>
          </div>
          <StoryMeta story={article} long />
          <div className="czi-reader__source-actions">
            <SourceLink url={sourceUrl} className="czi-text-link">OPEN ORIGINAL SOURCE FILING</SourceLink>
            <button type="button" onClick={copyCitation}>COPY SOURCE CITATION</button>
          </div>
        </header>

        <figure className="czi-reader__visual">
          <StoryVisual story={article} className="czi-cover--reader" eager onFallback={() => setFailedImage(imageKey)} />
          <figcaption>
            {sourceImage && failedImage !== imageKey
              ? "Source-supplied image. The original filing remains the authority for its context and rights."
              : "CZI deterministic editorial cover. Generated locally from the filing identity; not a source photograph."}
          </figcaption>
        </figure>

        <div className="czi-reader__layout">
          <aside className="czi-reader__rail" aria-label="Filing classification">
            <span className="czi-section-label">FILING CLASSIFICATION</span>
            <dl>
              <div><dt>EVIDENCE</dt><dd>{article.evidence}</dd></div>
              <div><dt>SEVERITY</dt><dd>{article.severity}</dd></div>
              <div><dt>EXPLOITATION</dt><dd>{article.exploitationStatus}</dd></div>
              <div><dt>PLACEMENT</dt><dd>{article.relevanceBasis}</dd></div>
            </dl>
          </aside>

          <div className="czi-reader__body">
            <section className="czi-reader__synopsis" aria-labelledby="source-synopsis-title">
              <span className="czi-kicker">SOURCE SYNOPSIS</span>
              <h2 id="source-synopsis-title">What the source supplied</h2>
              {paragraphs.length
                ? paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)
                : <p>The source supplied no summary. Open the original filing for its full context.</p>}
              <p className="czi-reader__disclosure">CZI preserves the collected synopsis; it has not fetched or republished the full article.</p>
            </section>

            {claims.length ? (
              <section className="czi-takeaways" aria-labelledby="takeaways-title">
                <span className="czi-kicker czi-kicker--gold">SOURCE-BOUND KEY TAKEAWAYS</span>
                <h2 id="takeaways-title">Claims attached to this filing</h2>
                <ol>
                  {claims.map((claim, index) => {
                    const claimUrl = safeSourceUrl(claim.url);
                    return (
                      <li key={`${index}-${claim.statement}`}>
                        <p>{claim.statement}</p>
                        <div className="czi-meta"><span>{claim.evidence}</span>{claim.qualifier ? <span>{claim.qualifier}</span> : null}</div>
                        {claimUrl ? <a href={claimUrl} target="_blank" rel="noreferrer noopener">CLAIM SOURCE</a> : null}
                      </li>
                    );
                  })}
                </ol>
              </section>
            ) : null}

            <section className="czi-reader__assessment" aria-labelledby="assessment-title">
              <h2 id="assessment-title">Evidence and editorial qualification</h2>
              <p>{article.confidence}</p>
              {article.rationale ? <p>{article.rationale}</p> : null}
            </section>

            {article.defensiveActions.length ? (
              <section className="czi-defensive-actions" aria-labelledby="defensive-actions-title">
                <span className="czi-kicker czi-kicker--gold">DEFENSIVE FOLLOW-UP</span>
                <h2 id="defensive-actions-title">Actions preserved from the source record</h2>
                <ul>{article.defensiveActions.map((action, index) => <li key={`${index}-${action}`}>{action}</li>)}</ul>
              </section>
            ) : null}

            <section className="czi-filing-metadata" aria-labelledby="filing-metadata-title">
              <h2 id="filing-metadata-title">Source filing details</h2>
              <dl>
                <div><dt>PUBLISHER</dt><dd>{article.source}</dd></div>
                <div><dt>FILING TYPE</dt><dd>{article.findingType}</dd></div>
                <div><dt>BEAT</dt><dd>{article.beat}{article.subtrack ? ` / ${article.subtrack}` : ""}</dd></div>
                <div><dt>PUBLISHED</dt><dd>{article.publishedAt ? displayDate(article.publishedAt) : "NOT SUPPLIED"}</dd></div>
                <div><dt>FIRST OBSERVED LOCALLY</dt><dd>{displayDate(article.firstSeenAt)}</dd></div>
                <div><dt>LAST OBSERVED LOCALLY</dt><dd>{displayDate(article.lastSeenAt)}</dd></div>
                {detail?.tracks.length ? <div><dt>TRACK MEMBERSHIP</dt><dd>{detail.tracks.join(" / ")}</dd></div> : null}
                {article.tags.length ? <div><dt>STRUCTURED IDENTIFIERS</dt><dd>{article.tags.join(" · ")}</dd></div> : null}
              </dl>
              <div className="czi-source-url">
                <span>ORIGINAL URL</span>
                {sourceUrl ? <a href={sourceUrl} target="_blank" rel="noreferrer noopener">{sourceUrl}</a> : <span>NO SAFE HTTPS SOURCE URL SUPPLIED</span>}
              </div>
            </section>

            {detailStatus === "loading" ? <p className="czi-reader__detail-status" role="status">Reading source citations and immutable revision history…</p> : null}
            {detailError ? (
              <div className="czi-reader__detail-error" role="alert">
                <p>The source synopsis remains available, but citations and revision history could not be read: {detailError}</p>
                <button type="button" onClick={onRetryDetail}>RETRY SOURCE RECORD</button>
              </div>
            ) : null}

            {detail?.citations.length ? (
              <section className="czi-citations" aria-labelledby="citations-title">
                <h2 id="citations-title">Citations and claim provenance</h2>
                {detail.citations.map((citation, index) => {
                  const citationUrl = safeSourceUrl(citation.url);
                  return (
                    <div className="czi-citation" key={`${index}-${citation.url}`}>
                      <h3>{citation.publisher || article.source}</h3>
                      <SourceLink url={citationUrl} className="czi-text-link">OPEN CITED FILING</SourceLink>
                      {citation.claims.length ? (
                        <ul>{citation.claims.map((claim, claimIndex) => (
                          <li key={`${claimIndex}-${claim.statement}`}>
                            <span>{claim.statement}</span>
                            <small>{claim.evidence}{claim.qualifier ? ` / ${claim.qualifier}` : ""}</small>
                          </li>
                        ))}</ul>
                      ) : null}
                    </div>
                  );
                })}
              </section>
            ) : null}

            {detail?.revisions.length ? (
              <section className="czi-revisions" aria-labelledby="revisions-title">
                <h2 id="revisions-title">Immutable source revisions</h2>
                <ol>
                  {detail.revisions.map((revision) => (
                    <li key={`${revision.createdAt}-${revision.digest}`}>
                      <span>{revision.displayAt}</span>
                      <strong>{revision.reason}</strong>
                      <code>{revision.digest}</code>
                    </li>
                  ))}
                </ol>
              </section>
            ) : null}
          </div>
        </div>
      </article>

      {nextStories.length ? (
        <section className="czi-continue-reading" aria-labelledby="continue-reading-title">
          <div className="czi-beat-heading">
            <div><span className="czi-kicker czi-kicker--gold">NEXT IN THIS EDITION</span><h2 id="continue-reading-title">Continue reading</h2></div>
          </div>
          <div className="czi-ledger">
            {nextStories.map((next) => <LedgerStory story={next} compact key={next.id} />)}
          </div>
        </section>
      ) : null}
    </div>
  );
}
