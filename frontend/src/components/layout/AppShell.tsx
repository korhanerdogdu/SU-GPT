import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import {
  BookOpen,
  CalendarDays,
  GraduationCap,
  LogOut,
  MessagesSquare,
  MoreVertical,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import { LogoMark, Wordmark } from "@/components/brand/Logo";
import HelpButton from "@/components/HelpButton";
import LanguageToggle from "@/components/LanguageToggle";
import ThemeToggle from "@/components/ThemeToggle";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import type { TranslationKey } from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * The one frame every signed-in page lives in.
 *
 * Desktop: a fixed navigation rail on the left and a title bar on top. Mobile: the same title
 * bar and a bottom tab bar inside thumb reach. Pages used to each draw their own header with a
 * "back to chat" link, which made the product read as four separate tools; one shell with a
 * persistent, always-in-the-same-place navigation makes it one.
 */

interface NavItem {
  to: string;
  icon: LucideIcon;
  label: TranslationKey;
  adminOnly?: boolean;
}

const NAV: NavItem[] = [
  { to: "/", icon: MessagesSquare, label: "nav.chat" },
  { to: "/schedule", icon: CalendarDays, label: "nav.schedule" },
  { to: "/courses", icon: BookOpen, label: "nav.courses" },
  { to: "/profile", icon: GraduationCap, label: "nav.profile" },
  { to: "/dev", icon: Workflow, label: "nav.dev", adminOnly: true },
];

interface AppShellProps {
  title: string;
  subtitle?: string;
  /** Leading control in the title bar (e.g. the chat-history toggle). */
  leading?: ReactNode;
  /** Page actions, placed before the help / language / theme cluster. */
  actions?: ReactNode;
  /** Full-width strip under the title bar (e.g. the incomplete-profile notice). */
  banner?: ReactNode;
  /** `true` when the page manages its own scrolling and wants the full remaining height. */
  fill?: boolean;
  children: ReactNode;
}

export default function AppShell({ title, subtitle, leading, actions, banner, fill = false, children }: AppShellProps) {
  const { user, signOut } = useAuth();
  const { t } = useLocale();
  const items = NAV.filter((item) => !item.adminOnly || user?.role === "admin");
  const initial = (user?.username ?? "?").charAt(0).toUpperCase();

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-background text-foreground">
      {/* ── Desktop rail */}
      <nav
        aria-label={t("nav.primary")}
        className="hidden w-[84px] shrink-0 flex-col items-center border-r border-border bg-shell py-4 md:flex"
      >
        <NavLink to="/" aria-label="adviSU" className="rounded-xl p-1.5">
          <LogoMark className="h-9 w-9" />
        </NavLink>
        <ul className="mt-6 flex w-full flex-1 flex-col items-center gap-1.5 px-2">
          {items.map(({ to, icon: Icon, label }) => (
            <li key={to} className="w-full">
              <NavLink
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  cn(
                    "group relative flex w-full flex-col items-center gap-1 rounded-xl px-1 py-2.5 text-[0.66rem] font-medium leading-tight transition-colors",
                    isActive
                      ? "bg-primary/10 text-primary-emphasis"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      aria-hidden="true"
                      className={cn(
                        "absolute -left-2 top-1/2 h-6 w-[3px] -translate-y-1/2 rounded-r-full brand-gradient transition-opacity",
                        isActive ? "opacity-100" : "opacity-0",
                      )}
                    />
                    <Icon className="h-5 w-5" strokeWidth={isActive ? 2.2 : 1.8} />
                    <span className="text-center">{t(label)}</span>
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="flex flex-col items-center gap-2">
          <span
            title={`${user?.username ?? ""} · ${user?.role === "admin" ? t("common.admin") : t("common.student")}`}
            className="grid h-9 w-9 place-items-center rounded-full bg-primary/15 font-display text-sm font-bold text-primary-emphasis"
          >
            {initial}
          </span>
          <button
            type="button"
            onClick={signOut}
            aria-label={t("sidebar.signOut")}
            title={t("sidebar.signOut")}
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <LogOut className="h-[1.1rem] w-[1.1rem]" />
          </button>
        </div>
      </nav>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* ── Title bar */}
        <header className="z-20 shrink-0 border-b border-border bg-shell/90 backdrop-blur-xl">
          <div className="flex h-14 items-center gap-2 px-3 sm:gap-3 sm:px-5">
            {leading}
            <NavLink to="/" aria-label="adviSU" className="md:hidden">
              <LogoMark className="h-7 w-7" />
            </NavLink>
            <div className="min-w-0 flex-1">
              <h1 className="truncate font-display text-[1.02rem] font-semibold leading-tight tracking-[-0.015em]">
                {title}
              </h1>
              {subtitle && (
                <p className="hidden truncate text-xs text-muted-foreground sm:block">{subtitle}</p>
              )}
            </div>
            {actions}
            <div className="flex items-center gap-1.5">
              <HelpButton />
              <div className="hidden items-center gap-1.5 md:flex">
                <LanguageToggle />
                <ThemeToggle />
              </div>
              <MobileMenu />
            </div>
          </div>
          {banner}
        </header>

        <main className={cn("min-h-0 flex-1", fill ? "overflow-hidden" : "overflow-y-auto scrollbar-thin")}>
          {children}
        </main>

        {/* ── Mobile tab bar */}
        <nav
          aria-label={t("nav.primary")}
          className="pb-safe z-20 shrink-0 border-t border-border bg-shell/95 backdrop-blur-xl md:hidden"
        >
          <ul className="flex items-stretch justify-around px-1">
            {items.map(({ to, icon: Icon, label }) => (
              <li key={to} className="flex-1">
                <NavLink
                  to={to}
                  end={to === "/"}
                  className={({ isActive }) =>
                    cn(
                      "relative flex min-h-[3.5rem] flex-col items-center justify-center gap-1 text-[0.68rem] font-medium",
                      isActive ? "text-primary-emphasis" : "text-muted-foreground",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <span
                        aria-hidden="true"
                        className={cn(
                          "absolute top-0 h-[3px] w-8 rounded-b-full brand-gradient transition-opacity",
                          isActive ? "opacity-100" : "opacity-0",
                        )}
                      />
                      <Icon className="h-[1.35rem] w-[1.35rem]" strokeWidth={isActive ? 2.2 : 1.8} />
                      {t(label)}
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </div>
  );
}

/** Phone-only overflow: language, theme and sign-out, so the title keeps its room. */
function MobileMenu() {
  const { signOut } = useAuth();
  const { t } = useLocale();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    const onDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative md:hidden">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("shell.more")}
        className="rounded-lg border border-border bg-background p-2 text-muted-foreground shadow-sm hover:bg-muted hover:text-foreground"
      >
        <MoreVertical className="h-4 w-4" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-50 mt-2 w-52 space-y-2 rounded-xl border border-border bg-card p-2.5 shadow-xl">
          <div className="flex items-center gap-2">
            <LanguageToggle className="flex-1 justify-center py-2" />
            <ThemeToggle />
          </div>
          <button
            type="button"
            role="menuitem"
            onClick={signOut}
            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-foreground hover:bg-muted"
          >
            <LogOut className="h-4 w-4 text-muted-foreground" /> {t("sidebar.signOut")}
          </button>
        </div>
      )}
    </div>
  );
}

/** Standard page intro: eyebrow, display headline, one-sentence lede. */
export function PageIntro({ eyebrow, title, body, aside }: { eyebrow: string; title: string; body?: string; aside?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <p className="eyebrow">{eyebrow}</p>
        <h2 className="mt-2 text-[1.6rem] font-extrabold leading-[1.1] tracking-[-0.025em] text-foreground sm:text-[1.9rem]">
          {title}
        </h2>
        {body && <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{body}</p>}
      </div>
      {aside}
    </div>
  );
}

export { Wordmark };
