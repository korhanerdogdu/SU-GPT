import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import LanguageToggle from "@/components/LanguageToggle";
import ThemeToggle from "@/components/ThemeToggle";
import HelpButton from "@/components/HelpButton";
import Logo from "@/components/brand/Logo";
import { IconArrowLeft, IconCheck, IconInfo, IconLock } from "@/components/icons";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import type { TranslationKey } from "@/localization/resources";
import {
  COURSE_REVIEW_DIMENSIONS,
  deleteMyCourseReview,
  fetchCourseReviewAggregate,
  fetchCourseReviewPolicy,
  submitCourseReview,
  type CourseReviewAggregate,
  type CourseReviewDimension,
  type CourseReviewPolicy,
} from "@/lib/api";

const DIMENSION_KEYS: Record<CourseReviewDimension, TranslationKey> = {
  difficulty: "review.difficulty",
  workload: "review.workload",
  learning_value: "review.learningValue",
  organization: "review.organization",
  overall_satisfaction: "review.satisfaction",
};

export default function CourseReviewPolicyPage() {
  const { locale, t } = useLocale();
  const { isAuthenticated } = useAuth();
  const [policy, setPolicy] = useState<CourseReviewPolicy | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [courseCode, setCourseCode] = useState("");
  const [comment, setComment] = useState("");
  const [consent, setConsent] = useState(false);
  const [ratings, setRatings] = useState<Record<CourseReviewDimension, number>>(() =>
    Object.fromEntries(COURSE_REVIEW_DIMENSIONS.map((name) => [name, 3])) as Record<CourseReviewDimension, number>
  );
  const [submitting, setSubmitting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [feedback, setFeedback] = useState<TranslationKey | null>(null);
  const [aggregate, setAggregate] = useState<CourseReviewAggregate | null>(null);
  const [aggregateState, setAggregateState] = useState<"idle" | "loading" | "error">("idle");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError(false);
    fetchCourseReviewPolicy(locale)
      .then((value) => { if (active) setPolicy(value); })
      .catch(() => { if (active) setLoadError(true); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [locale]);

  const normalizedCourseCode = useMemo(() => courseCode.trim().toUpperCase(), [courseCode]);

  async function refreshAggregate(code: string) {
    setAggregateState("loading");
    try {
      setAggregate(await fetchCourseReviewAggregate(code, locale));
      setAggregateState("idle");
    } catch {
      setAggregate(null);
      setAggregateState("error");
    }
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!consent || !normalizedCourseCode) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const result = await submitCourseReview({
        course_code: normalizedCourseCode,
        ...ratings,
        comment,
        consent: true,
        consent_version: "course-review-v1",
      }, locale);
      setFeedback(`review.${result.review.moderationState}` as TranslationKey);
      await refreshAggregate(normalizedCourseCode);
    } catch {
      setFeedback("review.submitError");
    } finally {
      setSubmitting(false);
    }
  }

  async function onDelete() {
    if (!normalizedCourseCode) return;
    setDeleting(true);
    try {
      await deleteMyCourseReview(normalizedCourseCode, locale);
      setFeedback("review.deleted");
      await refreshAggregate(normalizedCourseCode);
    } catch {
      setFeedback("review.deleteError");
    } finally {
      setDeleting(false);
    }
  }

  const points = [1, 2, 3, 4, 5, 6].map((number) =>
    t(`policy.point${number}` as TranslationKey)
  );
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-page items-center justify-between gap-3 px-4 sm:px-6">
          <Link to="/" aria-label="adviSU" className="mark-press rounded-xl">
            <Logo markClassName="h-9 w-9" wordClassName="text-[1.35rem]" interactive />
          </Link>
          <span className="util-capsule">
            <HelpButton />
            <LanguageToggle />
            <ThemeToggle />
          </span>
        </div>
      </header>
      <main className="relative">
        <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />
        <div aria-hidden="true" className="dot-grid pointer-events-none absolute inset-x-0 top-0 h-80 opacity-50 [mask-image:linear-gradient(180deg,#000,transparent)]" />
        <div className="relative mx-auto max-w-prose px-4 pb-20 pt-12 sm:px-6 sm:pt-16">
          <div className="animate-rise-in">
            <p className="eyebrow">{t("policy.eyebrow")}</p>
            <h1 className="mt-4 text-[2.25rem] font-extrabold leading-[1.05] tracking-[-0.04em] sm:text-display-md">{t("policy.title")}</h1>
            <p className="mt-5 text-body-lg text-muted-foreground">{t("policy.body")}</p>
          </div>
      <article id="privacy" className="surface mt-10 p-6 text-[0.95rem] leading-relaxed sm:p-8">
        {loading && <p role="status" className="text-muted-foreground">{t("common.loading")}</p>}
        {loadError && <p role="alert" className="rounded-xl bg-destructive/10 p-4 text-destructive-emphasis">{t("review.loadError")}</p>}
        {!loading && !loadError && !policy?.enabled && (
          <p className="flex items-center gap-3 rounded-xl border border-accent/40 bg-accent-subtle px-4 py-3 font-medium text-accent-emphasis">
            <IconInfo className="h-5 w-5 shrink-0" />
            {t("policy.status")}
          </p>
        )}
        <h2 className="mt-6 flex items-center gap-2.5 text-title-lg">
          <span className="icon-chip h-9 w-9"><IconLock className="h-[18px] w-[18px]" /></span>
          {t("policy.rulesTitle")}
        </h2>
        <ul className="mt-5 space-y-3.5">
          {points.map((point) => (
            <li key={point} className="flex gap-3">
              <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-secondary-subtle text-secondary-emphasis">
                <IconCheck className="h-3 w-3" strokeWidth={2.5} />
              </span>
              <span>{point}</span>
            </li>
          ))}
        </ul>

        {policy?.enabled && (
          <section className="mt-10 border-t border-border pt-8" aria-labelledby="review-form-title">
            <h2 id="review-form-title" className="text-title-lg text-foreground">{t("review.title")}</h2>
            <p className="mt-3 rounded-xl bg-primary-subtle p-4 text-primary-emphasis">{t("review.courseOnly")}</p>
            <a href="#privacy" className="mt-2 inline-block text-sm text-primary-emphasis underline">{t("review.privacyLink")}</a>
            {!isAuthenticated ? (
              <p className="mt-5"><Link to="/login" className="text-primary-emphasis underline">{t("review.signIn")}</Link></p>
            ) : (
              <form className="mt-5 space-y-5" onSubmit={onSubmit}>
                <label className="block font-medium">
                  {t("review.courseCode")}
                  <input
                    required
                    value={courseCode}
                    onChange={(event) => setCourseCode(event.target.value)}
                    placeholder={t("review.courseCodePlaceholder")}
                    maxLength={16}
                    pattern="[A-Za-z]{2,6}[ -]?[0-9]{3,5}[A-Za-z]?"
                    className="mt-2 block h-11 w-full rounded-xl border border-border-strong bg-card px-3.5 text-foreground shadow-xs outline-none transition-[border-color,box-shadow] hover:border-primary/40 focus:border-ring focus:ring-4 focus:ring-ring/20"
                  />
                </label>
                {COURSE_REVIEW_DIMENSIONS.map((dimension) => (
                  <fieldset key={dimension} className="rounded-xl border border-border p-4">
                    <legend className="px-1 text-label">{t(DIMENSION_KEYS[dimension])}</legend>
                    <div className="mt-1 grid grid-cols-5 gap-2">
                      {[1, 2, 3, 4, 5].map((score) => (
                        <label
                          key={score}
                          className="flex h-11 cursor-pointer items-center justify-center rounded-xl border border-border font-ledger font-semibold transition-colors duration-fast hover:border-primary/40 has-[:checked]:border-primary has-[:checked]:bg-primary has-[:checked]:text-primary-foreground has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring"
                        >
                          <input
                            className="sr-only"
                            type="radio"
                            name={dimension}
                            value={score}
                            checked={ratings[dimension] === score}
                            onChange={() => setRatings((current) => ({ ...current, [dimension]: score }))}
                            aria-label={t("review.scoreLabel", { dimension: t(DIMENSION_KEYS[dimension]), score })}
                          />
                          {score}
                        </label>
                      ))}
                    </div>
                  </fieldset>
                ))}
                <label className="block font-medium">
                  {t("review.comment")}
                  <textarea
                    value={comment}
                    onChange={(event) => setComment(event.target.value)}
                    placeholder={t("review.commentPlaceholder")}
                    maxLength={1000}
                    rows={4}
                    className="mt-2 block h-11 w-full rounded-xl border border-border-strong bg-card px-3.5 text-foreground shadow-xs outline-none transition-[border-color,box-shadow] hover:border-primary/40 focus:border-ring focus:ring-4 focus:ring-ring/20"
                  />
                </label>
                <label className="flex items-start gap-3 rounded-xl bg-muted/60 p-4">
                  <input type="checkbox" className="mt-1 h-4 w-4 accent-[hsl(var(--primary))]" checked={consent} onChange={(event) => setConsent(event.target.checked)} required />
                  <span>{t("review.consent")}</span>
                </label>
                <div className="flex flex-wrap gap-3">
                  <button
                    type="submit"
                    disabled={submitting || !consent}
                    className="h-11 rounded-xl bg-primary px-5 font-semibold text-primary-foreground shadow-sm transition-[background-color,transform] hover:bg-blue-600 active:scale-[0.98] disabled:opacity-45"
                  >
                    {t(submitting ? "review.submitting" : "review.submit")}
                  </button>
                  {feedback && !["review.submitError", "review.deleteError", "review.deleted"].includes(feedback) && (
                    <button
                      type="button"
                      disabled={deleting}
                      onClick={onDelete}
                      className="h-11 rounded-xl border border-destructive/40 px-5 font-semibold text-destructive-emphasis transition-colors hover:bg-destructive/10 disabled:opacity-45"
                    >
                      {t(deleting ? "review.deleting" : "review.delete")}
                    </button>
                  )}
                </div>
                {feedback && <p role="status">{t(feedback)}</p>}
              </form>
            )}

            {isAuthenticated && aggregateState !== "idle" && (
              <p role="status" className="mt-5">
                {t(aggregateState === "loading" ? "review.aggregateLoading" : "review.aggregateError")}
              </p>
            )}
            {isAuthenticated && aggregateState === "idle" && aggregate && (
              <section className="mt-6 rounded-2xl bg-muted/50 p-5" aria-labelledby="aggregate-title">
                <h3 id="aggregate-title" className="text-title">{t("review.aggregateTitle")}</h3>
                {!aggregate.available ? (
                  <p className="mt-2">{t("review.aggregateSuppressed")}</p>
                ) : (
                  <div className="mt-2">
                    <p>{t("review.reviewCount", { count: aggregate.reviewCount ?? 0 })}</p>
                    <dl className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 sm:[&>*:last-child:nth-child(odd)]:col-span-2">
                      {COURSE_REVIEW_DIMENSIONS.map((dimension) => (
                        <div key={dimension} className="flex justify-between gap-3">
                          <dt>{t(DIMENSION_KEYS[dimension])}</dt>
                          <dd>{aggregate.averages?.[dimension]?.toFixed(2) ?? "—"}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}
              </section>
            )}
          </section>
        )}
      </article>
          <Link to="/" className="group mt-8 inline-flex items-center gap-2 font-medium text-primary-emphasis hover:underline underline-offset-4">
            <IconArrowLeft className="h-4 w-4 transition-transform group-hover:-translate-x-0.5" />
            {t("policy.back")}
          </Link>
        </div>
      </main>
    </div>
  );
}
