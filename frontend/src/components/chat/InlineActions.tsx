import { useEffect, useMemo, useState } from "react";
import { IconCheck, IconPaperclip, IconSpinner } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { getCurricula, saveProfile, uploadTranscript, type CurriculumRow } from "@/lib/api";
import { programDisplayName, termDisplayLabel } from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * Small, deterministic actions that appear inside an answer when the server needs something from
 * the student before it can answer: the program and entry term, or the course history. Both use
 * the same endpoints as the Profile and Courses pages and then ask the original question again,
 * so the student never has to leave the chat or retype anything.
 */

const optionClass =
  "flex min-h-[2.75rem] items-center justify-center rounded-xl border border-border bg-background px-3 py-2 text-body-sm font-medium text-foreground transition-[border-color,background-color,transform] duration-fast ease-standard hover:border-primary/50 hover:bg-primary-subtle active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50";

export function ProfileSetupCard({ username, onDone }: { username: string; onDone: () => void }) {
  const { locale, t } = useLocale();
  const [rows, setRows] = useState<CurriculumRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [program, setProgram] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");

  useEffect(() => {
    let cancelled = false;
    getCurricula()
      .then((data) => !cancelled && setRows(data.majors))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  const programs = useMemo(() => {
    const byCode = new Map<string, string>();
    for (const row of rows ?? []) if (!byCode.has(row.program)) byCode.set(row.program, row.program_name);
    return [...byCode.entries()]
      .map(([code, name]) => ({ code, name: programDisplayName(locale, code, name) }))
      .sort((a, b) => a.name.localeCompare(b.name, locale));
  }, [rows, locale]);
  const terms = useMemo(
    () => (rows ?? []).filter((row) => row.program === program).sort((a, b) => b.curriculum_term.localeCompare(a.curriculum_term)),
    [rows, program],
  );

  async function choose(row: CurriculumRow) {
    setState("saving");
    try {
      await saveProfile(username, { major: row.program, degree_code: row.degree_code, curriculum_term: row.curriculum_term });
      setState("saved");
      onDone();
    } catch {
      setState("error");
    }
  }

  if (failed) return <p className="mt-3 text-body-sm text-muted-foreground">{t("onboarding.loadFailed")}</p>;
  if (state === "saved") {
    return (
      <p className="mt-3 flex items-center gap-2 text-body-sm text-secondary-emphasis">
        <IconCheck className="h-4 w-4" strokeWidth={2.5} /> {t("inline.profileSaved")}
      </p>
    );
  }
  return (
    <div className="mt-4 rounded-xl border border-border bg-muted/40 p-3 sm:p-4">
      {!rows ? (
        <p className="flex items-center gap-2 text-body-sm text-muted-foreground">
          <IconSpinner className="h-4 w-4 animate-spin" /> {t("common.loading")}
        </p>
      ) : !program ? (
        <>
          <p className="mb-2.5 text-body-sm font-semibold text-foreground">{t("onboarding.askProgram")}</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {programs.map(({ code, name }) => (
              <button key={code} type="button" className={cn(optionClass, "justify-start gap-2.5 text-left")} onClick={() => setProgram(code)}>
                <span className="font-ledger text-[0.72rem] font-semibold text-primary-emphasis">{code}</span>
                <span className="line-clamp-2 leading-snug">{name}</span>
              </button>
            ))}
          </div>
        </>
      ) : (
        <>
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <p className="text-body-sm font-semibold text-foreground">{t("onboarding.askTerm")}</p>
            <button type="button" onClick={() => setProgram(null)} className="rounded-md px-2 py-1 text-caption font-medium text-muted-foreground hover:bg-muted hover:text-foreground">
              {t("inline.changeProgram")}
            </button>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {terms.map((row) => (
              <button key={row.curriculum_term} type="button" disabled={state === "saving"} className={cn(optionClass, "whitespace-nowrap tabular")} onClick={() => void choose(row)}>
                {termDisplayLabel(locale, row.admit_term_label || row.curriculum_term)}
              </button>
            ))}
          </div>
          {state === "error" && <p className="mt-2 text-body-sm text-destructive">{t("onboarding.saveFailed")}</p>}
        </>
      )}
    </div>
  );
}

export function CourseHistoryCard({ username, onDone }: { username: string; onDone: () => void }) {
  const { t } = useLocale();
  const [state, setState] = useState<
    { kind: "idle" } | { kind: "reading"; name: string } | { kind: "done"; count: number } | { kind: "error"; message: string }
  >({ kind: "idle" });

  async function attach(file: File) {
    setState({ kind: "reading", name: file.name });
    try {
      const result = await uploadTranscript(username, file);
      setState({ kind: "done", count: result.matched_course_codes.length });
      onDone();
    } catch (err) {
      setState({ kind: "error", message: err instanceof Error ? err.message : "" });
    }
  }

  if (state.kind === "done") {
    return (
      <p className="mt-3 flex items-center gap-2 text-body-sm text-secondary-emphasis">
        <IconCheck className="h-4 w-4" strokeWidth={2.5} /> {t("onboarding.transcriptDone", { count: state.count })}
      </p>
    );
  }
  return (
    <div className="mt-4 rounded-xl border border-border bg-muted/40 p-3 sm:p-4">
      <label
        className={cn(
          "flex min-h-[3rem] w-full cursor-pointer items-center justify-center gap-2.5 rounded-xl bg-primary px-4 py-2.5 text-body-sm font-semibold text-primary-foreground shadow-sm transition-[background-color,transform] duration-fast hover:bg-blue-600 active:scale-[0.99] focus-within:ring-2 focus-within:ring-ring focus-within:ring-offset-2",
          state.kind === "reading" && "pointer-events-none opacity-80",
        )}
      >
        {state.kind === "reading" ? <IconSpinner className="h-4 w-4 animate-spin" /> : <IconPaperclip className="h-4 w-4" />}
        {state.kind === "reading" ? t("onboarding.reading") : t("inline.uploadTranscript")}
        <input
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          disabled={state.kind === "reading"}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) void attach(file);
          }}
        />
      </label>
      <p className="mt-2.5 text-center text-caption text-muted-foreground">{t("inline.pasteHint")}</p>
      {state.kind === "error" && <p className="mt-2 text-body-sm text-destructive">{t("onboarding.transcriptFailed", { message: state.message })}</p>}
    </div>
  );
}
