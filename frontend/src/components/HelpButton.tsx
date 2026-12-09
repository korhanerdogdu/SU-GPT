import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { IconChevronRight, IconClose, IconHelp } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { startNewSession } from "@/lib/api";
import type { TranslationKey } from "@/localization/resources";
import { cn } from "@/lib/utils";

/** What to do for better answers, each one a link straight to the place where it is done. */
const ITEMS: Array<{ label: TranslationKey; to: string; newChat?: boolean }> = [
  { label: "help.profile", to: "/profile" },
  { label: "help.courses", to: "/courses" },
  { label: "help.chat", to: "/", newChat: true },
];

/**
 * Same glyph, same relative position, on every signed-in page (WCAG 3.2.6 Consistent Help):
 * three short, actionable steps, each a large target that takes you there.
 */
export default function HelpButton({ className = "", inverse = false }: { className?: string; inverse?: boolean }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    function onClickOutside(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onClickOutside);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onClickOutside);
    };
  }, [open]);

  function go(item: (typeof ITEMS)[number]) {
    setOpen(false);
    if (item.newChat) {
      // A fresh conversation when the chat opens from elsewhere. On the chat page itself the
      // open conversation is kept (its session is already mounted), so only focus moves there.
      if (location.pathname !== "/") startNewSession();
      navigate("/");
      window.requestAnimationFrame(() => document.querySelector<HTMLElement>("#main textarea")?.focus());
      return;
    }
    navigate(item.to);
  }

  return (
    <div ref={rootRef} className={cn("relative", className)}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={t("help.button")}
        title={t("help.button")}
        className={cn("util-btn w-9", inverse && "util-btn-inverse", open && "bg-muted text-foreground")}
      >
        <IconHelp className="h-[18px] w-[18px]" />
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={t("help.title")}
          className="absolute right-0 top-full z-50 mt-2 w-[min(22rem,calc(100vw-1.5rem))] origin-top-right animate-in fade-in zoom-in-95 rounded-2xl border border-border bg-popover p-2 text-popover-foreground shadow-lg duration-base motion-reduce:zoom-in-100"
        >
          <div className="flex items-center justify-between gap-3 py-1 pl-3 pr-1">
            <h2 className="text-title">{t("help.title")}</h2>
            <button type="button" onClick={() => setOpen(false)} aria-label={t("help.close")} className="util-btn h-9 w-9">
              <IconClose className="h-4 w-4" />
            </button>
          </div>
          <ul className="mt-1 space-y-0.5">
            {ITEMS.map((item) => (
              <li key={item.label}>
                <a
                  href={item.to}
                  onClick={(event) => {
                    event.preventDefault();
                    go(item);
                  }}
                  className="group flex min-h-[3.25rem] items-center gap-3 rounded-xl px-3 py-2.5 text-body-sm text-foreground transition-colors duration-fast hover:bg-muted focus-visible:bg-muted"
                >
                  <span className="flex-1">{t(item.label)}</span>
                  <IconChevronRight className="h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-fast group-hover:translate-x-0.5 motion-reduce:transition-none" />
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
