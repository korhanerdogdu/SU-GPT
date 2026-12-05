import { useLocale } from "@/contexts/LocaleContext";
import type { UsageStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * Daily allowance as a remaining count on a small ring, so the student sees how many model-backed
 * questions are left before running out — not a surprise afterwards. Admins are exempt and see
 * nothing: a meter that never moves is noise.
 */
export default function UsageMeter({ usage }: { usage: UsageStatus | null }) {
  const { t } = useLocale();
  if (!usage || usage.exempt) return null;

  const { limit, remaining } = usage;
  const ratio = limit > 0 ? Math.max(0, Math.min(1, remaining / limit)) : 0;
  const level: "ok" | "warn" | "critical" = remaining <= 0 ? "critical" : ratio <= 0.25 ? "warn" : "ok";
  const stroke = { ok: "hsl(var(--secondary))", warn: "hsl(var(--accent))", critical: "hsl(var(--danger))" }[level];
  const r = 7;
  const c = 2 * Math.PI * r;
  const label = remaining <= 0 ? t("usage.none") : t("usage.remaining", { remaining, limit });

  return (
    <div
      role="meter"
      aria-label={t("usage.label")}
      aria-valuemin={0}
      aria-valuemax={limit}
      aria-valuenow={remaining}
      aria-valuetext={label}
      title={`${label} · ${t("usage.tooltip", { limit })}`}
      className={cn(
        "flex h-9 shrink-0 items-center gap-1.5 rounded-xl border bg-card px-2 shadow-xs sm:gap-2 sm:px-2.5",
        level === "critical" ? "border-destructive/40" : level === "warn" ? "border-accent/50" : "border-border",
      )}
    >
      <svg viewBox="0 0 20 20" className="h-5 w-5 -rotate-90" aria-hidden="true">
        <circle cx="10" cy="10" r={r} fill="none" stroke="hsl(var(--surface-sunken))" strokeWidth="3" />
        <circle
          cx="10"
          cy="10"
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - ratio)}
          className="transition-[stroke-dashoffset] duration-slow ease-decelerate"
        />
      </svg>
      <span className="flex items-baseline gap-1 font-ledger text-xs tabular">
        <strong className={cn("font-semibold", level === "critical" ? "text-destructive-emphasis" : "text-foreground")}>{remaining}</strong>
        <span className="hidden text-muted-foreground sm:inline">/{limit}</span>
      </span>
      <span className="hidden text-caption text-muted-foreground lg:inline">{t("usage.short")}</span>
    </div>
  );
}
