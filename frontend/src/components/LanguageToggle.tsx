import { IconGlobe } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";

/** Switches the interface locale only; answers still follow the language of the question. */
export default function LanguageToggle({ className = "", inverse = false }: { className?: string; inverse?: boolean }) {
  const { toggleLocale, t } = useLocale();
  return (
    <button
      type="button"
      onClick={toggleLocale}
      title={t("language.change")}
      aria-label={t("language.change")}
      className={cn("util-btn gap-1.5 px-2.5 font-ledger text-[0.72rem] font-semibold", inverse && "util-btn-inverse", className)}
    >
      <IconGlobe className="h-[18px] w-[18px]" /> {t("language.short")}
    </button>
  );
}
