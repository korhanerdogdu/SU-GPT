import { useEffect, useRef, useState } from "react";
import { IconClose, IconHelp } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";

/**
 * Same glyph, same relative position, on every page that has the language and theme switches
 * (WCAG 3.2.6 Consistent Help): a short, generic "how this works" panel.
 */
export default function HelpButton({ className = "", inverse = false }: { className?: string; inverse?: boolean }) {
  const { t } = useLocale();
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

  const tips = [t("help.tip1"), t("help.tip2"), t("help.tip3"), t("help.tip4")];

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
          className="absolute right-0 top-full z-50 mt-2 w-80 origin-top-right animate-in fade-in zoom-in-95 rounded-2xl border border-border bg-popover p-5 text-popover-foreground shadow-lg duration-base"
        >
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-title">{t("help.title")}</h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label={t("help.close")}
              className="util-btn w-8 h-8"
            >
              <IconClose className="h-4 w-4" />
            </button>
          </div>
          <ol className="mt-4 space-y-3 text-body-sm text-muted-foreground">
            {tips.map((tip, index) => (
              <li key={tip} className="flex gap-3">
                <span aria-hidden="true" className="grid h-5 w-5 shrink-0 place-items-center rounded-md bg-primary-subtle font-ledger text-[0.68rem] font-semibold text-primary-emphasis">
                  {index + 1}
                </span>
                <span>{tip}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
