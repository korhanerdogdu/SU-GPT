import { useEffect, useState } from "react";
import { usePrefersReducedMotion } from "@/hooks/motion";
import { useLocale } from "@/contexts/LocaleContext";
import { cn } from "@/lib/utils";

export const CAMPUS_PHOTOS = ["/campus/campus-1.jpg", "/campus/campus-2.jpg", "/campus/campus-3.jpg"] as const;

/** Author, licence and source page of each campus photo (public/campus/ATTRIBUTION.md). */
export interface CampusCredit {
  author: string;
  license: string;
  licenseUrl: string;
  sourceUrl: string;
}

export const CAMPUS_CREDITS: Record<string, CampusCredit> = {
  "/campus/campus-1.jpg": {
    author: "Kadı",
    license: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    sourceUrl: "https://commons.wikimedia.org/wiki/File:Sabanc%C4%B1_%C3%9Cniversitesi_Giri%C5%9F.jpg",
  },
  "/campus/campus-2.jpg": {
    author: "Retropandy",
    license: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    sourceUrl: "https://commons.wikimedia.org/wiki/File:Yurtlardan_g%C3%B6l_manzaras%C4%B1.jpg",
  },
  "/campus/campus-3.jpg": {
    author: "Cerian",
    license: "CC BY-SA 3.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/3.0/",
    sourceUrl: "https://commons.wikimedia.org/wiki/File:SabanciUniversity_DormView.jpg",
  },
};

/** Pixel widths of the small (`-800`, 600 px tall) and large (1200 px tall) variants. */
const CAMPUS_WIDTHS: Record<string, readonly [number, number]> = {
  "/campus/campus-1.jpg": [800, 1600],
  "/campus/campus-2.jpg": [1152, 2305],
  "/campus/campus-3.jpg": [995, 1990],
};

const ROTATE_MS = 7000;

/** `/campus/campus-1.jpg` → its smaller and WebP siblings (same name, `-800` and `.webp`). */
function variants(src: string) {
  const widths = CAMPUS_WIDTHS[src];
  if (!widths) return null;
  const base = src.replace(/\.jpg$/, "");
  const [small, large] = widths;
  return {
    webp: `${base}-800.webp ${small}w, ${base}.webp ${large}w`,
    jpeg: `${base}-800.jpg ${small}w, ${src} ${large}w`,
  };
}

/**
 * Real campus photos (public/campus/campus-N.jpg, with -800 and WebP variants). Under the photos
 * sits a quiet navy brand panel, so a missing file is never a broken image: a photo that fails to
 * load is hidden and the panel shows instead. With more than one photo available they cross-fade
 * slowly; under reduced motion the first photo simply stays. The photo on show carries its
 * credit (author, licence, Wikimedia Commons) in the bottom corner, as the CC BY-SA licences ask.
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
  const { t } = useLocale();
  const reduced = usePrefersReducedMotion();
  const [loaded, setLoaded] = useState<string[]>([]);
  const [failed, setFailed] = useState<string[]>([]);
  const [index, setIndex] = useState(0);
  // Keep the order of `sources`, whatever order the files arrive in.
  const available = sources.filter((src) => loaded.includes(src));
  const active = available.length ? available[index % available.length] : null;
  const credit = active ? CAMPUS_CREDITS[active] : undefined;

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
        .map((src, position) => {
          const set = variants(src);
          const sizes = "(min-width: 1024px) 50vw, 100vw";
          return (
            <picture key={src}>
              {set && <source type="image/webp" srcSet={set.webp} sizes={sizes} />}
              <img
                src={src}
                srcSet={set?.jpeg}
                sizes={set ? sizes : undefined}
                alt={src === active ? alt : ""}
                aria-hidden={src === active ? undefined : true}
                loading={eager && position === 0 ? "eager" : "lazy"}
                decoding="async"
                onLoad={() => setLoaded((current) => (current.includes(src) ? current : [...current, src]))}
                onError={() => setFailed((current) => [...current, src])}
                data-shown={src === active}
                className="campus-photo absolute inset-0 h-full w-full object-cover"
              />
            </picture>
          );
        })}
      {credit && (
        <p
          key={active}
          className="absolute inset-x-0 bottom-0 flex justify-end bg-gradient-to-t from-black/60 to-transparent px-4 pb-2.5 pt-8 text-right text-[0.6875rem] leading-snug text-white/90 [text-shadow:0_1px_2px_rgb(0_0_0/0.55)]"
        >
          <span>
            {t("landing.photoCredit")}:{" "}
            <a href={credit.sourceUrl} target="_blank" rel="noreferrer" className="underline-offset-2 hover:underline focus-visible:underline">
              {credit.author}
            </a>
            {" · "}
            <a href={credit.licenseUrl} target="_blank" rel="noreferrer license" className="underline-offset-2 hover:underline focus-visible:underline">
              {credit.license}
            </a>
            {" · Wikimedia Commons"}
          </span>
        </p>
      )}
    </div>
  );
}
