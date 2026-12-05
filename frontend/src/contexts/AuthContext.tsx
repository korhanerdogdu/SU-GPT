import { createContext, useContext, useState, type ReactNode } from "react";
import { continueWithEmail as continueRequest, login } from "@/lib/api";

interface AuthUser {
  username: string;
  email?: string;
  role: "admin" | "student";
  accessToken?: string;
  expiresAt?: number;
}

interface AuthContextValue {
  user: AuthUser | null;
  isAuthenticated: boolean;
  /** Legacy username sign-in (`/auth/login`), kept for the configured demo/admin accounts. */
  signIn: (username: string, password: string) => Promise<void>;
  /** The one sign-in/sign-up step. Resolves to `{ created }` so the caller can greet a newcomer. */
  continueWithEmail: (
    identifier: string,
    password: string,
    language: "tr" | "en",
  ) => Promise<{ created: boolean }>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const STORAGE_KEY = "su-gpt-auth";
/** Last identifier that signed in on this device: pre-fills the e-mail field and tells the form
 *  whether a password manager should offer the saved password or a new one. */
export const LAST_IDENTIFIER_KEY = "advisu-last-identifier";

export function AuthProvider({ children }: { children: ReactNode }) {
  // Read storage during the FIRST render, not in an effect. Loading it in useEffect made the
  // initial render unauthenticated, so RequireAuth bounced any deep link (or refresh) on a
  // guarded route to /login, and /login then redirected to "/" — silently dropping /profile.
  const [user, setUser] = useState<AuthUser | null>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const stored = raw ? (JSON.parse(raw) as AuthUser) : null;
      if (!stored?.accessToken || !stored.expiresAt || stored.expiresAt <= Date.now() / 1000) {
        localStorage.removeItem(STORAGE_KEY);
        return null;
      }
      return stored;
    } catch {
      return null; // ignore corrupt storage
    }
  });

  function persist(next: AuthUser | null) {
    setUser(next);
    if (next) localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    else localStorage.removeItem(STORAGE_KEY);
  }

  const value: AuthContextValue = {
    user,
    isAuthenticated: !!user,
    signIn: async (username, password) => {
      const result = await login(username, password);
      persist({
        username: result.username,
        role: result.role === "admin" ? "admin" : "student",
        accessToken: result.access_token,
        expiresAt: result.expires_at,
      });
    },
    continueWithEmail: async (identifier, password, language) => {
      const result = await continueRequest(identifier, password, language);
      persist({
        username: result.username,
        email: result.username.includes("@") ? result.username : undefined,
        role: result.role === "admin" ? "admin" : "student",
        accessToken: result.access_token,
        expiresAt: result.expires_at,
      });
      try {
        localStorage.setItem(LAST_IDENTIFIER_KEY, result.username);
      } catch {
        // Private mode: the form simply starts empty next time.
      }
      return { created: result.created };
    },
    signOut: () => persist(null),
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
