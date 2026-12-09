import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import SchedulePage from "@/pages/SchedulePage";
import { ScheduleConflictError, saveUserSchedule } from "@/lib/api";
import { createScheduleDocument, scheduleStorageKey, type ScheduleItem } from "@/lib/schedule";
import { renderApp } from "./render";

function item(courseCode: string): ScheduleItem {
  return {
    id: `${courseCode}-0`,
    bundleId: courseCode,
    courseCode,
    title: courseCode,
    crn: "10001",
    section: "0",
    component: "Lecture",
    componentCode: "",
    componentKind: "primary",
    instructor: "",
    location: "",
    meetings: [],
  };
}

function seedLocal(codes: string[]) {
  const doc = createScheduleDocument(codes.map(item), { updatedAt: new Date().toISOString() });
  localStorage.setItem(scheduleStorageKey("student"), JSON.stringify(doc));
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

interface Put {
  expected: number | undefined;
  courses: string[];
}

/** Fake API: GET schedule returns `revision`; each PUT is answered by `onPut`. */
function fakeApi(revision: number, onPut: (put: Put, index: number) => Promise<Response> | Response) {
  const puts: Put[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/users/student/schedule") && init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as {
          expected_revision?: number;
          schedule: { courses?: { course_id: string }[] };
        };
        const put = {
          expected: body.expected_revision,
          courses: (body.schedule.courses ?? []).map((course) => course.course_id),
        };
        puts.push(put);
        return onPut(put, puts.length - 1);
      }
      if (url.includes("/users/student/schedule")) return json({ schedule: null, revision });
      return json({ sections: [], has_more: false });
    }),
  );
  return puts;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("schedule saving", () => {
  it("raises a typed conflict carrying the server's current schedule on 409", async () => {
    const current = createScheduleDocument([item("BIO 101")]);
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: { message: "stale", current: { schedule: current, revision: 7 } } }, 409)));
    const error = await saveUserSchedule("student", createScheduleDocument([item("CS 201")]), 3).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ScheduleConflictError);
    expect((error as ScheduleConflictError).current.revision).toBe(7);
    expect((error as ScheduleConflictError).current.schedule?.items.map((i) => i.courseCode)).toEqual(["BIO 101"]);
  });

  it("serializes rapid edits so each save uses the revision the previous one returned", async () => {
    seedLocal(["CS 201", "MATH 101"]);
    let releaseFirst: () => void = () => {};
    const puts = fakeApi(3, (put, index) => {
      if (index === 0) {
        return new Promise<Response>((resolve) => {
          releaseFirst = () => resolve(json({ schedule: null, revision: 4 }));
        });
      }
      return json({ schedule: null, revision: (put.expected ?? 0) + 1 });
    });
    renderApp(<SchedulePage />, { role: "student" });

    await waitFor(() => expect(puts).toHaveLength(1));
    // Two removals while the first save is still in flight: no parallel request is sent.
    fireEvent.click(screen.getAllByRole("button", { name: /CS 201 ve bağlı/ })[0]);
    fireEvent.click(screen.getAllByRole("button", { name: /MATH 101 ve bağlı/ })[0]);
    expect(puts).toHaveLength(1);

    releaseFirst();
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts.map((put) => put.expected)).toEqual([3, 4]);
    expect(puts[1].courses).toEqual([]);
  });

  it("after a conflict, shows the server's schedule and saves the next edit on its revision", async () => {
    seedLocal(["CS 201"]);
    const current = createScheduleDocument([item("BIO 101"), item("NS 101")]);
    const puts = fakeApi(3, (put, index) => (
      index === 0
        ? json({ detail: { message: "stale", current: { schedule: current, revision: 7 } } }, 409)
        : json({ schedule: null, revision: (put.expected ?? 0) + 1 })
    ));
    renderApp(<SchedulePage />, { role: "student" });

    const remove = await screen.findAllByRole("button", { name: /BIO 101 ve bağlı/ });
    expect(screen.queryAllByRole("button", { name: /CS 201 ve bağlı/ })).toHaveLength(0);
    fireEvent.click(remove[0]);
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts[1]).toEqual({ expected: 7, courses: ["NS 101"] });
  });
});
