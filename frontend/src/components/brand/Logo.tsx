import { useCallback, useId, useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";

/**
 * adviSU brand mark and lockup (docs/design_system.md § Logo).
 *
 * Geometry on a 64-unit grid, mirrored about the spine (x = 32):
 *   - two leaves of an open book — the curriculum, read in full;
 *   - the left leaf's lower corner runs out into a speech-bubble tail — advice, in conversation;
 *   - the mortarboard sits on the spine — the outcome students come for.
 *
 * Each part is its own group so the mark can move without redrawing:
 *   `idle`     — still (default; used in chrome and lists)
 *   `breathe`  — a slow cap float for hero moments
 *   `thinking` — pages turn and the tassel swings while the assistant works
 *   `scroll`   — the cap lifts with the `--p` (0…1) custom property set by the caller
 * `intro` opens the book once on mount, and `interactive` tosses the cap on press.
 * Every motion is CSS, so `prefers-reduced-motion` stops it in one place (index.css).
 */

export type MarkState = "idle" | "breathe" | "thinking" | "scroll";
export type MarkTone = "brand" | "inverse" | "mono";

interface LogoMarkProps {
  className?: string;
  title?: string;
  state?: MarkState;
  tone?: MarkTone;
  intro?: boolean;
  /** Toss the cap when the mark (or its nearest pressable ancestor) is clicked. */
  interactive?: boolean;
  style?: CSSProperties;
}

// Leaves: page-top arcs meet the spine 4 units lower than the outer edge, like a book lying open.
const LEAF_L = "M30 27.5C24.6 24.2 16.4 22.7 8.5 23.6V58.2L17.6 48.4C22.3 48.4 26.6 49.7 30 52.4Z";
const LEAF_R = "M34 27.5C39.4 24.2 47.6 22.7 55.5 23.6V47.9C47.6 47 39.4 48.6 34 52.4Z";
const CAP_TOP = "M32 5.5 52 13.2 32 20.9 12 13.2Z";
const CAP_BAND = "M21.5 17.2V21.6C24.4 24.1 28 25.3 32 25.3S39.6 24.1 42.5 21.6V17.2L32 21.3Z";

export function LogoMark({
  className,
  title = "adviSU",
  state = "idle",
  tone = "brand",
  intro = false,
  interactive = false,
  style,
}: LogoMarkProps) {
  const id = useId().replace(/:/g, "");
  const [toss, setToss] = useState(0);
  const onPress = useCallback(() => setToss((n) => n + 1), []);
  const decorative = title === "";

  return (
    <svg
      viewBox="0 0 64 64"
      role={decorative ? undefined : "img"}
      aria-hidden={decorative ? true : undefined}
      aria-label={decorative ? undefined : title}
      data-state={state}
      data-tone={tone}
      data-intro={intro || undefined}
      data-toss={toss > 0 || undefined}
      onPointerDown={interactive ? onPress : undefined}
      className={cn("advisu-mark h-8 w-8 shrink-0 overflow-visible", className)}
      style={style}
    >
      <defs>
        <linearGradient id={`${id}-l`} x1="8" y1="24" x2="30" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="var(--mark-a)" />
          <stop offset="1" stopColor="var(--mark-a2)" />
        </linearGradient>
      </defs>
      <g className="m-spread-l">
        <path className="m-part m-leaf-l" d={LEAF_L} fill={`url(#${id}-l)`} />
      </g>
      <g className="m-spread-r">
        <path className="m-part m-leaf-r" d={LEAF_R} fill="var(--mark-b)" />
      </g>
      <g className="m-cap-lift">
        <g className="m-part m-cap" key={toss}>
          <path d={CAP_TOP} fill="var(--mark-cap)" />
          <path d={CAP_BAND} fill="var(--mark-cap)" opacity="0.82" />
          <g className="m-part m-tassel">
            <path d="M52 13.2V21.5" stroke="var(--mark-cap)" strokeWidth="2.2" strokeLinecap="round" fill="none" />
            <circle cx="52" cy="22.6" r="1.9" fill="var(--mark-cap)" />
          </g>
        </g>
      </g>
    </svg>
  );
}

export function Wordmark({ className, tone = "brand" }: { className?: string; tone?: MarkTone }) {
  return (
    <span
      className={cn(
        "font-display text-xl font-extrabold leading-none tracking-[-0.04em]",
        tone === "inverse" ? "text-white" : "text-foreground",
        className,
      )}
    >
      advi
      <span className={tone === "inverse" ? "text-blue-300" : "text-primary-emphasis"}>SU</span>
    </span>
  );
}

interface LogoProps {
  className?: string;
  markClassName?: string;
  wordClassName?: string;
  tone?: MarkTone;
  state?: MarkState;
  interactive?: boolean;
  /** Adds the "Sabancı · Academic Advisor" descriptor under the wordmark. */
  descriptor?: boolean;
}

export default function Logo({
  className,
  markClassName,
  wordClassName,
  tone = "brand",
  state = "idle",
  interactive = false,
  descriptor = false,
}: LogoProps) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark className={markClassName} tone={tone} state={state} interactive={interactive} title="" />
      <span className="flex flex-col">
        <Wordmark className={wordClassName} tone={tone} />
        {descriptor && (
          <span
            className={cn(
              "mt-1.5 font-ledger text-[0.58rem] uppercase leading-none tracking-[0.2em]",
              tone === "inverse" ? "text-inverse-muted" : "text-muted-foreground",
            )}
          >
            Sabancı · Academic Advisor
          </span>
        )}
      </span>
    </span>
  );
}
