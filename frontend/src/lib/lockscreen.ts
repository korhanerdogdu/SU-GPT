import tokens from "@/design/tokens.json";
import { localizedWeekDays, type Locale } from "@/localization/resources";
import { meetingLocation, shortRoom, type ScheduleDocument, type ScheduleItem } from "@/lib/schedule";

/**
 * The weekly schedule as a phone lock-screen image, drawn with the Canvas 2D API (no dependency).
 *
 * 1179 × 2556 px (an iPhone screen at 3×). The top 31 % stays empty for the clock and date, the
 * bottom 260 px for the torch and camera buttons. In between, day by day, one line per class:
 * time · course code · section · room, sized as large as the week allows so it stays legible on
 * the phone. Colours come from the design tokens: the night tile (#081A33) in the dark theme,
 * the light page colour otherwise; course bars use the same categorical colours as the web grid.
 */
export const LOCK_SCREEN_WIDTH = 1179;
export const LOCK_SCREEN_HEIGHT = 2556;
const TOP_CLEAR = Math.round(LOCK_SCREEN_HEIGHT * 0.31);
const BOTTOM_CLEAR = 260;
const SIDE = 64;

const FONT_TEXT = `"${tokens.font.family.text}", ${tokens.font.fallback.text.join(", ")}`;
const FONT_MONO = `"${tokens.font.family.mono}", ${tokens.font.fallback.mono.join(", ")}`;

interface Palette {
  background: string;
  bloom: string;
  row: string;
  rowBorder: string | null;
  foreground: string;
  muted: string;
  day: string;
}

const PALETTES: Record<"light" | "dark", Palette> = {
  dark: {
    background: tokens.color.light.night,
    bloom: "rgba(36, 112, 194, 0.34)",
    row: "rgba(255, 255, 255, 0.07)",
    rowBorder: null,
    foreground: tokens.color.inverse.foreground,
    muted: tokens.color.inverse["foreground-muted"],
    day: tokens.color.light.accent,
  },
  light: {
    background: tokens.color.light.background,
    bloom: "rgba(0, 75, 147, 0.10)",
    row: tokens.color.light.surface,
    rowBorder: tokens.color.light.border,
    foreground: tokens.color.light.foreground,
    muted: tokens.color.light["foreground-muted"],
    day: tokens.color.light["primary-emphasis"],
  },
};

export interface LockScreenRow {
  start: string;
  end: string;
  code: string;
  section: string;
  room: string;
  colour: string;
  conflict: boolean;
}

export interface LockScreenDay {
  label: string;
  rows: LockScreenRow[];
}

function minutes(value: string): number {
  const [hour, minute] = value.split(":").map(Number);
  return hour * 60 + minute;
}

/** Same course → colour mapping as the web week grid (SchedulePage `colourFor`). */
export function courseColour(code: string): string {
  let hash = 0;
  for (const character of code) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  const values = tokens.color.categorical.values;
  return values[hash % values.length];
}

/** Days with classes, in week order, each with its classes sorted by start time. */
export function lockScreenDays(items: ScheduleItem[], locale: Locale): LockScreenDay[] {
  const all = items.flatMap((item) =>
    item.meetings.map((meeting, index) => ({ item, meeting, location: meetingLocation(item, index) })),
  );
  return localizedWeekDays(locale)
    .map((day) => {
      const today = all.filter(({ meeting }) => meeting.day === day.code);
      const rows = today
        .map(({ item, meeting, location }) => ({
          start: meeting.start,
          end: meeting.end,
          code: item.courseCode,
          section: item.section || item.component,
          room: shortRoom(location),
          colour: courseColour(item.courseCode),
          conflict: today.some(
            (other) =>
              other.item.id !== item.id &&
              minutes(other.meeting.start) < minutes(meeting.end) &&
              minutes(other.meeting.end) > minutes(meeting.start),
          ),
        }))
        .sort((a, b) => minutes(a.start) - minutes(b.start) || a.code.localeCompare(b.code));
      return { label: day.label, rows };
    })
    .filter((day) => day.rows.length > 0);
}

/** Shrinks `text` with an ellipsis until it fits `maxWidth` at the context's current font. */
function fit(context: CanvasRenderingContext2D, text: string, maxWidth: number): string {
  if (context.measureText(text).width <= maxWidth) return text;
  let value = text;
  while (value.length > 1 && context.measureText(`${value}…`).width > maxWidth) value = value.slice(0, -1);
  return `${value.trimEnd()}…`;
}

function roundedRect(context: CanvasRenderingContext2D, x: number, y: number, width: number, height: number, radius: number) {
  context.beginPath();
  context.moveTo(x + radius, y);
  context.arcTo(x + width, y, x + width, y + height, radius);
  context.arcTo(x + width, y + height, x, y + height, radius);
  context.arcTo(x, y + height, x, y, radius);
  context.arcTo(x, y, x + width, y, radius);
  context.closePath();
}

export interface LockScreenOptions {
  theme: "light" | "dark";
  locale: Locale;
  /** e.g. "2026 Güz"; drawn small above the first day. */
  termLabel: string;
  /** Heading for classes without an announced time. */
  tbaLabel: string;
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

  context.fillStyle = palette.background;
  context.fillRect(0, 0, W, H);
  const bloom = context.createRadialGradient(W * 0.85, H * 0.08, 0, W * 0.85, H * 0.08, W * 0.95);
  bloom.addColorStop(0, palette.bloom);
  bloom.addColorStop(1, "rgba(0, 0, 0, 0)");
  context.fillStyle = bloom;
  context.fillRect(0, 0, W, H);

  const days = lockScreenDays(schedule.items, options.locale);
  const tba = [...new Set(schedule.items.filter((item) => item.meetings.length === 0).map((item) => item.courseCode))];
  const rowCount = days.reduce((sum, day) => sum + day.rows.length, 0);

  // One size unit F (the course-code size) for everything, as large as the week allows.
  const top = TOP_CLEAR + 24;
  const bottom = H - BOTTOM_CLEAR;
  const available = bottom - top;
  // Vertical budget in units of F: header 1.4, each class row 1.6, each day heading 1.55,
  // the "time not announced" line 2.4. F never grows past 56 px and always fits the band.
  const units = 1.4 + rowCount * 1.6 + days.length * 1.55 + (tba.length ? 2.4 : 0);
  const F = Math.max(16, Math.min(56, Math.floor(available / Math.max(units, 1))));
  const small = Math.round(F * 0.8);

  let y = top;
  context.textBaseline = "middle";

  // Header: term on the left, the product name on the right.
  context.font = `600 ${Math.round(F * 0.62)}px ${FONT_TEXT}`;
  context.fillStyle = palette.muted;
  context.textAlign = "left";
  context.fillText(options.termLabel, SIDE, y + F * 0.5);
  context.textAlign = "right";
  context.font = `700 ${Math.round(F * 0.62)}px ${FONT_TEXT}`;
  context.fillText("adviSU", W - SIDE, y + F * 0.5);
  context.textAlign = "left";
  y += F * 1.4;

  // Column positions inside a row: bar · time · code · section · room.
  context.font = `600 ${small}px ${FONT_MONO}`;
  const timeWidth = context.measureText("00:00–00:00").width;
  const xTime = SIDE + F * 0.6;
  const xCode = xTime + timeWidth + F * 0.55;
  context.font = `800 ${F}px ${FONT_TEXT}`;
  const codeWidth = Math.max(
    context.measureText("MATH 204").width,
    ...days.flatMap((day) => day.rows.map((row) => context.measureText(row.code).width)),
  );
  const xSection = xCode + codeWidth + F * 0.45;
  context.font = `700 ${small}px ${FONT_TEXT}`;
  const sectionWidth = Math.max(
    context.measureText("A1").width,
    ...days.flatMap((day) => day.rows.map((row) => context.measureText(row.section).width)),
  );
  const xRoom = Math.min(xSection + sectionWidth + F * 0.55, W - SIDE - F * 4);
  const rowWidth = W - SIDE * 2;

  for (const day of days) {
    y += F * 0.3;
    context.font = `800 ${Math.round(F * 0.66)}px ${FONT_TEXT}`;
    context.fillStyle = palette.day;
    context.fillText(day.label.toLocaleUpperCase(options.locale === "tr" ? "tr-TR" : "en-US"), SIDE, y + F * 0.55);
    y += F * 1.25;

    for (const row of day.rows) {
      const height = F * 1.45;
      roundedRect(context, SIDE, y, rowWidth, height, F * 0.32);
      context.fillStyle = palette.row;
      context.fill();
      if (palette.rowBorder) {
        context.strokeStyle = palette.rowBorder;
        context.lineWidth = 2;
        context.stroke();
      }
      context.save();
      roundedRect(context, SIDE, y, rowWidth, height, F * 0.32);
      context.clip();
      context.fillStyle = row.conflict ? tokens.color.categorical.conflict : row.colour;
      context.fillRect(SIDE, y, F * 0.22, height);
      context.restore();

      const middle = y + height / 2;
      context.fillStyle = palette.foreground;
      context.font = `600 ${small}px ${FONT_MONO}`;
      context.fillText(`${row.start}–${row.end}`, xTime, middle);
      context.font = `800 ${F}px ${FONT_TEXT}`;
      context.fillText(fit(context, row.code, xSection - xCode - F * 0.3), xCode, middle);
      context.font = `700 ${small}px ${FONT_TEXT}`;
      context.fillText(fit(context, row.section, Math.max(xRoom - xSection - F * 0.3, F)), xSection, middle);
      context.font = `500 ${small}px ${FONT_TEXT}`;
      context.fillStyle = palette.muted;
      context.fillText(fit(context, row.room, W - SIDE - F * 0.5 - xRoom), xRoom, middle);
      y += height + F * 0.15;
    }
  }

  if (tba.length) {
    y += F * 0.3;
    context.font = `800 ${Math.round(F * 0.66)}px ${FONT_TEXT}`;
    context.fillStyle = palette.day;
    context.fillText(options.tbaLabel.toLocaleUpperCase(options.locale === "tr" ? "tr-TR" : "en-US"), SIDE, y + F * 0.55);
    y += F * 1.25;
    context.font = `700 ${small}px ${FONT_TEXT}`;
    context.fillStyle = palette.foreground;
    context.fillText(fit(context, tba.join(" · "), rowWidth), SIDE, y + F * 0.4);
  }
  return true;
}

async function fontsReady(): Promise<void> {
  const fonts = (document as Document & { fonts?: FontFaceSet }).fonts;
  if (!fonts) return;
  try {
    await Promise.all([
      fonts.load(`800 40px ${FONT_TEXT}`),
      fonts.load(`700 40px ${FONT_TEXT}`),
      fonts.load(`500 40px ${FONT_TEXT}`),
      fonts.load(`600 40px ${FONT_MONO}`),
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
