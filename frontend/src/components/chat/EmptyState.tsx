import ChatInput from "./ChatInput";
import { LogoMark } from "@/components/brand/Logo";
import { IconArrowUpRight, IconAudit, IconCalendar, IconListCheck, IconTrend } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { greetingName, localizedContent } from "@/localization/resources";

interface Props {
  name?: string;
  onSend: (text: string) => void;
  disabled?: boolean;
  onFileSelect?: (file: File) => void;
  fileBusy?: boolean;
}

/** The visible wording is also a real router-recognised prompt, so a starter keeps the transcript
 *  natural while reaching the intended deterministic response type. */
const STARTER_ICONS = [IconAudit, IconCalendar, IconListCheck, IconTrend];

export default function EmptyState({ name, onSend, disabled, onFileSelect, fileBusy }: Props) {
  const { locale, t } = useLocale();
  const who = greetingName(locale, name);
  const starters = localizedContent.starters(locale).map(([label, prompt], index) => ({
    label,
    prompt,
    icon: STARTER_ICONS[index],
  }));
  return (
    <div className="relative flex h-full flex-col items-center overflow-y-auto px-4 py-8 scrollbar-thin sm:justify-center sm:py-12">
      <div className="relative my-auto flex w-full max-w-2xl flex-col items-center text-center">
        {/* Just the mark: one calm tile, no illustration or halo behind it. */}
        <span className="mark-press grid h-16 w-16 animate-rise-in place-items-center rounded-2xl bg-card shadow-md ring-1 ring-border">
          <LogoMark state="breathe" intro interactive className="h-10 w-10" title="" />
        </span>

        <h2 className="mt-6 text-[2rem] font-extrabold leading-[1.05] tracking-[-0.035em] text-foreground animate-rise-in [animation-delay:100ms] sm:text-display-sm">
          {t("chat.greeting", { suffix: who ? `, ${who}` : "" })}
        </h2>
        <p className="mt-3 max-w-md text-body text-muted-foreground animate-rise-in [animation-delay:140ms] sm:text-body-lg">{t("chat.help")}</p>

        <div className="mt-8 w-full animate-rise-in [animation-delay:180ms]">
          <ChatInput variant="hero" onSend={onSend} disabled={disabled} autoFocus onFileSelect={onFileSelect} fileBusy={fileBusy} />
        </div>

        <div className="mt-5 w-full">
          <p id="chat-starters-label" className="mb-3 text-left text-body-sm font-medium text-muted-foreground">{t("chat.startersLabel")}</p>
          <div role="group" aria-labelledby="chat-starters-label" className="grid w-full gap-2.5 text-left sm:grid-cols-2">
            {starters.map(({ label, prompt, icon: Icon }, index) => (
              <button
                key={label}
                type="button"
                onClick={() => onSend(prompt)}
                disabled={disabled}
                style={{ animationDelay: `${220 + index * 50}ms` }}
                className="group flex w-full animate-rise-in items-center gap-3 rounded-2xl border border-border bg-card px-3.5 py-3 text-left text-sm text-foreground shadow-xs transition-[transform,box-shadow,border-color] duration-base ease-standard hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md active:translate-y-0 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <span className="icon-chip h-9 w-9 transition-colors duration-base group-hover:bg-primary group-hover:text-primary-foreground">
                  <Icon className="h-[18px] w-[18px]" />
                </span>
                <span className="flex-1 font-medium leading-snug">{label}</span>
                <IconArrowUpRight className="h-4 w-4 -translate-x-1 text-muted-foreground opacity-0 transition-[opacity,transform] duration-base group-hover:translate-x-0 group-hover:opacity-100" />
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
