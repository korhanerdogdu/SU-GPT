import { useEffect, useRef, useState, type RefObject } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

/** Live `prefers-reduced-motion`. Every JS-driven motion (typing demo, scroll-linked mark) reads it. */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => window.matchMedia?.(QUERY).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(QUERY);
    if (!mq) return;
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);
  return reduced;
}

/**
 * Writes scroll progress (0 while `ref` sits at its start position, 1 once it has travelled
 * `distance` px up the viewport) to the element's `--p` custom property, at most once per frame.
 * A CSS variable rather than React state, so scrolling never re-renders the page.
 */
export function useScrollProgress<T extends HTMLElement>(ref: RefObject<T>, distance = 420) {
  const reduced = usePrefersReducedMotion();
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (reduced) {
      node.style.setProperty("--p", "0");
      return;
    }
    let frame = 0;
    const start = node.getBoundingClientRect().top + window.scrollY;
    const update = () => {
      frame = 0;
      const travelled = window.scrollY - (start - window.innerHeight * 0.35);
      const p = Math.min(1, Math.max(0, travelled / distance));
      node.style.setProperty("--p", p.toFixed(3));
    };
    const onScroll = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [ref, distance, reduced]);
}

/** Sets `data-visible="true"` on every `.reveal` inside `root` once it scrolls into view. */
export function useReveal<T extends HTMLElement>(): RefObject<T> {
  const root = useRef<T>(null);
  useEffect(() => {
    const node = root.current;
    if (!node) return;
    const targets = [...node.querySelectorAll<HTMLElement>(".reveal")];
    if (typeof IntersectionObserver === "undefined") {
      targets.forEach((target) => target.setAttribute("data-visible", "true"));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.setAttribute("data-visible", "true");
            observer.unobserve(entry.target);
          }
        }
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 },
    );
    targets.forEach((target) => observer.observe(target));
    return () => observer.disconnect();
  }, []);
  return root;
}
