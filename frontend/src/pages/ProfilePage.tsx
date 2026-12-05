import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/contexts/AuthContext";
import AppShell, { PageIntro } from "@/components/layout/AppShell";
import { Bar, EmptyState, Metric, Pill, ProgressRing, SectionHeader } from "@/components/ui/kit";
import {
  IconArrowRight,
  IconAudit,
  IconChevronDown,
  IconLayers,
  IconSheet,
  IconShieldCheck,
  IconSpinner,
} from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import {
  getCurricula,
  getDegreeAudit,
  getProfile,
  saveProfile,
  type CurriculumRow,
  type DegreeAudit,
} from "@/lib/api";

function Select({ label, hint, children, ...props }: React.SelectHTMLAttributes<HTMLSelectElement> & { label: string; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="text-label text-foreground">{label}</span>
      <span className="relative mt-2 block">
        <select
          {...props}
          className="h-11 w-full appearance-none rounded-xl border border-border-strong bg-card pl-3.5 pr-10 text-sm text-foreground shadow-xs outline-none transition-[border-color,box-shadow] duration-fast hover:border-primary/40 focus:border-ring focus:ring-4 focus:ring-ring/20 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {children}
        </select>
        <IconChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
      </span>
      {hint && <span className="mt-1.5 block text-caption text-muted-foreground">{hint}</span>}
    </label>
  );
}

function prettyCategory(value: string) {
  const text = value.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export default function ProfilePage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const username = user?.username ?? "admin";

  const [majors, setMajors] = useState<CurriculumRow[]>([]);
  const [major, setMajor] = useState("");
  const [curriculumTerm, setCurriculumTerm] = useState("");
  const [academicYear, setAcademicYear] = useState("");
  const [saving, setSaving] = useState(false);
  const [audit, setAudit] = useState<DegreeAudit | null>(null);
  const [auditing, setAuditing] = useState(false);

  useEffect(() => {
    getCurricula()
      .then((c) => setMajors(c.majors))
      .catch(() => toast.error(t("profile.loadFailed")));
    getProfile(username)
      .then((p) => {
        setMajor(p.major ?? "");
        setCurriculumTerm(p.curriculum_term ?? "");
        setAcademicYear(p.academic_year ? String(p.academic_year) : "");
      })
      .catch(() => {});
  }, [username]);

  const programs = useMemo(() => Array.from(new Set(majors.map((m) => m.program))).sort(), [majors]);
  const termsForMajor = useMemo(
    () => majors.filter((m) => m.program === major).sort((a, b) => a.curriculum_term.localeCompare(b.curriculum_term)),
    [majors, major],
  );
  const degreeCode = termsForMajor.find((row) => row.curriculum_term === curriculumTerm)?.degree_code ?? null;

  async function handleSave() {
    if (!major || !curriculumTerm) {
      toast.error(t("profile.pickFirst"));
      return;
    }
    setSaving(true);
    try {
      await saveProfile(username, {
        major,
        degree_code: degreeCode,
        curriculum_term: curriculumTerm,
        academic_year: academicYear ? Number(academicYear) : null,
      });
      toast.success(t("profile.saved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("profile.saveFailed"));
    } finally {
      setSaving(false);
    }
  }

  async function handleAudit() {
    setAuditing(true);
    setAudit(null);
    try {
      setAudit(await getDegreeAudit(username));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("profile.auditFailed"));
    } finally {
      setAuditing(false);
    }
  }

  async function exportAudit(current: DegreeAudit) {
    const { exportAuditXlsx } = await import("@/lib/export-xlsx");
    exportAuditXlsx(current, username);
  }

  const completed = audit?.completed_su_credits ?? 0;
  const total = audit?.total_min_su_credits ?? 0;
  const remaining = Math.max(0, total - completed);
  const categories = audit?.categories ?? [];
  const doneCategories = categories.filter((c) => !c.remaining_su_credits).length;

  return (
    <AppShell title={t("profile.title")}>
      <div className="brand-wash min-h-full">
        <div className="mx-auto max-w-page px-4 pb-16 pt-8 sm:px-6 md:pt-12">
          <PageIntro eyebrow={t("profile.eyebrow")} title={t("profile.heroTitle")} body={t("profile.heroBody")} />

          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
            {/* ── Curriculum: the contract the audit reads */}
            <section className="surface p-5 sm:p-6 lg:sticky lg:top-6">
              <SectionHeader icon={IconLayers} title={t("profile.curriculum")} hint={t("profile.curriculumHint")} />
              <div className="mt-6 space-y-5">
                <Select
                  label={t("profile.major")}
                  value={major}
                  onChange={(e) => {
                    setMajor(e.target.value);
                    setCurriculumTerm("");
                  }}
                >
                  <option value="">{t("profile.selectMajor")}</option>
                  {programs.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </Select>
                <Select
                  label={t("profile.term")}
                  value={curriculumTerm}
                  onChange={(e) => setCurriculumTerm(e.target.value)}
                  disabled={!major}
                  hint={degreeCode ? t("profile.degreeCode", { code: degreeCode }) : undefined}
                >
                  <option value="">{t("profile.selectTerm")}</option>
                  {termsForMajor.map((row) => (
                    <option key={row.curriculum_term} value={row.curriculum_term}>
                      {row.admit_term_label || row.curriculum_term} · {row.total_min_su_credits} SU
                    </option>
                  ))}
                </Select>
                <Select label={t("profile.year")} value={academicYear} onChange={(e) => setAcademicYear(e.target.value)}>
                  <option value="">{t("profile.yearUnknown")}</option>
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((year) => (
                    <option key={year} value={year}>
                      {year}
                    </option>
                  ))}
                </Select>
                <Button onClick={handleSave} disabled={saving} variant="outline" className="w-full">
                  {saving && <IconSpinner className="animate-spin" />} {t("profile.save")}
                </Button>
                <p className="flex gap-2 rounded-xl bg-muted/60 p-3 text-caption text-muted-foreground">
                  <IconShieldCheck className="mt-px h-4 w-4 shrink-0 text-secondary-emphasis" />
                  {t("profile.contract")}
                </p>
              </div>
            </section>

            {/* ── Audit: the one number the student came for */}
            <section className="surface overflow-hidden" aria-busy={auditing}>
              <div className="border-b border-border p-5 sm:p-6">
                <SectionHeader
                  icon={IconAudit}
                  title={t("profile.audit")}
                  hint={t("profile.auditHint")}
                  actions={
                    <>
                      {audit?.categories && (
                        <Button onClick={() => void exportAudit(audit)} variant="ghost" size="sm">
                          <IconSheet /> Excel
                        </Button>
                      )}
                      <Button onClick={handleAudit} disabled={auditing} size="sm" className="group">
                        {auditing ? <IconSpinner className="animate-spin" /> : null}
                        {t("profile.runAudit")}
                        {!auditing && <IconArrowRight className="transition-transform group-hover:translate-x-0.5" />}
                      </Button>
                    </>
                  }
                />
              </div>

              <div className="p-5 sm:p-6">
                {!audit && !auditing && (
                  <EmptyState
                    icon={IconAudit}
                    title={t("profile.auditEmptyTitle")}
                    body={`${t("profile.auditHelpBefore")} ${t("profile.auditHelpLink")} ${t("profile.auditHelpAfter")}`}
                    action={
                      <Link to="/courses" className="inline-flex items-center gap-1.5 text-sm font-semibold text-primary-emphasis hover:underline">
                        {t("profile.auditHelpLink")} <IconArrowRight className="h-4 w-4" />
                      </Link>
                    }
                  />
                )}

                {auditing && (
                  <div className="flex animate-pulse flex-col gap-6 sm:flex-row sm:items-center" role="status" aria-label={t("common.loading")}>
                    <div className="h-[168px] w-[168px] rounded-full border-[14px] border-muted" />
                    <div className="flex-1 space-y-3">
                      <div className="h-3 w-1/3 rounded-full bg-muted" />
                      <div className="h-10 w-1/2 rounded-xl bg-muted" />
                      <div className="h-3 w-2/3 rounded-full bg-muted" />
                    </div>
                  </div>
                )}

                {audit && audit.reliability === "unavailable" && (
                  <p className="flex gap-2.5 rounded-xl border border-warning/30 bg-warning/10 p-4 text-sm text-foreground">
                    <IconShieldCheck className="h-5 w-5 shrink-0 text-warning" />
                    {audit.message}
                  </p>
                )}

                {audit && audit.categories && (
                  <div className="space-y-8 animate-rise-in">
                    <div className="flex flex-col items-center gap-8 sm:flex-row sm:items-center">
                      <ProgressRing value={completed} max={total || 1} label={t("profile.audit")}>
                        <span>
                          <span className="block font-display text-[2.75rem] font-extrabold leading-none tracking-[-0.04em] tabular">
                            {completed}
                          </span>
                          <span className="mt-1 block font-ledger text-xs text-muted-foreground">/ {total || "—"} SU</span>
                        </span>
                      </ProgressRing>
                      <div className="w-full flex-1">
                        <Pill tone={audit.status === "complete" ? "success" : "accent"}>
                          {audit.status === "complete" ? t("profile.statusComplete") : t("profile.statusIncomplete")}
                        </Pill>
                        <dl className="mt-5 grid grid-cols-2 gap-6">
                          <Metric label={t("profile.remaining")} value={remaining} unit="SU" tone={remaining ? "primary" : "secondary"} />
                          <Metric label={t("profile.categoriesDone")} value={`${doneCategories}/${categories.length}`} />
                        </dl>
                      </div>
                    </div>

                    <div>
                      <p className="eyebrow">{t("profile.category")}</p>
                      <ul className="mt-4 divide-y divide-border">
                        {categories.map((c) => {
                          const need = c.required_su_credits ?? 0;
                          const done = c.completed_su_credits ?? 0;
                          return (
                            <li key={c.category} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 py-3.5">
                              <span className="text-sm font-medium text-foreground">{prettyCategory(c.category)}</span>
                              <span className="flex items-center gap-3 font-ledger text-xs tabular">
                                <span className="text-muted-foreground">
                                  {done}/{c.required_su_credits ?? "—"}
                                </span>
                                {c.remaining_su_credits ? (
                                  <Pill tone="primary">{t("profile.left", { count: c.remaining_su_credits })}</Pill>
                                ) : (
                                  <Pill tone="secondary">{t("profile.statusComplete")}</Pill>
                                )}
                              </span>
                              <div className="col-span-2">
                                <Bar value={done} max={need || done || 1} tone={c.remaining_su_credits ? "brand" : "done"} />
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    </div>

                    {audit.ects_requirements && audit.ects_requirements.length > 0 && (
                      <div className="rounded-2xl bg-muted/50 p-4">
                        <p className="eyebrow eyebrow-plain">ECTS</p>
                        <ul className="mt-3 space-y-2 text-sm">
                          {audit.ects_requirements.map((e) => (
                            <li key={e.category} className="flex justify-between gap-4">
                              <span>{prettyCategory(e.category)}</span>
                              <span className="font-ledger text-xs tabular">
                                {e.completed_ects} / {e.required_ects}
                                <span className={e.remaining_ects ? "ml-2 text-primary-emphasis" : "ml-2 text-secondary-emphasis"}>
                                  ({t("profile.left", { count: e.remaining_ects })})
                                </span>
                              </span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {audit.missing_required_courses && audit.missing_required_courses.length > 0 && (
                      <div>
                        <p className="eyebrow">{t("profile.missing")}</p>
                        <ul className="mt-3 flex flex-wrap gap-1.5">
                          {audit.missing_required_courses.map((code) => (
                            <li key={code} className="rounded-lg border border-border bg-card px-2 py-1 font-ledger text-xs text-foreground">
                              {code}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <p className="flex items-center gap-2 border-t border-border pt-4 text-caption text-muted-foreground">
                      <IconShieldCheck className="h-4 w-4 text-secondary-emphasis" />
                      {t("profile.reliability", { value: audit.reliability })}
                    </p>
                  </div>
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
