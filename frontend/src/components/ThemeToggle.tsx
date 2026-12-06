import { IconMoon, IconSun } from "@/components/icons";
import { useTheme } from "@/contexts/ThemeContext";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";

/**
 * Two states, one click: dark ↔ light. The glyph shows the current theme; on a switch the sun and
 * moon trade places with a short turn (no turn under reduced motion, only the fade).
 */
export default function ThemeToggle({ className = "", inverse = false }: { className?: string; inverse?: boolean }) {
  const { resolvedTheme, toggleTheme } = useTheme();
  const { t } = useLocale();
  const dark = resolvedTheme === "dark";
  const label = dark ? t("theme.toLight") : t("theme.toDark");
  const glyph =
    "absolute h-[18px] w-[18px] transition-[opacity,transform] duration-moderate ease-standard motion-reduce:transition-opacity";
  return (
    <button
      type="button"
      onClick={toggleTheme}
      title={label}
      aria-label={label}
      data-theme-state={resolvedTheme}
      className={cn("util-btn relative w-9", inverse && "util-btn-inverse", className)}
    >
      <IconSun className={cn(glyph, dark ? "-rotate-90 scale-50 opacity-0 motion-reduce:rotate-0 motion-reduce:scale-100" : "rotate-0 scale-100 opacity-100")} />
      <IconMoon className={cn(glyph, dark ? "rotate-0 scale-100 opacity-100" : "rotate-90 scale-50 opacity-0 motion-reduce:rotate-0 motion-reduce:scale-100")} />
    </button>
  );
}
