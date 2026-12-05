import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { IconArrowUp, IconPaperclip, IconSpinner, IconStop } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";

interface Props {
  onSend: (text: string) => void;
  disabled?: boolean;
  /** "docked" pins the composer to the bottom of the thread; "hero" floats it in the empty state. */
  variant?: "docked" | "hero";
  autoFocus?: boolean;
  /** Present only where a caller actually handles files (the chat page). */
  onFileSelect?: (file: File) => void;
  fileBusy?: boolean;
  /** While an answer is being prepared or streamed, the send button becomes a labelled Stop. */
  onStop?: () => void;
}

export default function ChatInput({ onSend, disabled, variant = "docked", autoFocus, onFileSelect, fileBusy, onStop }: Props) {
  const [value, setValue] = useState("");
  const { t } = useLocale();
  const area = useRef<HTMLTextAreaElement>(null);
  const hero = variant === "hero";

  // Grow with the text up to six lines, then scroll.
  useEffect(() => {
    const node = area.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = `${Math.min(node.scrollHeight, 168)}px`;
  }, [value]);

  function submit() {
    const text = value.trim();
    if (!text || disabled) return;
    onSend(text);
    setValue("");
  }

  function handleKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  const ready = Boolean(value.trim()) && !disabled;

  // Focus lives on the wrapping box so the whole composer — attach, text, send — reads as one
  // focused control (WCAG 2.4.13): a 2 px ring in the ring token plus a soft halo.
  const box = (
    <div
      className={cn(
        "group/composer flex items-end gap-1.5 rounded-2xl border border-border-strong bg-card p-2 transition-[border-color,box-shadow] duration-base ease-standard focus-within:border-ring focus-within:shadow-[0_0_0_4px_hsl(var(--ring)/0.16)]",
        hero ? "shadow-lg sm:p-2.5" : "shadow-sm",
      )}
    >
      {onFileSelect && (
        <label
          className={cn(
            "grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-xl text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-within:bg-muted",
            fileBusy && "pointer-events-none opacity-60",
          )}
          title={t("chat.attachTranscript")}
        >
          <span className="sr-only">{t("chat.attachTranscript")}</span>
          {fileBusy ? <IconSpinner className="animate-spin" /> : <IconPaperclip />}
          <input
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            disabled={disabled || fileBusy}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) onFileSelect(file);
            }}
          />
        </label>
      )}
      <textarea
        ref={area}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={handleKey}
        rows={1}
        autoFocus={autoFocus}
        placeholder={t("chat.placeholder")}
        aria-label={t("chat.placeholder")}
        disabled={disabled}
        className={cn(
          "min-h-10 min-w-0 flex-1 resize-none bg-transparent px-1.5 py-2 text-foreground placeholder:text-muted-foreground focus:outline-none disabled:opacity-60 [&:placeholder-shown]:overflow-hidden [&:placeholder-shown]:text-ellipsis [&:placeholder-shown]:whitespace-nowrap",
          hero ? "text-body" : "text-[0.9375rem]",
        )}
      />
      {onStop ? (
        // Same place as send, so the control the student just used is the one that stops it.
        // Visible text (not an icon alone): "Durdur" / "Stop" is the label (WCAG 2.5.3).
        <button
          type="button"
          onClick={onStop}
          aria-label={t("chat.stopLabel")}
          className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl border border-border-strong bg-background px-3 text-sm font-semibold text-foreground transition-[background-color,transform] duration-base ease-spring hover:bg-muted active:scale-95"
        >
          <IconStop className="h-4 w-4" />
          {t("chat.stop")}
        </button>
      ) : (
      <button
        type="button"
        onClick={submit}
        disabled={!ready}
        aria-label={t("chat.send")}
        className={cn(
          "grid h-10 w-10 shrink-0 place-items-center rounded-xl transition-[background-color,color,transform,box-shadow] duration-base ease-spring active:scale-90",
          ready ? "bg-primary text-primary-foreground shadow-primary hover:bg-blue-600" : "bg-muted text-muted-foreground",
        )}
      >
        <IconArrowUp className={cn("transition-transform duration-base ease-spring", ready && "-translate-y-px")} strokeWidth={2} />
      </button>
      )}
    </div>
  );

  // A calm, always-visible reminder that answers can be wrong; it sits under every composer.
  const note = <p className="mt-2 text-center text-caption text-muted-foreground">{t("chat.disclaimer")}</p>;

  if (hero)
    return (
      <div className="w-full">
        {box}
        {note}
      </div>
    );

  return (
    <div className="bg-gradient-to-t from-background via-background to-background/0 px-3 pb-3 pt-2 md:px-8 md:pb-5">
      <div className="mx-auto max-w-3xl">
        {box}
        {note}
      </div>
    </div>
  );
}
