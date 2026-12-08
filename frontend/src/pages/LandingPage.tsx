import { Link } from "react-router-dom";
import Logo from "@/components/brand/Logo";
import CampusPhoto from "@/components/brand/CampusPhoto";
import LanguageToggle from "@/components/LanguageToggle";
import ThemeToggle from "@/components/ThemeToggle";
import { IconArrowRight } from "@/components/icons";
import { buttonVariants } from "@/components/ui/button";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";

/**
 * Public landing page: one promise, one action. Everything here steers to sign-in; there are no
 * feature tours, statistics or illustrations to read past. The right half shows real campus
 * photos from Wikimedia Commons (public/campus/, credited in the photo corner and in
 * public/campus/ATTRIBUTION.md), over a quiet brand panel while they load.
 */
export default function LandingPage() {
  const { t } = useLocale();

  return (
    <div className="flex min-h-dvh flex-col overflow-x-clip bg-background text-foreground">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        {t("shell.skip")}
      </a>
      <header className="sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-page items-center justify-between gap-3 px-4 sm:px-6">
          <Link to="/welcome" aria-label="adviSU" className="mark-press rounded-xl">
            <Logo markClassName="h-9 w-9" wordClassName="text-[1.45rem]" interactive />
          </Link>
          <div className="flex items-center gap-2">
            <span className="util-capsule">
              <LanguageToggle />
              <ThemeToggle />
            </span>
            <Link to="/login" className={cn(buttonVariants({ variant: "outline", size: "sm" }), "px-4")}>
              {t("landing.signIn")}
            </Link>
          </div>
        </div>
      </header>

      <main id="main" className="relative flex flex-1 items-center">
        <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />
        <div className="relative mx-auto grid w-full max-w-page grid-cols-1 items-center gap-10 px-4 py-10 sm:px-6 sm:py-14 lg:grid-cols-[1.05fr_0.95fr] lg:gap-14 lg:py-16">
          <div className="min-w-0 animate-rise-in">
            <p className="kicker">{t("landing.heroEyebrow")}</p>
            <h1 className="mt-4 max-w-[16ch] text-[2.25rem] font-extrabold leading-[1.04] tracking-[-0.04em] sm:text-display-lg xl:text-[3.5rem]">
              {t("landing.heroTitle")}
            </h1>
            <p className="mt-6 max-w-xl text-body-lg text-muted-foreground">{t("landing.heroBody")}</p>
            <Link
              to="/login"
              className={cn(buttonVariants({ size: "xl" }), "group mt-9 w-full px-8 shadow-primary sm:w-auto")}
            >
              {t("landing.ctaPrimary")}
              <IconArrowRight className="transition-transform duration-base ease-spring group-hover:translate-x-1 motion-reduce:transition-none" />
            </Link>
            <p className="mt-4 text-body-sm text-muted-foreground">{t("landing.ctaNote")}</p>
          </div>
          <CampusPhoto
            alt={t("landing.photoAlt")}
            eager
            className="aspect-[4/3] w-full animate-rise-in [animation-delay:120ms] lg:aspect-[5/4] lg:max-h-[min(36rem,70dvh)]"
          />
        </div>
      </main>

      <footer className="border-t border-border bg-card/50">
        <div className="mx-auto flex max-w-page flex-col gap-3 px-4 py-6 text-caption text-muted-foreground sm:px-6 md:flex-row md:items-center md:justify-between">
          <p>{t("chat.disclaimer")}</p>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            <span>{t("landing.footer")}</span>
            <Link to="/course-review-policy" className="font-medium underline-offset-4 hover:text-foreground hover:underline">
              {t("login.policy")}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
