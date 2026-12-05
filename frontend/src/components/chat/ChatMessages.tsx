import { useEffect, useRef, useState } from "react";
import { LogoMark } from "@/components/brand/Logo";
import { IconArrowRight, IconCheck, IconChevronDown, IconCopy, IconDownload, IconFileCode, IconMinus } from "@/components/icons";
import { Link } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";
import { type StructuredContent, type StructuredTable } from "@/lib/api";
import { useLocale } from "@/contexts/LocaleContext";
import { endedUnanswered, stepLabelKey, type ProgressStep } from "@/lib/progress";

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: string[];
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
}

interface ChatMessagesProps {
  messages: Message[];
  showSources: boolean;
  /** Downloads the degree-audit workbook; offered on graduation-status answers. */
  onExportAudit?: () => void;
}

export default function ChatMessages({ messages, showSources, onExportAudit }: ChatMessagesProps) {
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  // The empty state (centered greeting + composer + starters) is owned by ChatPage/EmptyState;
  // this component only renders once there is at least one message.
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-7 px-4 py-6 md:px-8 md:py-10">
      {messages.map((message) => (
        <MessageBubble key={message.id} message={message} showSources={showSources} onExportAudit={onExportAudit} />
      ))}
      <div ref={endRef} />
    </div>
  );
}

function MessageBubble({
  message,
  showSources,
  onExportAudit,
}: {
  message: Message;
  showSources: boolean;
  onExportAudit?: () => void;
}) {
  const isUser = message.role === "user";
  const { t } = useLocale();
  const thinking = Boolean(message.pending && !message.content);
  const steps = message.steps ?? [];
  const activeStep = steps.find((step) => !step.done);
  const unanswered = Boolean(message.stopped || message.failed || endedUnanswered(steps));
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
          className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-card shadow-xs ring-1 ring-border"
        >
          <LogoMark className="h-6 w-6" state={message.pending ? "thinking" : "idle"} title="" />
        </span>
      )}
      <article
        aria-busy={message.pending || undefined}
        className={`min-w-0 text-[0.9375rem] leading-relaxed ${
          isUser
            ? "max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-primary-foreground shadow-sm sm:max-w-[72%]"
            : "flex-1 rounded-2xl rounded-tl-md border border-border bg-card px-4 py-3.5 text-card-foreground shadow-xs sm:px-5"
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
                : unanswered
                  ? t("chat.stepsUnanswered")
                  : t("chat.answerReady")}
          </p>
        )}
        {thinking && steps.length > 0 ? (
          <ProgressSteps steps={steps} />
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
          <>
            {steps.length > 0 && <StepsDisclosure steps={steps} stopped={Boolean(message.stopped)} failed={Boolean(message.failed)} />}
            {message.stopped && steps.length === 0 && !message.content && (
              <p className="flex items-center gap-2 text-muted-foreground">
                <NeutralGlyph />
                {t("chat.stopped")}
              </p>
            )}
            <MarkdownMessage content={withoutEmbeddedSummary(message.content, message.summary)} />
            {message.pending && (
              <span
                className="ml-1 inline-block h-4 w-0.5 animate-pulse rounded bg-accent align-middle"
                aria-label={t("chat.writing")}
              />
            )}
            {message.structuredContent && (
              <StructuredSections content={message.structuredContent} />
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
            {!message.pending && visibleSummary(message.content, message.summary) && (
              <section className="mt-5 border-t border-border pt-4">
                <p className="leading-relaxed text-muted-foreground">{visibleSummary(message.content, message.summary)}</p>
              </section>
            )}
          </>
        )}

        {!message.pending &&
          showSources &&
          message.sources &&
          message.sources.length > 0 && (
            <details className="mt-4 border-t border-border pt-3">
              <summary className="inline-flex cursor-pointer items-center gap-1.5 rounded-md text-caption font-medium text-muted-foreground hover:text-foreground">
                <IconFileCode className="h-3.5 w-3.5" />
                {t("chat.sources", { count: message.sources.length })}
              </summary>
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {message.sources.map((source, index) => (
                  <li
                    key={`${source}-${index}`}
                    className="rounded-md border border-border bg-muted px-2 py-1 font-ledger text-[11px] text-muted-foreground"
                  >
                    {source}
                  </li>
                ))}
              </ul>
            </details>
          )}
      </article>
    </div>
  );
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
function StepsDisclosure({ steps, stopped, failed }: { steps: ProgressStep[]; stopped: boolean; failed: boolean }) {
  const { t } = useLocale();
  const unanswered = stopped || failed || endedUnanswered(steps);
  const summary = stopped
    ? t("chat.stopped")
    : unanswered
      ? t("chat.stepsUnanswered")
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

function StructuredSections({ content }: { content: StructuredContent }) {
  const { t } = useLocale();
  const tables = content.tables ?? [];
  if (tables.length === 0) return null;
  const crns = content.crns ?? [];
  return (
    <div className="mt-5 space-y-4 border-t border-border pt-4">
      {tables.map((table) => (
        <StructuredTableView key={table.id} table={table} />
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

function StructuredTableView({ table }: { table: StructuredTable }) {
  const { t } = useLocale();
  function downloadCsv() {
    const escape = (value: unknown) => `"${String(value ?? "").split('"').join('""')}"`;
    const lines = [
      table.columns.map((column) => escape(column.label)).join(","),
      ...table.rows.map((row) =>
        table.columns.map((column) => escape(row[column.key])).join(","),
      ),
    ];
    const blob = new Blob(["\ufeff", lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${table.id}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function downloadXlsx() {
    // The spreadsheet writer is ~400 KB; load it only when someone actually exports.
    const XLSX = await import("xlsx");
    const header = table.columns.map((column) => column.label);
    const body = table.rows.map((row) =>
      table.columns.map((column) => row[column.key] ?? ""),
    );
    const ws = XLSX.utils.aoa_to_sheet([header, ...body]);
    ws["!cols"] = table.columns.map((column) => ({
      wch: Math.max(12, Math.min(48, column.label.length + 6)),
    }));
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, t("common.dataSheet"));
    XLSX.writeFile(wb, `${table.id}.xlsx`);
  }

  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-3">
        <h3 className="text-title text-foreground">{table.title}</h3>
        {table.exportable && (
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={downloadCsv}
              className="flex items-center gap-1 rounded-lg border border-border px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <IconDownload className="h-3.5 w-3.5" /> CSV
            </button>
            <button
              type="button"
              onClick={() => void downloadXlsx()}
              className="flex items-center gap-1 rounded-lg border border-border px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <IconDownload className="h-3.5 w-3.5" /> Excel
            </button>
          </div>
        )}
      </div>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full border-collapse text-left text-xs tabular">
          <thead className="bg-muted/70">
            <tr>
              {table.columns.map((column) => (
                <th key={column.key} className="whitespace-nowrap px-3 py-2.5 text-caption font-semibold text-muted-foreground">
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, rowIndex) => (
              <tr key={rowIndex} className="border-t border-border transition-colors hover:bg-muted/40">
                {table.columns.map((column) => (
                  <td key={column.key} className="px-3 py-2 align-top">
                    {row[column.key] ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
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
