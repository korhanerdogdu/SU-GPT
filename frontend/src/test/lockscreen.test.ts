import { describe, expect, it } from "vitest";
import {
  drawLockScreen,
  formatMinutes,
  LOCK_SCREEN_BOTTOM_CLEAR,
  LOCK_SCREEN_HEIGHT,
  LOCK_SCREEN_TOP_CLEAR,
  lockScreenLayout,
} from "@/lib/lockscreen";
import { parseScheduleText, type ScheduleDocument, type ScheduleItem, type ScheduleMeeting } from "@/lib/schedule";

function item(courseCode: string, meetings: Array<[string, string, string, string?]>, overrides: Partial<ScheduleItem> = {}): ScheduleItem {
  return {
    id: `${courseCode}-${overrides.section ?? "A"}`,
    bundleId: courseCode,
    courseCode,
    title: courseCode,
    crn: "20001",
    section: "A",
    component: "Ders",
    componentCode: "",
    componentKind: "primary",
    instructor: "",
    location: "",
    meetings: meetings.map(([day, start, end, location]) => ({ day, start, end, location }) as ScheduleMeeting),
    ...overrides,
  };
}

function schedule(items: ScheduleItem[]): ScheduleDocument {
  return { version: 1, term: "202601", termLabel: "", updatedAt: "", source: "manual", items };
}

describe("lock-screen layout", () => {
  it("runs the time axis from the earliest start to the latest end in whole hours", () => {
    const layout = lockScreenLayout(
      [item("MATH 201", [["T", "08:40", "10:30"]]), item("HUM 201", [["R", "13:40", "15:30"]])],
      "tr",
    );
    expect(formatMinutes(layout.start)).toBe("08:40");
    expect(formatMinutes(layout.end)).toBe("15:40");
    expect(layout.marks.map(formatMinutes)).toEqual(["08:40", "09:40", "10:40", "11:40", "12:40", "13:40", "14:40", "15:40"]);
  });

  it("always shows Monday to Friday, empty days included, and adds Saturday only when a class meets then", () => {
    const weekdays = lockScreenLayout([item("CS 300", [["T", "13:40", "15:30"]])], "tr");
    expect(weekdays.columns.map((column) => column.label)).toEqual(["Pzt", "Sal", "Çar", "Per", "Cum"]);
    expect(weekdays.blocks).toHaveLength(1);
    expect(weekdays.blocks[0].column).toBe(1);

    const saturday = lockScreenLayout([item("CS 300", [["S", "09:40", "11:30"]])], "en");
    expect(saturday.columns.map((column) => column.label)).toEqual(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]);
    expect(saturday.blocks[0].column).toBe(5);
  });

  it("puts each class in a block with code, section and its own short room", () => {
    const [block] = lockScreenLayout(
      [item("CS 201", [["M", "10:40", "12:30", "Fac. of Engin. and Nat. Sci. G077"]], { section: "A1" })],
      "tr",
    ).blocks;
    expect(block).toMatchObject({ code: "CS 201", section: "A1", room: "FENS G077", lane: 0, lanes: 1, conflict: false });
    expect(block.end - block.start).toBe(110);
  });

  it("splits overlapping classes into side-by-side lanes and marks them as conflicts", () => {
    const layout = lockScreenLayout(
      [
        item("CS 412", [["M", "08:40", "10:30"]]),
        item("MATH 306", [["M", "08:40", "09:30"]]),
        item("EE 202", [["M", "09:40", "11:30"]]),
        item("ECON 201", [["M", "13:40", "14:30"]]),
      ],
      "tr",
    );
    const byCode = Object.fromEntries(layout.blocks.map((block) => [block.code, block]));
    expect([byCode["CS 412"].lane, byCode["MATH 306"].lane, byCode["EE 202"].lane]).toEqual([0, 1, 1]);
    expect([byCode["CS 412"].lanes, byCode["MATH 306"].lanes, byCode["EE 202"].lanes]).toEqual([2, 2, 2]);
    expect([byCode["CS 412"].conflict, byCode["MATH 306"].conflict, byCode["EE 202"].conflict]).toEqual([true, true, true]);
    // A class after the cluster is on its own again.
    expect(byCode["ECON 201"]).toMatchObject({ lane: 0, lanes: 1, conflict: false });
    expect(layout.hasConflict).toBe(true);
  });

  it("does not count back-to-back classes or two meetings of the same section as a clash", () => {
    const layout = lockScreenLayout(
      [item("CS 201", [["W", "08:40", "09:30"], ["W", "09:30", "10:30"]]), item("MATH 201", [["W", "10:30", "11:30"]])],
      "tr",
    );
    expect(layout.blocks.every((block) => !block.conflict && block.lanes === 1)).toBe(true);
    expect(layout.hasConflict).toBe(false);
  });

  it("lists classes without an announced time separately, once per course", () => {
    const layout = lockScreenLayout(
      [item("CS 201", [["M", "10:40", "11:30"]]), item("PROJ 201", []), item("PROJ 201", [], { id: "PROJ 201-B" }), item("CIP 101N", [])],
      "tr",
    );
    expect(layout.tba).toEqual(["PROJ 201", "CIP 101N"]);
    expect(layout.blocks.map((block) => block.code)).toEqual(["CS 201"]);
  });

  it("has no axis when nothing has a time", () => {
    const layout = lockScreenLayout([item("PROJ 201", [])], "tr");
    expect(layout).toMatchObject({ blocks: [], marks: [], tba: ["PROJ 201"], hasConflict: false });
  });
});

/** A canvas whose 2D context records what is drawn, with text widths of 0.6 em per character. */
function recordingCanvas() {
  const texts: Array<{ text: string; x: number; y: number; font: string }> = [];
  const rects: Array<{ x: number; y: number; w: number; h: number }> = [];
  let font = "10px sans-serif";
  const context = new Proxy(
    {
      get font() {
        return font;
      },
      set font(value: string) {
        font = value;
      },
      measureText: (text: string) => ({ width: text.length * 0.6 * Number(/(\d+)px/.exec(font)?.[1] ?? 10) }),
      fillText: (text: string, x: number, y: number) => texts.push({ text, x, y, font }),
      fillRect: (x: number, y: number, w: number, h: number) => rects.push({ x, y, w, h }),
      createRadialGradient: () => ({ addColorStop: () => undefined }),
    } as Record<string, unknown>,
    {
      get: (target, key: string) => (key in target ? target[key] : () => undefined),
      set: (target, key: string, value) => {
        target[key] = value;
        return true;
      },
    },
  );
  const canvas = { width: 0, height: 0, getContext: () => context } as unknown as HTMLCanvasElement;
  return { canvas, texts, rects };
}

describe("lock-screen drawing", () => {
  const week = schedule([
    item("CS 201", [["M", "10:40", "12:30", "Fac. of Engin. and Nat. Sci. G077"]]),
    item("ENS 491", [["M", "11:40", "13:30", "Sabancı Business School G060"]]),
    item("HUM 201", [["R", "13:40", "15:30", "Fac. of Arts and Social Sci. G018"]], { section: "B" }),
    item("PROJ 201", []),
  ]);

  it("keeps the clock area and the bottom buttons clear and draws the week in between", () => {
    const { canvas, texts } = recordingCanvas();
    expect(drawLockScreen(canvas, week, { theme: "dark", locale: "tr", termLabel: "2026 Güz", tbaLabel: "Saati açıklanmayanlar" })).toBe(true);
    expect(canvas.width).toBe(1179);
    expect(canvas.height).toBe(2556);
    for (const text of texts) {
      expect(text.y, text.text).toBeGreaterThan(LOCK_SCREEN_TOP_CLEAR);
      expect(text.y, text.text).toBeLessThan(LOCK_SCREEN_HEIGHT - LOCK_SCREEN_BOTTOM_CLEAR);
    }
    const drawn = texts.map((text) => text.text);
    expect(drawn).toEqual(expect.arrayContaining(["2026 Güz", "PZT", "CUM", "10:40", "HUM 201", "FASS G018", "Çakışıyor", "SAATİ AÇIKLANMAYANLAR", "PROJ 201"]));
  });

  it("writes the time axis in the monospaced face so the digits line up", () => {
    const { canvas, texts } = recordingCanvas();
    drawLockScreen(canvas, week, { theme: "light", locale: "en", termLabel: "2026 Fall", tbaLabel: "Time not announced" });
    const axis = texts.filter((text) => /^\d\d:\d\d$/.test(text.text));
    expect(axis.length).toBeGreaterThan(3);
    for (const label of axis) expect(label.font).toMatch(/IBM Plex Mono/);
    expect(texts.map((text) => text.text)).toContain("Conflict");
  });

  it("keeps a Saturday meeting from the official schedule text instead of dropping it", () => {
    expect(parseScheduleText("S 09:40-11:30")).toEqual([{ day: "S", start: "09:40", end: "11:30" }]);
    expect(parseScheduleText("Cumartesi 13:40-15:30")[0]?.day).toBe("S");
  });
});
