import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import AppShell from "@/components/layout/AppShell";
import ChatMessages, { type Message } from "@/components/chat/ChatMessages";
import EmptyState from "@/components/chat/EmptyState";
import ChatPage from "@/pages/ChatPage";
import ProfilePage from "@/pages/ProfilePage";
import SchedulePage from "@/pages/SchedulePage";
import { AskStreamError, askQuestionStream } from "@/lib/api";
import { applyStep, closeUnfinished } from "@/lib/progress";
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

  it("fails when the pipeline breaks after the stream started, without a status code for the student", async () => {
    mockFetch([JSON.stringify({ type: "status", stage: "understand", state: "active" }), JSON.stringify({ type: "error", code: "pipeline_error" })]);
    const failure = await askQuestionStream("soru", () => {}).catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(AskStreamError);
    expect((failure as AskStreamError).kind).toBe("failed");
    expect((failure as Error).message).not.toMatch(/HTTP|500/);
  });

  it("closes a step as incomplete (never ticked) and passes the additive state through", async () => {
    let steps = applyStep([], "understand", "active");
    steps = applyStep(steps, "understand", "done");
    steps = applyStep(steps, "write", "active");
    steps = applyStep(steps, "write", "incomplete");
    expect(steps).toEqual([
      { stage: "understand", done: true },
      { stage: "write", done: true, incomplete: true },
    ]);
    expect(closeUnfinished([{ stage: "understand", done: true }, { stage: "search", done: false }])).toEqual([
      { stage: "understand", done: true },
      { stage: "search", done: true, incomplete: true },
    ]);
    mockFetch([
      JSON.stringify({ type: "status", stage: "write", state: "active" }),
      JSON.stringify({ type: "status", stage: "write", state: "incomplete" }),
      JSON.stringify({ type: "metadata", data: { sources: [], error: true } }),
      JSON.stringify({ type: "done" }),
    ]);
    const statuses: string[] = [];
    await askQuestionStream("soru", () => {}, { onStatus: (stage, state) => statuses.push(`${stage}:${state}`) });
    expect(statuses).toEqual(["write:active", "write:incomplete"]);
  });

  it("an unanswered question says so instead of 'prepared in N steps'", async () => {
    const messages: Message[] = [
      {
        id: "a",
        role: "assistant",
        content: "Şu an çok yoğunum, birkaç dakika sonra tekrar sorar mısın?",
        steps: [
          { stage: "understand", done: true },
          { stage: "write", done: true, incomplete: true },
        ],
      },
    ];
    renderApp(<ChatMessages messages={messages} />);
    expect(screen.queryByText(/adımda hazırlandı/)).toBeNull();
    const summary = await screen.findByText("Yanıt hazırlanamadı", { selector: "summary" }, { timeout: 3000 });
    fireEvent.click(summary);
    expect(within(summary.closest("details")!).getByText("(tamamlanmadı)")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Yanıt hazırlanamadı");
  });

  it("does not say 'couldn't answer' while the final answer is still streaming", async () => {
    const messages: Message[] = [
      {
        id: "p",
        role: "assistant",
        content: "Bunu hesaplayabilmem için hangi dersleri aldığını bilmem gerekiyor",
        pending: true,
        steps: [
          { stage: "understand", done: true },
          { stage: "credits", done: true, incomplete: true },
        ],
      },
    ];
    renderApp(<ChatMessages messages={messages} />);
    // Wait until the paced steps have opened the streamed text, then check the summary line.
    await screen.findByText(/hangi dersleri aldığını/, {}, { timeout: 3000 });
    expect(screen.queryByText("Yanıt hazırlanamadı")).toBeNull();
  });

  it("offers the degree-audit Excel download on a graduation-status answer only", () => {
    const onExportAudit = vi.fn();
    const audit: Message = {
      id: "g",
      role: "assistant",
      content: "120 SU krediden 84'ünü tamamladın.",
      intent: "graduation_status",
      structuredContent: { kind: "degree_audit", tables: [] },
    };
    const { unmount } = renderApp(<ChatMessages messages={[audit]} onExportAudit={onExportAudit} />);
    fireEvent.click(screen.getByRole("button", { name: "Excel olarak indir" }));
    expect(onExportAudit).toHaveBeenCalledOnce();
    unmount();
    renderApp(
      <ChatMessages
        messages={[{ ...audit, id: "o", intent: "course_detail" }, { ...audit, id: "s", stopped: true }]}

        onExportAudit={onExportAudit}
      />,
    );
    expect(screen.queryByRole("button", { name: "Excel olarak indir" })).toBeNull();
  });

  it("skips a malformed structured table instead of blanking the conversation", () => {
    const malformed = {
      id: "m",
      role: "assistant",
      content: "Toplam SU kredin 28 → 31 olur.",
      intent: "graduation_status",
      structuredContent: {
        kind: "academic_tool",
        tables: [
          { title: "Bozuk", headers: ["Koşul"], rows: [["Şimdi"]] },
          { id: "ok", title: "Önce / sonra", columns: [{ key: "c0", label: "Koşul" }], rows: [{ c0: "Şimdi" }] },
        ],
      },
    } as unknown as Message;
    renderApp(<ChatMessages messages={[malformed]} />);
    expect(screen.getByText("Toplam SU kredin 28 → 31 olur.")).toBeInTheDocument();
    expect(screen.getByText("Önce / sonra")).toBeInTheDocument();
    expect(screen.queryByText("Bozuk")).toBeNull();
  });

  it("shows the running step and finished steps while waiting, and announces politely", async () => {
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
    renderApp(<ChatMessages messages={messages} />);
    const list = screen.getByRole("list", { name: "Yanıtın hazırlanma adımları" });
    // Steps appear one at a time, even when the server reported both at once.
    expect(within(list).queryByText("Kredilerini hesaplıyorum")).toBeNull();
    expect(await within(list).findByText("Kredilerini hesaplıyorum")).toBeInTheDocument();
    expect(within(list).getByText("Sorunu anlıyorum")).toHaveClass("text-muted-foreground");
    expect(within(list).getByText("Kredilerini hesaplıyorum")).toHaveClass("text-shimmer");
    expect(screen.getByRole("status")).toHaveTextContent("Kredilerini hesaplıyorum");
    expect(screen.queryByText("adviSU düşünüyor…")).toBeNull();
  });

  it("reveals every step before the answer opens, then folds them with friendly sources", async () => {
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
        sources: ["Deterministic degree audit", "degree_requirements/CS/202301.jsonl"],
      },
    ];
    renderApp(<ChatMessages messages={messages} />);
    // The answer waits until all three steps have been shown.
    expect(screen.queryByText("120 SU krediden 84'ünü tamamladın.")).toBeNull();
    const summary = await screen.findByText("3 adımda hazırlandı", {}, { timeout: 3000 });
    expect(screen.getByText("120 SU krediden 84'ünü tamamladın.")).toBeInTheDocument();
    const details = summary.closest("details")!;
    expect(details).not.toHaveAttribute("open");
    fireEvent.click(summary);
    expect(details).toHaveAttribute("open");
    expect(within(details).getByText("Kredilerini hesaplıyorum")).toBeInTheDocument();
    expect(within(details).getByText("Ders geçmişin ve bölümünün mezuniyet koşulları")).toBeInTheDocument();
    expect(within(details).getByText("CS mezuniyet koşulları (2023-2024 girişliler)")).toBeInTheDocument();
    expect(within(details).queryByText(/jsonl|Deterministic/)).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Yanıt hazır");
  });

  it("shows no steps for answers loaded from history", () => {
    renderApp(<ChatMessages messages={[{ id: "h", role: "assistant", content: "Eski yanıt" }]} />);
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
    // Closed, the panel stays mounted (so it can slide) but is inert.
    expect(document.getElementById("chat-history")).toHaveAttribute("inert");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(document.getElementById("chat-history")).not.toHaveAttribute("inert");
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

describe("stop and failure in the chat", () => {
  async function ask(question: string) {
    fireEvent.change(screen.getByRole("textbox", { name: /./ }), { target: { value: question } });
    fireEvent.click(screen.getByRole("button", { name: "Gönder" }));
  }

  it("turns send into a labelled Stop while answering; Stop aborts and shows 'Durduruldu'", async () => {
    let streamSignal: AbortSignal | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/ask/stream")) {
          streamSignal = init?.signal ?? undefined;
          const body = new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(new TextEncoder().encode(`${JSON.stringify({ type: "status", stage: "understand", state: "active" })}\n`));
              streamSignal?.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")));
            },
          });
          return new Response(body, { headers: { "Content-Type": "application/x-ndjson" } });
        }
        const json = url.includes("/conversations")
          ? { conversations: [] }
          : url.includes("/profile")
            ? { major: "CS", curriculum_term: "202401" }
            : {};
        return new Response(JSON.stringify(json), { headers: { "Content-Type": "application/json" } });
      }),
    );
    renderApp(<ChatPage />, { role: "student" });
    await waitFor(() => expect(screen.getByRole("textbox", { name: /./ })).toBeInTheDocument());
    await ask("Staj zorunlu mu?");
    const stop = await screen.findByRole("button", { name: "Yanıtı durdur" });
    expect(stop).toHaveTextContent("Durdur");
    expect(screen.queryByRole("button", { name: "Gönder" })).toBeNull();
    await screen.findAllByText("Sorunu anlıyorum");
    fireEvent.click(stop);
    expect(streamSignal?.aborted).toBe(true);
    await waitFor(() => expect(screen.getByText("Durduruldu", { selector: "summary" })).toBeInTheDocument());
    expect(screen.queryByText(/adımda hazırlandı/)).toBeNull();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Yanıtı durdur" })).toBeNull());
    expect(screen.getByRole("button", { name: "Gönder" })).toBeInTheDocument();
  });

  it("a busy service reads as plain language, never as an HTTP status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/ask/stream")) return new Response("{}", { status: 503, headers: { "Content-Type": "application/json" } });
        const json = url.includes("/conversations") ? { conversations: [] } : url.includes("/profile") ? { major: "CS", curriculum_term: "202401" } : {};
        return new Response(JSON.stringify(json), { headers: { "Content-Type": "application/json" } });
      }),
    );
    renderApp(<ChatPage />, { role: "student" });
    await waitFor(() => expect(screen.getByRole("textbox", { name: /./ })).toBeInTheDocument());
    await ask("Staj zorunlu mu?");
    // Markdown re-renders replace the paragraph node, so assert on the live document.
    await waitFor(() => expect(document.body.textContent).toContain("Şu an çok yoğunum, birkaç dakika sonra tekrar sorar mısın?"));
    expect(screen.queryByText(/HTTP|503/)).toBeNull();
  });
});
