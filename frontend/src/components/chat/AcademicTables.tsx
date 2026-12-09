/**
 * Academic tables in a chat answer: what-if, two-course comparison, graduation summary and any
 * other structured table. Every number comes from the server's verified tool or audit output
 * (`structured_content`); nothing here re-derives academic facts from the answer text, and the
 * model is never asked for a second rendering.
 *
 * Layout rules (phone first, 360 px):
 *  - one semantic <table> per block, with a caption and row/column headers for screen readers;
 *  - text left, compared numbers right and tabular; numbers never wrap, labels do;
 *  - a wide table scrolls inside its own frame with the first column pinned, never the page;
 *  - long lists show the first rows in source order, then "Show all (N)";
 *  - unknown values show "—", never 0.
 */
import { Component, useId, useState, type ReactNode } from "react";

import { IconDownload, IconExternal } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import type {
  AcademicView,
  CurriculumContext,
  StructuredContent,
  StructuredTable,
  WhatIfCourse,
  WhatIfRow,
} from "@/lib/api";

const ROW_LIMIT = 8;

type Translate = (key: Parameters<ReturnType<typeof useLocale>["t"]>[0], values?: Record<string, string | number>) => string;

// ----------------------------------------------------------------------------- formatting

function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function useNumber() {
  const { locale } = useLocale();
  const format = new Intl.NumberFormat(locale === "tr" ? "tr-TR" : "en-US", { maximumFractionDigits: 1 });
  return (value: unknown): string => (isNumber(value) ? format.format(value) : "—");
}

function signed(value: number, fmt: (value: unknown) => string): string {
  return value > 0 ? `+${fmt(value)}` : value < 0 ? `−${fmt(Math.abs(value))}` : fmt(0);
}

// ----------------------------------------------------------------------------- shape checks

/** A view the components below can draw; anything else falls back to the plain tables. */
export function renderableView(content: StructuredContent | null | undefined): AcademicView | null {
  const view = content?.view;
  if (!view || typeof view !== "object" || typeof view.headline !== "string") return null;
  if (!Array.isArray(view.courses) || view.courses.some((course) => typeof course?.code !== "string")) return null;
  if (view.type === "whatif") {
    const ok =
      Array.isArray(view.rows) &&
      view.rows.length > 0 &&
      view.rows.every((row) => row && typeof row.label === "string" && (row.unit === "SU" || row.unit === "ECTS"));
    return ok ? view : null;
  }
  if (view.type === "compare") return view.courses.length >= 2 ? view : null;
  return null;
}

export function isValidTable(table: unknown): table is StructuredTable {
  const candidate = table as StructuredTable | undefined;
  return Boolean(candidate) && Array.isArray(candidate?.columns) && Array.isArray(candidate?.rows);
}

/** One broken block must not take the conversation down: it renders nothing instead. */
export class BlockBoundary extends Component<{ children: ReactNode; fallback?: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch() {
    /* already isolated; the rest of the answer stays readable */
  }

  render() {
    return this.state.failed ? (this.props.fallback ?? null) : this.props.children;
  }
}

// ----------------------------------------------------------------------------- small parts

type Status = "met" | "missing" | "unknown";

function StatusTag({ status }: { status: Status }) {
  const { t } = useLocale();
  const tone =
    status === "met"
      ? "bg-secondary-subtle text-secondary-emphasis"
      : status === "missing"
        ? "bg-accent-subtle text-accent-emphasis"
        : "bg-muted text-muted-foreground";
  const dot = status === "met" ? "bg-secondary" : status === "missing" ? "bg-accent" : "bg-muted-foreground/60";
  const label = status === "met" ? t("academic.statusMet") : status === "missing" ? t("academic.statusMissing") : t("academic.statusUnknown");
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-1.5 py-0.5 text-[0.68rem] font-semibold ${tone}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} aria-hidden="true" />
      {label}
    </span>
  );
}

/** Thin bar under a requirement; decorative (the exact numbers sit next to it). */
function Meter({ value, max, met }: { value: number | null; max: number | null; met?: boolean }) {
  if (!isNumber(value) || !isNumber(max) || max <= 0) return null;
  const ratio = Math.min(1, Math.max(0, value / max));
  return (
    <span className="mt-1.5 block h-1 w-full max-w-[9rem] overflow-hidden rounded-full bg-surface-sunken" aria-hidden="true">
      <span
        className={`block h-full rounded-full ${met ? "bg-secondary" : "bg-primary"}`}
        style={{ width: `${Math.max(ratio * 100, ratio > 0 ? 4 : 0)}%` }}
      />
    </span>
  );
}

function ContextLine({ context }: { context?: CurriculumContext }) {
  const { t } = useLocale();
  if (!context?.label) return null;
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-caption text-muted-foreground">
      <span>{context.label}</span>
      {context.url && /^https:\/\/([a-z0-9-]+\.)*sabanciuniv\.edu\//i.test(context.url) && (
        <a
          href={context.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 font-medium text-primary-emphasis underline decoration-primary/30 underline-offset-4 hover:decoration-primary"
        >
          {t("academic.officialPage")}
          <IconExternal className="h-3 w-3" aria-hidden="true" />
        </a>
      )}
    </p>
  );
}

/** Curriculum term + official link on the left, the workbook download on the right. */
function Footer({ context, tables, fileId }: { context?: CurriculumContext; tables: StructuredTable[]; fileId: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <ContextLine context={context} />
      <ExportButton tables={tables} fileId={fileId} />
    </div>
  );
}

function ShowAll({ total, open, onToggle }: { total: number; open: boolean; onToggle: () => void }) {
  const { t } = useLocale();
  if (total <= ROW_LIMIT) return null;
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      className="mt-2 rounded-lg px-2 py-1 text-xs font-semibold text-primary-emphasis transition-colors hover:bg-primary-subtle"
    >
      {open ? t("academic.showLess") : t("academic.showAll", { count: total })}
    </button>
  );
}

async function exportTables(tables: StructuredTable[], fileId: string, sheet: string) {
  // The spreadsheet writer is ~400 KB; load it only when someone actually exports.
  const XLSX = await import("xlsx");
  const wb = XLSX.utils.book_new();
  tables.forEach((table, index) => {
    const header = table.columns.map((column) => column.label);
    const body = table.rows.map((row) => table.columns.map((column) => row[column.key] ?? ""));
    const ws = XLSX.utils.aoa_to_sheet([header, ...body]);
    ws["!cols"] = table.columns.map((column) => ({ wch: Math.max(12, Math.min(48, column.label.length + 6)) }));
    const name = (tables.length > 1 ? table.title : sheet).replace(/[\\/?*[\]:]/g, " ").slice(0, 31) || `${sheet} ${index + 1}`;
    XLSX.utils.book_append_sheet(wb, ws, name);
  });
  XLSX.writeFile(wb, `${fileId}.xlsx`);
}

function ExportButton({ tables, fileId }: { tables: StructuredTable[]; fileId: string }) {
  const { t } = useLocale();
  const exportable = tables.filter((table) => isValidTable(table) && table.exportable);
  if (exportable.length === 0) return null;
  return (
    <button
      type="button"
      onClick={() => void exportTables(exportable, fileId, t("common.dataSheet"))}
      className="flex shrink-0 items-center gap-1 rounded-lg border border-border px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
    >
      <IconDownload className="h-3.5 w-3.5" aria-hidden="true" /> Excel
    </button>
  );
}

/** The frame every academic table sits in: scrolls sideways inside itself, never the page. */
function TableFrame({ children }: { children: ReactNode }) {
  return <div className="-mx-1 max-w-full overflow-x-auto overscroll-x-contain rounded-xl border border-border px-0">{children}</div>;
}

const TH = "px-1.5 py-2 text-caption font-semibold text-muted-foreground min-[420px]:px-2 sm:px-3";
const NUM = "px-1.5 py-2 text-right align-top tabular whitespace-nowrap min-[420px]:px-2 sm:px-3";
const CELL = "px-1.5 py-2 align-top min-[420px]:px-2 sm:px-3";
const STICKY = "sticky left-0 z-[1] bg-card";

// ----------------------------------------------------------------------------- what-if

function WhatIfTable({ view }: { view: Extract<AcademicView, { type: "whatif" }> }) {
  const { t } = useLocale();
  const fmt = useNumber();
  const course = view.courses.map((item) => item.code).join(", ");
  const [open, setOpen] = useState(false);
  const rows = view.rows;
  const shown = open ? rows : rows.slice(0, ROW_LIMIT);
  return (
    <TableFrame>
      <table className="w-full border-collapse text-left text-xs">
        <caption className="sr-only">{t("academic.tableCaptionWhatIf", { course })}</caption>
        <thead className="bg-muted">
          <tr>
            <th scope="col" className={`${TH} ${STICKY} !bg-muted`}>{t("academic.requirement")}</th>
            <th scope="col" className={`${TH} text-right`}>{t("academic.now")}</th>
            <th scope="col" className={`${TH} text-right`}>
              {t("academic.ifPassed")}
              <span className="block text-[0.65rem] font-medium normal-case text-muted-foreground/80">{t("academic.projection")}</span>
            </th>
            <th scope="col" className={`${TH} text-right`}>{t("academic.remaining")}</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((row) => (
            <WhatIfRowView key={row.key} row={row} fmt={fmt} t={t} />
          ))}
        </tbody>
      </table>
      <ShowAll total={rows.length} open={open} onToggle={() => setOpen((value) => !value)} />
    </TableFrame>
  );
}

function WhatIfRowView({ row, fmt, t }: { row: WhatIfRow; fmt: (value: unknown) => string; t: Translate }) {
  const changed = isNumber(row.delta) && row.delta !== 0;
  const unit = row.unit === "ECTS" ? "ECTS" : "SU";
  const of = (value: number | null) => (isNumber(row.required) ? `${fmt(value)} / ${fmt(row.required)}` : fmt(value));
  return (
    <tr className={`border-t border-border ${row.total ? "border-b-2 font-semibold" : ""}`}>
      <th scope="row" className={`${STICKY} ${changed ? "!bg-primary-subtle" : ""} ${CELL} font-medium text-foreground`}>
        <span className="block min-w-[5.5rem] max-w-[10rem] break-words">{row.label}</span>
        {row.unit === "ECTS" && <span className="text-[0.7rem] font-normal text-muted-foreground">ECTS</span>}
        <span className="sr-only">{changed ? `, ${t("academic.changes")}` : `, ${t("academic.noChange")}`}</span>
      </th>
      <td className={`${NUM} text-muted-foreground ${changed ? "bg-primary-subtle" : ""}`}>{of(row.before)}</td>
      <td className={`${NUM} ${changed ? "bg-primary-subtle text-foreground" : "text-muted-foreground"}`}>
        <span className="italic">{of(row.after)}</span>
        {changed && isNumber(row.delta) && (
          <span className="mt-1 block">
            <span className="inline-block rounded-full bg-primary px-1.5 py-px text-[0.68rem] font-semibold not-italic text-primary-foreground">
              {signed(row.delta, fmt)} {unit === "SU" ? "SU" : "ECTS"}
            </span>
          </span>
        )}
      </td>
      <td className={`${NUM} ${changed ? "bg-primary-subtle" : ""}`}>
        {isNumber(row.remaining_after) ? (
          row.remaining_after === 0 ? <StatusTag status="met" /> : `${fmt(row.remaining_after)} ${unit}`
        ) : (
          "—"
        )}
      </td>
    </tr>
  );
}

function CourseFacts({ view }: { view: Extract<AcademicView, { type: "whatif" }> }) {
  const { t } = useLocale();
  const fmt = useNumber();
  const counted = Object.values(view.counted_su ?? {}).filter(isNumber).reduce((sum, value) => sum + value, 0);
  const single = view.courses.length === 1 ? view.courses[0] : null;
  return (
    <ul className="mt-2 space-y-1.5 text-body-sm">
      {view.courses.map((course) => (
        <li key={course.code} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="font-ledger font-semibold text-foreground">{course.code}</span>
          {course.name && <span className="min-w-0 break-words text-muted-foreground">{course.name}</span>}
          {isNumber(course.su_credits) && (
            <span className="whitespace-nowrap rounded-md bg-muted px-1.5 py-px text-[0.72rem] font-semibold tabular text-foreground">
              {fmt(course.su_credits)} SU
            </span>
          )}
          <span className="text-muted-foreground">
            {course.counted_in_label ? t("academic.countsToward", { label: course.counted_in_label }) : t("academic.countsNowhere")}
          </span>
          {course.prerequisites_missing && course.prerequisites_missing.length > 0 && (
            <span className="basis-full text-caption font-medium text-accent-emphasis">
              {t("academic.prereqMissing", { list: course.prerequisites_missing.join(", ") })}
            </span>
          )}
        </li>
      ))}
      {single && isNumber(single.su_credits) && counted > 0 && counted !== single.su_credits && (
        <li className="text-caption text-muted-foreground">
          {t("academic.creditSplit", { credits: fmt(single.su_credits), counted: fmt(counted) })}
        </li>
      )}
    </ul>
  );
}

export function WhatIfBlock({ view, tables }: { view: Extract<AcademicView, { type: "whatif" }>; tables: StructuredTable[] }) {
  return (
    <section aria-label={view.headline} className="space-y-3">
      <p className="text-[0.9375rem] font-semibold leading-snug text-foreground">{view.headline}</p>
      <CourseFacts view={view} />
      <WhatIfTable view={view} />
      {view.assumption && <p className="text-caption italic text-muted-foreground">{view.assumption}</p>}
      <Footer context={view.context} tables={tables} fileId="advisu-whatif" />
    </section>
  );
}

// ----------------------------------------------------------------------------- comparison

type Criterion = {
  key: string;
  label: string;
  value: (course: WhatIfCourse) => ReactNode;
  raw: (course: WhatIfCourse) => string | number | null;
  numeric?: boolean;
  /** Higher numbers help more (gap closed, ECTS). */
  higherIsBetter?: boolean;
};

export function CompareBlock({ view, tables }: { view: Extract<AcademicView, { type: "compare" }>; tables: StructuredTable[] }) {
  const { t } = useLocale();
  const fmt = useNumber();
  const courses = view.courses.slice(0, 3);
  const criteria: Criterion[] = [
    { key: "su", label: t("academic.suCredits"), raw: (c) => c.su_credits ?? null, value: (c) => fmt(c.su_credits), numeric: true },
    {
      key: "where",
      label: t("academic.countedWhere"),
      raw: (c) => c.counted_in_label ?? null,
      value: (c) => c.counted_in_label ?? <span className="text-muted-foreground">{t("academic.notCounted")}</span>,
    },
    {
      key: "gap",
      label: t("academic.gapClosed"),
      raw: (c) => c.gap_closed_su ?? null,
      value: (c) => (isNumber(c.gap_closed_su) ? `${fmt(c.gap_closed_su)} SU` : "—"),
      numeric: true,
      higherIsBetter: true,
    },
    {
      key: "bs",
      label: t("academic.basicScience"),
      raw: (c) => c.basic_science_ects ?? null,
      value: (c) => fmt(c.basic_science_ects),
      numeric: true,
      higherIsBetter: true,
    },
    {
      key: "eng",
      label: t("academic.engineering"),
      raw: (c) => c.engineering_ects ?? null,
      value: (c) => fmt(c.engineering_ects),
      numeric: true,
      higherIsBetter: true,
    },
    {
      key: "prereq",
      label: t("academic.prerequisites"),
      raw: (c) => (c.prerequisites_missing?.length ? c.prerequisites_missing.join(",") : "ok"),
      value: (c) =>
        c.prerequisites_missing?.length ? (
          <span className="font-medium text-accent-emphasis">{c.prerequisites_text || c.prerequisites_missing.join(", ")}</span>
        ) : (
          <span className="text-secondary-emphasis">{t("academic.prereqOk")}</span>
        ),
    },
  ];
  return (
    <section aria-label={view.headline} className="space-y-3">
      <p className="text-[0.9375rem] font-semibold leading-snug text-foreground">{view.headline}</p>
      <TableFrame>
        <table className="w-full border-collapse text-left text-xs">
          <caption className="sr-only">{t("academic.tableCaptionCompare")}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className={`${TH} ${STICKY} !bg-muted`}>{t("academic.criterion")}</th>
              {courses.map((course) => (
                <th key={course.code} scope="col" className={`${TH} min-w-[5.5rem] align-bottom`}>
                  <span className="block font-ledger text-[0.8rem] font-semibold text-foreground">{course.code}</span>
                  {course.name && <span className="block break-words font-normal">{course.name}</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {criteria.map((criterion) => {
              const values = courses.map(criterion.raw);
              const known = values.filter((value) => value !== null);
              const same = known.length === courses.length && new Set(known.map(String)).size === 1;
              const numbers = values.map((value) => (isNumber(value) ? value : null));
              const best =
                criterion.higherIsBetter && !same && numbers.every(isNumber) ? Math.max(...(numbers as number[])) : null;
              const helping = criterion.key === "gap" ? courses.filter((c) => isNumber(c.gap_closed_su) && c.gap_closed_su > 0) : [];
              const note =
                same && criterion.key !== "prereq"
                  ? t("academic.same")
                  : criterion.key === "gap" && helping.length === 1
                    ? t("academic.onlyOne", { code: helping[0].code })
                    : null;
              return (
                <tr key={criterion.key} className="border-t border-border">
                  <th scope="row" className={`${STICKY} ${CELL} font-medium text-foreground`}>
                    <span className="block min-w-[5.5rem] max-w-[9rem] break-words">{criterion.label}</span>
                    {note && <span className="mt-0.5 block text-[0.7rem] font-normal text-secondary-emphasis">{note}</span>}
                  </th>
                  {courses.map((course, index) => {
                    const highlight = best !== null && numbers[index] === best;
                    return (
                      <td
                        key={course.code}
                        className={`${CELL} ${criterion.numeric ? "text-right tabular whitespace-nowrap" : "break-words"} ${
                          highlight ? "bg-primary-subtle font-semibold text-primary-emphasis" : ""
                        }`}
                      >
                        {criterion.value(course)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableFrame>
      {view.assumption && <p className="text-caption italic text-muted-foreground">{view.assumption}</p>}
      <Footer context={view.context} tables={tables} fileId="advisu-compare" />
    </section>
  );
}

// ----------------------------------------------------------------------------- graduation

type AuditRow = {
  key: string;
  label: string;
  unit: string;
  completed: number | null;
  required: number | null;
  remaining: number | null;
  status: Status;
  courses: string[];
};

const AUDIT_TABLE_IDS = new Set(["degree-audit-su", "degree-audit-ects", "degree-audit-faculty"]);

function numberOrNull(value: unknown): number | null {
  if (isNumber(value)) return value;
  if (typeof value === "string" && /^\s*-?\d+(?:[.,]\d+)?\s*$/.test(value)) return Number(value.replace(",", "."));
  return null;
}

function statusFrom(remaining: number | null, text?: unknown): Status {
  if (typeof text === "string") {
    if (/^(tamam|met)$/i.test(text.trim())) return "met";
    if (/^(eksik|missing)$/i.test(text.trim())) return "missing";
    if (text.trim()) return "unknown";
  }
  if (remaining === null) return "unknown";
  return remaining <= 0 ? "met" : "missing";
}

/** Requirement rows from the degree-audit tables (also works for answers saved before views). */
export function auditRows(content: StructuredContent | undefined, unitCourses: string): AuditRow[] | null {
  if (content?.kind !== "degree_audit") return null;
  const tables = (content.tables ?? []).filter(isValidTable);
  const su = tables.find((table) => table.id === "degree-audit-su");
  if (!su) return null;
  const rows: AuditRow[] = [];
  const courseList = (value: unknown) =>
    typeof value === "string" && value.trim() ? value.split(",").map((part) => part.trim()).filter(Boolean) : [];
  su.rows.forEach((row, index) => {
    const completed = numberOrNull(row.completed);
    const required = numberOrNull(row.required);
    const remaining = numberOrNull(row.remaining);
    rows.push({ key: `su-${index}`, label: String(row.category ?? "—"), unit: "SU", completed, required, remaining, status: statusFrom(remaining), courses: courseList(row.courses) });
  });
  tables
    .find((table) => table.id === "degree-audit-ects")
    ?.rows.forEach((row, index) => {
      const remaining = numberOrNull(row.remaining);
      rows.push({
        key: `ects-${index}`,
        label: String(row.category ?? "—").replace(/\s*ECTS$/i, ""),
        unit: "ECTS",
        completed: numberOrNull(row.completed),
        required: numberOrNull(row.required),
        remaining,
        status: statusFrom(remaining),
        courses: [],
      });
    });
  tables
    .find((table) => table.id === "degree-audit-faculty")
    ?.rows.forEach((row, index) => {
      const completed = numberOrNull(row.completed);
      const required = numberOrNull(row.required);
      const remaining = completed !== null && required !== null ? Math.max(required - completed, 0) : null;
      rows.push({
        key: `faculty-${index}`,
        label: String(row.constraint ?? "—"),
        unit: unitCourses,
        completed,
        required,
        remaining,
        status: statusFrom(remaining, row.status),
        courses: courseList(row.courses),
      });
    });
  return rows.length ? rows : null;
}

function MissingRequired({ content }: { content: StructuredContent }) {
  const { t } = useLocale();
  const [open, setOpen] = useState(false);
  const items = (content.missing_required_courses ?? []).filter((item): item is string => typeof item === "string");
  if (items.length === 0) return null;
  const shown = open ? items : items.slice(0, ROW_LIMIT);
  return (
    <div>
      <h4 className="text-caption font-semibold text-foreground">{t("academic.missingRequired")} ({items.length})</h4>
      <ul className="mt-1.5 flex flex-wrap gap-1.5">
        {shown.map((item) => {
          const options = item.split(/\s+\/\s+/).filter(Boolean);
          return (
            <li key={item} className="rounded-lg border border-border bg-background px-2 py-1 text-xs">
              {options.length > 1 ? (
                <>
                  <span className="font-ledger font-semibold">{options.join(` ${t("academic.or")} `)}</span>
                  <span className="ml-1.5 text-muted-foreground">· {t("academic.oneOf")}</span>
                </>
              ) : (
                <span className="font-ledger font-semibold">{item}</span>
              )}
            </li>
          );
        })}
      </ul>
      <ShowAll total={items.length} open={open} onToggle={() => setOpen((value) => !value)} />
    </div>
  );
}

function CountedCourses({ courses }: { courses: string[] }) {
  const [open, setOpen] = useState(false);
  const { t } = useLocale();
  if (courses.length === 0) return null;
  const limit = 4;
  const shown = open ? courses : courses.slice(0, limit);
  return (
    <span className="mt-1 block text-[0.7rem] font-normal leading-snug text-muted-foreground">
      <span className="sr-only">{t("academic.countedCourses")}: </span>
      {shown.join(", ")}
      {courses.length > limit && (
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          aria-expanded={open}
          className="ml-1 font-semibold text-primary-emphasis hover:underline"
        >
          {open ? t("academic.showLess") : `+${courses.length - limit}`}
        </button>
      )}
    </span>
  );
}

export function AuditBlock({ content, exportable = true }: { content: StructuredContent; exportable?: boolean }) {
  const { t } = useLocale();
  const fmt = useNumber();
  const titleId = useId();
  const rows = auditRows(content, t("academic.unitCourses"));
  if (!rows) return null;
  const tables = (content.tables ?? []).filter((table) => isValidTable(table) && AUDIT_TABLE_IDS.has(table.id));
  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <h3 id={titleId} className="text-title text-foreground">{t("academic.tableCaptionAudit")}</h3>
        {exportable && <ExportButton tables={tables} fileId="advisu-degree-audit" />}
      </div>
      <TableFrame>
        <table aria-labelledby={titleId} className="w-full border-collapse text-left text-xs">
          <thead className="bg-muted">
            <tr>
              <th scope="col" className={`${TH} ${STICKY} !bg-muted`}>{t("academic.requirement")}</th>
              <th scope="col" className={`${TH} text-right`}>{t("academic.progress")}</th>
              <th scope="col" className={`${TH} text-right`}>{t("academic.remaining")}</th>
              <th scope="col" className={TH}>{t("academic.status")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className="border-t border-border">
                <th scope="row" className={`${STICKY} ${CELL} font-medium text-foreground`}>
                  <span className="block min-w-[4.5rem] max-w-[11rem] break-words">{row.label}</span>
                  <Meter value={row.completed} max={row.required} met={row.status === "met"} />
                  <CountedCourses courses={row.courses} />
                </th>
                <td className={NUM}>
                  {fmt(row.completed)} / {fmt(row.required)}
                  <span className="sr-only"> {row.unit}</span>
                </td>
                <td className={NUM}>{isNumber(row.remaining) ? `${fmt(row.remaining)} ${row.unit}` : "—"}</td>
                <td className={CELL}>
                  <StatusTag status={row.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableFrame>
      <MissingRequired content={content} />
      <ContextLine context={content.context} />
    </section>
  );
}

export function coveredTableIds(content: StructuredContent | undefined): Set<string> {
  if (renderableView(content)) return new Set((content?.tables ?? []).map((table) => table?.id).filter(Boolean) as string[]);
  if (auditRows(content, "")) return AUDIT_TABLE_IDS;
  return new Set();
}

// ----------------------------------------------------------------------------- any other table

function looksNumeric(value: unknown): boolean {
  return isNumber(value) || (typeof value === "string" && /^\s*[-+]?\d+(?:[.,]\d+)?(?:\s*\/\s*\d+(?:[.,]\d+)?)?\s*(SU|ECTS)?\s*$/i.test(value));
}

/** Any other structured table: same frame, numbers right-aligned, long lists folded. */
export function DataTableBlock({ table }: { table: StructuredTable }) {
  const { t } = useLocale();
  const titleId = useId();
  const [open, setOpen] = useState(false);
  const rows = open ? table.rows : table.rows.slice(0, ROW_LIMIT);
  const numericColumns = new Set(
    table.columns
      .filter((column) => {
        const values = table.rows.map((row) => row[column.key]).filter((value) => value !== null && value !== undefined && value !== "");
        return values.length > 0 && values.every(looksNumeric);
      })
      .map((column) => column.key),
  );
  const [first, ...rest] = table.columns;
  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-3">
        <h3 id={titleId} className="text-title text-foreground">{table.title}</h3>
        {table.exportable && <ExportButton tables={[table]} fileId={table.id} />}
      </div>
      <TableFrame>
        <table aria-labelledby={titleId} className="w-full border-collapse text-left text-xs">
          <thead className="bg-muted">
            <tr>
              {table.columns.map((column, index) => (
                <th
                  key={column.key}
                  scope="col"
                  className={`${TH} ${index === 0 ? `${STICKY} !bg-muted` : ""} ${numericColumns.has(column.key) ? "text-right" : ""}`}
                >
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex} className="border-t border-border">
                {first && (
                  <th scope="row" className={`${STICKY} px-3 py-2 align-top font-medium text-foreground`}>
                    <span className="block max-w-[12rem] break-words">{row[first.key] ?? "—"}</span>
                  </th>
                )}
                {rest.map((column) => (
                  <td
                    key={column.key}
                    className={`px-3 py-2 align-top ${numericColumns.has(column.key) ? "text-right tabular whitespace-nowrap" : "break-words"}`}
                  >
                    {row[column.key] ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </TableFrame>
      <ShowAll total={table.rows.length} open={open} onToggle={() => setOpen((value) => !value)} />
    </section>
  );
}
