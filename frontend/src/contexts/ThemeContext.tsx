import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { runWithTransition } from "@/lib/transition";

export type Theme = "light" | "dark";

interface ThemeContextValue {
  /** The theme on screen: the student's choice, or the system theme until they choose. */
  resolvedTheme: Theme;
  setTheme: (theme: Theme) => void;
  /** One click, two states: dark ↔ light (no "system" step). Animated where motion is allowed. */
  toggleTheme: () => void;
}

const STORAGE_KEY = "advisu-theme";
const ThemeContext = createContext<ThemeContextValue | undefined>(undefined);

function systemTheme(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function storedTheme(): Theme | null {
  const stored = localStorage.getItem(STORAGE_KEY);
  return stored === "light" || stored === "dark" ? stored : null;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  // Until the student picks a theme, the page follows the system; the first click pins a choice.
  const [chosen, setChosen] = useState<Theme | null>(storedTheme);
  const [system, setSystem] = useState<Theme>(systemTheme);
  const resolvedTheme = chosen ?? system;

  useEffect(() => {
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!media) return;
    const listener = () => setSystem(media.matches ? "dark" : "light");
    media.addEventListener?.("change", listener);
    return () => media.removeEventListener?.("change", listener);
  }, []);

  // Layout effect: the attribute must be on <html> by the time a view transition snapshots the
  // new state (flushSync runs layout effects, not passive ones).
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = resolvedTheme;
    document.documentElement.style.colorScheme = resolvedTheme;
  }, [resolvedTheme]);

  const value = useMemo<ThemeContextValue>(() => {
    const setTheme = (next: Theme) => {
      setChosen(next);
      localStorage.setItem(STORAGE_KEY, next);
    };
    return {
      resolvedTheme,
      setTheme,
      toggleTheme: () => runWithTransition("theme", () => setTheme(resolvedTheme === "dark" ? "light" : "dark")),
    };
  }, [resolvedTheme]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const value = useContext(ThemeContext);
  if (!value) throw new Error("useTheme must be used inside ThemeProvider");
  return value;
}
