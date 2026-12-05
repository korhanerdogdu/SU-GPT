import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { LogoMark } from "@/components/brand/Logo";
import {
  IconArrowRight,
  IconArrowUpRight,
  IconAudit,
  IconCalendar,
  IconCheck,
  IconListCheck,
  IconPaperclip,
  IconSpinner,
} from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { getCurricula, saveProfile, uploadTranscript, type CurriculumRow } from "@/lib/api";
import {
  greetingName,
  localizedContent,
  programDisplayName,
  termDisplayLabel,
} from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * First-run onboarding inside the chat: three short questions rendered as assistant turns with
 * answer chips. It is plain UI over existing endpoints — no model call, nothing counted against
 * the daily allowance, nothing stored beyond what the profile and transcript endpoints already
 * store. Any typed question in the composer below leaves onboarding and starts the real chat.
 *
 *   1. program      GET /curricula/            -> chips
 *   2. entry term   (rows of that program)     -> PUT /users/{u}/profile
 *   3. transcript   POST /users/{u}/transcript -> or "skip for now"
 *   then three starter questions.
 */

type Step = "program" | "term" | "transcript" | "ready";
const STEPS: Step[] = ["program", "term", "transcript"];
const STARTER_ICONS = [IconAudit, IconCalendar, IconListCheck];
const UNLISTED = "__unlisted__";

interface Props {
  username: string;
  onSend: (text: string) => void;
  /** Called once the profile is saved so the page can drop its "complete your profile" notice. */
  onProfileSaved: () => void;
  /** "I'll do this later": show the regular empty state instead. */
  onDismiss: () => void;
  disabled?: boolean;
}

function AssistantTurn({ children, pending = false }: { children: ReactNode; pending?: boolean }) {
  return (
    <div className="flex animate-rise-in items-start gap-3">
      <span aria-hidden="true" className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-card shadow-xs ring-1 ring-border">
        <LogoMark className="h-6 w-6" state={pending ? "thinking" : "idle"} title="" />
      </span>
      <div className="min-w-0 flex-1 space-y-1.5 rounded-2xl rounded-tl-md border border-border bg-card px-4 py-3.5 text-[0.9375rem] leading-relaxed text-card-foreground shadow-xs sm:px-5">
        {children}
      </div>
    </div>
  );
}

function UserTurn({ children }: { children: ReactNode }) {
  return (
    <div className="flex animate-rise-in justify-end">
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-[0.9375rem] leading-relaxed text-primary-foreground shadow-sm sm:max-w-[72%]">
        {children}
      </p>
    </div>
  );
}

/** Answer options sit under the assistant turn, indented to its text, in an even grid. */
function Choices({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid animate-rise-in gap-2 pl-12 [animation-delay:80ms]", className)}>{children}</div>;
}

const chipClass =
  "group flex min-h-[3rem] w-full items-center gap-3 rounded-xl border border-border bg-card px-3 py-2.5 text-left shadow-xs transition-[transform,box-shadow,border-color] duration-base ease-standard hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md active:translate-y-0 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-50";

/** In a two-column grid, an odd last option spans the row instead of sitting alone. */
const noOrphan = "[&:last-child:nth-child(odd)]:col-span-2";
const noOrphanOnPhone = "max-sm:[&:last-child:nth-child(odd)]:col-span-2";

const badgeClass =
  "grid h-8 min-w-[2.25rem] shrink-0 place-items-center rounded-lg bg-primary-subtle px-1.5 font-ledger text-[0.7rem] font-semibold text-primary-emphasis transition-colors duration-base group-hover:bg-primary group-hover:text-primary-foreground";

function Thinking() {
  const { t } = useLocale();
  return (
    <span role="status" className="flex items-center gap-2.5 text-muted-foreground">
      <span className="sr-only">{t("common.loading")}</span>
      <span className="thinking-dots inline-flex gap-1 text-primary-emphasis" aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
    </span>
  );
}

export default function Onboarding({ username, onSend, onProfileSaved, onDismiss, disabled }: Props) {
  const { locale, t } = useLocale();
  const [rows, setRows] = useState<CurriculumRow[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [step, setStep] = useState<Step>("program");
  const [program, setProgram] = useState<string | null>(null);
  const [term, setTerm] = useState<CurriculumRow | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const [transcript, setTranscript] = useState<
    { state: "idle" } | { state: "reading"; name: string } | { state: "done"; name: string; count: number } | { state: "failed"; name: string; message: string } | { state: "skipped" }
  >({ state: "idle" });
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    getCurricula()
      .then((data) => !cancelled && setRows(data.majors))
      .catch(() => !cancelled && setLoadFailed(true));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [step, rows, saving, saveFailed, transcript]);

  const programs = useMemo(() => {
    const byCode = new Map<string, string>();
    for (const row of rows ?? []) if (!byCode.has(row.program)) byCode.set(row.program, row.program_name);
    return [...byCode.entries()]
      .map(([code, name]) => ({ code, name: programDisplayName(locale, code, name) }))
      .sort((a, b) => a.name.localeCompare(b.name, locale));
  }, [rows, locale]);

  const terms = useMemo(
    () =>
      (rows ?? [])
        .filter((row) => row.program === program)
        .sort((a, b) => b.curriculum_term.localeCompare(a.curriculum_term)),
    [rows, program],
  );

  const starters = localizedContent.starters(locale).slice(0, 3);
  const name = greetingName(locale, username);
  const stepIndex = step === "ready" ? STEPS.length : STEPS.indexOf(step);

  async function chooseTerm(row: CurriculumRow) {
    setTerm(row);
    setSaving(true);
    setSaveFailed(false);
    try {
      await saveProfile(username, {
        major: row.program,
        degree_code: row.degree_code,
        curriculum_term: row.curriculum_term,
      });
      onProfileSaved();
      setStep("transcript");
    } catch {
      setSaveFailed(true);
    } finally {
      setSaving(false);
    }
  }

  async function attach(file: File) {
    setTranscript({ state: "reading", name: file.name });
    try {
      const result = await uploadTranscript(username, file);
      setTranscript({ state: "done", name: file.name, count: result.matched_course_codes.length });
    } catch (err) {
      setTranscript({ state: "failed", name: file.name, message: err instanceof Error ? err.message : "" });
    }
    setStep("ready");
  }

  const programLabel =
    program === UNLISTED ? t("onboarding.programUnlisted") : programs.find((p) => p.code === program)?.name ?? program;

  return (
    <section aria-label={t("onboarding.label")} className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-4 py-6 md:px-8 md:py-10">
      {/* Progress: three quiet segments and a way out. */}
      <div className="flex items-center gap-3">
        <div className="flex flex-1 items-center gap-1.5" aria-hidden="true">
          {STEPS.map((s, index) => (
            <span
              key={s}
              className={cn(
                "h-1.5 flex-1 rounded-full transition-colors duration-slow",
                index < stepIndex ? "bg-secondary" : index === stepIndex ? "bg-primary" : "bg-muted",
              )}
            />
          ))}
        </div>
        <p className="font-ledger text-[0.7rem] text-muted-foreground" aria-live="polite">
          {step === "ready" ? <IconCheck className="h-4 w-4 text-secondary-emphasis" strokeWidth={2.5} /> : t("onboarding.progress", { step: stepIndex + 1, total: STEPS.length })}
        </p>
        {step !== "ready" && (
          <button
            type="button"
            onClick={onDismiss}
            className="rounded-lg px-2 py-1 text-caption font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            {t("onboarding.later")}
          </button>
        )}
      </div>

      {/* 1 · program */}
      <AssistantTurn pending={!rows && !loadFailed}>
        <p>{t("onboarding.intro", { suffix: name ? `, ${name}` : "" })}</p>
        <p className="font-semibold">{t("onboarding.askProgram")}</p>
      </AssistantTurn>
      {loadFailed && (
        <AssistantTurn>
          <p>{t("onboarding.loadFailed")}</p>
          <Link to="/profile" className="inline-flex items-center gap-1 text-body-sm font-semibold text-primary-emphasis hover:underline">
            {t("chat.openProfile")} <IconArrowRight className="h-3.5 w-3.5" />
          </Link>
        </AssistantTurn>
      )}
      {!rows && !loadFailed && (
        <div className="pl-12">
          <Thinking />
        </div>
      )}
      {rows && step === "program" && (
        <Choices className="grid-cols-2">
          {programs.map(({ code, name: label }) => (
            <button
              key={code}
              type="button"
              className={cn(chipClass, noOrphan)}
              onClick={() => {
                setProgram(code);
                setStep("term");
              }}
            >
              <span className={badgeClass}>{code}</span>
              <span className="line-clamp-2 text-body-sm font-medium leading-snug text-foreground">{label}</span>
            </button>
          ))}
          <button
            type="button"
            className={cn(chipClass, noOrphan)}
            onClick={() => {
              setProgram(UNLISTED);
              setStep("ready");
            }}
          >
            <span className={cn(badgeClass, "bg-muted text-muted-foreground")}>?</span>
            <span className="line-clamp-2 text-body-sm font-medium leading-snug text-muted-foreground">{t("onboarding.programUnlisted")}</span>
          </button>
        </Choices>
      )}

      {program && <UserTurn>{programLabel}</UserTurn>}
      {program === UNLISTED && (
        <AssistantTurn>
          <p>{t("onboarding.unlistedReply")}</p>
        </AssistantTurn>
      )}

      {/* 2 · entry term */}
      {program && program !== UNLISTED && (
        <AssistantTurn>
          <p className="font-semibold">{t("onboarding.askTerm")}</p>
          <p className="text-body-sm text-muted-foreground">{t("onboarding.termHint")}</p>
        </AssistantTurn>
      )}
      {step === "term" && !saving && (
        <Choices className="grid-cols-2 sm:grid-cols-4">
          {terms.map((row) => (
            <button key={row.curriculum_term} type="button" className={cn(chipClass, noOrphanOnPhone, "justify-center text-center")} onClick={() => void chooseTerm(row)}>
              <span className="text-body-sm font-semibold tabular text-foreground">{termDisplayLabel(locale, row.admit_term_label || row.curriculum_term)}</span>
            </button>
          ))}
        </Choices>
      )}
      {term && <UserTurn>{termDisplayLabel(locale, term.admit_term_label || term.curriculum_term)}</UserTurn>}
      {saving && (
        <AssistantTurn pending>
          <p className="text-muted-foreground">{t("onboarding.saving")}</p>
        </AssistantTurn>
      )}
      {saveFailed && (
        <AssistantTurn>
          <p>{t("onboarding.saveFailed")}</p>
        </AssistantTurn>
      )}

      {/* 3 · transcript */}
      {term && !saving && !saveFailed && (
        <AssistantTurn>
          <p>{t("onboarding.saved")}</p>
          <p className="font-semibold">{t("onboarding.askTranscript")}</p>
        </AssistantTurn>
      )}
      {step === "transcript" && transcript.state === "idle" && (
        <Choices className="grid-cols-2">
          <label className={cn(chipClass, "cursor-pointer border-primary/40 bg-primary-subtle focus-within:ring-2 focus-within:ring-ring")}>
            <span className={cn(badgeClass, "bg-primary text-primary-foreground")}>
              <IconPaperclip className="h-4 w-4" />
            </span>
            <span className="min-w-0">
              <span className="block text-body-sm font-semibold text-foreground">{t("onboarding.attach")}</span>
              <span className="block truncate text-caption text-muted-foreground">{t("onboarding.attachHint")}</span>
            </span>
            <input
              type="file"
              accept="application/pdf,.pdf"
              className="sr-only"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void attach(file);
              }}
            />
          </label>
          <button
            type="button"
            className={cn(chipClass, "justify-center")}
            onClick={() => {
              setTranscript({ state: "skipped" });
              setStep("ready");
            }}
          >
            <span className="text-body-sm font-medium text-muted-foreground">{t("onboarding.skip")}</span>
          </button>
        </Choices>
      )}
      {transcript.state === "skipped" && <UserTurn>{t("onboarding.skip")}</UserTurn>}
      {(transcript.state === "reading" || transcript.state === "done" || transcript.state === "failed") && (
        <UserTurn>{t("chat.transcriptAttached", { filename: transcript.name })}</UserTurn>
      )}
      {transcript.state === "reading" && (
        <AssistantTurn pending>
          <p className="flex items-center gap-2 text-muted-foreground">
            <IconSpinner className="h-4 w-4 animate-spin" /> {t("onboarding.reading")}
          </p>
        </AssistantTurn>
      )}
      {transcript.state === "done" && (
        <AssistantTurn>
          <p>{t("onboarding.transcriptDone", { count: transcript.count })}</p>
        </AssistantTurn>
      )}
      {transcript.state === "failed" && (
        <AssistantTurn>
          <p>{t("onboarding.transcriptFailed", { message: transcript.message })}</p>
        </AssistantTurn>
      )}

      {/* Ready: three starters, one equal row. */}
      {step === "ready" && (
        <>
          <AssistantTurn>
            <p className="font-semibold">{t("onboarding.ready")}</p>
          </AssistantTurn>
          <Choices className="sm:grid-cols-3">
            {starters.map(([label, prompt], index) => {
              const Icon = STARTER_ICONS[index];
              return (
                <button key={label} type="button" className={chipClass} disabled={disabled} onClick={() => onSend(prompt)}>
                  <span className={badgeClass}>
                    <Icon className="h-4 w-4" />
                  </span>
                  <span className="flex-1 text-body-sm font-medium leading-snug text-foreground">{label}</span>
                  <IconArrowUpRight className="h-4 w-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
                </button>
              );
            })}
          </Choices>
        </>
      )}
      <div ref={endRef} />
    </section>
  );
}
