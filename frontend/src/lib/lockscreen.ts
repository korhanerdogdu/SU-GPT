import tokens from "@/design/tokens.json";
import { localizedWeekDays, translate, type Locale } from "@/localization/resources";
import { meetingLocation, shortRoom, type ScheduleDocument, type ScheduleItem } from "@/lib/schedule";

/**
 * The weekly schedule as a phone lock-screen image, drawn with the Canvas 2D API (no dependency).
 *
 * 1179 × 2556 px (an iPhone screen at 3×). The top 31 % stays empty for the clock and date, the
 * bottom 260 px for the torch and camera buttons. In between sits a real week grid: one column
 * per weekday (Saturday only when a class meets then), a time axis from the earliest start to the
 * latest end, and one block per class sized by its duration with course code, section and room.
 * Overlapping classes are split side by side into lanes, hatched and outlined, with a legend;
 * classes without an announced time are listed in a compact footer. Colours come from the design
 * tokens: the night tile (#081A33) in the dark theme, the light page colour otherwise; course
 * blocks use the categorical colours of the web grid (white text passes AA on every fill). Times
 * use the monospaced face so digits line up.
 */
export const LOCK_SCREEN_WIDTH = 1179;
export const LOCK_SCREEN_HEIGHT = 2556;
/** Kept free for the clock, date and widgets. */
export const LOCK_SCREEN_TOP_CLEAR = Math.round(LOCK_SCREEN_HEIGHT * 0.31);
/** Kept free for the torch and camera buttons and the home indicator. */
export const LOCK_SCREEN_BOTTOM_CLEAR = 260;
const SIDE = 52;
/** A week grid never draws an hour taller than this, so a short week does not balloon. */
const MAX_HOUR_HEIGHT = 240;

const FONT_TEXT = `"${tokens.font.family.text}", ${tokens.font.fallback.text.join(", ")}`;
const FONT_MONO = `"${tokens.font.family.mono}", ${tokens.font.fallback.mono.join(", ")}`;

interface Palette {
  background: string;
  bloom: string;
  panel: string;
  panelBorder: string | null;
  line: string;
  foreground: string;
  muted: string;
  day: string;
  conflict: string;
}

const PALETTES: Record<"light" | "dark", Palette> = {
  dark: {
    background: tokens.color.light.night,
    bloom: "rgba(36, 112, 194, 0.30)",
    panel: "rgba(255, 255, 255, 0.045)",
    panelBorder: null,
    line: "rgba(255, 255, 255, 0.11)",
    foreground: tokens.color.inverse.foreground,
    muted: tokens.color.inverse["foreground-muted"],
    day: tokens.color.light.accent,
    conflict: tokens.color.dark["danger-emphasis"],
  },
  light: {
    background: tokens.color.light.background,
    bloom: "rgba(0, 75, 147, 0.08)",
    panel: tokens.color.light.surface,
    panelBorder: tokens.color.light.border,
    line: tokens.color.light.border,
    foreground: tokens.color.light.foreground,
    muted: tokens.color.light["foreground-muted"],
    day: tokens.color.light["primary-emphasis"],
    conflict: tokens.color.light.danger,
  },
};

/* ── Layout (pure, unit-tested) ─────────────────────────────────────────────────────────────── */

export interface LockScreenColumn {
  code: string;
  label: string;
}

export interface LockScreenBlock {
  /** Index into `LockScreenLayout.columns`. */
  column: number;
  start: number;
  end: number;
  code: string;
  section: string;
  room: string;
  colour: string;
  /** Side-by-side position among the classes it overlaps: lane `lane` of `lanes`. */
  lane: number;
  lanes: number;
  /** Overlaps another course's class on the same day. */
  conflict: boolean;
}

export interface LockScreenLayout {
  columns: LockScreenColumn[];
  /** Axis range in minutes after midnight; equal when nothing has a time. */
  start: number;
  end: number;
  /** Axis lines, every hour from `start`. */
  marks: number[];
  blocks: LockScreenBlock[];
  /** Course codes without an announced time, in schedule order. */
  tba: string[];
  hasConflict: boolean;
}

export function toMinutes(value: string): number {
  const [hour, minute] = value.split(":").map(Number);
  return hour * 60 + minute;
}

export function formatMinutes(value: number): string {
  return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`;
}

/** Same course → colour mapping as the web week grid (SchedulePage `colourFor`). */
export function courseColour(code: string): string {
  let hash = 0;
  for (const character of code) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  const values = tokens.color.categorical.values;
  return values[hash % values.length];
}

interface Slot {
  itemId: string;
  start: number;
  end: number;
  block: LockScreenBlock;
}

/**
 * Gives every class of one day a lane: overlapping classes form a cluster that is split into as
 * many side-by-side lanes as it needs at its busiest moment (greedy interval colouring), so no
 * class ever hides behind another. Mutates the blocks in `slots`.
 */
function assignLanes(slots: Slot[]): void {
  const sorted = [...slots].sort((a, b) => a.start - b.start || b.end - a.end || a.block.code.localeCompare(b.block.code));
  let cluster: Slot[] = [];
  let laneEnds: number[] = [];
  let clusterEnd = -1;
  const close = () => {
    for (const slot of cluster) slot.block.lanes = laneEnds.length;
    cluster = [];
    laneEnds = [];
  };
  for (const slot of sorted) {
    if (cluster.length && slot.start >= clusterEnd) close();
    let lane = laneEnds.findIndex((end) => end <= slot.start);
    if (lane === -1) {
      lane = laneEnds.length;
      laneEnds.push(slot.end);
    } else {
      laneEnds[lane] = slot.end;
    }
    slot.block.lane = lane;
    cluster.push(slot);
    clusterEnd = Math.max(clusterEnd, slot.end);
  }
  close();
  for (const slot of slots) {
    slot.block.conflict = slots.some(
      (other) => other !== slot && other.itemId !== slot.itemId && other.start < slot.end && other.end > slot.start,
    );
  }
}

/** Columns, axis, lanes and the TBA list for the lock-screen grid. */
export function lockScreenLayout(items: ScheduleItem[], locale: Locale): LockScreenLayout {
  const weekdays: LockScreenColumn[] = localizedWeekDays(locale).map((day) => ({ code: day.code, label: day.short }));
  // The schedule model knows Monday–Friday; a Saturday meeting still gets its own column.
  const hasSaturday = items.some((item) => item.meetings.some((meeting) => meeting.day === "S"));
  const columns = hasSaturday ? [...weekdays, { code: "S", label: translate(locale, "schedule.daySatShort") }] : weekdays;

  const slotsByColumn = new Map<number, Slot[]>();
  for (const item of items) {
    item.meetings.forEach((meeting, index) => {
      const column = columns.findIndex((candidate) => candidate.code === meeting.day);
      const start = toMinutes(meeting.start);
      const end = toMinutes(meeting.end);
      if (column === -1 || !(end > start)) return;
      const block: LockScreenBlock = {
        column,
        start,
        end,
        code: item.courseCode,
        section: item.section || item.component,
        room: shortRoom(meetingLocation(item, index)),
        colour: courseColour(item.courseCode),
        lane: 0,
        lanes: 1,
        conflict: false,
      };
      const list = slotsByColumn.get(column) ?? [];
      list.push({ itemId: item.id, start, end, block });
      slotsByColumn.set(column, list);
    });
  }
  for (const slots of slotsByColumn.values()) assignLanes(slots);

  const blocks = [...slotsByColumn.values()]
    .flat()
    .map((slot) => slot.block)
    .sort((a, b) => a.column - b.column || a.start - b.start || a.lane - b.lane);
  const tba = [
    ...new Set(
      items
        .filter((item) => !item.meetings.some((meeting) => columns.some((column) => column.code === meeting.day)))
        .map((item) => item.courseCode),
    ),
  ];

  if (blocks.length === 0) return { columns, start: 0, end: 0, marks: [], blocks, tba, hasConflict: false };
  // The axis starts at the earliest class and runs in whole hours past the latest end, so the
  // lines fall on Sabancı's :40 slot starts whenever the week does.
  const start = Math.min(...blocks.map((block) => block.start));
  const latest = Math.max(...blocks.map((block) => block.end));
  const end = start + Math.ceil((latest - start) / 60) * 60;
  const marks: number[] = [];
  for (let mark = start; mark <= end; mark += 60) marks.push(mark);
  return { columns, start, end, marks, blocks, tba, hasConflict: blocks.some((block) => block.conflict) };
}

/* ── Drawing ─────────────────────────────────────────────────────────────────────────────────── */

/** Shrinks `text` with an ellipsis until it fits `maxWidth` at the context's current font. */
function fit(context: CanvasRenderingContext2D, text: string, maxWidth: number): string {
  if (context.measureText(text).width <= maxWidth) return text;
  let value = text;
  while (value.length > 1 && context.measureText(`${value}…`).width > maxWidth) value = value.slice(0, -1);
  return `${value.trimEnd()}…`;
}

/** The largest size in [min, max] at which `text` fits `maxWidth`, or null if none does. */
function fittingSize(context: CanvasRenderingContext2D, text: string, weight: number, max: number, min: number, maxWidth: number): number | null {
  for (let size = max; size >= min; size -= 1) {
    context.font = `${weight} ${size}px ${FONT_TEXT}`;
    if (context.measureText(text).width <= maxWidth) return size;
  }
  return null;
}

function roundedRect(context: CanvasRenderingContext2D, x: number, y: number, width: number, height: number, radius: number) {
  const r = Math.max(0, Math.min(radius, width / 2, height / 2));
  context.beginPath();
  context.moveTo(x + r, y);
  context.arcTo(x + width, y, x + width, y + height, r);
  context.arcTo(x + width, y + height, x, y + height, r);
  context.arcTo(x, y + height, x, y, r);
  context.arcTo(x, y, x + width, y, r);
  context.closePath();
}

/** Diagonal stripes over the current clip: the non-colour cue for a clash. */
function hatch(context: CanvasRenderingContext2D, x: number, y: number, width: number, height: number) {
  context.save();
  context.strokeStyle = "rgba(255, 255, 255, 0.22)";
  context.lineWidth = 6;
  context.beginPath();
  for (let offset = -height; offset < width; offset += 22) {
    context.moveTo(x + offset, y + height);
    context.lineTo(x + offset + height, y);
  }
  context.stroke();
  context.restore();
}

function drawBlock(context: CanvasRenderingContext2D, block: LockScreenBlock, x: number, y: number, width: number, height: number, palette: Palette) {
  const radius = 14;
  roundedRect(context, x, y, width, height, radius);
  context.fillStyle = block.colour;
  context.fill();
  if (block.conflict) {
    context.save();
    roundedRect(context, x, y, width, height, radius);
    context.clip();
    hatch(context, x, y, width, height);
    context.restore();
    roundedRect(context, x + 2.5, y + 2.5, width - 5, height - 5, radius - 2);
    context.strokeStyle = palette.conflict;
    context.lineWidth = 5;
    context.stroke();
  }

  const pad = width < 120 ? 8 : 14;
  const padY = 10;
  const inner = width - pad * 2;
  const onFill = tokens.color.categorical["on-fill"];
  context.save();
  roundedRect(context, x, y, width, height, radius);
  context.clip();
  context.textAlign = "left";
  context.textBaseline = "top";

  // Course code: one line at the largest size that fits; in a narrow lane split "MATH 204" into
  // subject and number; as a last resort an ellipsis.
  let lines: string[] = [block.code];
  let codeSize = fittingSize(context, block.code, 700, 36, 26, inner);
  if (codeSize === null) {
    const parts = block.code.split(/\s+/);
    const twoLines = parts.length > 1 ? [parts[0], parts.slice(1).join(" ")] : null;
    const twoSize = twoLines
      ? Math.min(...twoLines.map((line) => fittingSize(context, line, 700, 32, 22, inner) ?? 0))
      : 0;
    if (twoLines && twoSize > 0 && height >= padY * 2 + twoSize * 2.3) {
      lines = twoLines;
      codeSize = twoSize;
    } else {
      codeSize = 24;
    }
  }
  const metaSize = Math.max(20, Math.min(28, Math.round(codeSize * 0.78)));
  const codeLine = codeSize * 1.12;
  const metaLine = metaSize * 1.2;
  const space = height - padY * 2 - codeLine * lines.length;
  const fits = Math.max(0, Math.floor((space + 2) / metaLine));
  // Section, then room; when only one line fits the room wins, since that is where to go.
  const meta = (fits >= 2 ? [block.section, block.room] : [block.room || block.section]).filter(Boolean).slice(0, fits);
  const contentHeight = codeLine * lines.length + metaLine * meta.length;
  // Short blocks centre their content; taller ones keep it at the top like a calendar.
  let ty = contentHeight + padY * 2 >= height ? y + Math.max(padY * 0.5, (height - contentHeight) / 2) : y + padY;

  context.fillStyle = onFill;
  context.font = `700 ${codeSize}px ${FONT_TEXT}`;
  for (const line of lines) {
    context.fillText(fit(context, line, inner), x + pad, ty);
    ty += codeLine;
  }
  context.font = `600 ${metaSize}px ${FONT_TEXT}`;
  context.fillStyle = "rgba(255, 255, 255, 0.92)";
  for (const text of meta) {
    context.fillText(fit(context, text, inner), x + pad, ty);
    ty += metaLine;
  }
  context.restore();
}

export interface LockScreenOptions {
  theme: "light" | "dark";
  locale: Locale;
  /** e.g. "2026 Güz"; drawn small above the grid. */
  termLabel: string;
  /** Heading for classes without an announced time. */
  tbaLabel: string;
  /** Legend text for overlapping classes; defaults to the schedule's own "conflict" word. */
  conflictLabel?: string;
}

/** Wraps `words` (joined by " · ") into at most `maxLines` lines of `maxWidth`. */
function wrapList(context: CanvasRenderingContext2D, words: string[], maxWidth: number, maxLines: number): string[] {
  const lines: string[] = [];
  let current = "";
  for (const word of words) {
    const next = current ? `${current} · ${word}` : word;
    if (context.measureText(next).width <= maxWidth || !current) {
      current = next;
    } else {
      lines.push(current);
      current = word;
    }
  }
  if (current) lines.push(current);
  if (lines.length <= maxLines) return lines;
  const kept = lines.slice(0, maxLines);
  kept[maxLines - 1] = fit(context, `${kept[maxLines - 1]} · ${lines.slice(maxLines).join(" · ")}`, maxWidth);
  return kept;
}

/** Draws the image onto `canvas` (resized to the phone format). Returns false without a 2D context. */
export function drawLockScreen(canvas: HTMLCanvasElement, schedule: ScheduleDocument, options: LockScreenOptions): boolean {
  canvas.width = LOCK_SCREEN_WIDTH;
  canvas.height = LOCK_SCREEN_HEIGHT;
  const context = canvas.getContext("2d");
  if (!context) return false;
  const palette = PALETTES[options.theme];
  const W = LOCK_SCREEN_WIDTH;
  const H = LOCK_SCREEN_HEIGHT;
  const layout = lockScreenLayout(schedule.items, options.locale);
  const upper = (text: string) => text.toLocaleUpperCase(options.locale === "tr" ? "tr-TR" : "en-US");

  context.fillStyle = palette.background;
  context.fillRect(0, 0, W, H);
  const bloom = context.createRadialGradient(W * 0.85, H * 0.08, 0, W * 0.85, H * 0.08, W * 0.95);
  bloom.addColorStop(0, palette.bloom);
  bloom.addColorStop(1, "rgba(0, 0, 0, 0)");
  context.fillStyle = bloom;
  context.fillRect(0, 0, W, H);

  // Header: term on the left, the product name on the right.
  let y = LOCK_SCREEN_TOP_CLEAR + 20;
  context.textBaseline = "middle";
  context.font = `600 30px ${FONT_TEXT}`;
  context.fillStyle = palette.muted;
  context.textAlign = "left";
  context.fillText(fit(context, options.termLabel, W / 2), SIDE, y + 18);
  context.textAlign = "right";
  context.font = `700 30px ${FONT_TEXT}`;
  context.fillText("adviSU", W - SIDE, y + 18);
  y += 64;

  // Footer, measured first so the grid knows how much height it may use.
  const footerWidth = W - SIDE * 2;
  context.font = `600 28px ${FONT_TEXT}`;
  const tbaLines = layout.tba.length ? wrapList(context, layout.tba, footerWidth, 2) : [];
  const footerHeight = (layout.hasConflict ? 56 : 0) + (tbaLines.length ? 48 + tbaLines.length * 40 : 0);
  const footerBottom = H - LOCK_SCREEN_BOTTOM_CLEAR;

  if (layout.blocks.length) {
    context.font = `500 26px ${FONT_MONO}`;
    const gutter = Math.ceil(context.measureText("00:00").width) + 18;
    const gridLeft = SIDE + gutter;
    const gridRight = W - SIDE;
    const columnWidth = (gridRight - gridLeft) / layout.columns.length;

    // Day heads.
    context.textAlign = "center";
    context.font = `700 30px ${FONT_TEXT}`;
    layout.columns.forEach((column, index) => {
      context.fillStyle = palette.day;
      context.fillText(upper(column.label), gridLeft + columnWidth * (index + 0.5), y + 22);
    });
    y += 60;

    const gridTop = y + 6;
    const span = layout.end - layout.start;
    const maxHeight = footerBottom - footerHeight - (footerHeight ? 28 : 0) - gridTop - 10;
    const perMinute = Math.min(maxHeight / span, MAX_HOUR_HEIGHT / 60);
    const gridHeight = span * perMinute;
    const yOf = (minute: number) => gridTop + (minute - layout.start) * perMinute;

    // Panel behind the week, then a column rule between days and an hour rule across them.
    roundedRect(context, gridLeft, gridTop, gridRight - gridLeft, gridHeight, 18);
    context.fillStyle = palette.panel;
    context.fill();
    if (palette.panelBorder) {
      context.strokeStyle = palette.panelBorder;
      context.lineWidth = 2;
      context.stroke();
    }
    context.strokeStyle = palette.line;
    context.lineWidth = 2;
    context.beginPath();
    for (let index = 1; index < layout.columns.length; index += 1) {
      const x = Math.round(gridLeft + columnWidth * index) + 0.5;
      context.moveTo(x, gridTop);
      context.lineTo(x, gridTop + gridHeight);
    }
    for (const mark of layout.marks.slice(1, -1)) {
      const lineY = Math.round(yOf(mark)) + 0.5;
      context.moveTo(gridLeft, lineY);
      context.lineTo(gridRight, lineY);
    }
    context.stroke();

    // Time axis (monospaced, so the digits line up).
    context.textAlign = "right";
    context.font = `500 26px ${FONT_MONO}`;
    context.fillStyle = palette.muted;
    for (const mark of layout.marks) context.fillText(formatMinutes(mark), gridLeft - 14, yOf(mark));

    // Class blocks.
    const gap = 4;
    for (const block of layout.blocks) {
      const laneWidth = columnWidth / block.lanes;
      const x = gridLeft + columnWidth * block.column + laneWidth * block.lane + gap;
      const top = yOf(block.start) + gap;
      drawBlock(context, block, x, top, laneWidth - gap * 2, Math.max(yOf(block.end) - top - gap, 24), palette);
    }
    y = gridTop + gridHeight + 28;
  }

  // Footer: conflict legend, then the classes without a time.
  context.textAlign = "left";
  context.textBaseline = "middle";
  if (layout.hasConflict) {
    const swatch = 40;
    const sy = y + 4;
    context.save();
    roundedRect(context, SIDE, sy, swatch * 1.5, swatch, 8);
    context.fillStyle = tokens.color.categorical.values[0];
    context.fill();
    context.clip();
    hatch(context, SIDE, sy, swatch * 1.5, swatch);
    context.restore();
    roundedRect(context, SIDE + 2, sy + 2, swatch * 1.5 - 4, swatch - 4, 7);
    context.strokeStyle = palette.conflict;
    context.lineWidth = 4;
    context.stroke();
    context.font = `600 28px ${FONT_TEXT}`;
    context.fillStyle = palette.foreground;
    context.fillText(options.conflictLabel ?? translate(options.locale, "schedule.conflicting"), SIDE + swatch * 1.5 + 18, sy + swatch / 2);
    y += 56;
  }
  if (tbaLines.length) {
    context.font = `700 26px ${FONT_TEXT}`;
    context.fillStyle = palette.day;
    context.fillText(upper(options.tbaLabel), SIDE, y + 20);
    y += 48;
    context.font = `600 28px ${FONT_TEXT}`;
    context.fillStyle = palette.foreground;
    for (const line of tbaLines) {
      context.fillText(line, SIDE, y + 18);
      y += 40;
    }
  }
  return true;
}

async function fontsReady(): Promise<void> {
  const fonts = (document as Document & { fonts?: FontFaceSet }).fonts;
  if (!fonts) return;
  try {
    await Promise.all([
      fonts.load(`700 40px ${FONT_TEXT}`),
      fonts.load(`600 40px ${FONT_TEXT}`),
      fonts.load(`500 40px ${FONT_MONO}`),
    ]);
  } catch {
    // System fallbacks in the font stacks are fine.
  }
}

/**
 * Renders the image and hands it to the student: the share sheet on touch phones (where
 * "Save Image" is one tap from the wallpaper picker), a PNG download everywhere else.
 */
export async function downloadLockScreen(schedule: ScheduleDocument, options: LockScreenOptions & { fileName: string }): Promise<void> {
  await fontsReady();
  const canvas = document.createElement("canvas");
  if (!drawLockScreen(canvas, schedule, options)) throw new Error("canvas unavailable");
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("canvas export failed");
  const file = new File([blob], options.fileName, { type: "image/png" });
  const coarse = window.matchMedia?.("(pointer: coarse)").matches ?? false;
  if (coarse && typeof navigator.canShare === "function" && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return;
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      // Fall through to a plain download.
    }
  }
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = options.fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 4000);
}
