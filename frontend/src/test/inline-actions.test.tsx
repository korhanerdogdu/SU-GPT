import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import ChatMessages, { type Message } from "@/components/chat/ChatMessages";
import { renderApp } from "./render";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  localStorage.clear();
});

const base: Message = { id: "a", role: "assistant", content: "Ders geçmişin şu an boş görünüyor.", askedQuestion: "Mezuniyete ne kaldı?" };

describe("inline actions inside an answer", () => {
  it("asks for the course history with an upload button and a paste hint, then asks again", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) =>
        String(input).includes("/transcript") ? json({ matched_course_codes: ["CS 201", "MATH 101"], unmatched_course_codes: [] }) : json({}),
      ),
    );
    const onAskAgain = vi.fn();
    renderApp(<ChatMessages messages={[{ ...base, needsCourseHistory: true }]} username="student" onAskAgain={onAskAgain} />, { role: "student" });
    expect(screen.getByText("Ya da aldığın dersleri notlarıyla birlikte sohbete yapıştırabilirsin.")).toBeInTheDocument();
    const input = screen.getByLabelText("Transkriptini yükle (PDF)");
    fireEvent.change(input, { target: { files: [new File(["%PDF"], "t.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByText("2 dersini ekledim.")).toBeInTheDocument();
    await waitFor(() => expect(onAskAgain).toHaveBeenCalledWith("Mezuniyete ne kaldı?"), { timeout: 2000 });
  });

  it("lets the student pick program and entry term in the chat, then asks again", async () => {
    const puts: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/curricula")) {
          return json({
            programs: ["CS"],
            minors: [],
            majors: [
              { program: "CS", degree_code: "BSCS", program_name: "Computer Science and Engineering", program_type: "major", curriculum_term: "202301", admit_term_label: "Fall 2023-2024" },
              { program: "CS", degree_code: "BSCS", program_name: "Computer Science and Engineering", program_type: "major", curriculum_term: "202401", admit_term_label: "Fall 2024-2025" },
            ],
          });
        }
        if (url.includes("/profile") && init?.method === "PUT") {
          puts.push(JSON.parse(String(init.body)));
          return json({ profile: {} });
        }
        return json({});
      }),
    );
    const onAskAgain = vi.fn();
    renderApp(<ChatMessages messages={[{ ...base, needsProfile: true }]} username="student" onAskAgain={onAskAgain} />, { role: "student" });
    fireEvent.click(await screen.findByRole("button", { name: /CS/ }));
    const terms = await screen.findAllByRole("button", { name: /2023/ });
    fireEvent.click(terms[0]);
    expect(await screen.findByText("Kaydettim, sorunu şimdi yanıtlıyorum.")).toBeInTheDocument();
    expect(puts[0]).toMatchObject({ major: "CS", curriculum_term: "202301" });
    await waitFor(() => expect(onAskAgain).toHaveBeenCalledWith("Mezuniyete ne kaldı?"), { timeout: 2000 });
  });
});
