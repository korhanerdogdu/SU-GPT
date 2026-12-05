import ChatInput from "./ChatInput";
import { LogoMark } from "@/components/brand/Logo";
import { IconArrowUpRight, IconAudit, IconCalendar, IconListCheck, IconTrend } from "@/components/icons";
import { useLocale } from "@/contexts/LocaleContext";
import { localizedContent } from "@/localization/resources";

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

function displayName(name?: string): string {
  if (!name) return "";
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export default function EmptyState({ name, onSend, disabled, onFileSelect, fileBusy }: Props) {
  const who = displayName(name);
  const { locale, t } = useLocale();
  const starters = localizedContent.starters(locale).map(([label, prompt], index) => ({
    label,
    prompt,
    icon: STARTER_ICONS[index],
  }));
  return (
    <div className="relative flex h-full flex-col items-center overflow-y-auto px-4 py-8 scrollbar-thin sm:justify-center sm:py-12">
      {/* Halo: concentric rings behind the mark, the same geometry as the landing stage. */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 flex h-[30rem] justify-center overflow-hidden sm:top-[6%]">
        <div className="relative mt-[-4rem] h-[34rem] w-[34rem] shrink-0 rounded-full [background:radial-gradient(circle,hsl(var(--primary)/0.10)_0%,transparent_62%)]">
          <span className="absolute inset-[22%] rounded-full border border-primary/10" />
          <span className="absolute inset-[32%] rounded-full border border-primary/10" />
          <span className="absolute inset-[12%] rounded-full border border-dashed border-primary/[0.07]" />
        </div>
      </div>

      <div className="relative my-auto flex w-full max-w-2xl flex-col items-center text-center">
        {/* Spot illustration on a lit plate (it is drawn on white, so the plate keeps it calm in
            dark mode too), with the mark as the badge that signs it. */}
        <div className="relative animate-rise-in">
          <span className="illustration-frame block h-32 w-32 overflow-hidden rounded-full bg-white shadow-md ring-1 ring-border sm:h-40 sm:w-40">
            <img
              src="/brand/generated/spot-chat.webp"
              width={768}
              height={768}
              alt=""
              aria-hidden="true"
              decoding="async"
              loading="lazy"
              draggable={false}
              className="h-full w-full scale-[1.45] select-none object-cover"
            />
          </span>
          <span className="mark-press absolute -bottom-2 -right-3 grid h-14 w-14 place-items-center rounded-2xl bg-card shadow-lg ring-1 ring-border">
            <LogoMark state="breathe" intro interactive className="h-9 w-9" title="" />
          </span>
        </div>

        <p className="eyebrow mt-7 animate-rise-in [animation-delay:60ms]">{t("chat.emptyEyebrow")}</p>
        <h2 className="mt-3 text-[2rem] font-extrabold leading-[1.05] tracking-[-0.035em] text-foreground animate-rise-in [animation-delay:100ms] sm:text-display-sm">
          {t("chat.greeting", { suffix: who ? `, ${who}` : "" })}
        </h2>
        <p className="mt-3 max-w-md text-body text-muted-foreground animate-rise-in [animation-delay:140ms] sm:text-body-lg">{t("chat.help")}</p>

        <div className="mt-8 w-full animate-rise-in [animation-delay:180ms]">
          <ChatInput variant="hero" onSend={onSend} disabled={disabled} autoFocus onFileSelect={onFileSelect} fileBusy={fileBusy} />
        </div>

        <div className="mt-5 w-full">
          <p className="eyebrow eyebrow-plain mb-3 text-left">{t("chat.startersLabel")}</p>
          <div className="grid w-full gap-2.5 text-left sm:grid-cols-2">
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
