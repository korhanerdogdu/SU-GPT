import { useEffect, useState } from "react";
import { fetchCourses } from "@/lib/api";

/**
 * SU credits per course code, read from the course list the Courses page already uses
 * (`GET /courses/?search=CODE`, field `su_credits`). The schedule snapshot itself carries no
 * credits, so each course in a schedule is looked up once and remembered for the session.
 * A course the list does not know resolves to `null` (shown as "credit unknown", never guessed).
 */
const cache = new Map<string, number | null>();
const inflight = new Map<string, Promise<number | null>>();

function normalise(code: string): string {
  return code.trim().toUpperCase().replace(/\s+/g, " ");
}

export async function courseCredits(code: string): Promise<number | null> {
  const key = normalise(code);
  if (cache.has(key)) return cache.get(key) ?? null;
  const pending = inflight.get(key);
  if (pending) return pending;
  const request = fetchCourses(key)
    .then((courses) => {
      const match = (courses ?? []).find((course) => normalise(course.code ?? "") === key);
      const value = typeof match?.su_credits === "number" ? match.su_credits : null;
      cache.set(key, value);
      return value;
    })
    .catch(() => null) // Not cached: a network failure is retried on the next schedule change.
    .finally(() => inflight.delete(key));
  inflight.set(key, request);
  return request;
}

/** Credits for every given course code, plus whether all lookups have finished. */
export function useCourseCredits(codes: string[]): { credits: Record<string, number | null>; ready: boolean } {
  const key = [...new Set(codes.map(normalise))].sort().join("|");
  const [state, setState] = useState<{ key: string; credits: Record<string, number | null> }>({ key: "", credits: {} });

  useEffect(() => {
    let cancelled = false;
    const list = key ? key.split("|") : [];
    void Promise.all(list.map(async (code) => [code, await courseCredits(code)] as const)).then((entries) => {
      if (!cancelled) setState({ key, credits: Object.fromEntries(entries) });
    });
    return () => {
      cancelled = true;
    };
  }, [key]);

  // Codes already known are shown at once; the rest arrive with the lookup.
  const credits: Record<string, number | null> = { ...state.credits };
  for (const code of key ? key.split("|") : []) if (cache.has(code)) credits[code] = cache.get(code) ?? null;
  return { credits, ready: state.key === key };
}

/** Test hook: forget remembered credits. */
export function clearCourseCreditCache(): void {
  cache.clear();
  inflight.clear();
}
