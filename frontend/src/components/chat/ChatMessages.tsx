import { useEffect, useRef, useState } from "react";
import { LogoMark } from "@/components/brand/Logo";
import { IconArrowRight, IconCheck, IconChevronDown, IconCopy, IconDownload, IconMinus, IconReset } from "@/components/icons";
import {
  AuditBlock,
  BlockBoundary,
  CompareBlock,
  DataTableBlock,
  WhatIfBlock,
  coveredTableIds,
  isValidTable,
  renderableView,
} from "@/components/chat/AcademicTables";
import { Link } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";
import { type StructuredContent } from "@/lib/api";
import { useLocale } from "@/contexts/LocaleContext";
import { endedUnanswered, stepLabelKey, type ProgressStep } from "@/lib/progress";
import { describeSourceLinks, type DescribedSource } from "@/lib/sources";
import { CourseHistoryCard, ProfileSetupCard } from "./InlineActions";
import { usePrefersReducedMotion } from "@/hooks/motion";

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: string[];
  /** Official page per cited source, from the server. */
  sourceLinks?: Array<{ source_id: string; url: string | null; course_id?: string | null }>;
  pending?: boolean;
  summary?: string;
  structuredContent?: StructuredContent | null;
  exportLinks?: Record<string, string>;
  /** Live preparation steps reported by the server for this answer (absent for history). */
  steps?: ProgressStep[];
  /** Canonical intent of the answer (from the server's metadata). */
  intent?: string;
  /** The student pressed Stop before the answer was complete. */
  stopped?: boolean;
  /** The request ended without an answer (the content is a plain-language explanation). */
  failed?: boolean;
  /** The student's question this answer replies to (asked again once a missing piece is added). */
  askedQuestion?: string;
  /** The server needs the program and entry term first: show the inline picker. */
  needsProfile?: boolean;
  /** The server needs the course history first: show the transcript card. */
  needsCourseHistory?: boolean;
  /** Short name of the model that answered (shown under the answer). */
  modelLabel?: string;
  /** The chosen model could not answer; asking again may work. */
  retryable?: boolean;
}

interface ChatMessagesProps {
  messages: Message[];
  /** Downloads the degree-audit workbook; offered on graduation-status answers. */
  onExportAudit?: () => void;
  /** Signed-in student; enables the inline profile and transcript actions. */
  username?: string;
  /** Ask a question again (after the student added what the answer was waiting for). */
  onAskAgain?: (question: string) => void;
  /** The program and entry term were saved from inside an answer. */
  onProfileSaved?: () => void;
}

export default function ChatMessages({ messages, onExportAudit, username, onAskAgain, onProfileSaved }: ChatMessagesProps) {
  const endRef = useRef<HTMLDivElement>(null);
  const followRef = useRef(true);
  const countRef = useRef(messages.length);

  // Follow the answer only while the student is at the bottom. Scrolling up to read stops the
  // follow (nothing jumps when the answer completes); a new question always brings the view down.
  useEffect(() => {
    // Whichever element scrolls the chat (column on desktop, page on a phone) reports here.
    const onScroll = (event: Event) => {
      const target = event.target === document ? document.scrollingElement : event.target;
      if (!(target instanceof HTMLElement) || !endRef.current || !target.contains(endRef.current)) return;
      followRef.current = target.scrollHeight - target.scrollTop - target.clientHeight < 96;
    };
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => document.removeEventListener("scroll", onScroll, { capture: true });
  }, []);

  useEffect(() => {
    const asked = messages.length > countRef.current && messages.some((m, i) => i >= countRef.current && m.role === "user");
    countRef.current = messages.length;
    if (asked) followRef.current = true;
    if (followRef.current) endRef.current?.scrollIntoView?.({ behavior: asked ? "smooth" : "auto", block: "end" });
  }, [messages]);

  // The empty state (centered greeting + composer + starters) is owned by ChatPage/EmptyState;
  // this component only renders once there is at least one message.
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-7 px-4 py-6 md:px-8 md:py-10">
      {messages.map((message) => (
        <MessageBubble
          key={message.id}
          message={message}
          onExportAudit={onExportAudit}
          username={username}
          onAskAgain={onAskAgain}
          onProfileSaved={onProfileSaved}
        />
      ))}
      <div ref={endRef} />
    </div>
  );
}

/** Time each preparation step stays on screen before the next one appears. Fast deterministic
 *  answers report all their steps within a few milliseconds; without pacing the student only ever
 *  saw the first one. */
const STEP_MS = 480;
/** The last tick stays visible this long before the steps fold into one line. */
const SETTLE_MS = 360;

/**
 * Reveal the server's steps one at a time. Returns how many steps are visible; `steps.length + 1`
 * means "settled" (every step shown and the answer may open). Reduced motion shows everything.
 */
function usePacedSteps(steps: ProgressStep[], live: boolean, finished: boolean): number {
  const reduced = usePrefersReducedMotion();
  const [shown, setShown] = useState(0);
  const total = steps.length;
  useEffect(() => {
    if (!live || reduced) return;
    if (shown < total) {
      const timer = setTimeout(() => setShown((value) => value + 1), shown === 0 ? 0 : STEP_MS);
      return () => clearTimeout(timer);
    }
    if (shown === total && total > 0 && finished) {
      const timer = setTimeout(() => setShown(total + 1), SETTLE_MS);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [live, reduced, shown, total, finished]);
  if (!live || reduced) return total + 1;
  return Math.min(shown, total + 1);
}

function MessageBubble({
  message,
  onExportAudit,
  username,
  onAskAgain,
  onProfileSaved,
}: {
  message: Message;
  onExportAudit?: () => void;
  username?: string;
  onAskAgain?: (question: string) => void;
  onProfileSaved?: () => void;
}) {
  const isUser = message.role === "user";
  const { t, locale } = useLocale();
  const steps = message.steps ?? [];
  // Only answers produced in this session carry steps; history and stopped/failed answers open
  // immediately.
  const live = !isUser && message.steps !== undefined && !message.stopped && !message.failed;
  const shown = usePacedSteps(steps, live, !message.pending);
  const revealing = live && steps.length > 0 && shown <= steps.length;
  // While the steps are still being revealed the answer waits, unless it is streaming text (then
  // it opens as soon as every step has been shown).
  const holdAnswer = revealing && !(shown >= steps.length && message.pending && message.content);
  const visibleSteps = steps
    .slice(0, Math.max(shown, steps.length ? 1 : 0))
    .map((step, index, list) =>
      // The newest visible step keeps turning until the next one appears; once every step is on
      // screen each shows its real state, so the last tick is seen before the answer opens.
      index === list.length - 1 && shown < steps.length && !step.incomplete ? { ...step, done: false } : step,
    );
  const thinking = Boolean(message.pending && !message.content) || holdAnswer;
  const sources = describeSourceLinks(message.sources ?? [], message.sourceLinks, locale);
  const activeStep = steps.find((step) => !step.done);
  const unanswered = Boolean(message.stopped || message.failed || endedUnanswered(steps));
  const toolView = isUser ? null : renderableView(message.structuredContent ?? undefined);
  const offerAuditExport =
    Boolean(onExportAudit) &&
    !message.pending &&
    !unanswered &&
    message.intent === "graduation_status" &&
    message.structuredContent?.kind === "degree_audit";
  return (
    <div className={`flex animate-rise-in items-start gap-3 ${isUser ? "justify-end" : "justify-start"}`}>
      {/* The assistant speaks with the mark; while it works, the mark turns its pages. The
          student's own bubbles are anchored right, so they need no mirrored avatar. */}
      {!isUser && (
        <span
          aria-hidden="true"
          className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-card shadow-xs ring-1 ring-border max-[419px]:hidden"
        >
          <LogoMark className="h-6 w-6" state={message.pending ? "thinking" : "idle"} title="" />
        </span>
      )}
      <article
        aria-busy={message.pending || undefined}
        className={`min-w-0 text-[0.9375rem] leading-relaxed ${
          isUser
            ? "max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-primary-foreground shadow-sm sm:max-w-[72%]"
            : "min-w-0 flex-1 rounded-2xl rounded-tl-md border border-border bg-card px-4 py-3.5 text-card-foreground shadow-xs max-[419px]:px-3 sm:px-5"
        }`}
      >
        {/* Polite, out-of-band announcements: the current step while waiting, then "answer
            ready". The streamed text itself is never put in a live region. */}
        {!isUser && message.steps && (
          <p role="status" aria-live="polite" className="sr-only">
            {message.pending
              ? activeStep
                ? t(stepLabelKey(activeStep.stage))
                : !message.content
                  ? t("chat.thinking")
                  : ""
              : message.stopped
                ? t("chat.stopped")
                : message.needsProfile || message.needsCourseHistory
                  ? t("chat.stepsNeedInput")
                  : unanswered
                  ? t("chat.stepsUnanswered")
                  : t("chat.answerReady")}
          </p>
        )}
        {thinking && steps.length > 0 ? (
          <ProgressSteps steps={visibleSteps} />
        ) : thinking ? (
          <div className="flex items-center gap-2.5 py-0.5 text-muted-foreground">
            <span>{t("chat.thinking")}</span>
            <span className="thinking-dots inline-flex gap-1 text-primary-emphasis" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
          </div>
        ) : isUser ? (
          <div className="whitespace-pre-wrap">{message.content}</div>
        ) : (
          <div className={live ? "animate-fade-in" : undefined}>
            {(steps.length > 0 || (!message.pending && sources.length > 0)) && (
              <StepsDisclosure
                steps={steps}
                sources={message.pending ? [] : sources}
                stopped={Boolean(message.stopped)}
                failed={Boolean(message.failed)}
                needsInput={Boolean(message.needsProfile || message.needsCourseHistory)}
                pending={Boolean(message.pending)}
              />
            )}
            {message.stopped && steps.length === 0 && !message.content && (
              <p className="flex items-center gap-2 text-muted-foreground">
                <NeutralGlyph />
                {t("chat.stopped")}
              </p>
            )}
            {/* A what-if or comparison answer is drawn from the tool's numbers (headline, table,
                assumption); its prose duplicate stays in the payload for history and copy. */}
            {!toolView && <MarkdownMessage content={withoutEmbeddedSummary(message.content, message.summary)} />}
            {message.pending && !toolView && (
              <span
                className="ml-1 inline-block h-4 w-0.5 animate-pulse rounded bg-accent align-middle"
                aria-label={t("chat.writing")}
              />
            )}
            {message.structuredContent && (
              <StructuredSections
                content={message.structuredContent}
                lead={Boolean(toolView)}
                auditExportElsewhere={offerAuditExport}
              />
            )}
            {!message.pending && username && message.needsProfile && (
              <ProfileSetupCard
                username={username}
                onDone={() => {
                  onProfileSaved?.();
                  askAgainSoon(message, onAskAgain);
                }}
              />
            )}
            {!message.pending && username && message.needsCourseHistory && !message.needsProfile && (
              <CourseHistoryCard username={username} onDone={() => askAgainSoon(message, onAskAgain)} />
            )}
            {offerAuditExport && (
              <button
                type="button"
                onClick={onExportAudit}
                className="mt-3 inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs font-semibold text-primary-emphasis transition-colors hover:bg-primary-subtle"
              >
                <IconDownload className="h-3.5 w-3.5" />
                {t("chat.auditExcel")}
              </button>
            )}
            {/* Closing summary, written directly with no "Kısa Özet" heading. Export buttons live
                on each table (top-right), never appended to the message. */}
            {!message.pending && message.retryable && message.askedQuestion && onAskAgain && (
              <button
                type="button"
                onClick={() => onAskAgain(message.askedQuestion as string)}
                className="mt-3 inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-border px-3.5 py-2 text-sm font-semibold text-primary-emphasis transition-colors hover:bg-primary-subtle"
              >
                <IconReset className="h-4 w-4" />
                {t("chat.retry")}
              </button>
            )}
            {!message.pending && visibleSummary(message.content, message.summary) && (
              <section className="mt-5 border-t border-border pt-4">
                <p className="leading-relaxed text-muted-foreground">{visibleSummary(message.content, message.summary)}</p>
              </section>
            )}
            {!message.pending && message.modelLabel && !message.failed && (
              <p className="mt-3 text-caption text-muted-foreground">{t("model.answeredBy", { model: message.modelLabel })}</p>
            )}
          </div>
        )}

      </article>
    </div>
  );
}

/** Once the missing piece is saved, the original question is asked again after a short beat, so
 *  the student sees the confirmation before the new answer starts. */
function askAgainSoon(message: Message, onAskAgain?: (question: string) => void) {
  const question = message.askedQuestion;
  if (!question || !onAskAgain) return;
  window.setTimeout(() => onAskAgain(question), 700);
}

/**
 * The answer's preparation, as it happens: finished steps carry a check, the running step has a
 * small turning ring and a soft shimmer. Rows rise in as the server reports them. Reduced motion
 * stops the ring and the shimmer (global rule in index.css) and keeps every row in place.
 */
function ProgressSteps({ steps }: { steps: ProgressStep[] }) {
  const { t } = useLocale();
  return (
    <ol aria-label={t("chat.stepsTitle")} className="space-y-2 py-0.5">
      {steps.map((step) => (
        <li key={step.stage} className="flex animate-rise-in items-center gap-2.5 text-[0.9375rem]">
          <StepGlyph done={step.done} incomplete={step.incomplete} />
          <span className={step.done ? "text-muted-foreground" : "text-shimmer font-medium"}>{t(stepLabelKey(step.stage))}</span>
        </li>
      ))}
    </ol>
  );
}

/** Neutral mark for a step that did not complete: no tick, no alarm colour. */
function NeutralGlyph() {
  return (
    <span aria-hidden="true" className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-muted text-muted-foreground">
      <IconMinus className="h-3 w-3" strokeWidth={2.75} />
    </span>
  );
}

function StepGlyph({ done, incomplete }: { done: boolean; incomplete?: boolean }) {
  if (incomplete) return <NeutralGlyph />;
  if (done) {
    return (
      <span aria-hidden="true" className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-secondary-subtle text-secondary-emphasis">
        <IconCheck className="h-3 w-3" strokeWidth={2.75} />
      </span>
    );
  }
  return (
    <span aria-hidden="true" className="relative grid h-5 w-5 shrink-0 place-items-center">
      <span className="absolute inset-0 animate-spin rounded-full border-2 border-primary/20 border-t-primary [animation-duration:900ms]" />
      <span className="h-1.5 w-1.5 rounded-full bg-primary" />
    </span>
  );
}

/** Once the answer arrives, the steps fold into one line the student can open. The line tells
 *  the truth about the outcome: "Prepared in N steps" only when an answer was given; otherwise
 *  "Couldn't prepare an answer" or "Stopped", with a neutral mark instead of a tick. */
function StepsDisclosure({
  steps,
  sources,
  stopped,
  failed,
  needsInput = false,
  pending = false,
}: {
  steps: ProgressStep[];
  sources: DescribedSource[];
  stopped: boolean;
  failed: boolean;
  /** The answer is waiting for the program/term or course history: not a failure. */
  needsInput?: boolean;
  /** The final payload has not arrived yet, so the outcome is not known: no "couldn't answer". */
  pending?: boolean;
}) {
  const { t } = useLocale();
  const unanswered = stopped || failed || (!pending && endedUnanswered(steps));
  const summary = stopped
    ? t("chat.stopped")
    : needsInput
      ? t("chat.stepsNeedInput")
    : unanswered
      ? t("chat.stepsUnanswered")
      : steps.length === 0
        ? t("chat.sourcesSummary", { count: sources.length })
        : steps.length === 1
          ? t("chat.stepsSummaryOne")
          : t("chat.stepsSummary", { count: steps.length });
  return (
    <details className="group mb-3 border-b border-border pb-2.5">
      <summary className="-mx-1 inline-flex min-h-[32px] cursor-pointer list-none items-center gap-1.5 rounded-lg px-1 text-caption font-medium text-muted-foreground transition-colors duration-fast hover:text-foreground [&::-webkit-details-marker]:hidden">
        {unanswered ? (
          <IconMinus className="h-3.5 w-3.5" strokeWidth={2.5} />
        ) : (
          <IconCheck className="h-3.5 w-3.5 text-secondary-emphasis" strokeWidth={2.5} />
        )}
        {summary}
        <IconChevronDown className="h-3.5 w-3.5 transition-transform duration-base ease-standard group-open:rotate-180" />
      </summary>
      <ol aria-label={t("chat.stepsTitle")} className="mt-2 space-y-1.5 pb-0.5">
        {steps.map((step) => (
          <li key={step.stage} className="flex items-center gap-2.5 text-body-sm text-muted-foreground">
            <StepGlyph done incomplete={step.incomplete} />
            {t(stepLabelKey(step.stage))}
            {step.incomplete && <span className="sr-only">({t("chat.stepIncomplete")})</span>}
          </li>
        ))}
      </ol>
      {sources.length > 0 && (
        <div className="mt-3 pb-0.5">
          <p className="text-caption font-medium text-muted-foreground">{t("chat.sourcesTitle")}</p>
          <ul className="mt-1.5 space-y-1">
            {sources.map((source) => (
              <li key={`${source.label}|${source.url ?? ""}`} className="flex gap-2 text-body-sm text-muted-foreground">
                <span aria-hidden="true" className="mt-[0.55em] h-1 w-1 shrink-0 rounded-full bg-muted-foreground/60" />
                {source.url ? (
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline decoration-muted-foreground/40 underline-offset-2 hover:text-foreground hover:decoration-foreground"
                  >
                    {source.label}
                  </a>
                ) : (
                  source.label
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </details>
  );
}

function withoutEmbeddedSummary(content: string, summary?: string) {
  if (!summary) return content;
  const match = content.match(/\n#{1,6}\s*(?:Kısa Özet|Kisa Ozet|Short Summary)\s*\n/i);
  return match?.index == null ? content : content.slice(0, match.index).trimEnd();
}

function plainText(value: string) {
  return value
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/^\s*(?:#{1,6}|[-*+]|\d+\.)\s*/gm, "")
    .replace(/\[(.*?)\]\([^)]*\)/g, "$1")
    .replace(/[`*_>#.,:;!?()[\]{}"“”'’—–-]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

function visibleSummary(content: string, summary?: string) {
  if (!summary) return "";
  const summaryText = plainText(summary);
  if (!summaryText) return "";
  const bodyText = plainText(withoutEmbeddedSummary(content, summary));
  if (bodyText === summaryText || bodyText.includes(summaryText) || bodyText.endsWith(summaryText)) return "";
  const summaryTokens = summaryText.split(/\s+/).filter((token) => token.length >= 3 || /^\d{3,5}$/.test(token));
  if (summaryTokens.length < 4) return "";
  const bodyTokens = new Set(bodyText.split(/\s+/));
  const overlap = summaryTokens.filter((token) => bodyTokens.has(token)).length / summaryTokens.length;
  if (overlap >= 0.78) return "";
  return summary;
}

function StructuredSections({
  content,
  lead = false,
  auditExportElsewhere = false,
}: {
  content: StructuredContent;
  /** The block is the answer itself (no prose above it), so it carries no divider. */
  lead?: boolean;
  /** The graduation answer already offers its own workbook download. */
  auditExportElsewhere?: boolean;
}) {
  const { t } = useLocale();
  // A table that does not follow the StructuredTable contract (keyed columns + rows) is skipped
  // rather than crashing the whole conversation view; each block also has its own boundary.
  const view = renderableView(content);
  const covered = coveredTableIds(content);
  const tables = (content.tables ?? []).filter(isValidTable);
  const rest = tables.filter((table) => !covered.has(table.id));
  const audit = !view && content.kind === "degree_audit" && covered.size > 0;
  const crns = content.crns ?? [];
  if (!view && !audit && rest.length === 0 && crns.length === 0 && content.kind !== "course_schedule") return null;
  return (
    <div className={`min-w-0 space-y-5 ${lead ? "mt-1" : "mt-5 border-t border-border pt-4"}`}>
      {view?.type === "whatif" && (
        <BlockBoundary>
          <WhatIfBlock view={view} tables={tables} />
        </BlockBoundary>
      )}
      {view?.type === "compare" && (
        <BlockBoundary>
          <CompareBlock view={view} tables={tables} />
        </BlockBoundary>
      )}
      {audit && (
        <BlockBoundary>
          <AuditBlock content={content} exportable={!auditExportElsewhere} />
        </BlockBoundary>
      )}
      {rest.map((table) => (
        <BlockBoundary key={table.id}>
          <DataTableBlock table={table} />
        </BlockBoundary>
      ))}
      {crns.length > 0 && <CopyCrns crns={crns} />}
      {content.kind === "course_schedule" && (
        <Link
          to="/schedule"
          className="group inline-flex items-center gap-1.5 rounded-xl bg-primary px-3.5 py-2 text-xs font-semibold text-primary-foreground shadow-sm transition-[background-color,transform] hover:bg-blue-600 active:scale-[0.98]"
        >
          {t("chat.scheduleOpen")}
          <IconArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
        </Link>
      )}
    </div>
  );
}

/** "Copy CRNs" — one click puts the schedule's registration CRNs on the clipboard. */
function CopyCrns({ crns }: { crns: string[] }) {
  const { t } = useLocale();
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(crns.join(" "));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard blocked — no-op */
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={copy}
        className="flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-semibold text-primary-emphasis transition-colors hover:bg-primary-subtle"
      >
        {copied ? <IconCheck className="h-3.5 w-3.5" /> : <IconCopy className="h-3.5 w-3.5" />}
        {copied ? t("chat.copied") : t("chat.copyCrns")}
      </button>
      <span className="font-ledger text-[11px] text-muted-foreground">{crns.join(" ")}</span>
    </div>
  );
}

function MarkdownMessage({ content }: { content: string }) {
  return (
    <div className="advisu-markdown space-y-2">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          h2: ({ children }) => (
            <h2 className="mt-5 border-t border-border pt-4 font-display text-title text-foreground">
              {children}
            </h2>
          ),
          h3: ({ children }) => <h3 className="mt-3 font-display font-semibold">{children}</h3>,
          a: ({ children, href }) => (
            <a href={href} target="_blank" rel="noreferrer" className="font-medium text-primary-emphasis underline decoration-primary/30 underline-offset-4 hover:decoration-primary">
              {children}
            </a>
          ),
          p: ({ children }) => <p className="leading-relaxed">{children}</p>,
          strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
          ul: ({ children }) => <ul className="ml-5 list-disc space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="ml-5 list-decimal space-y-1">{children}</ol>,
          li: ({ children }) => <li className="pl-1">{children}</li>,
          table: ({ children }) => (
            <div className="my-3 overflow-x-auto rounded-xl border border-border">
              <table className="w-full border-collapse text-xs">{children}</table>
            </div>
          ),
          thead: ({ children }) => <thead className="bg-muted/70">{children}</thead>,
          th: ({ children }) => <th className="px-3 py-2 text-left font-semibold">{children}</th>,
          td: ({ children }) => <td className="border-t border-border px-3 py-2">{children}</td>,
          code: ({ children }) => (
            <code className="rounded bg-muted px-1.5 py-0.5 text-[0.85em] text-primary-emphasis">
              {children}
            </code>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
