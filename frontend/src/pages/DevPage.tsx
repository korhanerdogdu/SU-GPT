import { useMemo } from "react";
import { IconArrowDown, IconArrowRight, IconChevronDown, IconCornerDownRight, IconFileCode, IconLock, IconShieldX } from "@/components/icons";
import AppShell, { PageIntro } from "@/components/layout/AppShell";
import { useLocale } from "@/contexts/LocaleContext";
import audit from "@/data/pipelineAudit.json";
import { PHASES, ROADMAP, STAGES, type Phase, type StageInfo } from "@/data/pipelineStages";
import type { TranslationKey } from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * /dev — the request pipeline explained for developers, in the order a question travels it.
 *
 * Top: a clickable schema of the whole pipeline. Below: one section per stage, each listing the
 * CS455 techniques that live there with their audit score and the concrete gaps to the
 * literature implementation. The audit data is generated (docs/llm_techniques_audit.md is the
 * agent-facing twin of this page).
 */

type Status = "implemented" | "partial" | "missing" | "n/a";

interface Technique {
  stage: number;
  technique: string;
  notesRef: string;
  notes: string;
  status: Status;
  evidence: string[];
  score: number | null;
  why: string;
  literature: string;
  gaps: string[];
  effort: string | null;
}

const TECHNIQUES = audit as Technique[];

const STATUS_KEY: Record<Status, TranslationKey> = {
  implemented: "dev.statusImplemented",
  partial: "dev.statusPartial",
  missing: "dev.statusMissing",
  "n/a": "dev.statusNa",
};

const STATUS_CLS: Record<Status, string> = {
  implemented: "border-success/40 bg-success/10 text-success",
  partial: "border-warning/40 bg-warning/10 text-warning",
  missing: "border-destructive/40 bg-destructive/10 text-destructive-emphasis",
  "n/a": "border-border bg-muted text-muted-foreground",
};

function scoreTone(score: number | null): string {
  if (score == null) return "bg-muted-foreground/40";
  if (score >= 80) return "bg-success";
  if (score >= 60) return "bg-primary-emphasis";
  if (score >= 40) return "bg-warning";
  return "bg-destructive";
}

function mean(items: Technique[]): number | null {
  const scored = items.filter((item) => item.score != null && item.status !== "n/a");
  if (scored.length === 0) return null;
  return Math.round(scored.reduce((sum, item) => sum + (item.score ?? 0), 0) / scored.length);
}

function ScoreBar({ score, className }: { score: number | null; className?: string }) {
  return (
    <span className={cn("flex items-center gap-2", className)}>
      <span className="h-1.5 w-16 overflow-hidden rounded-full bg-muted sm:w-24" aria-hidden="true">
        <span className={cn("block h-full rounded-full", scoreTone(score))} style={{ width: `${score ?? 0}%` }} />
      </span>
      <span className="w-7 text-right font-ledger text-xs font-semibold tabular-nums text-foreground">
        {score ?? "—"}
      </span>
    </span>
  );
}

/** One node of the schema. Scrolls to its stage section. */
function Node({ stage, score, last }: { stage: StageInfo; score: number | null; last: boolean }) {
  const { locale, t } = useLocale();
  return (
    <li className="relative flex">
      <a
        href={`#stage-${stage.id}`}
        className="group flex w-full flex-col rounded-xl border border-border bg-card p-2.5 transition-[transform,box-shadow,border-color] duration-base ease-standard hover:-translate-y-0.5 hover:border-primary/50 hover:shadow-md"
      >
        <span className="flex items-center justify-between gap-2">
          <span className="grid h-6 w-6 place-items-center rounded-md bg-primary-subtle font-ledger text-[0.7rem] font-semibold text-primary-emphasis">
            {stage.id}
          </span>
          <span className="flex items-center gap-1.5 font-ledger text-[0.7rem] tabular-nums text-muted-foreground">
            <span className={cn("h-2 w-2 rounded-full", scoreTone(score))} aria-hidden="true" />
            {score ?? "—"}
          </span>
        </span>
        <span className="mt-2 text-[0.8rem] font-semibold leading-snug text-foreground">{stage.title[locale]}</span>
        {(stage.id === 4 || stage.id === 5) && (
          <span className="mt-1.5 inline-flex items-center gap-1 text-[0.66rem] font-medium text-destructive-emphasis">
            <IconShieldX className="h-3.5 w-3.5" /> {t("dev.refuse")}
          </span>
        )}
        {stage.id === 9 && (
          <span className="mt-1.5 inline-flex items-center gap-1 text-[0.66rem] font-medium text-success">
            <IconCornerDownRight className="h-3.5 w-3.5" /> {t("dev.earlyExit")}
          </span>
        )}
        {stage.id === 15 && (
          <span className="mt-1.5 inline-flex items-center gap-1 text-[0.66rem] font-medium text-warning">
            <IconCornerDownRight className="h-3.5 w-3.5" /> {t("dev.abstain")}
          </span>
        )}
      </a>
      {!last && (
        <IconArrowRight
          className="absolute -right-[0.85rem] top-1/2 z-10 hidden h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground sm:block"
        />
      )}
    </li>
  );
}

function Schema({ scores }: { scores: Map<number, number | null> }) {
  const { locale, t } = useLocale();
  const phases: Phase[] = ["offline", "online", "eval"];
  return (
    <section aria-labelledby="schema-title" className="surface p-4 sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="schema-title" className="text-title-lg">
          {t("dev.diagramTitle")}
        </h3>
        <p className="text-xs text-muted-foreground">{t("dev.diagramHint")}</p>
      </div>
      <div className="mt-4 space-y-2">
        {phases.map((phase, index) => {
          const stages = STAGES.filter((stage) => stage.phase === phase);
          return (
            <div key={phase}>
              <div
                className={cn(
                  "rounded-2xl border p-3",
                  phase === "online" ? "border-primary/30 bg-primary-subtle/60" : "border-dashed border-border-strong bg-muted/40",
                )}
              >
                <p className="eyebrow">{PHASES[phase].title[locale]}</p>
                <ol
                  className={cn(
                    "mt-2.5 grid gap-x-4 gap-y-2.5",
                    phase === "online"
                      ? "grid-cols-2 sm:grid-cols-4 xl:grid-cols-7"
                      : "grid-cols-2 sm:grid-cols-4 xl:grid-cols-7",
                  )}
                >
                  {stages.map((stage, position) => (
                    <Node key={stage.id} stage={stage} score={scores.get(stage.id) ?? null} last={position === stages.length - 1} />
                  ))}
                </ol>
              </div>
              {index < phases.length - 1 && (
                <IconArrowDown className="mx-auto my-1.5 h-4 w-4 text-muted-foreground" />
              )}
            </div>
          );
        })}
      </div>
      <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 text-[0.7rem] text-muted-foreground">
        {[
          ["bg-success", "80+"],
          ["bg-primary-emphasis", "60–79"],
          ["bg-warning", "40–59"],
          ["bg-destructive", "<40"],
        ].map(([cls, label]) => (
          <li key={label} className="flex items-center gap-1.5">
            <span className={cn("h-2 w-2 rounded-full", cls)} aria-hidden="true" /> {label}
          </li>
        ))}
        <li>{t("dev.legend")}</li>
      </ul>
    </section>
  );
}

function TechniqueRow({ item }: { item: Technique }) {
  const { t } = useLocale();
  return (
    <details className="group rounded-xl border border-border bg-background transition-shadow open:bg-card open:shadow-sm">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-2 px-3.5 py-3 [&::-webkit-details-marker]:hidden">
        <span className={cn("rounded-full border px-2 py-0.5 text-[0.66rem] font-semibold", STATUS_CLS[item.status])}>
          {t(STATUS_KEY[item.status])}
        </span>
        <span className="min-w-0 flex-1 basis-56 text-sm font-medium leading-snug text-foreground">{item.technique}</span>
        <ScoreBar score={item.score} />
        <IconChevronDown className="h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-base group-open:rotate-180" />
      </summary>
      <div className="space-y-3 border-t border-border px-3.5 py-3.5 text-[0.82rem] leading-relaxed">
        <div>
          <p className="eyebrow">{t("dev.notesTeach")} · {item.notesRef}</p>
          <p className="mt-1 text-muted-foreground">{item.notes}</p>
        </div>
        <div>
          <p className="eyebrow">{t("dev.assessment")}</p>
          <p className="mt-1 text-foreground">{item.why}</p>
        </div>
        {item.gaps.length > 0 && (
          <div>
            <p className="eyebrow">
              {t("dev.gaps")}
              {item.effort ? ` · ${t("dev.effort")} ${item.effort}` : ""}
            </p>
            <ol className="mt-1.5 ml-4 list-decimal space-y-1.5 text-foreground marker:font-ledger marker:text-muted-foreground">
              {item.gaps.map((gap) => (
                <li key={gap} className="pl-1">{gap}</li>
              ))}
            </ol>
          </div>
        )}
        {item.literature && (
          <p className="text-muted-foreground">
            <span className="font-medium text-foreground">{t("dev.literature")}:</span> {item.literature}
          </p>
        )}
        {item.evidence.length > 0 && (
          <ul className="flex flex-wrap gap-1.5">
            {item.evidence.map((ref) => (
              <li key={ref} className="rounded-md border border-border bg-muted px-1.5 py-0.5 font-ledger text-[0.68rem] text-muted-foreground [overflow-wrap:anywhere]">
                {ref}
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function StageSection({ stage, items, score }: { stage: StageInfo; items: Technique[]; score: number | null }) {
  const { locale, t } = useLocale();
  return (
    <li id={`stage-${stage.id}`} className="relative scroll-mt-4 pl-11 sm:pl-14">
      {/* The numbered stop on the line. */}
      <span className="absolute left-0 top-0 grid h-8 w-8 place-items-center rounded-full bg-shell font-ledger text-xs font-semibold text-white ring-4 ring-background sm:h-9 sm:w-9">
        {stage.id}
      </span>
      <div className="surface p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h3 className="text-title-lg text-foreground">
            {stage.title[locale]}
          </h3>
          <span className="flex items-center gap-2 text-xs text-muted-foreground">
            {t("dev.stageScore")} <ScoreBar score={score} />
          </span>
        </div>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-muted-foreground">{stage.plain[locale]}</p>
        <ul className="mt-3 flex flex-wrap gap-1.5">
          {stage.files.map((file) => (
            <li key={file} className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/60 px-1.5 py-0.5 font-ledger text-[0.68rem] text-muted-foreground [overflow-wrap:anywhere]">
              <IconFileCode className="h-3.5 w-3.5 shrink-0" /> {file}
            </li>
          ))}
        </ul>
        {items.length > 0 && (
          <div className="mt-4 space-y-2">
            <p className="eyebrow">{t("dev.techniques", { count: items.length })}</p>
            {items.map((item) => (
              <TechniqueRow key={item.technique} item={item} />
            ))}
          </div>
        )}
      </div>
    </li>
  );
}

export default function DevPage() {
  const { locale, t } = useLocale();

  const { byStage, scores, counts, overall, outOfScope } = useMemo(() => {
    const grouped = new Map<number, Technique[]>();
    for (const item of TECHNIQUES) {
      grouped.set(item.stage, [...(grouped.get(item.stage) ?? []), item]);
    }
    const stageScores = new Map<number, number | null>();
    for (const stage of STAGES) stageScores.set(stage.id, mean(grouped.get(stage.id) ?? []));
    const tally = { implemented: 0, partial: 0, missing: 0, "n/a": 0 } as Record<Status, number>;
    for (const item of TECHNIQUES) tally[item.status] += 1;
    return {
      byStage: grouped,
      scores: stageScores,
      counts: tally,
      overall: mean(TECHNIQUES),
      outOfScope: grouped.get(99) ?? [],
    };
  }, []);

  const stats: Array<[string, string | number, string]> = [
    [t("dev.statTechniques"), TECHNIQUES.length, "text-foreground"],
    [t("dev.statusImplemented"), counts.implemented, "text-success"],
    [t("dev.statusPartial"), counts.partial, "text-warning"],
    [t("dev.statusMissing"), counts.missing, "text-destructive-emphasis"],
    [t("dev.statMean"), `${overall ?? "—"}/100`, "text-primary-emphasis"],
  ];

  return (
    <AppShell title={t("dev.title")} subtitle={t("dev.subtitle")}>
      <div className="brand-wash min-h-full">
        <div className="mx-auto max-w-6xl px-4 pb-16 pt-7 sm:px-6 sm:pt-10">
          <PageIntro eyebrow={t("dev.eyebrow")} title={t("dev.heroTitle")} body={t("dev.heroBody")} />

          <dl className="mb-6 grid grid-cols-2 gap-2.5 sm:grid-cols-5">
            {stats.map(([label, value, cls]) => (
              <div key={label} className="surface px-5 py-4 last:col-span-2 sm:last:col-span-1">
                <dt className="eyebrow eyebrow-plain">{label}</dt>
                <dd className={cn("mt-2 font-display text-[2rem] font-extrabold leading-none tabular-nums tracking-[-0.03em]", cls)}>{value}</dd>
              </div>
            ))}
          </dl>

          <Schema scores={scores} />

          {(["offline", "online", "eval"] as Phase[]).map((phase) => (
            <section key={phase} className="mt-14">
              <p className="eyebrow">{t("dev.phase")}</p>
              <h3 className="mt-2 text-headline">{PHASES[phase].title[locale]}</h3>
              <p className="mt-1 max-w-3xl text-sm leading-relaxed text-muted-foreground">{PHASES[phase].body[locale]}</p>
              {/* The line the question travels along; each stage is a stop on it. */}
              <ol className="relative mt-5 space-y-4 before:absolute before:bottom-2 before:left-4 before:top-2 before:w-px before:bg-border sm:before:left-[1.1rem]">
                {STAGES.filter((stage) => stage.phase === phase).map((stage) => (
                  <StageSection key={stage.id} stage={stage} items={byStage.get(stage.id) ?? []} score={scores.get(stage.id) ?? null} />
                ))}
              </ol>
            </section>
          ))}

          <section className="mt-12" aria-labelledby="roadmap-title">
            <h3 id="roadmap-title" className="text-headline">{t("dev.roadmapTitle")}</h3>
            <p className="mt-1 max-w-3xl text-sm leading-relaxed text-muted-foreground">{t("dev.roadmapBody")}</p>
            <ol className="mt-5 grid gap-3 md:grid-cols-2">
              {ROADMAP.map((item, index) => (
                <li key={item.title.en} className="surface flex gap-3.5 p-4">
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent font-ledger text-sm font-semibold text-accent-foreground">
                    {index + 1}
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold leading-snug text-foreground">{item.title[locale]}</p>
                    <p className="mt-1 text-[0.82rem] leading-relaxed text-muted-foreground">{item.body[locale]}</p>
                    <p className="mt-2 flex flex-wrap items-center gap-2 font-ledger text-[0.7rem] text-muted-foreground">
                      <a href={`#stage-${item.stage}`} className="rounded-md border border-border px-1.5 py-0.5 hover:text-foreground">
                        {t("dev.stage")} {item.stage}
                      </a>
                      <span className="tabular-nums">{item.from ?? "—"} → {item.to}</span>
                      <span>{t("dev.effort")} {item.effort}</span>
                      {item.blocked && (
                        <span className="inline-flex items-center gap-1 text-warning">
                          <IconLock className="h-3.5 w-3.5" /> {t("dev.blocked")}
                        </span>
                      )}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </section>

          <section className="mt-12 grid gap-4 md:grid-cols-2">
            <div className="surface p-4 sm:p-5">
              <h3 className="font-display text-lg font-semibold">{t("dev.methodTitle")}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t("dev.methodBody")}</p>
            </div>
            <div className="surface p-4 sm:p-5">
              <h3 className="font-display text-lg font-semibold">{t("dev.outOfScopeTitle")}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t("dev.outOfScopeBody")}</p>
              <ul className="mt-3 space-y-1.5 text-[0.8rem] text-muted-foreground">
                {outOfScope.map((item) => (
                  <li key={item.technique} className="flex gap-2">
                    <span aria-hidden="true" className="mt-[0.45rem] h-1 w-1 shrink-0 rounded-full bg-muted-foreground" />
                    {item.technique.split(" (")[0]}
                  </li>
                ))}
              </ul>
            </div>
          </section>
        </div>
      </div>
    </AppShell>
  );
}
