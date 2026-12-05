import { useEffect, useMemo, useState } from "react";
import {
  IconBook,
  IconCheck,
  IconChevronDown,
  IconClose,
  IconFile,
  IconInbox,
  IconPlus,
  IconSave,
  IconSearch,
  IconSheet,
  IconSpinner,
  IconTrash,
  IconUpload,
} from "@/components/icons";
import { EmptyState, Metric, Pill, SectionHeader } from "@/components/ui/kit";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import ConfirmDialog from "@/components/ui/confirm-dialog";
import { useAuth } from "@/contexts/AuthContext";
import AppShell, { PageIntro } from "@/components/layout/AppShell";
import { useLocale } from "@/contexts/LocaleContext";
import {
  ALL_GRADES,
  fetchCourses,
  fetchGpa,
  fetchUserCourses,
  saveUserCourses,
  SUPPORTED_EXTENSIONS,
  uploadDocuments,
  uploadTranscript,
  type Course,
} from "@/lib/api";

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Colour-codes a saved course's status so it reads at a glance, not just by label text. */
function statusTone(status: string | undefined): "success" | "primary" | "accent" | "neutral" {
  switch (status) {
    case "completed":
      return "success";
    case "transfer":
      return "primary";
    case "exempted":
      return "accent";
    default:
      return "neutral";
  }
}

async function exportCourses(courses: Course[], username: string) {
  const { exportCoursesXlsx } = await import("@/lib/export-xlsx");
  exportCoursesXlsx(courses, username);
}

/**
 * Course history lives on its own page rather than buried in the chat sidebar: saving a course
 * history is setup, and — more importantly — after saving you need to SEE what the system now
 * believes you have completed.
 *
 * Styled to match ProfilePage: both are "set up your record" screens, so they share the same
 * primary/card/border tokens as the rest of the app and follow the active theme.
 */
export default function CoursesPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const [search, setSearch] = useState("");
  const [pool, setPool] = useState<Course[]>([]);
  const [saved, setSaved] = useState<Course[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [loadingPool, setLoadingPool] = useState(false);
  const [saving, setSaving] = useState(false);

  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);

  const [gpa, setGpa] = useState<number | null>(null);
  const [transcriptBusy, setTranscriptBusy] = useState(false);
  const [confirmClearAll, setConfirmClearAll] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoadingPool(true);
    const timer = window.setTimeout(async () => {
      try {
        const data = await fetchCourses(search);
        if (!cancelled) setPool(data);
      } catch {
        if (!cancelled) toast.error(t("courses.catalogFailed"));
      } finally {
        if (!cancelled) setLoadingPool(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [search]);

  useEffect(() => {
    if (!user?.username) return;
    let cancelled = false;
    (async () => {
      try {
        const courses = await fetchUserCourses(user.username);
        if (cancelled) return;
        setSaved(courses);
        setSelectedIds(new Set(courses.map((c) => c.id)));
      } catch {
        if (!cancelled) toast.error(t("courses.historyFailed"));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user?.username]);

  async function refreshGpa() {
    if (!user?.username) return;
    try {
      const result = await fetchGpa(user.username);
      setGpa(result.gpa);
    } catch {
      // GPA is informational; a failed read must not block the rest of the page.
    }
  }

  useEffect(() => {
    void refreshGpa();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.username]);

  const totalSu = useMemo(
    () =>
      saved
        .filter((course) =>
          ["completed", "transfer", "exempted"].includes(course.status ?? "completed"),
        )
        .reduce((sum, course) => sum + (course.su_credits ?? 0), 0),
    [saved]
  );
  const dirty = useMemo(() => {
    const savedIds = new Set(saved.map((c) => c.id));
    if (savedIds.size !== selectedIds.size) return true;
    for (const id of selectedIds) if (!savedIds.has(id)) return true;
    return false;
  }, [saved, selectedIds]);

  function toggle(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function currentStatuses(courseList: Course[]) {
    return Object.fromEntries(
      courseList.filter((course) => course.status).map((course) => [course.id, course.status]),
    );
  }

  function currentGrades(courseList: Course[]) {
    return Object.fromEntries(
      courseList.filter((course) => course.grade).map((course) => [course.id, course.grade as string]),
    );
  }

  async function save() {
    if (!user?.username) return;
    setSaving(true);
    try {
      const result = await saveUserCourses(
        user.username,
        Array.from(selectedIds),
        currentStatuses(saved),
        currentGrades(saved),
      );
      setSaved(result);
      setSelectedIds(new Set(result.map((c) => c.id)));
      toast.success(t("courses.savedToast", { count: result.length }));
      void refreshGpa();
    } catch {
      toast.error(t("courses.saveFailed"));
    } finally {
      setSaving(false);
    }
  }

  /** Grade edits apply immediately (like a form field, not a batch save) — the course is already
   *  saved; only its grade is changing. */
  async function handleGradeChange(courseId: string, grade: string) {
    if (!user?.username) return;
    const next = saved.map((c) => (c.id === courseId ? { ...c, grade: grade || null } : c));
    setSaved(next);
    try {
      const result = await saveUserCourses(
        user.username,
        next.map((c) => c.id),
        currentStatuses(next),
        currentGrades(next),
      );
      setSaved(result);
      void refreshGpa();
    } catch {
      toast.error(t("courses.saveFailed"));
    }
  }

  /** Removing a course (single or all) is a persisted edit like a grade change, not a batch
   *  "select then Save" action -- the course is already saved, so the removal takes effect
   *  immediately. */
  async function removeCourse(courseId: string) {
    if (!user?.username) return;
    const next = saved.filter((c) => c.id !== courseId);
    try {
      const result = await saveUserCourses(
        user.username,
        next.map((c) => c.id),
        currentStatuses(next),
        currentGrades(next),
      );
      setSaved(result);
      setSelectedIds(new Set(result.map((c) => c.id)));
      void refreshGpa();
    } catch {
      toast.error(t("courses.saveFailed"));
    }
  }

  async function clearAllCourses() {
    if (!user?.username) return;
    setConfirmClearAll(false);
    try {
      const result = await saveUserCourses(user.username, [], {}, {});
      setSaved(result);
      setSelectedIds(new Set());
      void refreshGpa();
    } catch {
      toast.error(t("courses.saveFailed"));
    }
  }

  async function handleTranscriptFile(file: File) {
    if (!user?.username) return;
    setTranscriptBusy(true);
    try {
      const result = await uploadTranscript(user.username, file);
      setSaved(result.courses);
      setSelectedIds(new Set(result.courses.map((c) => c.id)));
      toast.success(
        t("courses.transcriptImported", {
          count: result.matched_course_codes.length,
          gpa: result.summary.gpa ?? "—",
        }),
      );
      if (result.unmatched_course_codes.length > 0) {
        toast.warning(t("courses.transcriptUnmatched", { codes: result.unmatched_course_codes.join(", ") }));
      }
      if (result.profile_major_update) {
        toast.success(t("courses.transcriptProgramUpdated", { program: result.profile_major_update.to }));
      }
      void refreshGpa();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t("courses.transcriptFailed"));
    } finally {
      setTranscriptBusy(false);
    }
  }

  function onPickTranscript(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) void handleTranscriptFile(file);
  }

  function onPickFiles(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = e.target.files ? Array.from(e.target.files) : [];
    if (picked.length === 0) return;
    setFiles((prev) => {
      const seen = new Set(prev.map((f) => f.name + f.size));
      return [...prev, ...picked.filter((p) => !seen.has(p.name + p.size))];
    });
    e.target.value = "";
  }

  async function handleUpload() {
    if (files.length === 0) return;
    setUploading(true);
    try {
      const result = await uploadDocuments(files);
      toast.success(
        t("courses.uploaded", { files: result.accepted_files.length, chunks: result.chunks })
      );
      if (result.skipped_files.length > 0) {
        toast.warning(t("courses.skipped", { files: result.skipped_files.join(", ") }));
      }
      setFiles([]);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t("courses.uploadFailed"));
    } finally {
      setUploading(false);
    }
  }

  return (
    <AppShell title={t("courses.title")}>
      <div className="brand-wash min-h-full">
        <div className="mx-auto max-w-page px-4 pb-16 pt-8 sm:px-6 md:pt-12">
          <PageIntro
            eyebrow={t("courses.eyebrow")}
            title={t("courses.heroTitle")}
            body={t("courses.heroBody")}
            aside={
              <dl className="surface grid w-full grid-cols-3 divide-x divide-border px-1 py-4 sm:w-auto sm:min-w-[26rem]">
                <Metric className="px-4" label={t("courses.totalSu")} value={totalSu} unit="SU" tone="primary" />
                <Metric className="px-4" label={t("courses.countLabel")} value={saved.length} />
                <Metric className="px-4" label={t("courses.gpa")} value={gpa != null ? gpa.toFixed(2) : "—"} />
              </dl>
            }
          />

          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
            {/* ── Completed courses: what the audit will read */}
            <section className="surface flex flex-col p-5 sm:p-6">
              <SectionHeader
                icon={IconBook}
                title={t("courses.completed")}
                hint={t("courses.countNote")}
                actions={
                  saved.length > 0 && (
                    <>
                      <Button onClick={() => void exportCourses(saved, user?.username ?? "student")} variant="ghost" size="sm">
                        <IconSheet /> Excel
                      </Button>
                      <Button
                        onClick={() => setConfirmClearAll(true)}
                        variant="ghost"
                        size="sm"
                        className="text-destructive-emphasis hover:bg-destructive/10 hover:text-destructive-emphasis"
                      >
                        <IconTrash /> {t("courses.clearAll")}
                      </Button>
                    </>
                  )
                }
              />

              <div className="mt-6">
                {saved.length === 0 ? (
                  <EmptyState icon={IconInbox} title={t("courses.emptyTitle")} body={t("courses.empty")} />
                ) : (
                  <ul className="max-h-[36rem] divide-y divide-border overflow-y-auto pr-1 scrollbar-thin">
                    {saved.map((c) => (
                      <li key={c.id} className="group flex items-center gap-3 py-3">
                        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-secondary-subtle text-secondary-emphasis">
                          <IconCheck className="h-4 w-4" strokeWidth={2.25} />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="flex flex-wrap items-center gap-2">
                            <span className="font-ledger text-sm font-semibold text-foreground">{c.code}</span>
                            {/* Only a non-default status earns a badge; "completed" is this list. */}
                            {c.status && c.status !== "completed" && <Pill tone={statusTone(c.status)}>{c.status}</Pill>}
                          </p>
                          <p className="truncate text-caption text-muted-foreground">{c.title}</p>
                        </div>
                        <span className="hidden font-ledger text-xs tabular text-muted-foreground sm:inline">{c.su_credits ?? "—"} SU</span>
                        <span className="relative">
                          <select
                            value={c.grade ?? ""}
                            onChange={(e) => void handleGradeChange(c.id, e.target.value)}
                            aria-label={`${t("courses.grade")} · ${c.code}`}
                            title={t("courses.grade")}
                            className="h-8 w-[4.25rem] appearance-none rounded-lg border border-border bg-card pl-2.5 pr-6 font-ledger text-xs font-semibold text-foreground outline-none transition-colors hover:border-primary/40 focus:border-ring focus:ring-2 focus:ring-ring/25"
                          >
                            <option value="">{t("courses.gradeNone")}</option>
                            {ALL_GRADES.map((g) => (
                              <option key={g} value={g}>
                                {g}
                              </option>
                            ))}
                          </select>
                          <IconChevronDown className="pointer-events-none absolute right-1.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                        </span>
                        <button
                          type="button"
                          onClick={() => void removeCourse(c.id)}
                          aria-label={`${t("courses.removeCourse")} · ${c.code}`}
                          title={t("courses.removeCourse")}
                          className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive-emphasis md:opacity-0 md:group-hover:opacity-100 md:focus-visible:opacity-100"
                        >
                          <IconClose className="h-4 w-4" />
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            <div className="space-y-6">
              {/* ── Fastest path: import the transcript */}
              <section className="surface-quiet overflow-hidden bg-primary-subtle/60">
                <label
                  className={`group flex cursor-pointer items-center gap-4 p-5 transition-colors hover:bg-primary-subtle focus-within:bg-primary-subtle sm:p-6 ${transcriptBusy ? "pointer-events-none opacity-70" : ""}`}
                >
                  <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-card text-primary-emphasis shadow-sm ring-1 ring-primary/15 transition-transform duration-base ease-spring group-hover:-translate-y-0.5">
                    {transcriptBusy ? <IconSpinner className="h-6 w-6 animate-spin" /> : <IconUpload className="h-6 w-6" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-title text-foreground">{t("courses.transcriptTitle")}</span>
                    <span className="mt-0.5 block text-body-sm text-muted-foreground">
                      {transcriptBusy ? t("courses.transcriptParsing") : t("courses.transcriptBrowse")}
                    </span>
                  </span>
                  <span className="hidden rounded-lg border border-primary/25 bg-card px-2.5 py-1 font-ledger text-[0.7rem] text-primary-emphasis sm:inline">PDF</span>
                  <input type="file" accept="application/pdf,.pdf" className="sr-only" disabled={transcriptBusy} onChange={onPickTranscript} />
                </label>
              </section>

              {/* ── Or pick from the catalogue */}
              <section className="surface p-5 sm:p-6">
                <SectionHeader icon={IconPlus} title={t("courses.add")} />
                <div className="relative mt-5">
                  <IconSearch className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-foreground" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder={t("courses.search")}
                    aria-label={t("courses.search")}
                    className="h-11 w-full rounded-xl border border-border-strong bg-card pl-11 pr-3 text-sm text-foreground shadow-xs outline-none transition-[border-color,box-shadow] placeholder:text-muted-foreground hover:border-primary/40 focus:border-ring focus:ring-4 focus:ring-ring/20"
                  />
                </div>

                <div className="mt-3 max-h-[18rem] space-y-1 overflow-y-auto pr-1 scrollbar-thin">
                  {loadingPool ? (
                    <div className="flex items-center gap-2 px-3 py-6 text-sm text-muted-foreground" role="status">
                      <IconSpinner className="h-4 w-4 animate-spin" />
                      {t("courses.loading")}
                    </div>
                  ) : pool.length === 0 ? (
                    <p className="px-3 py-6 text-center text-sm text-muted-foreground">{t("courses.none")}</p>
                  ) : (
                    pool.slice(0, 120).map((course) => {
                      const checked = selectedIds.has(course.id);
                      return (
                        <label
                          key={course.id}
                          className={`flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 transition-colors duration-fast ${
                            checked ? "bg-primary-subtle" : "hover:bg-muted/70"
                          }`}
                        >
                          <input type="checkbox" checked={checked} onChange={() => toggle(course.id)} className="peer sr-only" />
                          <span
                            aria-hidden="true"
                            className={`grid h-5 w-5 shrink-0 place-items-center rounded-md border transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-ring ${
                              checked ? "border-primary bg-primary text-primary-foreground" : "border-border-strong bg-card"
                            }`}
                          >
                            {checked && <IconCheck className="h-3.5 w-3.5" strokeWidth={2.5} />}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block font-ledger text-sm font-semibold text-foreground">{course.code}</span>
                            <span className="line-clamp-1 text-caption text-muted-foreground">{course.title}</span>
                          </span>
                          <span className="shrink-0 font-ledger text-xs tabular text-muted-foreground">{course.su_credits ?? "—"} SU</span>
                        </label>
                      );
                    })
                  )}
                </div>

                <Button onClick={save} disabled={saving || !dirty} size="lg" className="mt-5 w-full">
                  {saving ? <IconSpinner className="animate-spin" /> : dirty ? <IconSave /> : <IconCheck />}
                  {dirty ? t("courses.saveCount", { count: selectedIds.size }) : t("common.saved")}
                </Button>
              </section>

              {user?.role === "admin" && (
                <section className="surface p-5 sm:p-6">
                  <SectionHeader icon={IconFile} title={t("courses.documents")} hint="PDF · PPTX · DOCX · MD · TXT" />
                  <label className="mt-5 flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-border-strong bg-muted/40 px-4 py-7 text-center text-sm text-muted-foreground transition-colors hover:border-primary hover:bg-primary-subtle focus-within:border-primary">
                    <IconUpload className="h-6 w-6 text-primary-emphasis" />
                    <span className="font-medium text-foreground">{t("courses.browse")}</span>
                    <input type="file" multiple accept={SUPPORTED_EXTENSIONS.join(",")} className="sr-only" onChange={onPickFiles} />
                  </label>

                  {files.length > 0 && (
                    <>
                      <ul className="mt-3 space-y-2">
                        {files.map((f, i) => (
                          <li key={f.name + i} className="flex items-center gap-2.5 rounded-xl border border-border bg-muted/40 px-3 py-2.5">
                            <IconFile className="h-4 w-4 text-muted-foreground" />
                            <div className="min-w-0 flex-1">
                              <p className="truncate text-sm text-foreground">{f.name}</p>
                              <p className="text-caption text-muted-foreground">{formatSize(f.size)}</p>
                            </div>
                            <button
                              type="button"
                              onClick={() => setFiles((prev) => prev.filter((_, idx) => idx !== i))}
                              aria-label={t("courses.removeFile")}
                              className="grid h-7 w-7 shrink-0 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                            >
                              <IconClose className="h-4 w-4" />
                            </button>
                          </li>
                        ))}
                      </ul>
                      <Button onClick={handleUpload} disabled={uploading} variant="outline" className="mt-3 w-full">
                        {uploading && <IconSpinner className="animate-spin" />}
                        {uploading ? t("courses.indexing") : t("courses.upload")}
                      </Button>
                    </>
                  )}
                </section>
              )}
            </div>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={confirmClearAll}
        title={t("courses.clearAllConfirmTitle")}
        description={t("courses.clearAllConfirmBody", { count: saved.length })}
        confirmLabel={t("courses.clearAllConfirmAction")}
        destructive
        onConfirm={() => void clearAllCourses()}
        onCancel={() => setConfirmClearAll(false)}
      />
    </AppShell>
  );
}
