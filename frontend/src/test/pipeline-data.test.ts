import { describe, expect, it } from "vitest";
import audit from "@/data/pipelineAudit.json";
import { PHASES, ROADMAP, STAGES } from "@/data/pipelineStages";
import { resources } from "@/localization/resources";

describe("pipeline audit data", () => {
  const stageIds = new Set(STAGES.map((stage) => stage.id));

  it("lists stages in strictly increasing pipeline order with both languages", () => {
    const ids = STAGES.map((stage) => stage.id);
    expect(ids).toEqual([...ids].sort((a, b) => a - b));
    expect(new Set(ids).size).toBe(ids.length);
    for (const stage of STAGES) {
      expect(stage.title.tr && stage.title.en && stage.plain.tr && stage.plain.en).toBeTruthy();
      expect(PHASES[stage.phase]).toBeDefined();
      expect(stage.files.length).toBeGreaterThan(0);
    }
  });

  it("keeps the online request stages contiguous: safety before retrieval before generation", () => {
    const online = STAGES.filter((stage) => stage.phase === "online").map((stage) => stage.id);
    expect(online).toEqual([3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]);
  });

  it("attaches every audited technique to a known stage (or the out-of-scope bucket)", () => {
    for (const item of audit) {
      expect(stageIds.has(item.stage) || item.stage === 99, `${item.technique} → stage ${item.stage}`).toBe(true);
    }
  });

  it("uses valid statuses and scores, and never scores an out-of-scope item", () => {
    for (const item of audit) {
      expect(["implemented", "partial", "missing", "n/a"]).toContain(item.status);
      if (item.score != null) {
        expect(item.score).toBeGreaterThanOrEqual(0);
        expect(item.score).toBeLessThanOrEqual(100);
      }
      if (item.status === "n/a") expect(item.score).toBeNull();
      if (item.status === "implemented") expect(item.evidence.length).toBeGreaterThan(0);
    }
  });

  it("points every roadmap item at a real stage with a higher target than its current score", () => {
    for (const item of ROADMAP) {
      expect(stageIds.has(item.stage)).toBe(true);
      if (item.from != null) expect(item.to).toBeGreaterThan(item.from);
    }
  });
});

describe("translation catalogue", () => {
  it("has the same keys in Turkish and English, none empty", () => {
    expect(Object.keys(resources.en).sort()).toEqual(Object.keys(resources.tr).sort());
    for (const locale of ["tr", "en"] as const) {
      for (const [key, value] of Object.entries(resources[locale])) {
        expect(value.trim(), `${locale}:${key}`).not.toBe("");
      }
    }
  });

  it("keeps placeholders symmetric between the two languages", () => {
    const tokens = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort().join(",");
    for (const key of Object.keys(resources.tr) as Array<keyof typeof resources.tr>) {
      expect(tokens(resources.en[key]), key).toBe(tokens(resources.tr[key]));
    }
  });
});
