import type { ProgressStage } from "@/lib/api";
import type { TranslationKey } from "@/localization/resources";

/** One step of the answer's preparation as reported by the server (`/ask/stream` status events). */
export interface ProgressStep {
  stage: ProgressStage;
  done: boolean;
}

/** Fold one status event into the ordered step list: a stage is added when it starts and ticked
 *  when it ends. Order is the server's (the order the work began); nothing is invented here. */
export function applyStep(steps: ProgressStep[], stage: ProgressStage, state: "active" | "done"): ProgressStep[] {
  const index = steps.findIndex((step) => step.stage === stage);
  if (index === -1) return [...steps, { stage, done: state === "done" }];
  if (state !== "done" || steps[index].done) return steps;
  return steps.map((step, position) => (position === index ? { ...step, done: true } : step));
}

export function stepLabelKey(stage: ProgressStage): TranslationKey {
  return `chat.step.${stage}` as TranslationKey;
}
