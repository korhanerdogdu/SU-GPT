import { flushSync } from "react-dom";

/**
 * Soft page-wide changes for the two global switches (theme, interface language).
 *
 * Where the View Transitions API exists, the old and new page cross-fade (styles in index.css,
 * keyed by `data-transition` on <html>). Elsewhere a short CSS fallback runs: colours ease for a
 * theme change, the page fades back in for a language change. Under prefers-reduced-motion the
 * change is applied instantly.
 */
export type TransitionKind = "theme" | "locale";

type ViewTransitionDocument = Document & {
  startViewTransition?: (update: () => void) => { finished: Promise<void> };
};

const FALLBACK_MS = 360;
let fallbackTimer = 0;

export function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

export function runWithTransition(kind: TransitionKind, update: () => void): void {
  const root = document.documentElement;
  if (prefersReducedMotion()) {
    update();
    return;
  }
  const doc = document as ViewTransitionDocument;
  if (typeof doc.startViewTransition === "function") {
    root.dataset.transition = kind;
    try {
      const transition = doc.startViewTransition(() => flushSync(update));
      transition.finished.finally(() => {
        if (root.dataset.transition === kind) delete root.dataset.transition;
      });
    } catch {
      delete root.dataset.transition;
      update();
    }
    return;
  }
  // Fallback: restart the CSS animation/transition hook on <html> for a moment.
  window.clearTimeout(fallbackTimer);
  delete root.dataset.transition;
  void root.offsetWidth;
  root.dataset.transition = kind;
  update();
  fallbackTimer = window.setTimeout(() => {
    delete root.dataset.transition;
  }, FALLBACK_MS);
}
