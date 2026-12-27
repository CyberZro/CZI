export function EditionSkeleton() {
  return (
    <div className="czi-edition-skeleton" aria-busy="true" aria-label="Loading the local CZI edition">
      <p className="czi-visually-hidden" role="status">Reading the local CZI edition…</p>
      <div className="czi-skeleton-grid" aria-hidden="true">
        <div className="czi-skeleton-lead"><span /><span /><span /><span /></div>
        <div className="czi-skeleton-secondary"><span /><span /><span /><span /><span /></div>
        <div className="czi-skeleton-wire"><span /><span /><span /><span /><span /><span /></div>
      </div>
      <div className="czi-skeleton-brief" aria-hidden="true"><span /><span /><span /></div>
    </div>
  );
}

export function ReaderSkeleton() {
  return (
    <div className="czi-reader-skeleton" aria-busy="true">
      <p role="status">Opening the source synopsis…</p>
      <div aria-hidden="true"><span /><span /><span /><span /><span /></div>
    </div>
  );
}

export function EditionUnavailable({ error, onRetry }: { error: string; onRetry: () => void }) {
  return (
    <section className="czi-unavailable" aria-labelledby="edition-unavailable-title">
      <span className="czi-kicker czi-kicker--crimson">LOCAL BRIDGE UNAVAILABLE</span>
      <h1 id="edition-unavailable-title">Today’s edition cannot be read.</h1>
      <p>The browser publication has no live edition or usable cached edition. No demonstration stories have been substituted.</p>
      <details>
        <summary>READER DIAGNOSTIC</summary>
        <p>{error}</p>
        <p>Start the existing local read-only bridge from the repository after building the browser edition:</p>
        <code>PYTHONPATH=src python3 -m czi web</code>
      </details>
      <button type="button" className="czi-primary-action" onClick={onRetry}>RETRY THE LOCAL EDITION</button>
    </section>
  );
}

export function EmptyEdition({ onSync }: { onSync: () => void }) {
  return (
    <section className="czi-unavailable czi-empty-edition" aria-labelledby="empty-edition-title">
      <span className="czi-kicker czi-kicker--gold">AN HONEST EMPTY EDITION</span>
      <h1 id="empty-edition-title">No source filings are ready for publication.</h1>
      <p>The local store returned no qualifying stories. CZI does not fill empty fronts with sample headlines.</p>
      <p>Open the native CZI application to review Source Health and collect enabled sources. This browser bridge is read-only and never starts collection.</p>
      <button type="button" className="czi-primary-action" onClick={onSync}>READ THE LOCAL STORE AGAIN</button>
    </section>
  );
}

export function OfflineNotice({ fromCache, lastSynced }: { fromCache: boolean; lastSynced: string }) {
  return (
    <aside className="czi-offline-notice" role="status">
      <strong>OFFLINE EDITION</strong>
      <span>{fromCache ? "Showing the last browser-cached edition." : "The local bridge is unavailable; showing the last edition in memory."}</span>
      {lastSynced ? <span>LAST SUCCESSFUL READ {lastSynced}</span> : null}
      <span>API responses are never stored by the service worker.</span>
    </aside>
  );
}
