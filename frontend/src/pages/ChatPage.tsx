import { useCallback, useEffect, useRef, useState } from "react";
import { renderableView } from "@/components/chat/AcademicTables";
import { toast } from "sonner";
import Sidebar from "@/components/chat/Sidebar";
import AppShell from "@/components/layout/AppShell";
import UsageMeter from "@/components/chat/UsageMeter";
import ModelPicker from "@/components/chat/ModelPicker";
import { IconAlert, IconArrowRight, IconPanel } from "@/components/icons";
import { Link, useNavigate } from "react-router-dom";
import ChatMessages, { type Message } from "@/components/chat/ChatMessages";
import { applyStep, closeUnfinished } from "@/lib/progress";
import ChatInput from "@/components/chat/ChatInput";
import EmptyState from "@/components/chat/EmptyState";
import Onboarding from "@/components/chat/Onboarding";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import {
  AskStreamError,
  askQuestionStream,
  currentSessionId,
  deleteConversation,
  getConversation,
  getDegreeAudit,
  getProfile,
  getUsage,
  listConversations,
  saveUserSchedule,
  startNewSession,
  updateConversation,
  uploadTranscript,
  useSession,
  type ConversationSummary,
  type UsageStatus,
} from "@/lib/api";
import {
  normaliseScheduleDocument,
  scheduleFromStructuredContent,
  storeLocalSchedule,
} from "@/lib/schedule";

const HISTORY_OPEN_KEY = "advisu-history-open";

function makeId() {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

export default function ChatPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const navigate = useNavigate();
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [fileBusy, setFileBusy] = useState(false);
  const [sessionId, setSessionId] = useState<string>(() => currentSessionId());
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [profileReady, setProfileReady] = useState(true); // assume ok until told otherwise
  // A student without a program/entry term is welcomed by a short guided conversation instead of
  // a form; it ends when they finish it, dismiss it, or simply type a question.
  const [onboarding, setOnboarding] = useState(false);
  const [usage, setUsage] = useState<UsageStatus | null>(null);
  // The history panel starts closed; a student who opens it keeps it open (remembered here).
  const [historyOpen, setHistoryOpen] = useState(() => localStorage.getItem(HISTORY_OPEN_KEY) === "true");
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  // The in-flight question; aborting it closes the stream and the server stops the work.
  const inFlight = useRef<AbortController | null>(null);

  const refreshConversations = useCallback(async () => {
    if (!user?.username) return;
    try {
      setConversations(await listConversations(user.username));
    } catch {
      // History is a convenience; never block the chat on it.
    }
  }, [user?.username]);

  useEffect(() => {
    void refreshConversations();
  }, [refreshConversations]);

  // A saved major + curriculum term is what makes answers personal, so prompt for it when absent.
  useEffect(() => {
    if (!user?.username) return;
    let cancelled = false;
    (async () => {
      try {
        const profile = await getProfile(user.username);
        const complete = Boolean(profile?.major && profile?.curriculum_term);
        if (!cancelled) {
          setProfileReady(complete);
          setOnboarding(!complete);
        }
      } catch {
        if (!cancelled) setProfileReady(true); // don't nag when the check itself failed
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user?.username]);

  // Leaving the chat mid-answer stops the work, exactly like Stop.
  useEffect(() => () => inFlight.current?.abort(), []);

  const refreshUsage = useCallback(async () => {
    if (!user?.username) return;
    try {
      setUsage(await getUsage(user.username));
    } catch {
      // The meter is informational; a failed read must not block chat.
    }
  }, [user?.username]);

  useEffect(() => {
    void refreshUsage();
  }, [refreshUsage]);

  /** A question that waited for the course history; asked again once a pasted list is saved. */
  const awaitingHistory = useRef<string | null>(null);

  async function handleSend(text: string) {
    setOnboarding(false);
    const pendingId = makeId();
    setMessages((m) => [
      ...m,
      { id: makeId(), role: "user", content: text },
      { id: pendingId, role: "assistant", content: "", pending: true, steps: [], askedQuestion: text },
    ]);
    setBusy(true);
    const controller = new AbortController();
    inFlight.current = controller;
    try {
      const res = await askQuestionStream(
        text,
        (token) => {
          setMessages((current) =>
            current.map((message) =>
              message.id === pendingId
                ? {
                    ...message,
                    content: message.content + token,
                    pending: true,
                  }
                : message,
            ),
          );
        },
        {
          // Real pipeline stages from the server, shown as they start and finish.
          onStatus: (stage, state) => {
            setMessages((current) =>
              current.map((message) =>
                message.id === pendingId ? { ...message, steps: applyStep(message.steps ?? [], stage, state) } : message,
              ),
            );
          },
          // A what-if or comparison is drawn from its numbers as soon as they arrive, so the
          // text replay never swaps into a table at the end (no jump while reading).
          onMetadata: (metadata) => {
            if (!renderableView(metadata.structured_content)) return;
            setMessages((current) =>
              current.map((message) =>
                message.id === pendingId ? { ...message, structuredContent: metadata.structured_content } : message,
              ),
            );
          },
          signal: controller.signal,
        },
      );
      setMessages((m) =>
        m.map((msg) =>
          msg.id === pendingId
            ? {
                ...msg,
                content: res.response,
                sources: res.sources,
                sourceLinks: res.source_links,
                summary: res.summary,
                structuredContent: res.structured_content,
                exportLinks: res.export_links,
                intent: res.intent,
                needsProfile: Boolean(res.profile_required),
                needsCourseHistory: Boolean(res.course_history_required),
                modelLabel: res.model_choice && res.model_used !== false ? shortModelLabel(res.model_choice.label) : undefined,
                retryable: Boolean(res.error && res.retryable),
                pending: false,
              }
            : msg
        )
      );
      if (res.course_history_required) {
        awaitingHistory.current = text;
      } else if (res.intent === "course_history_update" && awaitingHistory.current) {
        const waiting = awaitingHistory.current;
        awaitingHistory.current = null;
        window.setTimeout(() => void handleSend(waiting), 900);
      }
      const responseSchedule = normaliseScheduleDocument(res.schedule);
      const generatedSchedule =
        (responseSchedule?.items.length ? responseSchedule : null) ??
        scheduleFromStructuredContent(res.structured_content);
      if (generatedSchedule) {
        storeLocalSchedule(user?.username, generatedSchedule);
        toast.success(t("chat.scheduleSaved"), {
          description: t("chat.scheduleSavedDescription"),
          action: {
            label: t("chat.goSchedule"),
            onClick: () => navigate("/schedule"),
          },
        });
        if (user?.username) {
          void saveUserSchedule(user.username, generatedSchedule).catch(() => {
            toast.warning(t("chat.scheduleOffline"));
          });
        }
      }
      void refreshConversations();
      void refreshUsage();
      setMobileSidebarOpen(false);
    } catch (err) {
      if (controller.signal.aborted) {
        // Stopped by the student: keep what already arrived, close the running step neutrally.
        setMessages((m) =>
          m.map((msg) =>
            msg.id === pendingId
              ? { ...msg, pending: false, stopped: true, steps: closeUnfinished(msg.steps ?? []) }
              : msg,
          ),
        );
        // The server settles the allowance after it has cancelled the work.
        window.setTimeout(() => void refreshUsage(), 1200);
      } else {
        // Plain language only: no status codes or internal names reach the student.
        const content =
          err instanceof AskStreamError && err.kind === "limit"
            ? err.message || t("chat.failedGeneric")
            : err instanceof AskStreamError && err.kind === "busy"
              ? t("chat.failedBusy")
              : t("chat.failedGeneric");
        setMessages((m) =>
          m.map((msg) =>
            msg.id === pendingId
              ? { ...msg, content, pending: false, failed: true, steps: closeUnfinished(msg.steps ?? []) }
              : msg,
          ),
        );
        void refreshUsage();
      }
    } finally {
      if (inFlight.current === controller) inFlight.current = null;
      setBusy(false);
    }
  }

  function handleStop() {
    inFlight.current?.abort();
  }

  /** The degree-audit workbook (summary, categories, ECTS, missing required courses), built from
   *  the same server-computed audit the answer shows. Offered on graduation-status answers. */
  async function handleExportAudit() {
    if (!user?.username) return;
    try {
      const [audit, { exportAuditXlsx }] = await Promise.all([
        getDegreeAudit(user.username),
        import("@/lib/export-xlsx"),
      ]);
      exportAuditXlsx(audit, user.username);
    } catch {
      toast.error(t("chat.auditExcelFailed"));
    }
  }

  /** A transcript upload is a deterministic action, not a model turn: it never touches
   *  askQuestionStream or the daily usage quota. The user+assistant bubbles are appended
   *  directly so the exchange still reads naturally in the transcript. */
  async function handleFileUpload(file: File) {
    if (!user?.username) return;
    setMessages((m) => [...m, { id: makeId(), role: "user", content: t("chat.transcriptAttached", { filename: file.name }) }]);
    setFileBusy(true);
    try {
      const result = await uploadTranscript(user.username, file);
      let body = t("chat.transcriptProcessed", {
        count: result.matched_course_codes.length,
        gpa: result.summary.gpa ?? "—",
      });
      if (result.unmatched_course_codes.length > 0) {
        body += t("chat.transcriptProcessedUnmatched", { codes: result.unmatched_course_codes.join(", ") });
      }
      setMessages((m) => [...m, { id: makeId(), role: "assistant", content: body }]);
    } catch (err) {
      const message = err instanceof Error ? err.message : t("chat.requestFailed");
      setMessages((m) => [...m, { id: makeId(), role: "assistant", content: t("chat.transcriptChatFailed", { message }) }]);
    } finally {
      setFileBusy(false);
    }
  }

  function handleNewChat() {
    setSessionId(startNewSession());
    setMessages([]);
  }

  async function handleOpenChat(id: string) {
    try {
      const conversation = await getConversation(id);
      useSession(id);
      setSessionId(id);
      setMessages(
        conversation.messages.map((m) => ({
          id: makeId(),
          role: m.role,
          content: m.content,
          sources: m.sources,
        }))
      );
    } catch {
      toast.error(t("chat.openFailed"));
    }
  }

  async function handleDeleteChat(id: string) {
    try {
      await deleteConversation(id);
      if (id === sessionId) handleNewChat();
      void refreshConversations();
    } catch {
      toast.error(t("chat.deleteFailed"));
    }
  }

  async function handleRenameChat(id: string, title: string) {
    try {
      await updateConversation(id, { title });
      void refreshConversations();
    } catch {
      toast.error(t("chat.renameFailed"));
    }
  }

  async function handlePinChat(id: string, pinned: boolean) {
    try {
      await updateConversation(id, { pinned });
      void refreshConversations();
    } catch {
      toast.error(t("chat.pinFailed"));
    }
  }

  function toggleHistory() {
    const next = !historyOpen;
    setHistoryOpen(next);
    localStorage.setItem(HISTORY_OPEN_KEY, String(next));
  }

  return (
    <AppShell
      fill
      title={t("chat.header")}
      subtitle={t("chat.subtitle")}
      leading={
        <>
          {/* One labelled toggle in a fixed place. Phone: opens the history drawer. Desktop:
              shows/hides the history panel (closed by default, the choice is remembered). */}
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(true)}
            aria-label={t("chat.openHistory")}
            aria-expanded={mobileSidebarOpen}
            aria-controls="chat-history"
            className="util-btn w-11 md:hidden"
          >
            <IconPanel className="h-5 w-5" />
          </button>
          <button
            type="button"
            onClick={toggleHistory}
            aria-expanded={historyOpen}
            aria-controls="chat-history"
            title={historyOpen ? t("chat.closeHistory") : t("chat.openHistory")}
            className={`util-btn hidden gap-2 border px-3 text-sm font-medium md:inline-flex ${
              historyOpen ? "border-primary/30 bg-primary-subtle text-primary-emphasis hover:bg-primary-subtle" : "border-border"
            }`}
          >
            <IconPanel className="h-[18px] w-[18px]" />
            {t("chat.history")}
          </button>
        </>
      }
      actions={
        <>
          <ModelPicker />
          <UsageMeter usage={usage} />
        </>
      }
      banner={
        !profileReady && !(onboarding && messages.length === 0) && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-accent/30 bg-accent-subtle px-4 py-2 md:px-6">
            <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-accent/25 text-accent-emphasis">
              <IconAlert className="h-3.5 w-3.5" />
            </span>
            <p className="min-w-0 flex-1 text-caption text-foreground">{t("chat.profileNotice")}</p>
            <Link
              to="/profile"
              className="group inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-accent-emphasis hover:bg-accent/15"
            >
              {t("chat.openProfile")}
              <IconArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>
        )
      }
    >
      <div className="flex h-full min-h-0">
        <Sidebar
          conversations={conversations}
          activeSessionId={sessionId}
          collapsed={!historyOpen}
          mobileOpen={mobileSidebarOpen}
          onCloseMobile={() => setMobileSidebarOpen(false)}
          onNewChat={handleNewChat}
          onOpenChat={handleOpenChat}
          onDeleteChat={handleDeleteChat}
          onRenameChat={handleRenameChat}
          onPinChat={handlePinChat}
        />
        <section className="flex min-w-0 flex-1 flex-col">
          {messages.length === 0 && onboarding && user?.username ? (
            <>
              <div className="flex-1 overflow-y-auto scrollbar-thin">
                <Onboarding
                  username={user.username}
                  onSend={handleSend}
                  disabled={busy}
                  onProfileSaved={() => setProfileReady(true)}
                  onDismiss={() => setOnboarding(false)}
                />
              </div>
              <ChatInput variant="docked" onSend={handleSend} disabled={busy} onStop={busy ? handleStop : undefined} />
            </>
          ) : messages.length === 0 ? (
            // Empty state owns its own centered composer, so the docked bar is not rendered
            // here — there is exactly one input on screen.
            <EmptyState
              name={user?.username}
              onSend={handleSend}
              disabled={busy}
              onFileSelect={handleFileUpload}
              fileBusy={fileBusy}
            />
          ) : (
            <>
              {/* No aria-live here: the streamed answer would be read out character by character.
                  Progress steps and completion are announced by each answer's own status region. */}
              <div className="flex-1 overflow-y-auto scrollbar-thin">
                <ChatMessages
                  messages={messages}
                  onExportAudit={user?.username ? handleExportAudit : undefined}
                  username={user?.username}
                  onAskAgain={(question) => void handleSend(question)}
                  onProfileSaved={() => setProfileReady(true)}
                />
              </div>
              <ChatInput
                variant="docked"
                onSend={handleSend}
                disabled={busy}
                onFileSelect={handleFileUpload}
                fileBusy={fileBusy}
                onStop={busy ? handleStop : undefined}
              />
            </>
          )}
        </section>
      </div>
    </AppShell>
  );
}

/** "Llama 3.1 8B Instruct (MLX 3-bit)" -> "Llama 3.1 8B"; "openai/gpt-oss-20b (Groq)" -> "gpt-oss-20b". */
function shortModelLabel(label: string): string {
  return label.replace(/\s*\(.*\)\s*$/, "").replace(/^.*\//, "").replace(/\s+Instruct$/i, "");
}
