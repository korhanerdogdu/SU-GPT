import { cn } from "@/lib/utils";

/**
 * Brand illustration from `public/brand/generated/` (docs/design_system.md § Imagery).
 *
 * The artwork is drawn on white, so it always sits in a white "print" frame — in dark mode the
 * frame reads as a lit card rather than a glaring rectangle, and the image is dimmed slightly.
 * Explicit width/height reserve the space (no layout shift); it is lazy-loaded and never animated.
 */
export default function Illustration({
  name,
  width,
  height,
  alt = "",
  className,
  eager = false,
}: {
  name: string;
  width: number;
  height: number;
  /** Empty when decorative; a short description (from resources.ts) when it carries meaning. */
  alt?: string;
  className?: string;
  eager?: boolean;
}) {
  return (
    <figure className={cn("illustration-frame overflow-hidden rounded-4xl bg-white p-4 shadow-lg ring-1 ring-border sm:p-6", className)}>
      <img
        src={`/brand/generated/${name}.webp`}
        width={width}
        height={height}
        alt={alt}
        aria-hidden={alt ? undefined : true}
        loading={eager ? "eager" : "lazy"}
        decoding="async"
        className="h-auto w-full select-none"
        draggable={false}
      />
    </figure>
  );
}
