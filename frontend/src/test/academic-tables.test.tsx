import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import ChatMessages, { type Message } from "@/components/chat/ChatMessages";
import type { StructuredContent } from "@/lib/api";
import { auditContent, auditResponse, compareContent, compareResponse, whatIfContent, whatIfResponse } from "./academicFixtures";
import { renderApp } from "./render";

function answer(content: string, structuredContent: StructuredContent, intent = "course_requirement_lookup"): Message {
  return { id: `a-${Math.random()}`, role: "assistant", content, intent, structuredContent };
}

function cellsOf(row: HTMLElement) {
  return within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent?.replace(/\s+/g, " ").trim());
}

describe("what-if answer", () => {
  it("puts the one-sentence result first and the before/after table under it", () => {
    renderApp(<ChatMessages messages={[answer(whatIfResponse, whatIfContent)]} />);
    const view = whatIfContent.view!;
    expect(view.type).toBe("whatif");
    // The headline is the tool's sentence; the prose duplicate is not shown twice.
    expect(screen.getByText(view.headline)).toBeInTheDocument();
    expect(screen.queryByText(/dersini aldığını varsayarsak/)).toBeNull();
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual([
      "Koşul",
      "Şimdi",
      "Dersi geçersemöngörü",
      "Kalan",
    ]);
  });

  it("shows every number exactly as the tool computed it, with the change and its unit", () => {
    renderApp(<ChatMessages messages={[answer(whatIfResponse, whatIfContent)]} />);
    if (whatIfContent.view?.type !== "whatif") throw new Error("fixture");
    for (const row of whatIfContent.view.rows) {
      const header = screen.getByRole("rowheader", { name: new RegExp(`^${row.label}`) });
      const cells = cellsOf(header.closest("tr") as HTMLElement);
      expect(cells[0]).toBe(`${row.before} / ${row.required}`);
      expect(cells[1]).toContain(`${row.after} / ${row.required}`);
      if (row.delta) expect(cells[1]).toContain(`+${row.delta} ${row.unit}`);
      else expect(cells[1]).not.toContain("+");
      if (row.remaining_after) expect(cells[2]).toBe(`${row.remaining_after} ${row.unit}`);
    }
    // Only the rows the course changes are marked.
    const changed = whatIfContent.view.rows.filter((row) => row.delta);
    expect(screen.getAllByText(/^\+\d/)).toHaveLength(changed.length);
  });

  it("names the curriculum term and links its official page", () => {
    renderApp(<ChatMessages messages={[answer(whatIfResponse, whatIfContent)]} />);
    expect(screen.getByText("CS · 2023-2024 Güz müfredatı")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Resmî sayfa/ })).toHaveAttribute("href", expect.stringMatching(/^https:\/\/www\.sabanciuniv\.edu\//));
  });

  it("shows the course's own credits apart from what lands in a requirement when they differ", () => {
    if (whatIfContent.view?.type !== "whatif") throw new Error("fixture");
    const split = {
      ...whatIfContent,
      view: { ...whatIfContent.view, counted_su: { "Alan seçmelileri": 2 } },
    } as StructuredContent;
    renderApp(<ChatMessages messages={[answer(whatIfResponse, split)]} />);
    expect(screen.getByText("Dersin kredisi 3 SU; koşullara sayılan 2 SU.")).toBeInTheDocument();
  });
});

describe("two-course comparison", () => {
  it("puts courses in columns and decision criteria in rows", () => {
    renderApp(<ChatMessages messages={[answer(compareResponse, compareContent)]} />);
    const table = screen.getByRole("table");
    const headers = within(table).getAllByRole("columnheader").map((th) => th.textContent ?? "");
    expect(headers[0]).toBe("Kriter");
    expect(headers[1]).toMatch(/^MATH 306/);
    expect(headers[2]).toMatch(/^ENS 208/);
    // Both close the same gap: said once on the criterion, not left for the reader to compare.
    const gap = screen.getByRole("rowheader", { name: /Kapattığı açık/ });
    expect(gap).toHaveTextContent("İkisinde aynı");
    expect(cellsOf(gap.closest("tr") as HTMLElement)).toEqual(["3 SU", "3 SU"]);
    // Where they differ, the larger contribution is marked.
    const basic = screen.getByRole("rowheader", { name: /Temel bilim ECTS/ }).closest("tr") as HTMLElement;
    const [math, ens] = within(basic).getAllByRole("cell");
    expect(math.className).toContain("bg-primary-subtle");
    expect(ens.className).not.toContain("bg-primary-subtle");
  });
});

describe("graduation summary", () => {
  it("reads as requirement, completed / required, remaining, status", () => {
    renderApp(<ChatMessages messages={[answer(auditResponse, auditContent, "graduation_status")]} />);
    const table = screen.getByRole("table", { name: "Mezuniyet koşulların" });
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual([
      "Koşul",
      "Tamamlanan / Gereken",
      "Kalan",
      "Durum",
    ]);
    const su = auditContent.tables!.find((t) => t.id === "degree-audit-su")!;
    for (const row of su.rows) {
      const header = within(table).getByRole("rowheader", { name: new RegExp(`^${row.category}`) });
      const cells = cellsOf(header.closest("tr") as HTMLElement);
      expect(cells[0]).toBe(`${row.completed} / ${row.required} SU`); // unit is read out, shown once under "Kalan"
      expect(cells[1]).toBe(`${row.remaining} SU`);
    }
    // An alternative-course rule is one requirement that any option satisfies.
    expect(screen.getByText("MATH 201 ya da MATH 212")).toBeInTheDocument();
    expect(screen.getAllByText("· biri yeter").length).toBeGreaterThan(0);
  });

  it("never turns an unknown value into zero", () => {
    const unknown = {
      kind: "degree_audit",
      tables: [
        {
          id: "degree-audit-su",
          title: "x",
          columns: [],
          rows: [{ category: "Serbest seçmeliler", completed: null, required: 15, remaining: null, courses: "" }],
        },
      ],
    } as StructuredContent;
    renderApp(<ChatMessages messages={[answer("…", unknown, "graduation_status")]} />);
    const row = screen.getByRole("rowheader", { name: /Serbest seçmeliler/ }).closest("tr") as HTMLElement;
    expect(cellsOf(row)).toEqual(["— / 15 SU", "—", "Bilinmiyor"]);
  });
});

describe("robustness", () => {
  it("falls back to the plain table when the view is malformed, and keeps the answer text", () => {
    const broken = { ...whatIfContent, view: { type: "whatif", headline: 3, rows: "x" } } as unknown as StructuredContent;
    renderApp(<ChatMessages messages={[answer(whatIfResponse, broken)]} />);
    expect(screen.getByText(/dersini aldığını varsayarsak/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Önce / sonra" })).toBeInTheDocument();
  });

  it("a view that throws while drawing leaves the rest of the conversation readable", () => {
    if (whatIfContent.view?.type !== "whatif") throw new Error("fixture");
    const poisoned = {
      ...whatIfContent,
      // Passes the shape check but throws inside the component (`.join` of a non-array).
      view: { ...whatIfContent.view, courses: [{ code: "CS 300", su_credits: 3, prerequisites_missing: { length: 2 } }] },
    } as unknown as StructuredContent;
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    renderApp(
      <ChatMessages messages={[{ id: "q", role: "user", content: "CS 300?" }, answer(whatIfResponse, poisoned)]} />,
    );
    spy.mockRestore();
    expect(screen.getByText("CS 300?")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("long lists show the first rows in source order, then 'show all (N)'", () => {
    const rows = Array.from({ length: 12 }, (_, i) => ({ code: `CS ${401 + i}`, title: `Ders ${i + 1}` }));
    const list = {
      kind: "category_courses",
      tables: [{ id: "list", title: "Alan seçmelileri", columns: [{ key: "code", label: "Ders" }, { key: "title", label: "Ad" }], rows }],
    } as StructuredContent;
    renderApp(<ChatMessages messages={[answer("Liste:", list)]} />);
    expect(screen.getAllByRole("rowheader").map((th) => th.textContent)).toEqual(rows.slice(0, 8).map((r) => r.code));
    fireEvent.click(screen.getByRole("button", { name: "Tümünü göster (12)" }));
    expect(screen.getAllByRole("rowheader").map((th) => th.textContent)).toEqual(rows.map((r) => r.code));
  });

  it("an old answer saved as a markdown table still renders as a table", () => {
    renderApp(
      <ChatMessages
        messages={[{ id: "old", role: "assistant", content: "| Koşul | Kalan |\n|---|---|\n| Alan seçmelileri | 9 SU |" }]}
      />,
    );
    expect(within(screen.getByRole("table")).getByText("9 SU")).toBeInTheDocument();
  });
});
