import { useId } from "react";
import { cn } from "@/lib/utils";

/**
 * adviSU brand mark and lockup (docs/brand.md).
 *
 * An open book whose left leaf is the teal→amber brand gradient and whose right leaf is the
 * brand ink; the tail under the left leaf turns the book into a chat bubble, and the cap marks
 * the outcome students come for. Drawn as vector so it is crisp from a 16px favicon to a hero,
 * and coloured from CSS tokens so one component serves both themes.
 */
export function LogoMark({ className, title = "adviSU" }: { className?: string; title?: string }) {
  const id = useId();
  return (
    <svg viewBox="0 0 64 64" role="img" aria-label={title} className={cn("h-8 w-8 shrink-0", className)}>
      <defs>
        <linearGradient id={id} x1="8" y1="18" x2="31" y2="52" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="hsl(var(--brand-teal))" />
          <stop offset="1" stopColor="hsl(var(--brand-amber))" />
        </linearGradient>
      </defs>
      <path d="M31 21c-6-4.400-15.500-5.400-23-3.500V47c7.500-1.900 17-.9 23 3.500Z" fill={`url(#${id})`} />
      <path d="M33 21c6-4.400 15.500-5.400 23-3.500V47c-7.500-1.900-17-.9-23 3.500Z" fill="hsl(var(--brand-ink))" />
      <path d="M11 48.500V59l9.300-10.300c-3.300-.6-6.500-.7-9.300-.2Z" fill="hsl(var(--brand-teal))" />
      <path d="M46 3 61 9.300 46 15.600 31 9.300Z" fill="hsl(var(--brand-amber))" />
      <path d="M38 14.600v4.600c4.100 2.800 11.900 2.800 16 0v-4.600l-8 3.400Z" fill="hsl(var(--brand-amber))" opacity=".78" />
      <path d="M59.300 10.500V19" stroke="hsl(var(--brand-amber))" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn("font-display text-xl font-extrabold leading-none tracking-[-0.035em] text-brand-ink", className)}>
      advi<span className="brand-text">SU</span>
    </span>
  );
}

interface LogoProps {
  className?: string;
  markClassName?: string;
  wordClassName?: string;
  /** Adds the "Sabancı University · Academic Advisor" descriptor under the wordmark. */
  descriptor?: boolean;
}

export default function Logo({ className, markClassName, wordClassName, descriptor = false }: LogoProps) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark className={markClassName} />
      <span className="flex flex-col">
        <Wordmark className={wordClassName} />
        {descriptor && (
          <span className="mt-1 font-ledger text-[0.58rem] uppercase leading-none tracking-[0.2em] text-muted-foreground">
            Sabancı · Academic Advisor
          </span>
        )}
      </span>
    </span>
  );
}
