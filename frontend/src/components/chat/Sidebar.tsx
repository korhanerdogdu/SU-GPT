import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent as ReactMouseEvent } from "react";
import {
  IconClose,
  IconNewChat,
  IconPencil,
  IconPin,
  IconPinOff,
  IconTrash,
} from "@/components/icons";
import type { ConversationSummary } from "@/lib/api";
import { useLocale } from "@/contexts/LocaleContext";
import { translate, type Locale } from "@/localization/resources";
import ConfirmDialog from "@/components/ui/confirm-dialog";

interface SidebarProps {
  conversations: ConversationSummary[];
  activeSessionId: string;
  collapsed: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onNewChat: () => void;
  onOpenChat: (sessionId: string) => void;
  onDeleteChat: (sessionId: string) => void;
  onRenameChat: (sessionId: string, title: string) => void;
  onPinChat: (sessionId: string, pinned: boolean) => void;
}

function relativeTime(iso: string | null, locale: Locale): string {
  if (!iso) return "";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return translate(locale, "time.now");
  if (minutes < 60) return translate(locale, "time.minute", { count: minutes });
  if (minutes < 1440) return translate(locale, "time.hour", { count: Math.round(minutes / 60) });
  return translate(locale, "time.day", { count: Math.round(minutes / 1440) });
}

export default function Sidebar({
  conversations,
  activeSessionId,
  collapsed,
  mobileOpen,
  onCloseMobile,
  onNewChat,
  onOpenChat,
  onDeleteChat,
  onRenameChat,
  onPinChat,
}: SidebarProps) {
  const { locale, t } = useLocale();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [pendingDelete, setPendingDelete] = useState<ConversationSummary | null>(null);

  // Drag-resizable width (persisted). Collapse is a separate control; this only tunes the
  // expanded width between sensible bounds.
  const MIN_W = 232;
  const MAX_W = 480;
  const [resizing, setResizing] = useState(false);
  const [width, setWidth] = useState<number>(() => {
    const stored = Number(localStorage.getItem("advisu-sidebar-width"));
    return stored >= MIN_W && stored <= MAX_W ? stored : 288;
  });
  useEffect(() => {
    localStorage.setItem("advisu-sidebar-width", String(width));
  }, [width]);

  function startResize(e: ReactMouseEvent) {
    e.preventDefault();
    const startX = e.clientX;
    const startW = width;
    function onMove(ev: globalThis.MouseEvent) {
      setWidth(Math.min(MAX_W, Math.max(MIN_W, startW + (ev.clientX - startX))));
    }
    function onUp() {
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      setResizing(false);
    }
    setResizing(true);
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
  }

  // Keyboard-operable alternative to the mouse drag above, so resizing does not require a
  // dragging gesture (WCAG 2.5.7). Arrow keys nudge by 16px; Home/End jump to the bounds.
  function onResizeKeyDown(e: ReactKeyboardEvent) {
    const STEP = 16;
    if (e.key === "ArrowLeft") { e.preventDefault(); setWidth((w) => Math.max(MIN_W, w - STEP)); }
    else if (e.key === "ArrowRight") { e.preventDefault(); setWidth((w) => Math.min(MAX_W, w + STEP)); }
    else if (e.key === "Home") { e.preventDefault(); setWidth(MIN_W); }
    else if (e.key === "End") { e.preventDefault(); setWidth(MAX_W); }
  }

  function beginRename(item: ConversationSummary) {
    setEditing(item.session_id);
    setDraft(item.title);
  }

  function commitRename() {
    if (editing && draft.trim()) onRenameChat(editing, draft.trim());
    setEditing(null);
  }

  // The panel stays mounted so it can slide: on desktop the column's width eases between 0 and
  // the chosen width while the panel fades and drifts in; on phones it is a drawer that slides
  // over the chat. A hidden panel is inert, so focus and screen readers skip it.
  const hidden = collapsed && !mobileOpen;
  const panelRef = useRef<HTMLElement>(null);
  useEffect(() => {
    // React 18 has no `inert` prop; set the attribute directly.
    panelRef.current?.toggleAttribute("inert", hidden);
  }, [hidden]);

  return (
    <>
      <button
        type="button"
        tabIndex={mobileOpen ? 0 : -1}
        aria-hidden={!mobileOpen}
        className={`fixed inset-0 z-30 bg-night/50 backdrop-blur-[2px] transition-opacity duration-moderate ease-standard md:hidden ${
          mobileOpen ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
        onClick={onCloseMobile}
        aria-label={t("sidebar.closeMenu")}
      />
      <div
        style={{ ["--history-w" as string]: collapsed ? "0px" : `${width}px` }}
        className={`relative w-0 shrink-0 md:w-[var(--history-w)] md:overflow-hidden ${
          resizing ? "" : "md:transition-[width] md:duration-moderate md:ease-standard"
        }`}
      >
      <aside
        id="chat-history"
        aria-labelledby="chat-history-title"
        ref={panelRef}
        style={{ width }}
        className={`fixed inset-y-0 left-0 z-40 flex h-full max-w-[86vw] shrink-0 flex-col border-r border-border bg-card shadow-lg transition-[transform,opacity] duration-moderate ease-standard md:absolute md:z-10 md:bg-card/60 md:shadow-none ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        } ${collapsed ? "md:-translate-x-6 md:opacity-0" : "md:translate-x-0 md:opacity-100"}`}
      >
        <div className="flex h-14 shrink-0 items-center justify-between px-4 pt-2">
          <h2 id="chat-history-title" className="font-sans text-body-sm font-semibold text-foreground">
            {t("sidebar.history")}
          </h2>
          {/* On desktop the labelled "History" toggle in the title bar opens and closes this panel
              from one fixed place; the phone drawer needs its own close button. */}
          {mobileOpen && (
            <button type="button" onClick={onCloseMobile} aria-label={t("chat.closeHistory")} className="util-btn w-11 md:hidden">
              <IconClose className="h-[18px] w-[18px]" />
            </button>
          )}
        </div>

        <div className="px-4">
          <button
            type="button"
            onClick={onNewChat}
            className="flex w-full items-center gap-2.5 rounded-xl border border-border-strong bg-card px-3 py-2.5 text-sm font-semibold text-foreground shadow-xs transition-[background-color,border-color,transform] duration-fast hover:border-primary/50 hover:bg-primary-subtle active:scale-[0.98]"
          >
            <IconNewChat className="h-[18px] w-[18px] text-primary-emphasis" />
            {t("sidebar.newChat")}
          </button>
        </div>

        <div className="mt-5 flex-1 overflow-y-auto px-3 pb-4 scrollbar-thin">
          {conversations.length === 0 ? (
            <p className="mx-1 rounded-xl border border-dashed border-border-strong/70 px-3 py-4 text-caption leading-relaxed text-muted-foreground">
              {t("sidebar.empty")}
            </p>
          ) : (
            <ul className="space-y-1">
              {conversations.map((item) => {
                const active = item.session_id === activeSessionId;
                return (
                  <li
                    key={item.session_id}
                    className={`group relative rounded-xl transition-colors duration-fast ${
                      active ? "bg-primary-subtle" : "hover:bg-muted/70"
                    }`}
                  >
                    <div className="flex items-start">
                      <button
                        type="button"
                        onClick={() => onOpenChat(item.session_id)}
                        className="min-w-0 flex-1 px-2.5 py-2 text-left"
                      >
                        {editing === item.session_id ? (
                          <input
                            autoFocus
                            value={draft}
                            onChange={(event) => setDraft(event.target.value)}
                            onBlur={commitRename}
                            onKeyDown={(event) => {
                              if (event.key === "Enter") commitRename();
                              if (event.key === "Escape") setEditing(null);
                            }}
                            onClick={(event) => event.stopPropagation()}
                            className="w-full rounded border border-primary bg-background px-1.5 py-0.5 text-sm text-foreground outline-none"
                          />
                        ) : (
                          <span className="flex items-center gap-1.5">
                            {item.pinned && <IconPin className="h-3.5 w-3.5 shrink-0 text-accent-emphasis" />}
                            <span className={`block truncate text-[0.9rem] ${active ? "font-medium text-primary-emphasis" : "text-foreground"}`}>
                              {item.title}
                            </span>
                          </span>
                        )}
                        <span className="mt-0.5 block text-[11px] text-muted-foreground">
                          {relativeTime(item.updated_at, locale)}
                        </span>
                      </button>
                      {/* Always at reduced opacity on touch widths (no hover state to reveal
                          them there); the hover-only reveal is desktop-only polish. */}
                      <div className="flex pt-1 opacity-60 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 md:opacity-0">
                        <button
                          type="button"
                          onClick={() => onPinChat(item.session_id, !item.pinned)}
                          aria-label={item.pinned ? t("sidebar.unpin") : t("sidebar.pin")}
                          className="grid h-7 w-7 place-items-center rounded-lg text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          {item.pinned ? <IconPinOff className="h-3.5 w-3.5" /> : <IconPin className="h-3.5 w-3.5" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => beginRename(item)}
                          aria-label={t("sidebar.rename")}
                          className="grid h-7 w-7 place-items-center rounded-lg text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconPencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setPendingDelete(item)}
                          aria-label={t("sidebar.delete")}
                          className="grid h-7 w-7 place-items-center rounded-lg text-muted-foreground hover:bg-destructive/10 hover:text-destructive-emphasis"
                        >
                          <IconTrash className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Resize handle: drag with the mouse, or focus it and use the arrow/Home/End keys
            (WCAG 2.5.7 — dragging must have a non-drag alternative). The clickable zone is a
            full 24px even though the visible line stays hairline-thin (WCAG 2.5.8). */}
        <div
          onMouseDown={startResize}
          onKeyDown={onResizeKeyDown}
          tabIndex={0}
          role="separator"
          aria-orientation="vertical"
          aria-label={t("sidebar.resize")}
          aria-valuenow={width}
          aria-valuemin={MIN_W}
          aria-valuemax={MAX_W}
          title={t("sidebar.resizeTitle")}
          className="group absolute inset-y-0 right-0 z-10 hidden w-6 cursor-col-resize items-center justify-end focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring md:flex"
        >
          <div className="h-full w-px bg-transparent transition-colors group-hover:bg-primary/50 group-focus-visible:bg-primary" />
        </div>
      </aside>
      </div>

      <ConfirmDialog
        open={pendingDelete !== null}
        title={t("sidebar.deleteConfirmTitle")}
        description={translate(locale, "sidebar.deleteConfirmBody", { title: pendingDelete?.title ?? "" })}
        confirmLabel={t("sidebar.delete")}
        destructive
        onConfirm={() => {
          if (pendingDelete) onDeleteChat(pendingDelete.session_id);
          setPendingDelete(null);
        }}
        onCancel={() => setPendingDelete(null)}
      />
    </>
  );
}
