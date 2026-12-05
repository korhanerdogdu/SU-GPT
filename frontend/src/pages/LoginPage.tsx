import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Eye, EyeOff, KeyRound, UserRound } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import ThemeToggle from "@/components/ThemeToggle";
import LanguageToggle from "@/components/LanguageToggle";
import HelpButton from "@/components/HelpButton";
import Logo from "@/components/brand/Logo";
import AskDemo from "@/components/marketing/AskDemo";

/**
 * Sign-in screen. Left: what the product does, shown by the product's own composer. Right: the
 * form, kept quiet so the one action is obvious. On phones the form comes first — a returning
 * student should never scroll past marketing to reach the password field.
 */
export default function LoginPage() {
  const navigate = useNavigate();
  const { signIn } = useAuth();
  const { t } = useLocale();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!username.trim() || !password.trim()) {
      toast.error(t("login.missingFields"));
      return;
    }
    setSubmitting(true);
    try {
      await signIn(username.trim(), password);
      navigate("/", { replace: true });
    } catch {
      toast.error(t("login.invalid"));
    } finally {
      setSubmitting(false);
    }
  }

  const fieldLabel = "font-ledger text-[0.68rem] font-medium uppercase tracking-[0.16em] text-muted-foreground";
  const field =
    "h-12 rounded-xl border-border bg-background px-4 text-[0.95rem] focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-0";

  return (
    <div className="flex min-h-dvh w-full flex-col bg-background text-foreground lg:h-dvh lg:flex-row lg:overflow-hidden">
      {/* ── Story panel (second on phones). */}
      <section className="relative order-2 flex min-h-0 flex-1 flex-col overflow-hidden px-6 py-10 sm:px-12 lg:order-1 lg:px-14 lg:py-9 xl:px-20">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 right-0 w-3/5 opacity-70"
          style={{
            backgroundImage: "url(/assets/campus.jpg)",
            backgroundSize: "cover",
            backgroundPosition: "10% center",
            filter: "saturate(0.6) contrast(0.95)",
            maskImage: "linear-gradient(90deg, transparent 0%, rgba(0,0,0,0.5) 45%, #000 100%)",
            WebkitMaskImage: "linear-gradient(90deg, transparent 0%, rgba(0,0,0,0.5) 45%, #000 100%)",
          }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "linear-gradient(90deg, hsl(var(--background)) 0%, hsl(var(--background)) 38%, hsl(var(--background) / 0.88) 62%, hsl(var(--background) / 0.72) 100%)",
          }}
        />
        <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />

        <Link to="/welcome" className="relative hidden w-fit rounded-xl lg:block" aria-label="adviSU">
          <Logo descriptor markClassName="h-11 w-11" wordClassName="text-[1.7rem]" />
        </Link>

        <div className="relative flex w-full flex-1 items-center">
          <div className="w-full max-w-2xl">
            <p className="eyebrow">{t("login.eyebrow")}</p>
            <h1 className="mt-3 font-display text-[2.1rem] font-extrabold leading-[1.02] tracking-[-0.035em] sm:text-[2.9rem] xl:text-[3.4rem]">
              {t("login.headlineTop")}
              <br />
              <span className="brand-text">{t("login.headlineBottom")}</span>
            </h1>
            <p className="mt-4 max-w-lg text-[1rem] leading-relaxed text-muted-foreground">{t("login.lede")}</p>
            <div className="mt-8">
              <AskDemo />
            </div>
          </div>
        </div>
      </section>

      {/* ── Form panel (first on phones). */}
      <section className="relative order-1 flex w-full flex-col justify-center border-b border-border bg-card px-6 pb-10 pt-5 sm:px-12 lg:order-2 lg:w-[28rem] lg:shrink-0 lg:overflow-y-auto lg:border-b-0 lg:border-l lg:py-8 xl:w-[31rem] xl:px-14">
        <div className="flex items-center justify-between gap-3 lg:absolute lg:inset-x-6 lg:top-5">
          <Link to="/welcome" className="rounded-xl lg:hidden" aria-label="adviSU">
            <Logo markClassName="h-9 w-9" wordClassName="text-[1.35rem]" />
          </Link>
          <Link
            to="/welcome"
            className="hidden items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground lg:inline-flex"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> {t("login.back")}
          </Link>
          <div className="flex items-center gap-1.5">
            <HelpButton />
            <LanguageToggle />
            <ThemeToggle />
          </div>
        </div>

        <div className="mx-auto mt-9 w-full max-w-sm lg:mt-0">
          <h2 className="font-display text-[1.9rem] font-extrabold leading-tight tracking-[-0.03em]">
            {t("login.welcome")}
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{t("login.subtitle")}</p>

          <form onSubmit={handleSubmit} className="mt-7 space-y-4">
            <div className="space-y-2">
              <Label htmlFor="username" className={fieldLabel}>
                {t("login.username")}
              </Label>
              <Input
                id="username"
                autoComplete="username"
                autoCapitalize="none"
                placeholder="student"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className={field}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="password" className={fieldLabel}>
                {t("login.password")}
              </Label>
              <div className="relative">
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  placeholder={t("login.passwordHint")}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className={`${field} pr-12`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? t("login.hidePassword") : t("login.showPassword")}
                  className="absolute right-2 top-1/2 grid h-9 w-9 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground transition-colors hover:text-foreground"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <Button type="submit" size="xl" className="group w-full" disabled={submitting}>
              {submitting ? t("login.submitting") : t("login.submit")}
              {!submitting && <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />}
            </Button>
          </form>

          <div className="mt-7 border-t border-border pt-5">
            <p className="eyebrow">{t("login.demoHeading")}</p>
            <dl className="mt-3 grid grid-cols-2 gap-2 font-ledger text-[0.78rem]">
              <div className="rounded-xl border border-border bg-muted/40 px-3 py-2.5">
                <dt className="flex items-center gap-1.5 text-muted-foreground">
                  <UserRound className="h-3.5 w-3.5 shrink-0" />
                  {t("login.demoAccounts")}
                </dt>
                <dd className="mt-1 text-foreground">student / student</dd>
              </div>
              <div className="rounded-xl border border-border bg-muted/40 px-3 py-2.5">
                <dt className="flex items-center gap-1.5 text-muted-foreground">
                  <KeyRound className="h-3.5 w-3.5 shrink-0" />
                  {t("login.adminAccount")}
                </dt>
                <dd className="mt-1 text-foreground">admin / admin</dd>
              </div>
            </dl>
          </div>

          {/* Honest attribution: a course project, not a university publication. */}
          <p className="mt-8 text-center font-ledger text-[0.66rem] text-muted-foreground">{t("login.footer")}</p>
        </div>
      </section>
    </div>
  );
}
