import { useEffect, useState } from "react";
import { usePrefersReducedMotion } from "@/hooks/motion";
import { cn } from "@/lib/utils";

export const CAMPUS_PHOTOS = ["/campus/campus-1.jpg", "/campus/campus-2.jpg", "/campus/campus-3.jpg"] as const;

const ROTATE_MS = 7000;

/**
 * A slot for real campus photos (public/campus/campus-N.jpg). Under the photos sits a quiet
 * navy brand panel, so a missing file is never a broken image: a photo that fails to load is
 * hidden and the panel shows instead. With more than one photo available they cross-fade slowly;
 * under reduced motion the first photo simply stays.
 */
export default function CampusPhoto({
  alt,
  sources = CAMPUS_PHOTOS,
  eager = false,
  className,
}: {
  alt: string;
  sources?: readonly string[];
  eager?: boolean;
  className?: string;
}) {
  const reduced = usePrefersReducedMotion();
  const [loaded, setLoaded] = useState<string[]>([]);
  const [failed, setFailed] = useState<string[]>([]);
  const [index, setIndex] = useState(0);
  // Keep the order of `sources`, whatever order the files arrive in.
  const available = sources.filter((src) => loaded.includes(src));
  const active = available.length ? available[index % available.length] : null;

  useEffect(() => {
    if (reduced || available.length < 2) return;
    const timer = window.setInterval(() => setIndex((value) => value + 1), ROTATE_MS);
    return () => window.clearInterval(timer);
  }, [reduced, available.length]);

  return (
    <div
      className={cn("relative isolate overflow-hidden rounded-3xl bg-night shadow-lg", className)}
      data-photo={active ? "shown" : "fallback"}
    >
      {/* Brand panel: night with one soft blue bloom and a warm edge, no pattern, no glyphs. */}
      <div
        aria-hidden="true"
        className="absolute inset-0 -z-10 [background:radial-gradient(ellipse_80%_60%_at_80%_10%,hsl(var(--blue-500)/0.45)_0%,transparent_70%),radial-gradient(ellipse_70%_50%_at_10%_100%,hsl(var(--accent)/0.16)_0%,transparent_65%)]"
      />
      {sources
        .filter((src) => !failed.includes(src))
        .map((src, position) => (
          <img
            key={src}
            src={src}
            alt={src === active ? alt : ""}
            aria-hidden={src === active ? undefined : true}
            loading={eager && position === 0 ? "eager" : "lazy"}
            decoding="async"
            onLoad={() => setLoaded((current) => (current.includes(src) ? current : [...current, src]))}
            onError={() => setFailed((current) => [...current, src])}
            data-shown={src === active}
            className="campus-photo absolute inset-0 h-full w-full object-cover"
          />
        ))}
    </div>
  );
}
