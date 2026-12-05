import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { LogoMark } from "@/components/brand/Logo";
import HelpButton from "@/components/HelpButton";
import LanguageToggle from "@/components/LanguageToggle";
import ThemeToggle from "@/components/ThemeToggle";
import {
  IconBook,
  IconCalendar,
  IconCap,
  IconChat,
  IconMore,
  IconPipeline,
  IconSignOut,
  type IconComponent,
} from "@/components/icons";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import type { TranslationKey } from "@/localization/resources";
import { cn } from "@/lib/utils";

/**
 * The one frame every signed-in page lives in.
 *
 * Desktop: a navy navigation rail (the brand's night tile, identical in both themes) and a quiet
 * title bar. Phone: the same title bar and a navy tab bar in thumb reach. The navy edge is the
 * product's signature: wherever you are, the mark and the four destinations sit on it.
 */

interface NavItem {
  to: string;
  icon: IconComponent;
  label: TranslationKey;
  adminOnly?: boolean;
}

export const NAV: NavItem[] = [
  { to: "/", icon: IconChat, label: "nav.chat" },
  { to: "/schedule", icon: IconCalendar, label: "nav.schedule" },
  { to: "/courses", icon: IconBook, label: "nav.courses" },
  { to: "/profile", icon: IconCap, label: "nav.profile" },
  { to: "/dev", icon: IconPipeline, label: "nav.dev", adminOnly: true },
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
  const roleLabel = user?.role === "admin" ? t("common.admin") : t("common.student");

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-background text-foreground">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        {t("shell.skip")}
      </a>

      {/* ── Desktop rail */}
      <nav
        aria-label={t("nav.primary")}
        className="relative hidden w-rail shrink-0 flex-col items-center bg-shell pb-4 pt-4 text-shell-foreground md:flex"
      >
        <NavLink to="/" aria-label="adviSU" className="mark-press grid h-14 w-14 place-items-center rounded-2xl">
          <LogoMark tone="inverse" interactive className="h-10 w-10" title="" />
        </NavLink>
        <span aria-hidden="true" className="mt-4 h-px w-8 bg-shell-border" />
        <ul className="mt-4 flex w-full flex-1 flex-col items-center gap-1 px-2">
          {items.map(({ to, icon: Icon, label }) => (
            <li key={to} className="w-full">
              <NavLink
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  cn(
                    "group relative flex w-full flex-col items-center gap-1.5 rounded-2xl px-1 py-2 text-[0.6875rem] font-medium leading-tight transition-colors duration-fast",
                    isActive ? "text-white" : "text-shell-muted hover:text-white",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      aria-hidden="true"
                      className={cn(
                        "absolute -left-2 top-3 h-6 w-1 rounded-r-full bg-accent transition-[opacity,transform] duration-base ease-spring",
                        isActive ? "scale-y-100 opacity-100" : "scale-y-0 opacity-0",
                      )}
                    />
                    <span
                      className={cn(
                        "grid h-8 w-14 place-items-center rounded-full transition-[background-color,transform] duration-base ease-standard group-active:scale-95",
                        isActive ? "bg-white/[0.14]" : "group-hover:bg-white/[0.07]",
                      )}
                    >
                      <Icon className="h-[22px] w-[22px]" strokeWidth={isActive ? 2 : 1.75} />
                    </span>
                    <span className="text-center">{t(label)}</span>
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
        {/* Sign-out is a labelled rail action like the destinations above it (no avatar: the
            account lives on the Profile page, which is already in the navigation). */}
        <div className="w-full px-2">
          <span aria-hidden="true" className="mx-auto mb-3 block h-px w-8 bg-shell-border" />
          <button
            type="button"
            onClick={signOut}
            title={user?.username ? `${user.username} · ${roleLabel}` : undefined}
            className="group flex w-full flex-col items-center gap-1.5 rounded-2xl px-1 py-2 text-[0.6875rem] font-medium leading-tight text-shell-muted transition-colors duration-fast hover:text-white"
          >
            <span className="grid h-8 w-14 place-items-center rounded-full transition-[background-color,transform] duration-base ease-standard group-hover:bg-white/[0.07] group-active:scale-95">
              <IconSignOut className="h-[20px] w-[20px]" />
            </span>
            <span className="text-center">{t("sidebar.signOut")}</span>
          </button>
        </div>
      </nav>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* ── Title bar */}
        <header className="z-20 shrink-0 border-b border-border bg-background/85 backdrop-blur-xl">
          <div className="flex h-14 items-center gap-2 px-3 sm:gap-3 md:h-title-bar md:px-6">
            {leading}
            <NavLink to="/" aria-label="adviSU" className={cn("mark-press md:hidden", leading && "max-[399px]:hidden")}>
              <LogoMark className="h-8 w-8" interactive title="" />
            </NavLink>
            <div className="min-w-0 flex-1">
              <h1 className="truncate font-display text-[1.0625rem] font-semibold leading-tight tracking-[-0.015em] md:text-title-lg">
                {title}
              </h1>
              {subtitle && <p className="hidden truncate text-caption text-muted-foreground sm:block">{subtitle}</p>}
            </div>
            {actions}
            <div className="flex items-center gap-1.5">
              <div className="util-capsule">
                <HelpButton />
                <span className="hidden items-center gap-0.5 md:flex">
                  <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-border" />
                  <LanguageToggle />
                  <ThemeToggle />
                </span>
                <MobileMenu name={user?.username ?? ""} role={roleLabel} />
              </div>
            </div>
          </div>
          {banner}
        </header>

        <main
          id="main"
          tabIndex={-1}
          className={cn("min-h-0 flex-1 focus:outline-none", fill ? "overflow-hidden" : "overflow-y-auto scrollbar-thin")}
        >
          {children}
        </main>

        {/* ── Phone tab bar */}
        <nav aria-label={t("nav.primary")} className="pb-safe z-20 shrink-0 bg-shell text-shell-foreground md:hidden">
          <ul className="flex h-tab-bar items-stretch justify-around px-1">
            {items.map(({ to, icon: Icon, label }) => (
              <li key={to} className="flex-1">
                <NavLink
                  to={to}
                  end={to === "/"}
                  className={({ isActive }) =>
                    cn(
                      "group flex h-full flex-col items-center justify-center gap-1 text-[0.6875rem] font-medium",
                      isActive ? "text-white" : "text-shell-muted",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <span
                        className={cn(
                          "relative grid h-7 w-12 place-items-center rounded-full transition-colors duration-base group-active:scale-95",
                          isActive && "bg-white/[0.14]",
                        )}
                      >
                        <Icon className="h-[22px] w-[22px]" strokeWidth={isActive ? 2 : 1.75} />
                        <span
                          aria-hidden="true"
                          className={cn(
                            "absolute -top-[7px] h-[3px] w-6 rounded-b-full bg-accent transition-opacity",
                            isActive ? "opacity-100" : "opacity-0",
                          )}
                        />
                      </span>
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

/** Phone-only overflow: account, language, theme and sign-out, so the title keeps its room. */
function MobileMenu({ name, role }: { name: string; role: string }) {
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
        className={cn("util-btn w-9", open && "bg-muted text-foreground")}
      >
        <IconMore className="h-[18px] w-[18px]" />
      </button>
      {open && (
        <div
          role="menu"
          className="absolute right-0 top-full z-50 mt-2 w-64 origin-top-right animate-in fade-in zoom-in-95 rounded-2xl border border-border bg-popover p-2 shadow-lg duration-base"
        >
          <div className="min-w-0 px-2 pb-3 pt-2">
            <span className="block truncate text-sm font-semibold">{name}</span>
            <span className="block text-caption text-muted-foreground">{role}</span>
          </div>
          <div className="flex items-center gap-2 border-t border-border px-1 pt-2">
            <span className="mr-auto pl-1 text-caption text-muted-foreground">{t("shell.preferences")}</span>
            <span className="util-capsule">
              <LanguageToggle />
              <ThemeToggle />
            </span>
          </div>
          <button
            type="button"
            role="menuitem"
            onClick={signOut}
            className="mt-2 flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium text-foreground hover:bg-muted"
          >
            <IconSignOut className="h-[18px] w-[18px] text-muted-foreground" /> {t("sidebar.signOut")}
          </button>
        </div>
      )}
    </div>
  );
}

/** Standard page intro: display headline, optional one-sentence lede and aside. An optional
 *  `kicker` is set in the normal UI type (the mono overline "eyebrow" is retired). */
export function PageIntro({
  kicker,
  title,
  body,
  aside,
  className,
}: {
  kicker?: string;
  title: string;
  body?: string;
  aside?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-8 flex flex-wrap items-end justify-between gap-x-8 gap-y-5 md:mb-10", className)}>
      <div className="max-w-2xl animate-rise-in">
        {kicker && <p className="mb-3 kicker">{kicker}</p>}
        <h2 className="text-headline text-foreground md:text-display-sm">{title}</h2>
        {body && <p className="mt-3 max-w-prose text-body text-muted-foreground md:text-body-lg">{body}</p>}
      </div>
      {aside}
    </div>
  );
}
