import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import AppShell from "@/components/layout/AppShell";
import ThemeToggle from "@/components/ThemeToggle";
import LoginPage from "@/pages/LoginPage";
import ProfilePage from "@/pages/ProfilePage";
import CoursesPage from "@/pages/CoursesPage";
import CourseReviewPolicyPage from "@/pages/CourseReviewPolicyPage";
import SchedulePage from "@/pages/SchedulePage";
import { clearCourseCreditCache } from "@/lib/course-credits";
import { lockScreenDays } from "@/lib/lockscreen";
import {
  createScheduleDocument,
  MAX_TERM_SU_CREDITS,
  scheduleCreditSummary,
  scheduleStorageKey,
  shortRoom,
  type ScheduleItem,
} from "@/lib/schedule";
import { renderApp } from "./render";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Catalogue credits by code; everything else answers with an empty, valid body. */
function mockApi(credits: Record<string, number> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://test");
      if (url.pathname.endsWith("/courses/")) {
        const code = url.searchParams.get("search") ?? "";
        return json({ courses: code in credits ? [{ id: code, code, title: code, su_credits: credits[code] }] : [] });
      }
      if (url.pathname.includes("/schedule") && init?.method === "PUT") return json({ schedule: null, revision: 1 });
      if (url.pathname.includes("/users/") && url.pathname.endsWith("/schedule")) return json({ schedule: null, revision: 0 });
      if (url.pathname.includes("/schedule")) return json({ sections: [], has_more: false });
      if (url.pathname.includes("/curricula")) return json({ programs: [], majors: [], minors: [] });
      if (url.pathname.includes("/profile")) return json({ major: "CS", curriculum_term: "202401" });
      if (url.pathname.includes("/course-reviews/policy")) return json({ enabled: false });
      if (url.pathname.includes("/courses")) return json({ courses: [] });
      if (url.pathname.includes("/gpa")) return json({ gpa: null });
      return json({});
    }),
  );
}

function stubViewport(match: (query: string) => boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: match(query),
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
}

function item(courseCode: string, overrides: Partial<ScheduleItem> = {}): ScheduleItem {
  return {
    id: `${courseCode}-A`,
    bundleId: courseCode,
    courseCode,
    title: courseCode,
    crn: String(10000 + courseCode.length * 7 + courseCode.charCodeAt(courseCode.length - 1)),
    section: "A",
    component: "Ders",
    componentCode: "",
    componentKind: "primary",
    instructor: "",
    location: "",
    meetings: [],
    ...overrides,
  };
}

function seed(items: ScheduleItem[]) {
  localStorage.setItem(scheduleStorageKey("student"), JSON.stringify(createScheduleDocument(items, { updatedAt: new Date().toISOString() })));
}

beforeEach(() => clearCourseCreditCache());
afterEach(() => {
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute("data-theme");
});

describe("theme toggle", () => {
  it("switches dark ↔ light in one click each, with no system step", () => {
    renderApp(<ThemeToggle />);
    const root = document.documentElement;
    const start = root.dataset.theme;
    const button = screen.getByRole("button", { name: start === "dark" ? "Açık temaya geç" : "Koyu temaya geç" });
    fireEvent.click(button);
    const second = root.dataset.theme;
    expect(second).not.toBe(start);
    expect(localStorage.getItem("advisu-theme")).toBe(second);
    fireEvent.click(button);
    expect(root.dataset.theme).toBe(start);
    fireEvent.click(button);
    expect(root.dataset.theme).toBe(second);
    expect(button).toHaveAccessibleName(second === "dark" ? "Açık temaya geç" : "Koyu temaya geç");
  });
});

describe("help button", () => {
  it("offers three actionable steps, each linking to where it is done", () => {
    renderApp(<AppShell title="x">y</AppShell>, { role: "student", route: "/schedule" });
    fireEvent.click(screen.getByRole("button", { name: "Yardım" }));
    const dialog = screen.getByRole("dialog", { name: "Daha doğru yanıtlar için" });
    const links = within(dialog).getAllByRole("link");
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/profile", "/courses", "/"]);
    expect(links[0]).toHaveTextContent("Profil'de bölümünü ve giriş dönemini doğru seçtiğinden emin ol");
    expect(links[1]).toHaveTextContent("transkriptinden yükleyebilirsin");
    expect(links[2]).toHaveTextContent("sohbete aldığın dersleri yazarak");
  });

  it("the chat step starts a fresh conversation when opened from another page", () => {
    renderApp(<AppShell title="x">y</AppShell>, { role: "student", route: "/schedule" });
    localStorage.setItem("advisu-session:student", "old-session");
    fireEvent.click(screen.getByRole("button", { name: "Yardım" }));
    fireEvent.click(within(screen.getByRole("dialog")).getAllByRole("link")[2]);
    expect(localStorage.getItem("advisu-session:student")).not.toBe("old-session");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("sign-in and profile copy", () => {
  it("login shows the plain promise, no stats or course-project footer", () => {
    const { container } = renderApp(<LoginPage />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Hangi dersleri alabileceğini kolayca gör");
    expect(container.textContent ?? "").not.toMatch(/11 program|müfredat yılı|Ne kaldığını|CS 455/);
    expect(container.querySelector('img[src="/campus/campus-1.jpg"]')).not.toBeNull();
  });

  it("profile shows neither the account type nor the 'signed in on this device' note", async () => {
    mockApi();
    const { container } = renderApp(<ProfilePage />, { role: "admin" });
    expect(screen.getByRole("heading", { name: "Hesap" })).toBeInTheDocument();
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/Hesap türü|Yönetici|Öğrenci|Bu cihazda oturumun açık/);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });
});

describe("courses and course reviews", () => {
  it("has no course-documents upload section, even for administrators", async () => {
    mockApi();
    const { container } = renderApp(<CoursesPage />, { role: "admin" });
    expect(screen.queryByText("Ders belgeleri")).toBeNull();
    expect(container.querySelector("input[type=file][multiple]")).toBeNull();
    // The transcript import stays.
    expect(container.querySelector('input[type=file][accept*="pdf"]')).not.toBeNull();
    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });

  it("states the review rules in plain sentences, with a calm one-line 'switched off' note", async () => {
    mockApi();
    const { container } = renderApp(<CourseReviewPolicyPage />);
    const note = await screen.findByText("Ders değerlendirme şu an kapalı.");
    expect(note.tagName).toBe("P");
    expect(note.className).not.toMatch(/bg-accent|border/);
    const text = container.textContent ?? "";
    expect(text).not.toContain("Yayınlanırsa");
    expect(text).not.toContain("Veri kuralları");
    const rules = screen.getAllByRole("listitem");
    expect(rules).toHaveLength(7);
    for (const rule of rules) expect(rule.querySelector("svg")).toBeNull();
    expect(text).toContain("isimsiz");
    expect(text).toContain("en az 10");
  });
});

describe("schedule credits, conflicts and lock-screen image", () => {
  it("counts each course's SU credits once, against the 20-credit term maximum", () => {
    const items = [item("CS 201"), item("CS 201", { id: "CS 201-R", section: "A1", componentKind: "secondary" }), item("MATH 102"), item("XYZ 999")];
    expect(scheduleCreditSummary(items, { "CS 201": 3, "MATH 102": 4 })).toEqual({ total: 7, unknown: ["XYZ 999"] });
    expect(MAX_TERM_SU_CREDITS).toBe(20);
  });

  it("shortens building names the way students say them", () => {
    expect(shortRoom("Fac. of Engin. and Nat. Sci. G077")).toBe("FENS G077");
    expect(shortRoom("Fac.of Arts and Social Sci. G018 | Fac.of Arts and Social Sci. 1010")).toBe("FASS G018 / FASS 1010");
    expect(shortRoom("Sabancı Business School G060")).toBe("SBS G060");
  });

  it("lists each class with time, section and its own room for the lock screen", () => {
    const days = lockScreenDays(
      [
        item("CS 201", {
          location: "Fac. of Engin. and Nat. Sci. G077 | Fac. of Engin. and Nat. Sci. L045",
          meetings: [
            { day: "M", start: "10:40", end: "11:30" },
            { day: "W", start: "08:40", end: "10:30" },
          ],
        }),
        item("MATH 102", { meetings: [{ day: "M", start: "08:40", end: "10:30", location: "University Center 1093" }] }),
      ],
      "tr",
    );
    expect(days.map((day) => day.label)).toEqual(["Pazartesi", "Çarşamba"]);
    expect(days[0].rows.map((row) => [row.start, row.code, row.section, row.room])).toEqual([
      ["08:40", "MATH 102", "A", "UC 1093"],
      ["10:40", "CS 201", "A", "FENS G077"],
    ]);
    expect(days[1].rows[0].room).toBe("FENS L045");
  });

  it("shows 'x/20 SU kredi' instead of the CRN count, a quiet conflict chip, and the lock-screen download", async () => {
    mockApi({ "CS 201": 3, "MATH 102": 4 });
    seed([item("CS 201", { meetings: [{ day: "M", start: "08:40", end: "10:30" }] }), item("MATH 102", { meetings: [{ day: "T", start: "08:40", end: "10:30" }] })]);
    renderApp(<SchedulePage />, { role: "student" });
    const credits = await screen.findByText("7/20 SU kredi");
    expect(credits.closest('[role="status"]')!.className).not.toContain("text-warning");
    expect(screen.queryByText("CRN", { exact: true })).toBeNull();
    const conflict = screen.getByText("Çakışma yok");
    expect(conflict.querySelector("svg")).toBeNull();
    expect(screen.getAllByRole("button", { name: "Kilit ekranı görseli indir" }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /Excel/ })).toBeNull();
  });

  it("turns the credit counter into a warning above 20 SU credits", async () => {
    const codes = ["CS 201", "CS 204", "MATH 201", "MATH 203", "ECON 201", "HIST 191", "SPS 101"];
    mockApi(Object.fromEntries(codes.map((code) => [code, 3])));
    seed(codes.map((code) => item(code)));
    renderApp(<SchedulePage />, { role: "student" });
    const credits = await screen.findByText("21/20 SU kredi");
    expect(credits.closest('[role="status"]')!.className).toContain("text-warning");
  });

  it("on phones, lists the week day by day with time, section and room visible", async () => {
    stubViewport((query) => query.includes("max-width"));
    mockApi({ "CS 201": 3 });
    seed([item("CS 201", { section: "B", meetings: [{ day: "W", start: "13:40", end: "15:30", location: "Fac. of Engin. and Nat. Sci. G077" }] })]);
    renderApp(<SchedulePage />, { role: "student" });
    const day = screen.getByRole("region", { name: "Çarşamba" });
    expect(within(day).getByText("13:40")).toBeInTheDocument();
    expect(within(day).getByText("15:30")).toBeInTheDocument();
    expect(within(day).getByText("B")).toBeInTheDocument();
    expect(within(day).getByText("FENS G077")).toBeInTheDocument();
    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });
});
