import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import AppShell from "@/components/layout/AppShell";
import ChatMessages, { type Message } from "@/components/chat/ChatMessages";
import EmptyState from "@/components/chat/EmptyState";
import ChatPage from "@/pages/ChatPage";
import ProfilePage from "@/pages/ProfilePage";
import SchedulePage from "@/pages/SchedulePage";
import { askQuestionStream } from "@/lib/api";
import { applyStep } from "@/lib/progress";
import { renderApp } from "./render";

/** JSON for every request; `/ask/stream` gets the NDJSON lines given. */
function mockFetch(ndjson: string[] = []) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/ask/stream")) {
        return new Response(ndjson.map((line) => `${line}\n`).join(""), {
          headers: { "Content-Type": "application/x-ndjson" },
        });
      }
      const body = url.includes("/conversations")
        ? { conversations: [] }
        : url.includes("/curricula")
          ? { programs: ["CS"], majors: [], minors: [] }
          : url.includes("/profile")
            ? { major: "CS", curriculum_term: "202401", academic_year: 2 }
            : url.includes("/schedule")
              ? { sections: [], has_more: false, revision: 0, schedule: null }
              : {};
      return new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
    }),
  );
}

function desktopViewport() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width"),
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
}

// jsdom does not implement scrolling; the message list scrolls its end into view.
Element.prototype.scrollIntoView ??= function scrollIntoView() {};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("answer progress steps", () => {
  it("folds status events into an ordered list without inventing steps", () => {
    let steps = applyStep([], "understand", "active");
    steps = applyStep(steps, "understand", "done");
    steps = applyStep(steps, "profile", "active");
    steps = applyStep(steps, "profile", "active");
    expect(steps).toEqual([
      { stage: "understand", done: true },
      { stage: "profile", done: false },
    ]);
  });

  it("parses status events from /ask/stream and keeps the answer contract", async () => {
    mockFetch([
      JSON.stringify({ type: "status", stage: "understand", state: "active" }),
      JSON.stringify({ type: "status", stage: "future_stage", state: "active" }),
      JSON.stringify({ type: "status", stage: "understand", state: "done" }),
      JSON.stringify({ type: "metadata", data: { sources: ["a"], intent: "x" } }),
      JSON.stringify({ type: "token", text: "Mer" }),
      JSON.stringify({ type: "token", text: "haba" }),
      JSON.stringify({ type: "done" }),
    ]);
    const statuses: string[] = [];
    const result = await askQuestionStream("soru", () => {}, { onStatus: (stage, state) => statuses.push(`${stage}:${state}`) });
    expect(statuses).toEqual(["understand:active", "understand:done"]);
    expect(result.response).toBe("Merhaba");
    expect(result.sources).toEqual(["a"]);
  });

  it("fails when the pipeline breaks after the stream started", async () => {
    mockFetch([JSON.stringify({ type: "status", stage: "understand", state: "active" }), JSON.stringify({ type: "error", code: "pipeline_error" })]);
    await expect(askQuestionStream("soru", () => {})).rejects.toThrow("HTTP 500");
  });

  it("shows the running step and finished steps while waiting, and announces politely", () => {
    const messages: Message[] = [
      {
        id: "a",
        role: "assistant",
        content: "",
        pending: true,
        steps: [
          { stage: "understand", done: true },
          { stage: "credits", done: false },
        ],
      },
    ];
    renderApp(<ChatMessages messages={messages} showSources={false} />);
    const list = screen.getByRole("list", { name: "Yanıtın hazırlanma adımları" });
    expect(within(list).getByText("Sorunu anlıyorum")).toHaveClass("text-muted-foreground");
    expect(within(list).getByText("Kredilerini hesaplıyorum")).toHaveClass("text-shimmer");
    expect(screen.getByRole("status")).toHaveTextContent("Kredilerini hesaplıyorum");
    expect(screen.queryByText("adviSU düşünüyor…")).toBeNull();
  });

  it("collapses the steps into one line once the answer is there", () => {
    const messages: Message[] = [
      {
        id: "a",
        role: "assistant",
        content: "120 SU krediden 84'ünü tamamladın.",
        steps: [
          { stage: "understand", done: true },
          { stage: "profile", done: true },
          { stage: "credits", done: true },
        ],
      },
    ];
    renderApp(<ChatMessages messages={messages} showSources={false} />);
    const summary = screen.getByText("3 adımda hazırlandı");
    const details = summary.closest("details")!;
    expect(details).not.toHaveAttribute("open");
    fireEvent.click(summary);
    expect(details).toHaveAttribute("open");
    expect(within(details).getByText("Kredilerini hesaplıyorum")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Yanıt hazır");
  });

  it("shows no steps for answers loaded from history", () => {
    renderApp(<ChatMessages messages={[{ id: "h", role: "assistant", content: "Eski yanıt" }]} showSources={false} />);
    expect(screen.queryByText(/adımda hazırlandı/)).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("HCI pass: shell, chat, profile, schedule", () => {
  it("has no avatar in the rail and a labelled sign-out", () => {
    renderApp(<AppShell title="x">y</AppShell>, { role: "student" });
    const rail = screen.getAllByRole("navigation", { name: "Ana gezinme" })[0];
    expect(within(rail).queryByText("S")).toBeNull();
    expect(within(rail).getByRole("button", { name: "Çıkış yap" })).toHaveTextContent("Çıkış yap");
  });

  it("chat empty state: no mono eyebrow, no 'advisor is ready' line, graduation starter first", () => {
    const { container } = renderApp(<EmptyState name="ada" onSend={() => {}} />);
    expect(container.querySelector(".eyebrow")).toBeNull();
    expect(screen.queryByText(/danışmanın hazır/i)).toBeNull();
    const starters = within(screen.getByRole("group", { name: "Buradan başlayabilirsin" })).getAllByRole("button");
    expect(starters[0]).toHaveTextContent("Mezuniyete ne kaldı?");
  });

  it("chat history starts closed, opens from a labelled toggle and remembers it", async () => {
    mockFetch();
    renderApp(<ChatPage />, { role: "student" });
    const toggle = screen.getByRole("button", { name: /Geçmiş/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(document.getElementById("chat-history")).toBeNull();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("heading", { name: "Sohbet geçmişi" })).toBeInTheDocument();
    expect(localStorage.getItem("advisu-history-open")).toBe("true");
    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });

  it("profile keeps program, term and account only — no degree audit, no contract copy", async () => {
    mockFetch();
    const { container } = renderApp(<ProfilePage />, { role: "student" });
    expect(screen.getByRole("heading", { name: "Müfredatın" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Hesap" })).toBeInTheDocument();
    expect(screen.queryByText(/Mezuniyet denetimi/)).toBeNull();
    expect(screen.queryByText(/sözleşmendir/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Denetimi çalıştır/ })).toBeNull();
    expect(container.querySelector(".eyebrow")).toBeNull();
    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });

  it("schedule course panel collapses from a handle that stays in place, by click or '['", async () => {
    desktopViewport();
    mockFetch();
    renderApp(<SchedulePage />, { role: "student" });
    const collapse = screen.getByRole("button", { name: "Ders panelini daralt" });
    expect(collapse).toHaveAttribute("aria-expanded", "true");
    expect(collapse).toHaveAttribute("aria-keyshortcuts", "[");
    fireEvent.click(collapse);
    const expand = screen.getByRole("button", { name: /Ders panelini aç/ });
    expect(expand).toHaveAttribute("aria-expanded", "false");
    expect(localStorage.getItem("advisu-schedule-panel-open")).toBe("false");
    fireEvent.keyDown(window, { key: "[" });
    expect(screen.getByRole("button", { name: "Ders panelini daralt" })).toBeInTheDocument();
    // Typing "[" into the search field must not toggle the panel.
    fireEvent.keyDown(screen.getByRole("textbox", { name: /Ders kodu/ }), { key: "[" });
    expect(screen.getByRole("button", { name: "Ders panelini daralt" })).toBeInTheDocument();
    await waitFor(() => expect(fetch).toHaveBeenCalled());
  });
});
