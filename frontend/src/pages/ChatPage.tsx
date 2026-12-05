import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import Sidebar from "@/components/chat/Sidebar";
import AppShell from "@/components/layout/AppShell";
import UsageMeter from "@/components/chat/UsageMeter";
import { IconAlert, IconArrowRight, IconPanel } from "@/components/icons";
import { Link, useNavigate } from "react-router-dom";
import ChatMessages, { type Message } from "@/components/chat/ChatMessages";
import ChatInput from "@/components/chat/ChatInput";
import EmptyState from "@/components/chat/EmptyState";
import Onboarding from "@/components/chat/Onboarding";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import {
  askQuestionStream,
  currentSessionId,
  deleteConversation,
  getConversation,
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
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => localStorage.getItem("advisu-sidebar-collapsed") === "true",
  );
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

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

  async function handleSend(text: string) {
    setOnboarding(false);
    const pendingId = makeId();
    setMessages((m) => [
      ...m,
      { id: makeId(), role: "user", content: text },
      { id: pendingId, role: "assistant", content: "", pending: true },
    ]);
    setBusy(true);
    try {
      const res = await askQuestionStream(text, (token) => {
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
      });
      setMessages((m) =>
        m.map((msg) =>
          msg.id === pendingId
            ? {
                ...msg,
                content: res.response,
                sources: res.sources,
                summary: res.summary,
                structuredContent: res.structured_content,
                exportLinks: res.export_links,
                pending: false,
              }
            : msg
        )
      );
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
      const message = err instanceof Error ? err.message : t("chat.requestFailed");
      toast.error(message);
      setMessages((m) =>
        m.map((msg) =>
          msg.id === pendingId
            ? {
                ...msg,
                content: t("chat.backendError", { message }),
                pending: false,
              }
            : msg
        )
      );
    } finally {
      setBusy(false);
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

  function toggleSidebar() {
    const next = !sidebarCollapsed;
    setSidebarCollapsed(next);
    localStorage.setItem("advisu-sidebar-collapsed", String(next));
  }

  const historyVisible = !sidebarCollapsed;

  return (
    <AppShell
      fill
      title={t("chat.header")}
      subtitle={t("chat.subtitle")}
      leading={
        <>
          {/* Mobile: opens the history drawer. Desktop: shows/hides the history panel. */}
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(true)}
            aria-label={t("chat.openHistory")}
            className="util-btn w-9 md:hidden"
          >
            <IconPanel className="h-5 w-5" />
          </button>
          {!historyVisible && (
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label={t("chat.openHistory")}
              title={t("chat.openHistory")}
              className="util-btn hidden w-9 md:inline-flex"
            >
              <IconPanel className="h-5 w-5" />
            </button>
          )}
        </>
      }
      actions={<UsageMeter usage={usage} />}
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
          collapsed={sidebarCollapsed}
          mobileOpen={mobileSidebarOpen}
          onToggle={toggleSidebar}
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
              <ChatInput variant="docked" onSend={handleSend} disabled={busy} />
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
              <div className="flex-1 overflow-y-auto scrollbar-thin" aria-live="polite">
                <ChatMessages messages={messages} showSources={user?.role === "admin"} />
              </div>
              <ChatInput
                variant="docked"
                onSend={handleSend}
                disabled={busy}
                onFileSelect={handleFileUpload}
                fileBusy={fileBusy}
              />
            </>
          )}
        </section>
      </div>
    </AppShell>
  );
}
