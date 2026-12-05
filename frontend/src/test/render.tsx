import type { ReactElement } from "react";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "@/contexts/AuthContext";
import { LocaleProvider } from "@/contexts/LocaleContext";
import { ThemeProvider } from "@/contexts/ThemeContext";

interface Options {
  route?: string;
  role?: "admin" | "student" | null;
  locale?: "tr" | "en";
}

/** Renders inside the real providers, optionally with a stored (unexpired) session. */
export function renderApp(ui: ReactElement, { route = "/", role = null, locale = "tr" }: Options = {}) {
  localStorage.setItem("advisu-locale", locale);
  if (role) {
    localStorage.setItem(
      "su-gpt-auth",
      JSON.stringify({ username: role, role, accessToken: "test-token", expiresAt: Date.now() / 1000 + 3600 }),
    );
  }
  return render(
    <MemoryRouter initialEntries={[route]}>
      <LocaleProvider>
        <ThemeProvider>
          <AuthProvider>{ui}</AuthProvider>
        </ThemeProvider>
      </LocaleProvider>
    </MemoryRouter>,
  );
}
