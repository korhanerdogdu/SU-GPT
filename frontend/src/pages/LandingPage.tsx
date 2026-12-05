import { useRef } from "react";
import { Link } from "react-router-dom";
import Logo, { LogoMark } from "@/components/brand/Logo";
import Illustration from "@/components/brand/Illustration";
import AskDemo from "@/components/marketing/AskDemo";
import LanguageToggle from "@/components/LanguageToggle";
import ThemeToggle from "@/components/ThemeToggle";
import {
  IconAbstain,
  IconArrowRight,
  IconAudit,
  IconBook,
  IconCalendar,
  IconChat,
  IconCheck,
  IconInfo,
  IconListCheck,
  IconLock,
  IconMail,
  IconCap,
  type IconComponent,
} from "@/components/icons";
import { ProgressRing } from "@/components/ui/kit";
import { buttonVariants } from "@/components/ui/button";
import { useLocale } from "@/contexts/LocaleContext";
import { useReveal, useScrollProgress } from "@/hooks/motion";
import type { TranslationKey } from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * Public landing page — attention → interest → desire → action.
 *
 * Hero: the promise, one primary action, and the mark on its navy stage (it opens on arrival and
 * the cap lifts as you scroll). Then true numbers, the product answering, the three jobs, three
 * steps, why it can be relied on (with an honest "it can make mistakes"), and one final call.
 * Copy speaks to students: no pipeline, model or benchmark talk here (that lives on /dev). Every
 * claim is still something the product contract (CLAUDE.md §1) enforces; nothing is invented.
 */

const STEPS: Array<{ icon: IconComponent; title: TranslationKey; body: TranslationKey }> = [
  { icon: IconMail, title: "landing.s1Title", body: "landing.s1Body" },
  { icon: IconCap, title: "landing.s2Title", body: "landing.s2Body" },
  { icon: IconChat, title: "landing.s3Title", body: "landing.s3Body" },
];

const TRUST: Array<{ icon: IconComponent; title: TranslationKey; body: TranslationKey }> = [
  { icon: IconBook, title: "landing.t1Title", body: "landing.t1Body" },
  { icon: IconAbstain, title: "landing.t2Title", body: "landing.t2Body" },
  { icon: IconLock, title: "landing.t3Title", body: "landing.t3Body" },
];

/** Three equal cells under the hero action: same shape, same weight, no orphan on any width. */
const HERO_TRUST: Array<{ icon: IconComponent; label: TranslationKey }> = [
  { icon: IconBook, label: "landing.trustRow1" },
  { icon: IconListCheck, label: "landing.trustRow2" },
  { icon: IconLock, label: "landing.trustRow3" },
];

const PROOF: Array<[TranslationKey, TranslationKey]> = [
  ["landing.proof1Value", "landing.proof1Label"],
  ["landing.proof2Value", "landing.proof2Label"],
  ["landing.proof3Value", "landing.proof3Label"],
  ["landing.proof4Value", "landing.proof4Label"],
];

/** Amber hand-drawn underline under the promise; draws itself once. */
function Swash() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 300 18"
      preserveAspectRatio="none"
      className="absolute -bottom-[0.22em] left-0 h-[0.28em] w-full overflow-visible text-accent"
    >
      <path
        d="M3 13C60 5 140 2.5 297 7"
        fill="none"
        stroke="currentColor"
        strokeWidth="6"
        strokeLinecap="round"
        pathLength={1}
        className="[stroke-dasharray:1] [stroke-dashoffset:1] motion-safe:animate-[draw_900ms_cubic-bezier(0.2,0,0,1)_500ms_forwards] motion-reduce:[stroke-dashoffset:0]"
      />
    </svg>
  );
}

/** The navy stage: rings, the mark, the three jobs orbiting it, and the composer asking. */
function MarkStage() {
  const { t } = useLocale();
  const stage = useRef<HTMLDivElement>(null);
  useScrollProgress(stage, 520);
  const chips: Array<{ icon: IconComponent; label: TranslationKey; cls: string; rate: number }> = [
    { icon: IconAudit, label: "landing.f1Title", cls: "left-[5%] top-[5%]", rate: -26 },
    { icon: IconListCheck, label: "landing.f2Title", cls: "right-[6%] top-[30%]", rate: -46 },
    { icon: IconCalendar, label: "landing.f3Title", cls: "left-[5%] top-[43%]", rate: -14 },
  ];
  return (
    <div
      ref={stage}
      className="night-panel relative isolate flex min-h-[30rem] min-w-0 flex-col overflow-hidden rounded-4xl p-5 shadow-lg sm:min-h-[34rem] sm:p-7"
    >
      {/* Concentric rings turn a few degrees with scroll. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute left-1/2 top-[36%] -z-0 aspect-square w-[118%] -translate-x-1/2 -translate-y-1/2 sm:w-[92%]"
        style={{ transform: "translate(-50%, -50%) rotate(calc(var(--p, 0) * 40deg))" }}
      >
        <span className="absolute inset-0 rounded-full border border-white/[0.06]" />
        <span className="absolute inset-[14%] rounded-full border border-dashed border-white/[0.09]" />
        <span className="absolute inset-[29%] rounded-full border border-white/[0.08]" />
        <span className="absolute inset-[29%] rounded-full [background:radial-gradient(circle,hsl(var(--blue-500)/0.38)_0%,transparent_70%)]" />
        <span className="absolute left-1/2 top-0 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent shadow-[0_0_16px_hsl(var(--accent))]" />
        <span className="absolute bottom-[14%] right-[14%] h-1.5 w-1.5 rounded-full bg-secondary" />
      </div>

      <div className="relative flex flex-1 items-center justify-center pb-24 pt-6">
        <span className="mark-press block">
          <LogoMark
            tone="inverse"
            state="scroll"
            intro
            interactive
            title="adviSU"
            className="h-40 w-40 drop-shadow-[0_24px_40px_rgba(0,0,0,0.35)] sm:h-44 sm:w-44"
          />
        </span>
      </div>

      {chips.map(({ icon: Icon, label, cls, rate }, index) => (
        <span
          key={label}
          aria-hidden="true"
          className={cn(
            "absolute hidden items-center gap-2 rounded-full border border-white/10 bg-white/[0.07] py-1.5 pl-1.5 pr-3.5 text-[0.8125rem] font-medium text-white shadow-lg backdrop-blur-md animate-rise-in sm:inline-flex",
            cls,
          )}
          style={{ transform: `translateY(calc(var(--p, 0) * ${rate}px))`, animationDelay: `${600 + index * 120}ms` }}
        >
          <span className={cn("grid h-6 w-6 place-items-center rounded-full", index === 1 ? "bg-secondary text-night" : "bg-accent text-night")}>
            <Icon className="h-3.5 w-3.5" strokeWidth={2} />
          </span>
          {t(label)}
        </span>
      ))}

      <div className="relative mt-auto">
        <AskDemo inverse />
      </div>
    </div>
  );
}

/** A static answer in the product's own shape: question, verified total, breakdown, source. */
function AnswerPreview() {
  const { t } = useLocale();
  const rows: Array<[TranslationKey, number, number]> = [
    ["landing.mockRow1", 29, 29],
    ["landing.mockRow2", 21, 31],
    ["landing.mockRow3", 6, 9],
  ];
  return (
    <div className="surface relative w-full overflow-hidden p-0 shadow-lg">
      <div className="flex items-center gap-2 border-b border-border bg-muted/50 px-4 py-2.5">
        <span className="h-2.5 w-2.5 rounded-full bg-border-strong" />
        <span className="h-2.5 w-2.5 rounded-full bg-border-strong" />
        <span className="h-2.5 w-2.5 rounded-full bg-border-strong" />
        <span className="ml-2 font-ledger text-[0.68rem] text-muted-foreground">advisu · {t("nav.chat").toLowerCase()}</span>
      </div>
      <div className="space-y-4 p-4 sm:p-6">
        <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-sm text-primary-foreground shadow-sm">
          {t("landing.mockQuestion")}
        </p>
        <div className="flex gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-card shadow-xs ring-1 ring-border">
            <LogoMark className="h-6 w-6" title="" />
          </span>
          <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-border bg-card p-4">
            <div className="flex items-center gap-4">
              <ProgressRing value={98} max={125} size={76} stroke={8} label={t("landing.mockAnswer")}>
                <span className="font-display text-lg font-extrabold tabular leading-none">78%</span>
              </ProgressRing>
              <p className="text-sm font-medium leading-relaxed text-foreground">{t("landing.mockAnswer")}</p>
            </div>
            <ul className="mt-4 space-y-3">
              {rows.map(([label, done, total]) => (
                <li key={label}>
                  <div className="flex items-baseline justify-between gap-3 text-xs">
                    <span className="text-muted-foreground">{t(label)}</span>
                    <span className="font-ledger tabular text-foreground">
                      {done}/{total}
                    </span>
                  </div>
                  <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted">
                    <div
                      className={cn("h-full rounded-full", done === total ? "bg-secondary" : "brand-gradient")}
                      style={{ width: `${(done / total) * 100}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
            <p className="mt-4 inline-flex items-center gap-1.5 rounded-full bg-secondary-subtle px-2.5 py-1 font-ledger text-[0.66rem] text-secondary-emphasis">
              <IconCheck className="h-3 w-3" strokeWidth={2.25} />
              {t("landing.mockSource")}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function SectionHead({
  eyebrow,
  title,
  body,
  center = false,
  inverse = false,
}: {
  eyebrow: TranslationKey;
  title: TranslationKey;
  body?: TranslationKey;
  center?: boolean;
  inverse?: boolean;
}) {
  const { t } = useLocale();
  return (
    <div className={cn("reveal max-w-2xl", center && "mx-auto text-center")}>
      <p className={cn("eyebrow", inverse && "text-inverse-muted")}>{t(eyebrow)}</p>
      <h2 className={cn("mt-3 text-[2rem] font-extrabold leading-[1.06] tracking-[-0.035em] sm:text-display-md", inverse && "text-white")}>
        {t(title)}
      </h2>
      {body && (
        <p className={cn("mt-4 text-body-lg", inverse ? "text-inverse-muted" : "text-muted-foreground")}>{t(body)}</p>
      )}
    </div>
  );
}

/** Bento visuals — schematic, not data: no numbers that could be mistaken for a claim. */
function PlanVisual() {
  return (
    <div aria-hidden="true" className="mt-6 grid grid-cols-3 gap-2">
      {[0, 1, 2].map((col) => (
        <div key={col} className={cn("space-y-1.5 rounded-xl p-2", col === 1 ? "bg-primary-subtle ring-1 ring-primary/25" : "bg-muted/60")}>
          <span className={cn("block h-1.5 w-8 rounded-full", col === 1 ? "bg-primary" : "bg-border-strong")} />
          {[0, 1, 2, 3].map((row) => (
            <span
              key={row}
              className={cn(
                "flex h-5 items-center gap-1 rounded-md px-1.5",
                col === 0 ? "bg-secondary/15" : col === 1 && row < 3 ? "bg-card shadow-xs" : "bg-card/60",
              )}
            >
              {col === 0 && <IconCheck className="h-3 w-3 text-secondary-emphasis" strokeWidth={2.5} />}
              <span className={cn("h-1 flex-1 rounded-full", col === 1 && row < 3 ? "bg-primary/40" : "bg-border-strong/70")} />
            </span>
          ))}
        </div>
      ))}
    </div>
  );
}

function WeekVisual() {
  const blocks = [
    [0, 1, 2, 0],
    [1, 3, 1, 1],
    [2, 0, 3, 2],
    [3, 2, 2, 3],
    [4, 2, 1, 4],
  ];
  return (
    <div aria-hidden="true" className="relative mt-6 grid h-32 grid-cols-5 gap-1.5 rounded-xl bg-muted/60 p-2">
      {blocks.map(([col, top, height, colour]) => (
        <div key={col} className="relative">
          <span
            className="absolute inset-x-0 rounded-md"
            style={{ top: `${top * 20 + 2}%`, height: `${height * 20 + 10}%`, background: `hsl(var(--cat-${colour}))` }}
          />
        </div>
      ))}
      <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-full bg-secondary px-2 py-1 text-[0.66rem] font-semibold text-secondary-foreground shadow-md">
        <IconCheck className="h-3 w-3" strokeWidth={2.5} /> 0
      </span>
    </div>
  );
}

function AuditVisual() {
  const { t } = useLocale();
  const rows: Array<[TranslationKey, number]> = [
    ["landing.mockRow1", 100],
    ["landing.mockRow2", 68],
    ["landing.mockRow3", 67],
  ];
  return (
    <div
      aria-hidden="true"
      className="relative mt-8 flex flex-1 flex-col justify-center overflow-hidden rounded-3xl bg-muted/60 p-5 ring-1 ring-border sm:p-7"
    >
      <div className="dot-grid pointer-events-none absolute inset-0 opacity-60 [mask-image:radial-gradient(ellipse_60%_70%_at_20%_50%,#000,transparent)]" />
      <div className="relative flex flex-col gap-7 sm:flex-row sm:items-center">
        <ProgressRing value={78} max={100} size={168} stroke={14} label="">
          <span>
            <span className="block font-display text-[2.6rem] font-extrabold leading-none tracking-[-0.04em] tabular">78</span>
            <span className="font-ledger text-[0.7rem] text-muted-foreground">/ 100 %</span>
          </span>
        </ProgressRing>
        <ul className="flex-1 space-y-4">
          {rows.map(([label, pct]) => (
            <li key={label}>
              <div className="flex justify-between text-body-sm">
                <span className="text-foreground">{t(label)}</span>
                <span className="font-ledger tabular text-muted-foreground">{pct}%</span>
              </div>
              <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-card ring-1 ring-border">
                <div className={cn("h-full rounded-full", pct === 100 ? "bg-secondary" : "brand-gradient")} style={{ width: `${pct}%` }} />
              </div>
            </li>
          ))}
        </ul>
      </div>
      <div className="relative mt-7 flex flex-wrap items-center gap-2 border-t border-border pt-5">
        <span className="mr-1 text-caption text-muted-foreground">{t("profile.missing")}</span>
        {["CS 300", "CS 395", "ENS 491"].map((code) => (
          <span key={code} className="rounded-lg bg-card px-2.5 py-1 font-ledger text-[0.75rem] text-foreground ring-1 ring-border">
            {code}
          </span>
        ))}
        <span className="ml-auto font-ledger text-[0.66rem] text-muted-foreground">{t("landing.mockSource")}</span>
      </div>
    </div>
  );
}

export default function LandingPage() {
  const { t } = useLocale();
  const root = useReveal<HTMLDivElement>();

  return (
    <div ref={root} className="min-h-dvh overflow-x-clip bg-background text-foreground">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        {t("shell.skip")}
      </a>
      <header className="sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-page items-center justify-between gap-3 px-4 sm:px-6 lg:h-[4.5rem]">
          <Link to="/welcome" aria-label="adviSU" className="mark-press rounded-xl">
            <Logo markClassName="h-9 w-9" wordClassName="text-[1.45rem]" interactive />
          </Link>
          <nav aria-label={t("landing.navLabel")} className="hidden items-center gap-1 md:flex">
            {(
              [
                ["#features", "landing.navFeatures"],
                ["#how", "landing.navHow"],
                ["#trust", "landing.navTrust"],
              ] as const
            ).map(([href, label]) => (
              <a
                key={href}
                href={href}
                className="rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                {t(label)}
              </a>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            <span className="util-capsule">
              <LanguageToggle />
              <ThemeToggle />
            </span>
            <Link to="/login" className={cn(buttonVariants({ variant: "outline", size: "sm" }), "px-4")}>
              {t("landing.signIn")}
            </Link>
          </div>
        </div>
      </header>

      <main id="main">
        {/* ── Hero: promise · action · the mark on its stage */}
        <section className="relative overflow-hidden">
          <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />
          <div aria-hidden="true" className="dot-grid pointer-events-none absolute inset-0 opacity-50 [mask-image:linear-gradient(180deg,#000,transparent_70%)]" />
          <div className="relative mx-auto grid max-w-page grid-cols-1 items-center gap-12 px-4 pb-16 pt-10 sm:px-6 sm:pt-14 lg:grid-cols-[1.12fr_0.88fr] lg:gap-12 lg:pb-24 lg:pt-20">
            <div className="min-w-0 animate-rise-in">
              <p className="eyebrow">{t("landing.heroEyebrow")}</p>
              <h1 className="mt-5 text-[2.25rem] font-extrabold leading-[1.02] tracking-[-0.045em] sm:text-display-lg lg:text-[2.9rem] xl:text-[3.5rem]">
                <span className="sm:whitespace-nowrap">{t("landing.heroTitleA")}</span>
                <br />
                <span className="relative inline-block text-primary-emphasis sm:whitespace-nowrap">
                  {t("landing.heroTitleB")}
                  <Swash />
                </span>
              </h1>
              <p className="mt-7 max-w-xl text-body-lg text-muted-foreground">{t("landing.heroBody")}</p>
              <div className="mt-9 flex flex-wrap items-center gap-3">
                <Link to="/login" className={cn(buttonVariants({ size: "xl" }), "group px-7 shadow-primary")}>
                  {t("landing.ctaPrimary")}
                  <IconArrowRight className="transition-transform duration-base ease-spring group-hover:translate-x-1" />
                </Link>
                <a href="#features" className={cn(buttonVariants({ variant: "ghost", size: "xl" }), "px-5 text-foreground")}>
                  {t("landing.ctaSecondary")}
                </a>
              </div>
              <ul className="mt-10 grid max-w-xl grid-cols-3 divide-x divide-border overflow-hidden rounded-2xl border border-border bg-card/80 shadow-xs backdrop-blur">
                {HERO_TRUST.map(({ icon: Icon, label }) => (
                  <li key={label} className="flex flex-col items-center gap-2.5 px-2 py-4 text-center sm:px-4 sm:py-5">
                    <span className="icon-chip h-10 w-10">
                      <Icon className="h-5 w-5" />
                    </span>
                    <span className="text-caption font-semibold leading-snug text-foreground sm:text-body-sm sm:font-medium">{t(label)}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div className="animate-rise-in [animation-delay:120ms]">
              <MarkStage />
            </div>
          </div>

          {/* Proof strip: checkable numbers only. */}
          <div className="relative border-y border-border bg-card/70 backdrop-blur">
            <dl className="mx-auto grid max-w-page grid-cols-2 px-4 sm:px-6 md:grid-cols-4">
              {PROOF.map(([value, label], index) => (
                <div
                  key={label}
                  className={cn("reveal py-6 md:py-7", index % 2 === 1 && "pl-4 md:pl-0", index > 0 && "md:border-l md:border-border md:pl-8")}
                  style={{ ["--reveal-delay" as string]: `${index * 70}ms` }}
                >
                  <dd className="font-display text-[2.25rem] font-extrabold leading-none tracking-[-0.035em] text-foreground tabular sm:text-[2.75rem]">
                    {t(value)}
                  </dd>
                  <dt className="mt-2 text-body-sm text-muted-foreground">{t(label)}</dt>
                </div>
              ))}
            </dl>
          </div>
        </section>

        {/* ── Product: one question, one verified answer */}
        <section className="mx-auto grid max-w-page items-center gap-12 px-4 py-20 sm:px-6 lg:grid-cols-2 lg:gap-16 lg:py-28">
          <div>
            <SectionHead eyebrow="landing.productEyebrow" title="landing.productTitle" body="landing.productBody" />
            <ol className="mt-9 space-y-5">
              {(
                [
                  ["landing.p1Title", "landing.p1Body"],
                  ["landing.p2Title", "landing.p2Body"],
                  ["landing.p3Title", "landing.p3Body"],
                ] as const
              ).map(([title, body], index) => (
                <li key={title} className="reveal flex gap-4" style={{ ["--reveal-delay" as string]: `${index * 90}ms` }}>
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-border-strong bg-card font-ledger text-sm font-semibold text-primary-emphasis">
                    {index + 1}
                  </span>
                  <div>
                    <h3 className="text-title">{t(title)}</h3>
                    <p className="mt-1 text-body-sm text-muted-foreground">{t(body)}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
          <div className="reveal relative">
            <div aria-hidden="true" className="absolute -inset-6 -z-0 rounded-[3rem] bg-primary/[0.05] [mask-image:radial-gradient(closest-side,#000,transparent)]" />
            <div className="relative">
              <AnswerPreview />
            </div>
          </div>
        </section>

        {/* ── Features: bento, the audit leads */}
        <section id="features" className="scroll-mt-20 border-y border-border bg-card/50">
          <div className="mx-auto max-w-page px-4 py-20 sm:px-6 lg:py-28">
            <SectionHead eyebrow="landing.featuresEyebrow" title="landing.featuresTitle" />
            <div className="mt-12 grid gap-4 lg:grid-cols-5 lg:grid-rows-2">
              <article className="reveal surface flex flex-col p-6 transition-shadow duration-base hover:shadow-md sm:p-8 lg:col-span-3 lg:row-span-2">
                <span className="icon-chip h-11 w-11">
                  <IconAudit className="h-[22px] w-[22px]" />
                </span>
                <h3 className="mt-5 text-headline">{t("landing.f1Title")}</h3>
                <p className="mt-2 max-w-md text-body text-muted-foreground">{t("landing.f1Body")}</p>
                <AuditVisual />
              </article>
              <article className="reveal surface p-6 transition-shadow duration-base hover:shadow-md lg:col-span-2" style={{ ["--reveal-delay" as string]: "90ms" }}>
                <span className="icon-chip h-10 w-10">
                  <IconListCheck className="h-5 w-5" />
                </span>
                <h3 className="mt-4 text-title-lg">{t("landing.f2Title")}</h3>
                <p className="mt-1.5 text-body-sm text-muted-foreground">{t("landing.f2Body")}</p>
                <PlanVisual />
              </article>
              <article className="reveal surface p-6 transition-shadow duration-base hover:shadow-md lg:col-span-2" style={{ ["--reveal-delay" as string]: "180ms" }}>
                <span className="icon-chip h-10 w-10">
                  <IconCalendar className="h-5 w-5" />
                </span>
                <h3 className="mt-4 text-title-lg">{t("landing.f3Title")}</h3>
                <p className="mt-1.5 text-body-sm text-muted-foreground">{t("landing.f3Body")}</p>
                <WeekVisual />
              </article>
            </div>
          </div>
        </section>

        {/* ── How it works: the illustrated path (book → steps → cap) beside the three steps */}
        <section id="how" className="scroll-mt-20">
          <div className="mx-auto grid max-w-page items-center gap-12 px-4 py-20 sm:px-6 lg:grid-cols-[1.05fr_0.95fr] lg:gap-16 lg:py-28">
            <Illustration
              name="hero-path-crop"
              width={1130}
              height={900}
              alt={t("landing.illustrationAlt")}
              className="order-2 lg:order-1"
            />
            <div className="order-1 lg:order-2">
              <SectionHead eyebrow="landing.howEyebrow" title="landing.howTitle" />
              <ol className="relative mt-10 space-y-7">
                <span aria-hidden="true" className="absolute bottom-7 left-7 top-7 border-l-2 border-dashed border-border-strong" />
                {STEPS.map(({ icon: Icon, title, body }, index) => (
                  <li
                    key={title}
                    className="reveal relative flex gap-5"
                    style={{ ["--reveal-delay" as string]: `${index * 110}ms` }}
                  >
                    <span className="relative grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-card text-primary-emphasis shadow-md ring-1 ring-border">
                      <Icon className="h-6 w-6" />
                      <span className="absolute -right-2 -top-2 grid h-6 w-6 place-items-center rounded-full bg-accent font-ledger text-[0.7rem] font-bold text-accent-foreground">
                        {index + 1}
                      </span>
                    </span>
                    <div className="pt-1.5">
                      <h3 className="text-title-lg">{t(title)}</h3>
                      <p className="mt-1 max-w-sm text-body-sm text-muted-foreground">{t(body)}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </section>

        {/* ── Trust, on night */}
        <section id="trust" className="night-panel scroll-mt-20">
          <div className="mx-auto grid max-w-page gap-12 px-4 py-20 sm:px-6 lg:grid-cols-[0.9fr_1.1fr] lg:gap-16 lg:py-28">
            <div>
              <SectionHead eyebrow="landing.trustEyebrow" title="landing.trustTitle" body="landing.trustBody" inverse />
              {/* The one place on this page that says it out loud: it can be wrong. */}
              <p className="reveal mt-8 flex max-w-md items-start gap-3 rounded-2xl border border-accent/30 bg-accent/10 p-4 text-body-sm text-white">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent text-night">
                  <IconInfo className="h-4 w-4" />
                </span>
                <span className="pt-1">{t("chat.disclaimer")}</span>
              </p>
            </div>
            <ul className="grid gap-4">
              {TRUST.map(({ icon: Icon, title, body }, index) => (
                <li
                  key={title}
                  className="reveal flex gap-5 rounded-2xl border border-white/10 bg-white/[0.04] p-5 sm:p-6"
                  style={{ ["--reveal-delay" as string]: `${index * 100}ms` }}
                >
                  <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-white/10 text-accent">
                    <Icon className="h-[22px] w-[22px]" />
                  </span>
                  <div>
                    <h3 className="text-title-lg text-white">{t(title)}</h3>
                    <p className="mt-1.5 text-body-sm text-inverse-muted">{t(body)}</p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* ── Final call */}
        <section className="relative overflow-hidden px-4 py-24 sm:px-6 lg:py-32">
          <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />
          <div className="reveal relative mx-auto flex max-w-2xl flex-col items-center text-center">
            <span className="mark-press grid h-24 w-24 place-items-center rounded-[2rem] bg-card shadow-lg ring-1 ring-border">
              <LogoMark state="breathe" interactive className="h-14 w-14" title="" />
            </span>
            <h2 className="mt-8 text-[2rem] font-extrabold leading-[1.06] tracking-[-0.035em] sm:text-display-md">
              {t("landing.finalTitle")}
            </h2>
            <p className="mt-4 text-body-lg text-muted-foreground">{t("landing.finalBody")}</p>
            <Link to="/login" className={cn(buttonVariants({ size: "xl" }), "group mt-9 px-8 shadow-primary")}>
              {t("landing.ctaPrimary")}
              <IconArrowRight className="transition-transform duration-base ease-spring group-hover:translate-x-1" />
            </Link>
            <p className="mt-4 font-ledger text-[0.72rem] text-muted-foreground">{t("landing.ctaNote")}</p>
          </div>
        </section>
      </main>

      <footer className="border-t border-border bg-card/50">
        <div className="mx-auto flex max-w-page flex-col gap-6 px-4 py-10 sm:px-6 md:flex-row md:items-center md:justify-between">
          <Logo markClassName="h-8 w-8" wordClassName="text-lg" descriptor />
          <p className="max-w-md font-ledger text-[0.7rem] leading-relaxed text-muted-foreground">{t("landing.footer")}</p>
          <Link to="/course-review-policy" className="text-sm font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
            {t("login.policy")}
          </Link>
        </div>
      </footer>
    </div>
  );
}
