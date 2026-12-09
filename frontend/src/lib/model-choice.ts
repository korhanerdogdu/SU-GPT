/**
 * Which model writes the answers: one remembered, explicit choice for this browser.
 *
 * The server offers a short allowlist (GET /models). The default is the local model on this
 * computer; a hosted model is used only after the student picks it here. Nothing switches models
 * automatically — when the chosen one fails, the answer says so and offers a retry.
 */
import { useSyncExternalStore } from "react";

const KEY = "advisu-model";
const listeners = new Set<() => void>();

export function getStoredModel(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setStoredModel(id: string): void {
  try {
    localStorage.setItem(KEY, id);
  } catch {
    // storage unavailable (private mode): the choice lasts for this page only
  }
  memory = id;
  listeners.forEach((listener) => listener());
}

let memory: string | null = null;

function snapshot(): string | null {
  return getStoredModel() ?? memory;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key === KEY) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** The stored choice (null = the server's default), kept in sync across tabs. */
export function useStoredModel(): string | null {
  return useSyncExternalStore(subscribe, snapshot, () => null);
}
