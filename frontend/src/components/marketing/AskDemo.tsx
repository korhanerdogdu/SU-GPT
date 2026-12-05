import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUp } from "lucide-react";
import { useLocale } from "@/contexts/LocaleContext";
import { sampleQuestions } from "@/lib/sample-questions";

/**
 * The product's own composer, typing the questions students actually bring. Shared by the
 * landing page and the sign-in screen: showing a question being asked says more about the
 * product than a description of it.
 */

const TYPE_MS = 42;
const DELETE_MS = 18;
const HOLD_MS = 2000;

/** Types one question, holds it, clears it, moves to the next. Cycles forever. */
function useTypedQuestion(questions: readonly string[], enabled: boolean) {
  const [index, setIndex] = useState(0);
  const [text, setText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const timer = useRef<number>();

  // Restart cleanly when the interface language changes mid-cycle.
  useEffect(() => {
    setIndex(0);
    setText("");
    setDeleting(false);
  }, [questions]);

  useEffect(() => {
    if (!enabled) {
      setText(questions[index] ?? "");
      return;
    }
    const target = questions[index] ?? "";

    if (!deleting && text === target) {
      timer.current = window.setTimeout(() => setDeleting(true), HOLD_MS);
    } else if (deleting && text === "") {
      setDeleting(false);
      setIndex((current) => (current + 1) % questions.length);
    } else {
      timer.current = window.setTimeout(
        () =>
          setText((current) =>
            deleting ? current.slice(0, -1) : target.slice(0, current.length + 1),
          ),
        deleting ? DELETE_MS : TYPE_MS,
      );
    }
    return () => window.clearTimeout(timer.current);
  }, [text, deleting, index, questions, enabled]);

  // Reduced motion: no typing, just swap the whole question on a slow timer.
  useEffect(() => {
    if (enabled) return;
    const id = window.setInterval(
      () => setIndex((current) => (current + 1) % questions.length),
      5000,
    );
    return () => window.clearInterval(id);
  }, [enabled, questions.length]);

  return { text, index };
}

function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(
    () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false,
  );
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

/** The signature: the product's own composer, asking the product's own questions. */
export default function AskDemo() {
  const { locale, t } = useLocale();
  const reduced = usePrefersReducedMotion();
  const questions = useMemo(() => sampleQuestions(locale), [locale]);
  const { text, index } = useTypedQuestion(questions, !reduced);
  const upNext = useMemo(
    () => [1, 2].map((step) => questions[(index + step) % questions.length]),
    [questions, index],
  );

  return (
    <div className="w-full max-w-xl">
      <p className="font-ledger text-[0.68rem] uppercase tracking-[0.18em] text-muted-foreground">
        {t("login.askLabel")}
      </p>

      <div className="mt-3 flex items-center gap-3 rounded-2xl border border-border bg-card px-4 py-3.5 shadow-lg shadow-black/5">
        <p className="flex min-h-[2.75rem] min-w-0 flex-1 items-center text-[1.02rem] leading-snug text-foreground">
          {text}
          <span
            aria-hidden="true"
            className="ml-[3px] inline-block h-[1.15em] w-[2px] translate-y-[0.22em] bg-brand-amber motion-safe:animate-pulse"
          />
        </p>
        <span
          aria-hidden="true"
          className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-primary text-primary-foreground"
        >
          <ArrowUp className="h-4 w-4" />
        </span>
      </div>

      {/* Position in the cycle, then the two questions queued up next. The chips are part of the
          same mock as the composer — deliberately not buttons, because nothing here can be
          clicked until you are signed in, and a control that does nothing is worse than a label. */}
      <div className="mt-4 flex items-center gap-1.5" aria-hidden="true">
        {questions.map((question, dot) => (
          <span
            key={question}
            className={`h-[3px] rounded-full transition-all duration-300 ${
              dot === index ? "w-6 bg-brand-amber" : "w-2.5 bg-border"
            }`}
          />
        ))}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2" aria-hidden="true">
        {upNext.map((question) => (
          <span
            key={question}
            className="max-w-full truncate rounded-full border border-border bg-card/60 px-3 py-1.5 text-[0.78rem] text-muted-foreground backdrop-blur-sm"
          >
            {question}
          </span>
        ))}
      </div>

      {/* The live region carries the whole question, so a screen reader never reads a half-typed
          string letter by letter. */}
      <p className="sr-only" aria-live="polite">
        {questions[index]}
      </p>
    </div>
  );
}

