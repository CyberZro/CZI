import { Component } from "react";
import type { ReactNode } from "react";

type BoundaryProps = { children: ReactNode };
type BoundaryState = { failed: boolean };

export class PublicationBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { failed: false };

  static getDerivedStateFromError(): BoundaryState {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="czi-main" id="main-content">
        <section className="czi-unavailable" aria-labelledby="publication-recovery-title">
          <span className="czi-kicker czi-kicker--crimson">PUBLICATION RECOVERY</span>
          <h1 id="publication-recovery-title">The browser edition stopped rendering.</h1>
          <p>The loopback bridge is read-only; this recovery screen does not alter the native CZI store. Reload the browser shell to reconstruct the publication from local data.</p>
          <button type="button" className="czi-primary-action" onClick={() => window.location.reload()}>
            RELOAD THE BROWSER EDITION
          </button>
        </section>
      </main>
    );
  }
}
