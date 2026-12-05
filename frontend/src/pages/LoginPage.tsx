import { useId, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LAST_IDENTIFIER_KEY, useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import ThemeToggle from "@/components/ThemeToggle";
import LanguageToggle from "@/components/LanguageToggle";
import HelpButton from "@/components/HelpButton";
import Logo, { LogoMark } from "@/components/brand/Logo";
import Illustration from "@/components/brand/Illustration";
import {
  IconArrowLeft,
  IconArrowRight,
  IconCheck,
  IconEye,
  IconEyeOff,
  IconKey,
  IconMail,
  IconSpinner,
} from "@/components/icons";
import { AccountError } from "@/lib/api";
import { cn } from "@/lib/utils";

/** An e-mail, or a bare username (the server appends the university domain). */
const IDENTIFIER_RE = /^[^\s@]+(?:@[^\s@]+\.[^\s@]{2,})?$/;

type Field = "identifier" | "password";

/** Which field a server refusal belongs to, so the message sits next to what must change. */
function fieldForCode(code: string): Field {
  return code === "auth.invalid_email" || code === "auth.domain_not_allowed" ? "identifier" : "password";
}

function readLastIdentifier(): string {
  try {
    return localStorage.getItem(LAST_IDENTIFIER_KEY) ?? "";
  } catch {
    return "";
  }
}

/**
 * The one sign-in step: e-mail, password, "Continue". The server signs a returning student in
 * or creates the account on a first visit, so there is no separate sign-up page and nothing else
 * is asked here; program, entry term and transcript are collected afterwards in the chat.
 *
 * Left: the promise and the illustrated path. Right: the form. On phones the form comes first.
 */
export default function LoginPage() {
  const navigate = useNavigate();
  const { continueWithEmail } = useAuth();
  const { locale, t } = useLocale();
  const [lastIdentifier] = useState(readLastIdentifier);
  const [identifier, setIdentifier] = useState(lastIdentifier);
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const ids = { identifier: useId(), password: useId(), hint: useId() };

  // A returning address on this device gets the saved password; anything else is probably a
  // first visit, where a password manager should offer to generate one.
  const returning = Boolean(lastIdentifier) && identifier.trim().toLowerCase() === lastIdentifier;

  function validateIdentifier(value: string): string | undefined {
    const clean = value.trim();
    if (!clean) return t("login.emailMissing");
    if (!IDENTIFIER_RE.test(clean)) return t("login.emailInvalid");
    return undefined;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const next: Partial<Record<Field, string>> = {
      identifier: validateIdentifier(identifier),
      password: password ? undefined : t("login.passwordMissing"),
    };
    setErrors(next);
    if (next.identifier || next.password) {
      document.getElementById(next.identifier ? ids.identifier : ids.password)?.focus();
      return;
    }
    setSubmitting(true);
    try {
      const { created } = await continueWithEmail(identifier.trim(), password, locale);
      if (created) toast.success(t("login.created"));
      navigate("/", { replace: true });
    } catch (err) {
      if (err instanceof AccountError) {
        const field = fieldForCode(err.code);
        setErrors({ [field]: err.message });
        document.getElementById(field === "identifier" ? ids.identifier : ids.password)?.focus();
      } else {
        setErrors({ password: t("login.genericError") });
      }
    } finally {
      setSubmitting(false);
    }
  }

  function fillDemo(name: string) {
    setIdentifier(name);
    setPassword(name);
    setErrors({});
  }

  const fieldLabel = "text-label text-foreground";
  const errorText = "flex items-start gap-1.5 text-body-sm font-medium text-destructive-emphasis";

  return (
    <div className="flex min-h-dvh w-full flex-col bg-background text-foreground lg:h-dvh lg:flex-row lg:overflow-hidden">
      {/* ── Story panel (second on phones). */}
      <section className="relative order-2 flex min-h-0 flex-1 flex-col overflow-hidden px-6 py-12 sm:px-12 lg:order-1 lg:px-14 lg:py-10 xl:px-20">
        <div aria-hidden="true" className="brand-wash pointer-events-none absolute inset-0" />
        <div aria-hidden="true" className="dot-grid pointer-events-none absolute inset-0 opacity-50 [mask-image:radial-gradient(ellipse_70%_60%_at_30%_40%,#000,transparent)]" />

        <Link to="/welcome" className="mark-press relative hidden w-fit rounded-xl lg:block" aria-label="adviSU">
          <Logo descriptor markClassName="h-11 w-11" wordClassName="text-[1.75rem]" interactive />
        </Link>

        <div className="relative flex w-full flex-1 flex-col justify-center gap-8 lg:gap-10">
          <div className="max-w-xl animate-rise-in">
            <p className="kicker">{t("login.eyebrow")}</p>
            <h1 className="mt-3 text-[2.25rem] font-extrabold leading-[1.02] tracking-[-0.04em] sm:text-display-md xl:text-display-lg">
              {t("login.headlineTop")}
              <br />
              <span className="text-primary-emphasis">{t("login.headlineBottom")}</span>
            </h1>
            <p className="mt-5 max-w-lg text-body-lg text-muted-foreground">{t("login.lede")}</p>
          </div>
          <Illustration
            name="hero-path-crop"
            width={1130}
            height={900}
            eager
            className="max-w-[34rem] animate-rise-in p-3 [animation-delay:120ms] sm:p-4 lg:max-h-[46vh] lg:w-auto [&_img]:lg:max-h-[calc(46vh-2rem)] [&_img]:lg:w-auto"
          />
        </div>
      </section>

      {/* ── Form panel (first on phones). */}
      <section className="relative order-1 flex w-full flex-col border-b border-border bg-card px-6 pb-10 pt-5 sm:px-12 lg:order-2 lg:w-[30rem] lg:shrink-0 lg:overflow-y-auto lg:border-b-0 lg:border-l lg:py-8 xl:w-[33rem] xl:px-16">
        <div className="flex items-center justify-between gap-3">
          <Link to="/welcome" className="mark-press rounded-xl lg:hidden" aria-label="adviSU">
            <Logo markClassName="h-9 w-9" wordClassName="text-[1.35rem]" interactive />
          </Link>
          <Link
            to="/welcome"
            className="hidden items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground lg:inline-flex"
          >
            <IconArrowLeft className="h-4 w-4" /> {t("login.back")}
          </Link>
          <span className="util-capsule">
            <HelpButton />
            <LanguageToggle />
            <ThemeToggle />
          </span>
        </div>

        <div className="mx-auto my-auto w-full max-w-sm pt-10 lg:pt-0">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-primary-subtle ring-1 ring-primary/15">
            <LogoMark className="h-9 w-9" state={submitting ? "thinking" : "idle"} title="" />
          </span>
          <h2 className="mt-6 text-headline md:text-display-sm">{t("login.welcome")}</h2>
          <p className="mt-2 text-body text-muted-foreground">{t("login.continueSubtitle")}</p>

          <form onSubmit={handleSubmit} noValidate className="mt-8 space-y-5" aria-busy={submitting}>
            <div className="space-y-2">
              <Label htmlFor={ids.identifier} className={fieldLabel}>
                {t("login.email")}
              </Label>
              <div className="relative">
                <IconMail className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-foreground" />
                <Input
                  id={ids.identifier}
                  name="username"
                  type="email"
                  inputMode="email"
                  // "webauthn" lets a later passkey step use conditional UI on this same field.
                  autoComplete="username webauthn"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  placeholder={t("login.emailPlaceholder")}
                  value={identifier}
                  onChange={(e) => {
                    setIdentifier(e.target.value);
                    if (errors.identifier) setErrors((current) => ({ ...current, identifier: undefined }));
                  }}
                  onBlur={() => {
                    if (identifier.trim()) setErrors((current) => ({ ...current, identifier: validateIdentifier(identifier) }));
                  }}
                  aria-invalid={Boolean(errors.identifier)}
                  aria-describedby={errors.identifier ? `${ids.identifier}-error` : undefined}
                  className={cn("h-12 pl-11 text-[0.95rem]", errors.identifier && "border-destructive focus-visible:ring-destructive")}
                />
              </div>
              {errors.identifier && (
                <p id={`${ids.identifier}-error`} role="alert" className={errorText}>
                  {errors.identifier}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <Label htmlFor={ids.password} className={fieldLabel}>
                {t("login.password")}
              </Label>
              <div className="relative">
                <IconKey className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-foreground" />
                <Input
                  id={ids.password}
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={returning ? "current-password" : "new-password"}
                  placeholder={t("login.passwordHint")}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (errors.password) setErrors((current) => ({ ...current, password: undefined }));
                  }}
                  aria-invalid={Boolean(errors.password)}
                  aria-describedby={errors.password ? `${ids.password}-error` : returning ? undefined : ids.hint}
                  className={cn("h-12 pl-11 pr-12 text-[0.95rem]", errors.password && "border-destructive focus-visible:ring-destructive")}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? t("login.hidePassword") : t("login.showPassword")}
                  aria-pressed={showPassword}
                  aria-controls={ids.password}
                  className="absolute right-1.5 top-1/2 grid h-9 w-9 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                >
                  {showPassword ? <IconEyeOff className="h-[18px] w-[18px]" /> : <IconEye className="h-[18px] w-[18px]" />}
                </button>
              </div>
              {errors.password ? (
                <p id={`${ids.password}-error`} role="alert" className={errorText}>
                  {errors.password}
                </p>
              ) : (
                !returning && (
                  <p id={ids.hint} className="text-caption text-muted-foreground">
                    {t("login.passwordNewHint")}
                  </p>
                )
              )}
            </div>

            <Button type="submit" size="xl" className="group w-full shadow-primary" disabled={submitting}>
              {submitting ? (
                <>
                  <IconSpinner className="animate-spin" /> {t("login.continuing")}
                </>
              ) : (
                <>
                  {t("login.continue")}
                  <IconArrowRight className="transition-transform duration-base ease-spring group-hover:translate-x-1" />
                </>
              )}
            </Button>

            <p className="text-center text-caption text-muted-foreground">
              {t("login.consentBefore")}
              <Link to="/course-review-policy" className="font-medium text-primary-emphasis underline-offset-4 hover:underline">
                {t("login.consentLink")}
              </Link>
              {t("login.consentAfter")}
            </p>
          </form>

          {import.meta.env.DEV && (
            <div className="mt-8">
              <div className="flex items-center gap-3">
                <span className="h-px flex-1 bg-border" />
                <p className="text-caption font-medium text-muted-foreground">{t("login.demoHeading")}</p>
                <span className="h-px flex-1 bg-border" />
              </div>
              <div className="mt-4 grid grid-cols-2 gap-2.5">
                {(
                  [
                    ["student", "login.demoAccounts"],
                    ["admin", "login.adminAccount"],
                  ] as const
                ).map(([name, label]) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => fillDemo(name)}
                    className="group rounded-xl border border-border bg-background px-3 py-2.5 text-left transition-[border-color,background-color,transform] duration-fast hover:border-primary/50 hover:bg-primary-subtle active:scale-[0.98]"
                  >
                    <span className="flex items-center justify-between text-caption text-muted-foreground">
                      {t(label)}
                      <IconCheck
                        className={`h-3.5 w-3.5 text-primary-emphasis transition-opacity ${identifier === name && password === name ? "opacity-100" : "opacity-0"}`}
                        strokeWidth={2.25}
                      />
                    </span>
                    <span className="mt-1 block font-ledger text-[0.8rem] text-foreground">
                      {name} / {name}
                    </span>
                  </button>
                ))}
              </div>
              <p className="mt-2.5 text-caption text-muted-foreground">{t("login.demoHint")}</p>
            </div>
          )}

          {/* Honest attribution: a course project, not a university publication. */}
          <p className="mt-10 text-center font-ledger text-[0.66rem] text-muted-foreground">{t("login.footer")}</p>
        </div>
      </section>
    </div>
  );
}
