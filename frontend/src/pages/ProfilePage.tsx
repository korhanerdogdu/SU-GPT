import { useEffect, useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/contexts/AuthContext";
import AppShell, { PageIntro } from "@/components/layout/AppShell";
import { SectionHeader } from "@/components/ui/kit";
import { IconChevronDown, IconLayers, IconSignOut, IconSpinner, IconUser } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { programDisplayName, termDisplayLabel } from "@/localization/resources";
import { getCurricula, getProfile, saveProfile, type CurriculumRow } from "@/lib/api";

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

/**
 * Profile holds what only the profile can: the program, entry (curriculum) term and year that
 * personalise every answer, and the account. Graduation status, plans and schedules are asked
 * for in the chat, so they are not repeated here.
 */
export default function ProfilePage() {
  const { user, signOut } = useAuth();
  const { locale, t } = useLocale();
  const username = user?.username ?? "admin";

  const [majors, setMajors] = useState<CurriculumRow[]>([]);
  const [major, setMajor] = useState("");
  const [curriculumTerm, setCurriculumTerm] = useState("");
  const [academicYear, setAcademicYear] = useState("");
  const [saving, setSaving] = useState(false);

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

  // Programs are shown by name (the code alone is opaque to most students), sorted by that name.
  const programs = useMemo(() => {
    const names = new Map<string, string>();
    for (const row of majors) if (!names.has(row.program)) names.set(row.program, programDisplayName(locale, row.program, row.program_name));
    return [...names.entries()].sort((a, b) => a[1].localeCompare(b[1], locale === "tr" ? "tr" : "en"));
  }, [majors, locale]);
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

  const roleLabel = user?.role === "admin" ? t("common.admin") : t("common.student");

  return (
    <AppShell title={t("profile.title")}>
      <div className="brand-wash min-h-full">
        <div className="mx-auto max-w-page px-4 pb-16 pt-8 sm:px-6 md:pt-12">
          <PageIntro title={t("profile.heroTitle")} />

          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
            {/* ── Program and entry term: what personalises every answer */}
            <section className="surface p-5 sm:p-6" aria-labelledby="profile-curriculum">
              <SectionHeader icon={IconLayers} title={t("profile.curriculum")} hint={t("profile.curriculumHint")} titleId="profile-curriculum" />
              <div className="mt-6 grid gap-5 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <Select
                    label={t("profile.major")}
                    value={major}
                    onChange={(e) => {
                      setMajor(e.target.value);
                      setCurriculumTerm("");
                    }}
                  >
                    <option value="">{t("profile.selectMajor")}</option>
                    {programs.map(([code, name]) => (
                      <option key={code} value={code}>
                        {name} ({code})
                      </option>
                    ))}
                  </Select>
                </div>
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
                      {termDisplayLabel(locale, row.admit_term_label || row.curriculum_term)} · {row.total_min_su_credits} SU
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
              </div>
              <div className="mt-6 flex justify-end border-t border-border pt-5">
                <Button onClick={handleSave} disabled={saving} className="w-full sm:w-auto">
                  {saving && <IconSpinner className="animate-spin" />} {t("profile.save")}
                </Button>
              </div>
            </section>

            {/* ── Account */}
            <section className="surface p-5 sm:p-6" aria-labelledby="profile-account">
              <SectionHeader icon={IconUser} title={t("profile.account")} hint={t("profile.accountHint")} titleId="profile-account" />
              <dl className="mt-6 space-y-4 text-sm">
                <div>
                  <dt className="text-caption font-medium text-muted-foreground">{t("profile.email")}</dt>
                  <dd className="mt-1 break-all font-medium text-foreground">{user?.username ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-caption font-medium text-muted-foreground">{t("profile.accountType")}</dt>
                  <dd className="mt-1 font-medium text-foreground">{roleLabel}</dd>
                </div>
              </dl>
              <div className="mt-6 border-t border-border pt-5">
                <Button onClick={signOut} variant="outline" className="w-full">
                  <IconSignOut /> {t("sidebar.signOut")}
                </Button>
              </div>
            </section>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
