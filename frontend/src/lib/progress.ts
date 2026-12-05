import type { ProgressStage } from "@/lib/api";
import type { TranslationKey } from "@/localization/resources";

import type { ProgressState } from "@/lib/api";

/** One step of the answer's preparation as reported by the server (`/ask/stream` status events).
 *  `done` means the step is no longer running; `incomplete` marks the step that was running when
 *  the question ended without an answer (abstention, failure, Stop), so it is never ticked. */
export interface ProgressStep {
  stage: ProgressStage;
  done: boolean;
  incomplete?: boolean;
}

/** Fold one status event into the ordered step list: a stage is added when it starts and ticked
 *  (or closed as incomplete) when it ends. Order is the server's (the order the work began);
 *  nothing is invented here. */
export function applyStep(steps: ProgressStep[], stage: ProgressStage, state: ProgressState): ProgressStep[] {
  const incomplete = state === "incomplete";
  const index = steps.findIndex((step) => step.stage === stage);
  if (index === -1) return [...steps, { stage, done: state !== "active", ...(incomplete ? { incomplete } : {}) }];
  if (state === "active" || steps[index].done) return steps;
  return steps.map((step, position) => (position === index ? { ...step, done: true, ...(incomplete ? { incomplete } : {}) } : step));
}

/** The client-side end of an unanswered question (Stop, a failed request): the step that was
 *  still running is closed as incomplete; finished steps keep their tick. */
export function closeUnfinished(steps: ProgressStep[]): ProgressStep[] {
  return steps.map((step) => (step.done ? step : { ...step, done: true, incomplete: true }));
}

/** True when the list ended without an answer (some step closed as incomplete). */
export function endedUnanswered(steps: ProgressStep[]): boolean {
  return steps.some((step) => step.incomplete);
}

export function stepLabelKey(stage: ProgressStage): TranslationKey {
  return `chat.step.${stage}` as TranslationKey;
}
