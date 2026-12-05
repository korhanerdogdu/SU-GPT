import { Link } from "react-router-dom";
import {
  ArrowRight,
  CalendarRange,
  Calculator,
  CircleSlash,
  GraduationCap,
  ListChecks,
  LockKeyhole,
  type LucideIcon,
} from "lucide-react";
import Logo, { LogoMark } from "@/components/brand/Logo";
import AskDemo from "@/components/marketing/AskDemo";
import LanguageToggle from "@/components/LanguageToggle";
import ThemeToggle from "@/components/ThemeToggle";
import { buttonVariants } from "@/components/ui/button";
import { useLocale } from "@/contexts/LocaleContext";
import type { TranslationKey } from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * Public landing page. One promise, one primary action, proof in numbers, then how it works.
 * Every claim on this page is something the product contract (CLAUDE.md §1) actually enforces.
 */

type Card = { icon: LucideIcon; title: TranslationKey; body: TranslationKey };

const FEATURES: Card[] = [
  { icon: GraduationCap, title: "landing.f1Title", body: "landing.f1Body" },
  { icon: ListChecks, title: "landing.f2Title", body: "landing.f2Body" },
  { icon: CalendarRange, title: "landing.f3Title", body: "landing.f3Body" },
];

const TRUST: Card[] = [
  { icon: Calculator, title: "landing.t1Title", body: "landing.t1Body" },
  { icon: CircleSlash, title: "landing.t2Title", body: "landing.t2Body" },
  { icon: LockKeyhole, title: "landing.t3Title", body: "landing.t3Body" },
];

const STEPS: Array<[TranslationKey, TranslationKey]> = [
  ["landing.s1Title", "landing.s1Body"],
  ["landing.s2Title", "landing.s2Body"],
  ["landing.s3Title", "landing.s3Body"],
];

const PROOF: Array<[TranslationKey, TranslationKey]> = [
  ["landing.proof1Value", "landing.proof1Label"],
  ["landing.proof2Value", "landing.proof2Label"],
  ["landing.proof3Value", "landing.proof3Label"],
  ["landing.proof4Value", "landing.proof4Label"],
];

/** A static preview of a real answer shape: the question, the verified total, the breakdown. */
function AnswerPreview() {
  const { t } = useLocale();
  const rows: Array<[TranslationKey, number, number]> = [
    ["landing.mockRow1", 29, 29],
    ["landing.mockRow2", 21, 31],
    ["landing.mockRow3", 6, 9],
  ];
  return (
    <div className="surface relative w-full max-w-md p-4 shadow-2xl shadow-black/10 sm:p-5">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-sm text-primary-foreground">
        {t("landing.mockQuestion")}
      </p>
      <div className="mt-3 flex gap-2.5">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-border bg-background">
          <LogoMark className="h-5 w-5" title="" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium leading-relaxed text-foreground">{t("landing.mockAnswer")}</p>
          <ul className="mt-3 space-y-2.5">
            {rows.map(([label, done, total]) => (
              <li key={label}>
                <div className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="text-muted-foreground">{t(label)}</span>
                  <span className="font-ledger tabular-nums text-foreground">
                    {done}/{total}
                  </span>
                </div>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted">
                  <div className="brand-gradient h-full rounded-full" style={{ width: `${(done / total) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-3 font-ledger text-[0.66rem] text-muted-foreground">{t("landing.mockSource")}</p>
        </div>
      </div>
    </div>
  );
}

function SectionHead({ eyebrow, title }: { eyebrow: TranslationKey; title: TranslationKey }) {
  const { t } = useLocale();
  return (
    <div className="max-w-2xl">
      <p className="eyebrow">{t(eyebrow)}</p>
      <h2 className="mt-2.5 text-[1.75rem] font-extrabold leading-[1.08] tracking-[-0.03em] sm:text-[2.4rem]">
        {t(title)}
      </h2>
    </div>
  );
}

export default function LandingPage() {
  const { t } = useLocale();
  const cta = cn(buttonVariants({ size: "xl" }), "group px-7");

  return (
    <div className="min-h-dvh bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b border-border/70 bg-background/85 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <Logo markClassName="h-9 w-9" wordClassName="text-[1.4rem]" />
          <div className="flex items-center gap-1.5">
            <LanguageToggle />
            <ThemeToggle />
            <Link to="/login" className={cn(buttonVariants({ size: "sm" }), "ml-1 px-4")}>
              {t("landing.signIn")}
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* ── Hero: promise · action · the product itself */}
        <section className="relative overflow-hidden">
          <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />
          <div className="relative mx-auto grid max-w-6xl items-center gap-10 px-4 pb-14 pt-12 sm:px-6 sm:pt-16 lg:grid-cols-[1.2fr_0.8fr] lg:gap-10 lg:pb-20 lg:pt-20">
            <div>
              <p className="eyebrow">{t("landing.heroEyebrow")}</p>
              <h1 className="mt-4 font-display text-[2.5rem] font-extrabold leading-[0.98] tracking-[-0.04em] sm:text-[3.3rem] lg:text-[3.35rem] xl:text-[3.7rem]">
                {t("landing.heroTitleA")}
                <br />
                <span className="brand-text">{t("landing.heroTitleB")}</span>
              </h1>
              <p className="mt-5 max-w-xl text-[1.05rem] leading-relaxed text-muted-foreground">
                {t("landing.heroBody")}
              </p>
              <div className="mt-7 flex flex-wrap items-center gap-3">
                <Link to="/login" className={cta}>
                  {t("landing.ctaPrimary")}
                  <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                </Link>
                <a href="#how" className={cn(buttonVariants({ variant: "outline", size: "xl" }), "bg-background/60 px-6")}>
                  {t("landing.ctaSecondary")}
                </a>
              </div>
              <p className="mt-3 font-ledger text-[0.7rem] text-muted-foreground">{t("landing.ctaNote")}</p>
            </div>

            <div className="flex flex-col items-center gap-4 lg:items-end">
              <AnswerPreview />
              <div className="w-full max-w-md">
                <AskDemo />
              </div>
            </div>
          </div>

          {/* Proof strip */}
          <div className="relative border-y border-border bg-card/60">
            <dl className="mx-auto grid max-w-6xl grid-cols-2 px-4 sm:px-6 md:grid-cols-4">
              {PROOF.map(([value, label]) => (
                <div key={label} className="py-5 pr-4">
                  <dd className="font-display text-[1.9rem] font-extrabold leading-none tracking-[-0.03em] text-foreground">
                    {t(value)}
                  </dd>
                  <dt className="mt-1.5 text-xs text-muted-foreground">{t(label)}</dt>
                </div>
              ))}
            </dl>
          </div>
        </section>

        {/* ── Features */}
        <section className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20">
          <SectionHead eyebrow="landing.featuresEyebrow" title="landing.featuresTitle" />
          <ul className="mt-9 grid gap-4 md:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, body }) => (
              <li key={title} className="surface p-5 transition-transform hover:-translate-y-0.5 sm:p-6">
                <span className="grid h-11 w-11 place-items-center rounded-xl bg-primary/10 text-primary-emphasis">
                  <Icon className="h-5 w-5" />
                </span>
                <h3 className="mt-4 font-display text-lg font-semibold tracking-[-0.015em]">{t(title)}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{t(body)}</p>
              </li>
            ))}
          </ul>
        </section>

        {/* ── How it works */}
        <section id="how" className="scroll-mt-16 border-y border-border bg-card/50">
          <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20">
            <SectionHead eyebrow="landing.howEyebrow" title="landing.howTitle" />
            <ol className="mt-9 grid gap-6 md:grid-cols-3 md:gap-4">
              {STEPS.map(([title, body], index) => (
                <li key={title} className="relative flex gap-4 md:block">
                  <span className="brand-gradient grid h-10 w-10 shrink-0 place-items-center rounded-xl font-display text-lg font-extrabold text-[#081A33]">
                    {index + 1}
                  </span>
                  {index < STEPS.length - 1 && (
                    <span aria-hidden="true" className="absolute left-14 right-2 top-5 hidden h-px bg-border md:block" />
                  )}
                  <div className="md:mt-4">
                    <h3 className="font-display text-lg font-semibold tracking-[-0.015em]">{t(title)}</h3>
                    <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{t(body)}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ── Trust */}
        <section className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20">
          <SectionHead eyebrow="landing.trustEyebrow" title="landing.trustTitle" />
          <ul className="mt-9 grid gap-x-8 gap-y-7 md:grid-cols-3">
            {TRUST.map(({ icon: Icon, title, body }) => (
              <li key={title} className="border-t-2 border-border pt-4">
                <Icon className="h-5 w-5 text-brand-teal" />
                <h3 className="mt-3 font-display text-lg font-semibold tracking-[-0.015em]">{t(title)}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{t(body)}</p>
              </li>
            ))}
          </ul>
        </section>

        {/* ── Final call */}
        <section className="px-4 pb-16 sm:px-6 sm:pb-20">
          <div className="relative mx-auto max-w-6xl overflow-hidden rounded-3xl bg-[#081A33] px-6 py-12 text-center text-white sm:py-16">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0"
              style={{
                background:
                  "radial-gradient(ellipse 50% 70% at 15% 0%, rgba(39,167,160,0.28) 0%, transparent 65%), radial-gradient(ellipse 45% 65% at 90% 100%, rgba(246,168,35,0.24) 0%, transparent 60%)",
              }}
            />
            <div className="relative">
              <h2 className="mx-auto max-w-2xl text-[1.8rem] font-extrabold leading-[1.08] tracking-[-0.03em] sm:text-[2.5rem]">
                {t("landing.finalTitle")}
              </h2>
              <p className="mt-3 text-white/75">{t("landing.finalBody")}</p>
              <Link
                to="/login"
                className="brand-gradient group mt-7 inline-flex h-12 items-center gap-2 rounded-xl px-7 text-base font-semibold text-[#081A33] shadow-lg transition hover:brightness-105"
              >
                {t("landing.ctaPrimary")}
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 sm:px-6">
          <Logo markClassName="h-7 w-7" wordClassName="text-lg" />
          <p className="font-ledger text-[0.68rem] text-muted-foreground">{t("landing.footer")}</p>
          <Link to="/course-review-policy" className="text-xs text-muted-foreground underline-offset-4 hover:underline">
            {t("login.policy")}
          </Link>
        </div>
      </footer>
    </div>
  );
}
