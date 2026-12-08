import { useEffect, useId, useRef, useState } from "react";
import { IconCheck, IconChevronDown } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { getModels, type ModelList, type ModelOption } from "@/lib/api";
import { setStoredModel, useStoredModel } from "@/lib/model-choice";
import { cn } from "@/lib/utils";

/**
 * Title-bar model menu. Two options at most (Hick-Hyman), a 36 px target placed next to the
 * allowance meter (Fitts), and the active model always visible on the button itself. The local
 * model is the default; the hosted one is used only when picked, and its row says that questions
 * then leave this computer.
 */
export default function ModelPicker() {
  const { t } = useLocale();
  const stored = useStoredModel();
  const [models, setModels] = useState<ModelList | null>(null);
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const listId = useId();

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      getModels()
        .then((data) => !cancelled && setModels(Array.isArray(data?.choices) ? data : null))
        .catch(() => !cancelled && setModels(null));
    void load();
    // The local model loads on first use and unloads when idle; refresh its state now and then.
    const timer = window.setInterval(load, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!models || !models.choices?.length) return null;
  const activeId = models.choices.some((choice) => choice.id === stored) ? stored : models.default;
  const active = models.choices.find((choice) => choice.id === activeId) ?? models.choices[0];

  function pick(choice: ModelOption) {
    setStoredModel(choice.id);
    setOpen(false);
  }

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={t("model.button", { model: shortLabel(active) })}
        title={active.label}
        className="flex h-9 max-w-[11rem] items-center gap-1.5 rounded-xl border border-border bg-card px-2.5 text-xs font-medium text-foreground shadow-xs transition-colors hover:border-primary/40 sm:max-w-none"
      >
        <StatusDot option={active} />
        <span className="truncate">{shortLabel(active)}</span>
        <IconChevronDown className={cn("h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform duration-fast", open && "rotate-180")} />
      </button>
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label={t("model.menuTitle")}
          className="absolute right-0 z-50 mt-2 w-[17.5rem] animate-fade-in overflow-hidden rounded-2xl border border-border bg-popover p-1.5 text-popover-foreground shadow-lg"
        >
          <li className="px-2.5 pb-1.5 pt-1 text-caption font-semibold text-muted-foreground" aria-hidden="true">
            {t("model.menuTitle")}
          </li>
          {models.choices.map((choice) => {
            const selected = choice.id === active.id;
            return (
              <li key={choice.id} role="option" aria-selected={selected}>
                <button
                  type="button"
                  onClick={() => pick(choice)}
                  className={cn(
                    "flex min-h-[3.25rem] w-full items-start gap-2.5 rounded-xl px-2.5 py-2 text-left transition-colors",
                    selected ? "bg-primary-subtle" : "hover:bg-muted",
                  )}
                >
                  <span className="mt-1"><StatusDot option={choice} /></span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-body-sm font-semibold text-foreground">{shortLabel(choice)}</span>
                    <span className="block text-caption text-muted-foreground">
                      {choice.location === "local"
                        ? choice.available
                          ? t("model.localNote")
                          : t("model.localDown")
                        : t("model.hostedNote")}
                    </span>
                  </span>
                  {selected && <IconCheck className="mt-1 h-4 w-4 shrink-0 text-primary-emphasis" strokeWidth={2.5} />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function shortLabel(option: ModelOption): string {
  // "Llama 3.1 8B Instruct (MLX 3-bit)" -> "Llama 3.1 8B"; "openai/gpt-oss-20b (Groq)" -> "gpt-oss-20b"
  const base = option.label.replace(/\s*\(.*\)\s*$/, "").replace(/^.*\//, "");
  return base.replace(/\s+Instruct$/i, "");
}

function StatusDot({ option }: { option: ModelOption }) {
  const tone = option.location === "hosted" ? "bg-sky-500" : option.available ? "bg-emerald-500" : "bg-muted-foreground/50";
  return <span className={cn("inline-block h-2 w-2 shrink-0 rounded-full", tone)} aria-hidden="true" />;
}
