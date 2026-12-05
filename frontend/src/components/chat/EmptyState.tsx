import {
  ArrowUpRight,
  CalendarRange,
  GraduationCap,
  ListChecks,
  TrendingUp,
} from "lucide-react";
import ChatInput from "./ChatInput";
import { LogoMark } from "@/components/brand/Logo";
import { useLocale } from "@/contexts/LocaleContext";
import { localizedContent } from "@/localization/resources";

interface Props {
  name?: string;
  onSend: (text: string) => void;
  disabled?: boolean;
  onFileSelect?: (file: File) => void;
  fileBusy?: boolean;
}

/** The visible wording is also a real router-recognised prompt, so clicking a starter keeps the
 * chat transcript natural while preserving the intended deterministic response type. */
const STARTER_ICONS = [GraduationCap, CalendarRange, ListChecks, TrendingUp];

function displayName(name?: string): string {
  if (!name) return "";
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export default function EmptyState({ name, onSend, disabled, onFileSelect, fileBusy }: Props) {
  const who = displayName(name);
  const { locale, t } = useLocale();
  const starters = localizedContent.starters(locale).map(([label, prompt], index) => ({
    label, prompt, icon: STARTER_ICONS[index],
  }));
  return (
    <div className="relative flex h-full flex-col items-center overflow-y-auto px-4 py-8 sm:justify-center sm:py-10">
      {/* Soft radial glow behind the composer — the "shadow/aura" register from the reference
          apps. Purely decorative, so it is aria-hidden and never intercepts clicks. */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0">
        <div className="absolute left-1/2 top-1/2 h-[42rem] w-[42rem] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[radial-gradient(circle,_rgba(214,161,58,0.16)_0%,_rgba(0,75,147,0.12)_38%,_transparent_70%)] blur-2xl" />
      </div>

      <div className="relative my-auto flex w-full max-w-2xl flex-col items-center text-center">
        <LogoMark className="h-14 w-14 sm:h-16 sm:w-16" />

        <h1 className="mt-5 text-[1.9rem] font-extrabold leading-[1.05] tracking-[-0.03em] text-foreground sm:text-[2.6rem]">
          {t("chat.greeting", { suffix: who ? `, ${who}` : "" })}
        </h1>
        <p className="mt-2.5 max-w-md text-[0.98rem] leading-relaxed text-muted-foreground">
          {t("chat.help")}
        </p>

        <div className="mt-7 w-full">
          <ChatInput
            variant="hero"
            onSend={onSend}
            disabled={disabled}
            autoFocus
            onFileSelect={onFileSelect}
            fileBusy={fileBusy}
          />
        </div>

        {/* Starters: a 2×2 grid on wide screens, a list on phones. Icon chip · label · hover arrow. */}
        <div className="mt-4 grid w-full gap-2.5 text-left sm:grid-cols-2">
          {starters.map(({ label, prompt, icon: Icon }) => (
            <button
              key={label}
              type="button"
              onClick={() => onSend(prompt)}
              disabled={disabled}
              className="group flex w-full items-center gap-3 rounded-2xl border border-border bg-card/70 px-3.5 py-3 text-left text-sm text-foreground backdrop-blur-sm transition-all hover:-translate-y-px hover:border-primary/40 hover:bg-card hover:shadow-md disabled:cursor-not-allowed disabled:opacity-50"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary-emphasis transition-colors group-hover:bg-primary/15">
                <Icon className="h-[1.05rem] w-[1.05rem]" />
              </span>
              <span className="flex-1 font-medium leading-snug">{label}</span>
              <ArrowUpRight className="h-4 w-4 shrink-0 -translate-x-1 text-muted-foreground opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100" />
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
