/**
 * Plain-language names for the sources the server reports with an answer.
 *
 * The server's `sources` are stable technical identifiers (file paths, engine names) that the
 * citation checks rely on, so they are never changed on the wire. The student sees what each one
 * actually is: "CS graduation requirements (for students who started in 2023-2024)", not
 * `degree_requirements/CS/202301.jsonl` or "Deterministic degree audit".
 */
import type { Locale } from "@/localization/resources";

type Labels = {
  audit: string;
  gpa: string;
  planner: string;
  pools: string;
  savedSchedule: string;
  schedule: (term: string) => string;
  scheduleAny: string;
  catalog: string;
  syllabi: (term: string) => string;
  syllabiAny: string;
  requirements: (program: string, term: string) => string;
  minor: (code: string, term: string) => string;
  suggested: (program: string) => string;
  suggestedAny: string;
  faculty: string;
  document: (name: string) => string;
};

const TR: Labels = {
  audit: "Ders geçmişin ve bölümünün mezuniyet koşulları",
  gpa: "Ders geçmişindeki notların",
  planner: "Bulunduğun döneme göre ders planı",
  pools: "Bölümünün müfredatındaki ders havuzları",
  savedSchedule: "Kayıtlı haftalık programın",
  schedule: (term) => `${term} resmî ders programı`,
  scheduleAny: "Resmî ders programı",
  catalog: "Sabancı ders kataloğu",
  syllabi: (term) => `${term} ders izlenceleri (syllabus)`,
  syllabiAny: "Ders izlenceleri (syllabus)",
  requirements: (program, term) => `${program} mezuniyet koşulları (${term} girişliler)`,
  minor: (code, term) => `${code} yan dal koşulları (${term})`,
  suggested: (program) => `${program} için önerilen ders planı`,
  suggestedAny: "Bölümün önerdiği ders planı",
  faculty: "Öğretim üyesi sayfaları",
  document: (name) => `Belge: ${name}`,
};

const EN: Labels = {
  audit: "Your course history and your program's graduation requirements",
  gpa: "The grades in your course history",
  planner: "Course plan for your current semester",
  pools: "Your program's course pools",
  savedSchedule: "Your saved weekly schedule",
  schedule: (term) => `${term} official class schedule`,
  scheduleAny: "Official class schedule",
  catalog: "Sabancı course catalogue",
  syllabi: (term) => `${term} course syllabi`,
  syllabiAny: "Course syllabi",
  requirements: (program, term) => `${program} graduation requirements (entry ${term})`,
  minor: (code, term) => `${code} minor requirements (${term})`,
  suggested: (program) => `Suggested course plan for ${program}`,
  suggestedAny: "Your department's suggested course plan",
  faculty: "Faculty pages",
  document: (name) => `Document: ${name}`,
};

/** "202301" → "2023-2024 Güz" / "Fall 2023-2024" (Sabancı term codes: 01 fall, 02 spring, 03 summer). */
export function termLabel(code: string, locale: Locale): string {
  const match = /^(\d{4})(0[123])$/.exec(code);
  if (!match) return code;
  const year = Number(match[1]);
  const span = `${year}-${year + 1}`;
  const season = {
    "01": locale === "tr" ? "Güz" : "Fall",
    "02": locale === "tr" ? "Bahar" : "Spring",
    "03": locale === "tr" ? "Yaz" : "Summer",
  }[match[2] as "01" | "02" | "03"];
  return locale === "tr" ? `${span} ${season}` : `${season} ${span}`;
}

/** Entry cohort: "202301" → "2023-2024". */
function cohort(code: string): string {
  const match = /^(\d{4})0[123]$/.exec(code);
  return match ? `${match[1]}-${Number(match[1]) + 1}` : code;
}

function readableName(raw: string): string {
  const base = raw.split("/").pop() ?? raw;
  return base
    .replace(/\.(pdf|docx?|xlsx?|pptx?|jsonl?|html?|csv|txt)(?=$|[_\s-])/gi, "")
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function describeSource(source: string, locale: Locale): string {
  const labels = locale === "tr" ? TR : EN;
  // Location suffixes ("…, page 3") add nothing a student can use.
  const value = source.split(",")[0].trim();
  const lower = value.toLowerCase();

  if (lower.includes("degree audit")) return labels.audit;
  if (lower.includes("gpa")) return labels.gpa;
  if (lower.includes("category course finder")) return labels.pools;
  if (lower.includes("academic-stage planner") || lower.includes("planner")) return labels.planner;
  if (lower.includes("saved weekly schedule")) return labels.savedSchedule;
  if (lower.includes("course schedule") || lower.includes("suis")) return labels.scheduleAny;
  if (lower.includes("faculty_profiles")) return labels.faculty;
  if (lower.includes("course_catalog")) return labels.catalog;

  let match = /schedule\/(\d{6})/.exec(value);
  if (match) return labels.schedule(termLabel(match[1], locale));
  match = /^course_syllabus:(\d{6}):/.exec(value);
  if (match) return labels.syllabi(termLabel(match[1], locale));
  match = /syllabi\/(\d{6})/.exec(value) ?? /raw\/(\d{6})\/\d+\/.*\.html?$/i.exec(value);
  if (match) return labels.syllabi(termLabel(match[1], locale));
  if (lower.includes("syllab")) return labels.syllabiAny;
  match = /degree_requirements\/([A-Z0-9-]+)\/(\d{6})/i.exec(value);
  if (match) return labels.requirements(match[1].toUpperCase(), cohort(match[2]));
  match = /minors\/([A-Z0-9-]+?)(?:-MINOR)?\/(\d{6})/i.exec(value);
  if (match) return labels.minor(match[1].toUpperCase(), cohort(match[2]));
  match = /suggested_programs\/([A-Z0-9]+)\//i.exec(value);
  if (match && match[1].toLowerCase() !== "sources") return labels.suggested(match[1].toUpperCase());
  match = /^([a-z]{2,5})[_-](?:sample ?programs|suggested)/i.exec(value.split("/").pop() ?? "");
  if (match) return labels.suggested(match[1].toUpperCase());
  if (lower.includes("suggested") || lower.includes("sampleprogram")) return labels.suggestedAny;
  if (/\.(pdf|docx?|xlsx?|pptx?|jsonl?|html?|csv|txt)\b/i.test(value)) return labels.document(readableName(value));
  return value;
}

/** Friendly, de-duplicated source names in the order the server gave them. */
export function describeSources(sources: string[], locale: Locale): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const source of sources) {
    const label = describeSource(source, locale);
    if (label && !seen.has(label)) {
      seen.add(label);
      out.push(label);
    }
  }
  return out;
}

export interface DescribedSource {
  label: string;
  url?: string;
}

/** Plain source names, each linked to its official page when the server resolved one. */
export function describeSourceLinks(
  sources: string[],
  links: Array<{ source_id: string; url: string | null; course_id?: string | null }> | undefined,
  locale: Locale,
): DescribedSource[] {
  const byId = new Map((links ?? []).map((link) => [link.source_id, link]));
  const seen = new Set<string>();
  const out: DescribedSource[] = [];
  for (const source of sources) {
    const link = byId.get(source.split(",")[0].trim());
    const base = describeSource(source, locale);
    const label = link?.course_id ? `${link.course_id} · ${base}` : base;
    const url = link?.url && /^https:\/\/([a-z0-9-]+\.)*sabanciuniv\.edu(\/|$)/i.test(link.url) ? link.url : undefined;
    const key = `${label}|${url ?? ""}`;
    if (!label || seen.has(key)) continue;
    seen.add(key);
    out.push(url ? { label, url } : { label });
  }
  return out;
}
