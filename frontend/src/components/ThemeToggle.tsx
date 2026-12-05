import { IconAuto, IconMoon, IconSun } from "@/components/icons";
import { useTheme } from "@/contexts/ThemeContext";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";
import type { TranslationKey } from "@/localization/resources";

/** Cycles system → light → dark; the glyph shows the current preference, not just the result. */
export default function ThemeToggle({ className = "", inverse = false }: { className?: string; inverse?: boolean }) {
  const { cycleTheme, preference } = useTheme();
  const { t } = useLocale();
  const Glyph = preference === "system" ? IconAuto : preference === "dark" ? IconMoon : IconSun;
  return (
    <button
      type="button"
      onClick={cycleTheme}
      title={t("theme.title", { preference: t(`theme.${preference}` as TranslationKey) })}
      aria-label={t("theme.change")}
      className={cn("util-btn w-9", inverse && "util-btn-inverse", className)}
    >
      <Glyph key={preference} className="h-[18px] w-[18px] animate-in fade-in spin-in-45 duration-moderate" />
    </button>
  );
}
