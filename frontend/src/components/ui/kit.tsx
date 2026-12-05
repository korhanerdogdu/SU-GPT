import type { ReactNode } from "react";
import type { IconComponent } from "@/components/icons";
import { cn } from "@/lib/utils";

/**
 * Small, shared building blocks so every page states numbers, sections and empty states the same
 * way (docs/design_system.md § Components).
 */

/** A card section header: icon chip · title · optional trailing actions. */
export function SectionHeader({
  icon: Icon,
  title,
  titleId,
  hint,
  actions,
  className,
}: {
  icon?: IconComponent;
  title: string;
  /** id for `aria-labelledby` on the section this header names. */
  titleId?: string;
  hint?: string;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-center justify-between gap-x-4 gap-y-3", className)}>
      <div className="flex min-w-0 items-center gap-3">
        {Icon && (
          <span className="icon-chip h-10 w-10">
            <Icon className="h-5 w-5" />
          </span>
        )}
        <div className="min-w-0">
          <h3 id={titleId} className="text-title text-foreground">{title}</h3>
          {hint && <p className="mt-0.5 text-caption text-muted-foreground">{hint}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** A labelled number. `size="hero"` is the one emphasised figure on a page. */
export function Metric({
  label,
  value,
  unit,
  hint,
  tone = "default",
  size = "md",
  className,
}: {
  label: string;
  value: ReactNode;
  unit?: string;
  hint?: ReactNode;
  tone?: "default" | "primary" | "secondary" | "accent" | "danger";
  size?: "md" | "hero";
  className?: string;
}) {
  const toneCls = {
    default: "text-foreground",
    primary: "text-primary-emphasis",
    secondary: "text-secondary-emphasis",
    accent: "text-accent-emphasis",
    danger: "text-destructive-emphasis",
  }[tone];
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="text-caption font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-1.5 flex items-baseline gap-1.5">
        <span
          className={cn(
            "font-display font-extrabold tabular leading-none tracking-[-0.03em]",
            size === "hero" ? "text-[3.25rem] md:text-numeral-xl" : "text-[1.75rem]",
            toneCls,
          )}
        >
          {value}
        </span>
        {unit && <span className="text-body-sm font-medium text-muted-foreground">{unit}</span>}
      </dd>
      {hint && <dd className="mt-1.5 text-caption text-muted-foreground">{hint}</dd>}
    </div>
  );
}

/**
 * Empty states share one composition: the glyph on two offset tiles over a dot grid, a title that
 * says what is missing, one sentence on what to do, and at most one action.
 */
export function EmptyState({
  icon: Icon,
  title,
  body,
  action,
  className,
  compact = false,
}: {
  icon: IconComponent;
  title: string;
  body?: string;
  action?: ReactNode;
  className?: string;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "relative flex flex-col items-center overflow-hidden rounded-2xl border border-dashed border-border-strong/70 text-center",
        compact ? "gap-3 px-5 py-7" : "gap-4 px-6 py-12",
        className,
      )}
    >
      <div aria-hidden="true" className="dot-grid pointer-events-none absolute inset-0 opacity-60 [mask-image:radial-gradient(ellipse_60%_70%_at_50%_30%,#000_20%,transparent_75%)]" />
      <div aria-hidden="true" className="relative">
        <span className="absolute -right-2 -top-2 h-12 w-12 rotate-12 rounded-xl bg-accent/30 dark:bg-accent/25" />
        <span className="relative grid h-12 w-12 place-items-center rounded-xl bg-card text-primary-emphasis shadow-md ring-1 ring-border">
          <Icon className="h-6 w-6" />
        </span>
      </div>
      <div className="relative max-w-sm">
        <p className="text-title text-foreground">{title}</p>
        {body && <p className="mt-1.5 text-body-sm text-muted-foreground">{body}</p>}
      </div>
      {action && <div className="relative">{action}</div>}
    </div>
  );
}

/** Circular progress for the one headline ratio on a page (degree audit). */
export function ProgressRing({
  value,
  max,
  size = 168,
  stroke = 14,
  label,
  children,
}: {
  value: number;
  max: number;
  size?: number;
  stroke?: number;
  label: string;
  children?: ReactNode;
}) {
  const ratio = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const id = `ring-${size}-${stroke}`;
  return (
    <div
      className="relative grid shrink-0 place-items-center"
      style={{ width: size, height: size }}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" aria-hidden="true">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="hsl(var(--blue-500))" />
            <stop offset="1" stopColor="hsl(var(--secondary))" />
          </linearGradient>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="hsl(var(--surface-sunken))" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={`url(#${id})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - ratio)}
          className="transition-[stroke-dashoffset] duration-deliberate ease-decelerate"
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">{children}</div>
    </div>
  );
}

/** Thin labelled bar used for category breakdowns. */
export function Bar({ value, max, tone = "brand" }: { value: number; max: number; tone?: "brand" | "done" }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
      <div
        className={cn("h-full rounded-full transition-[width] duration-slow ease-decelerate", tone === "done" ? "bg-secondary" : "brand-gradient")}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

/** Small status pill. */
export function Pill({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "neutral" | "primary" | "secondary" | "accent" | "success" | "warning" | "danger";
  className?: string;
}) {
  const toneCls = {
    neutral: "bg-muted text-muted-foreground",
    primary: "bg-primary-subtle text-primary-emphasis",
    secondary: "bg-secondary-subtle text-secondary-emphasis",
    accent: "bg-accent-subtle text-accent-emphasis",
    success: "bg-success/10 text-success",
    warning: "bg-warning/10 text-warning",
    danger: "bg-destructive/10 text-destructive-emphasis",
  }[tone];
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[0.72rem] font-semibold", toneCls, className)}>
      {children}
    </span>
  );
}
