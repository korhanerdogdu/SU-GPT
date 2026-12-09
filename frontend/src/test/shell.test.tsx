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
    expect(await screen.findByRole("heading", { level: 1 }, { timeout: 5000 })).toHaveTextContent("Hangi dersleri alabileceğini kolayca gör");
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
    expect(await screen.findByRole("heading", { level: 1 }, { timeout: 5000 })).toHaveTextContent("Hangi dersleri alabileceğini kolayca gör");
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
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("See which courses you can take, easily");
    expect(screen.getByRole("link", { name: /Get started/ })).toHaveAttribute("href", "/login");
  });

  it("is short: one promise, one action to sign-in, no stats, tours or course-project footer", () => {
    const { container } = renderApp(<LandingPage />);
    const text = container.textContent ?? "";
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Hangi dersleri alabileceğini kolayca gör");
    expect(text).not.toMatch(/11 program|lisans programı|yan dal programı|müfredat yılı|CS 455|dönem projesi/i);
    expect(text).not.toMatch(/yapay zek|kodla hesap|deterministik|benchmark/i);
    expect(screen.getAllByRole("heading")).toHaveLength(1);
    for (const link of screen.getAllByRole("link", { name: /Hemen başla|Giriş yap/ })) expect(link).toHaveAttribute("href", "/login");
    expect(screen.getAllByText(/adviSU hata yapabilir/)).toHaveLength(1);
  });

  it("shows a campus photo slot that falls back to the brand panel when the photo is missing", () => {
    const { container } = renderApp(<LandingPage />);
    const photo = container.querySelector('img[src="/campus/campus-1.jpg"]')!;
    expect(photo).not.toBeNull();
    const slot = photo.closest("[data-photo]")!;
    expect(slot).toHaveAttribute("data-photo", "fallback");
    fireEvent.error(photo);
    expect(container.querySelector('img[src="/campus/campus-1.jpg"]')).toBeNull();
    expect(slot).toHaveAttribute("data-photo", "fallback");
  });

  it("credits the photo on show with its author, licence and Wikimedia Commons, keeping the footer line", () => {
    const { container } = renderApp(<LandingPage />);
    expect(screen.queryByRole("link", { name: "Kadı" })).toBeNull();
    const photo = container.querySelector('img[src="/campus/campus-1.jpg"]')!;
    expect(photo.closest("picture")!.querySelector('source[type="image/webp"]')).toHaveAttribute(
      "srcset",
      "/campus/campus-1-800.webp 800w, /campus/campus-1.webp 1600w",
    );
    fireEvent.load(photo);
    expect(photo.closest("[data-photo]")).toHaveAttribute("data-photo", "shown");
    expect(screen.getByRole("link", { name: "Kadı" })).toHaveAttribute(
      "href",
      "https://commons.wikimedia.org/wiki/File:Sabanc%C4%B1_%C3%9Cniversitesi_Giri%C5%9F.jpg",
    );
    expect(screen.getByRole("link", { name: "CC BY-SA 4.0" })).toHaveAttribute("href", "https://creativecommons.org/licenses/by-sa/4.0/");
    expect(screen.getByText(/Fotoğraf:/).textContent).toBe("Fotoğraf: Kadı · CC BY-SA 4.0 · Wikimedia Commons");
    expect(screen.getByText("Sabancı Üniversitesi'nin resmî bir hizmeti değildir.")).toBeInTheDocument();
  });

  it("keeps the technical vocabulary out of English copy too", () => {
    const { container } = renderApp(<LandingPage />, { locale: "en" });
    expect(container.textContent ?? "").not.toMatch(/computed in code|the model|\bAI\b|deterministic|benchmark|term project/i);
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
