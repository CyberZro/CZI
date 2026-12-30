import { createRoot } from "react-dom/client";
import App from "./App";
import { PublicationBoundary } from "./components/PublicationBoundary";
import { initialTheme } from "./data";
import "./styles.css";

document.documentElement.dataset.theme = initialTheme();

const root = document.getElementById("root");
if (!root) throw new Error("CZI publication root is missing");

createRoot(root).render(
  <PublicationBoundary>
    <App />
  </PublicationBoundary>,
);

if ("serviceWorker" in navigator && import.meta.env.PROD) {
  window.addEventListener("load", () => {
    void navigator.serviceWorker.register("/sw.js").catch(() => {
      // The publication remains fully usable online when shell caching is unavailable.
    });
  });
}
