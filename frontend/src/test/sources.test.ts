import { describe, expect, it } from "vitest";
import { describeSource, describeSources, termLabel } from "@/lib/sources";

describe("plain-language source names", () => {
  it("names engine and file identifiers the way a student would", () => {
    expect(describeSource("Deterministic GPA projection (student's own course-history grades)", "tr")).toBe("Ders geçmişindeki notların");
    expect(describeSource("degree_requirements/CS/202301.jsonl", "tr")).toBe("CS mezuniyet koşulları (2023-2024 girişliler)");
    expect(describeSource("schedule/202502.jsonl", "tr")).toBe("2025-2026 Bahar resmî ders programı");
    expect(describeSource("raw/202502/20022/new_app.html", "en")).toBe("Spring 2025-2026 course syllabi");
    expect(describeSource("suggested_programs/sources/cs_sampleprograms_v2.xlsx_-_fast_track_2_1.pdf, page 2", "tr")).toBe("CS için önerilen ders planı");
    expect(describeSource("minors/ANALY-MINOR/202401.jsonl", "en")).toBe("ANALY minor requirements (2024-2025)");
  });

  it("never shows a file extension and removes duplicates", () => {
    const labels = describeSources(["course_catalog/current.jsonl", "course_catalog/current.jsonl", "notes_2024.xlsx"], "tr");
    expect(labels).toEqual(["Sabancı ders kataloğu", "Belge: notes 2024"]);
    expect(termLabel("202501", "tr")).toBe("2025-2026 Güz");
  });
});

describe("describeSourceLinks", () => {
  it("links a plain source name to its official page and names the syllabus course", async () => {
    const { describeSourceLinks } = await import("@/lib/sources");
    const out = describeSourceLinks(
      ["raw/202601/10004/new_app.html, page 1", "Deterministic degree audit", "suggested_programs/CS/standard.jsonl"],
      [
        { source_id: "raw/202601/10004/new_app.html", url: "https://apps.sabanciuniv.edu/courses/syllabus/view.php?cn=301", course_id: "ACC 301" },
        { source_id: "suggested_programs/CS/standard.jsonl", url: "https://cs.sabanciuniv.edu/plan.pdf" },
        { source_id: "evil", url: "https://example.com/x" },
      ],
      "tr",
    );
    expect(out[0].label.startsWith("ACC 301 · ")).toBe(true);
    expect(out[0].url).toContain("apps.sabanciuniv.edu");
    expect(out[1].url).toBeUndefined();
    expect(out[2].url).toBe("https://cs.sabanciuniv.edu/plan.pdf");
  });

  it("never links outside sabanciuniv.edu", async () => {
    const { describeSourceLinks } = await import("@/lib/sources");
    const out = describeSourceLinks(["x.pdf"], [{ source_id: "x.pdf", url: "https://sabanciuniv.edu.evil.com/a" }], "en");
    expect(out[0].url).toBeUndefined();
  });
});
