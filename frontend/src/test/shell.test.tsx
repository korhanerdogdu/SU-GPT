import { describe, expect, it } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import App from "@/App";
import AppShell from "@/components/layout/AppShell";
import LandingPage from "@/pages/LandingPage";
import DevPage from "@/pages/DevPage";
import { renderApp } from "./render";

describe("AppShell navigation", () => {
  it("shows the four student destinations and hides the developer guide from students", () => {
    renderApp(<AppShell title="Başlık">içerik</AppShell>, { role: "student" });
    const rail = screen.getAllByRole("navigation", { name: "Ana gezinme" })[0];
    const labels = within(rail).getAllByRole("link").map((link) => link.textContent?.trim());
    expect(labels).toEqual(expect.arrayContaining(["Sohbet", "Program", "Dersler", "Profil"]));
    expect(labels).not.toContain("Geliştirici");
    expect(screen.getByRole("heading", { level: 1, name: "Başlık" })).toBeInTheDocument();
  });

  it("offers the developer guide to administrators", () => {
    renderApp(<AppShell title="x">y</AppShell>, { role: "admin" });
    const rail = screen.getAllByRole("navigation", { name: "Ana gezinme" })[0];
    expect(within(rail).getByRole("link", { name: "Geliştirici" })).toHaveAttribute("href", "/dev");
  });

  it("marks the current destination", () => {
    renderApp(<AppShell title="x">y</AppShell>, { role: "student", route: "/courses" });
    const rail = screen.getAllByRole("navigation", { name: "Ana gezinme" })[0];
    expect(within(rail).getByRole("link", { name: "Dersler" })).toHaveAttribute("aria-current", "page");
    expect(within(rail).getByRole("link", { name: "Sohbet" })).not.toHaveAttribute("aria-current");
  });

  it("signing out clears the stored session", () => {
    renderApp(<AppShell title="x">y</AppShell>, { role: "student" });
    fireEvent.click(screen.getAllByRole("button", { name: "Çıkış yap" })[0]);
    expect(localStorage.getItem("su-gpt-auth")).toBeNull();
  });
});

describe("routing", () => {
  it("sends signed-out visitors to the landing page, whose primary action leads to sign-in", async () => {
    renderApp(<App />, { route: "/profile" });
    // Routes are code-split, so the page arrives after its chunk loads.
    expect(await screen.findByRole("heading", { level: 1 }, { timeout: 5000 })).toHaveTextContent("Mezuniyete ne kaldı?");
    const cta = screen.getAllByRole("link", { name: /Hemen başla/ });
    expect(cta.length).toBeGreaterThan(0);
    for (const link of cta) expect(link).toHaveAttribute("href", "/login");
  });

  it("treats an expired token as signed out", async () => {
    localStorage.setItem(
      "su-gpt-auth",
      JSON.stringify({ username: "student", role: "student", accessToken: "t", expiresAt: 1000 }),
    );
    renderApp(<App />, { route: "/" });
    expect(await screen.findByRole("heading", { level: 1 }, { timeout: 5000 })).toHaveTextContent("Mezuniyete ne kaldı?");
    expect(localStorage.getItem("su-gpt-auth")).toBeNull();
  });

  it("shows a branded loading state while a route chunk loads, then the sign-in form", async () => {
    renderApp(<App />, { route: "/login" });
    expect(await screen.findByRole("heading", { level: 2, name: "adviSU'ya hoş geldin" }, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByLabelText("Sabancı e-postası")).toBeInTheDocument();
  });

  it("redirects the old sign-up address to the single continue screen", async () => {
    renderApp(<App />, { route: "/signup" });
    expect(await screen.findByRole("button", { name: /Devam et/ }, { timeout: 5000 })).toBeInTheDocument();
  });
});

describe("landing page", () => {
  it("renders in English when the interface locale is English", () => {
    renderApp(<LandingPage />, { locale: "en" });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("How far to graduation?");
    expect(screen.getByText("Built on official sources")).toBeInTheDocument();
  });

  it("balances the hero trust items: three equal cells, no orphan", () => {
    renderApp(<LandingPage />);
    const item = screen.getByText("Resmî müfredata dayanır").closest("li")!;
    const list = item.parentElement!;
    expect(list.children).toHaveLength(3);
    expect(list.className).toContain("grid-cols-3");
  });

  it("talks to students, not engineers, and says once that it can be wrong", () => {
    const { container } = renderApp(<LandingPage />);
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/yapay zek|kodla hesap|deterministik|registry\.jsonl|52\/52|benchmark/i);
    expect(text).not.toContain("Tahmin değil, hesap.");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Birlikte bakalım.");
    expect(screen.getAllByText(/adviSU hata yapabilir/)).toHaveLength(1);
  });

  it("keeps the technical vocabulary out of English copy too", () => {
    const { container } = renderApp(<LandingPage />, { locale: "en" });
    expect(container.textContent ?? "").not.toMatch(/computed in code|the model|\bAI\b|deterministic|benchmark/i);
    expect(screen.getByText(/adviSU can make mistakes/)).toBeInTheDocument();
  });
});

describe("developer guide", () => {
  it("renders every pipeline stage in order, each linked from the schema", () => {
    const { container } = renderApp(<DevPage />, { role: "admin", route: "/dev" });
    const sections = [...container.querySelectorAll('li[id^="stage-"]')].map((node) => Number(node.id.replace("stage-", "")));
    expect(sections).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]);
    for (const id of sections) {
      expect(container.querySelector(`a[href="#stage-${id}"]`), `schema node ${id}`).not.toBeNull();
    }
  });

  it("expands a technique to show its assessment and gaps", () => {
    renderApp(<DevPage />, { role: "admin", route: "/dev" });
    const summary = screen.getByText(/^Intent classification/);
    const details = summary.closest("details")!;
    expect(details.open).toBe(false);
    fireEvent.click(summary);
    details.open = true; // jsdom does not toggle <details> on click
    expect(within(details).getByText(/Literatüre yaklaşmak için/)).toBeInTheDocument();
    expect(within(details).getAllByRole("listitem").length).toBeGreaterThan(1);
  });
});
