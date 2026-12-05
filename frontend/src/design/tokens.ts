import tokens from "./tokens.json";

/**
 * Turns `tokens.json` (the platform-neutral source of truth) into CSS custom properties.
 *
 * The Vite plugin in `vite.config.ts` serves the result as `virtual:advisu-tokens.css`, so the
 * web app never keeps a second hand-copied list of colours. Colours are emitted as bare HSL
 * channels (`213 100% 29%`) because Tailwind composes them as `hsl(var(--x) / <alpha>)`.
 */

export type Theme = "light" | "dark";
export type SemanticColor = keyof typeof tokens.color.light;

/** Web-only aliases kept so shadcn-style class names (`bg-card`, `text-muted-foreground`) work. */
const ALIASES: Record<string, SemanticColor> = {
  card: "surface",
  "card-foreground": "foreground",
  popover: "surface-raised",
  "popover-foreground": "foreground",
  muted: "surface-sunken",
  "muted-foreground": "foreground-muted",
  "primary-foreground": "on-primary",
  "accent-foreground": "on-accent",
  "secondary-foreground": "on-secondary",
  "success-foreground": "on-success",
  "warning-foreground": "on-warning",
  destructive: "danger",
  "destructive-foreground": "on-danger",
  "destructive-emphasis": "danger-emphasis",
  "brand-ink": "foreground",
  "brand-teal": "secondary",
  "brand-amber": "accent",
  "brand-blue": "primary",
  "shell-foreground": "on-shell",
};

export function hexToHslChannels(hex: string): string {
  const value = hex.replace("#", "").slice(0, 6);
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(value.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  let h = 0;
  let s = 0;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60;
  }
  const round = (n: number) => Math.round(n * 10) / 10;
  return `${round(h)} ${round(s * 100)}% ${round(l * 100)}%`;
}

/** #RRGGBBAA → rgba() for shadows. */
function hexToRgba(hex: string): string {
  const value = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(value.slice(i, i + 2), 16));
  const a = value.length === 8 ? parseInt(value.slice(6, 8), 16) / 255 : 1;
  return `rgba(${r}, ${g}, ${b}, ${Math.round(a * 1000) / 1000})`;
}

type ShadowLayer = { x: number; y: number; blur: number; spread: number; color: string };

function shadow(layers: ShadowLayer[]): string {
  return layers.map((l) => `${l.x}px ${l.y}px ${l.blur}px ${l.spread}px ${hexToRgba(l.color)}`).join(", ");
}

function colorBlock(theme: Theme): string[] {
  const set = tokens.color[theme] as Record<string, string>;
  const lines = Object.entries(set).map(([name, hex]) => `--${name}: ${hexToHslChannels(hex)};`);
  for (const [alias, source] of Object.entries(ALIASES)) lines.push(`--${alias}: var(--${source});`);
  for (const [name, layers] of Object.entries(tokens.shadow[theme])) {
    lines.push(`--shadow-${name}: ${shadow(layers as ShadowLayer[])};`);
  }
  return lines;
}

function staticBlock(): string[] {
  const lines: string[] = [];
  for (const [family, scale] of Object.entries(tokens.color.palette)) {
    for (const [step, hex] of Object.entries(scale)) lines.push(`--${family}-${step}: ${hexToHslChannels(hex)};`);
  }
  for (const [name, hex] of Object.entries(tokens.color.inverse)) {
    if (name.startsWith("$")) continue;
    lines.push(`--inverse-${name}: ${hexToHslChannels(hex as string)};`);
  }
  tokens.color.categorical.values.forEach((hex, index) => lines.push(`--cat-${index}: ${hexToHslChannels(hex)};`));
  lines.push(`--cat-conflict: ${hexToHslChannels(tokens.color.categorical.conflict)};`);
  for (const [name, ms] of Object.entries(tokens.motion.duration)) lines.push(`--dur-${name}: ${ms}ms;`);
  for (const [name, p] of Object.entries(tokens.motion.easing)) lines.push(`--ease-${name}: cubic-bezier(${p.join(", ")});`);
  for (const [name, px] of Object.entries(tokens.radius)) lines.push(`--radius-${name}: ${px}px;`);
  lines.push(`--rail: ${tokens.layout.rail}px;`, `--title-bar: ${tokens.layout.titleBar}px;`, `--tab-bar: ${tokens.layout.tabBar}px;`);
  return lines;
}

export function tokensToCss(): string {
  const indent = (lines: string[]) => lines.map((line) => `  ${line}`).join("\n");
  return [
    "/* Generated from src/design/tokens.json — edit the JSON, not this output. */",
    `:root {\n${indent([...staticBlock(), ...colorBlock("light")])}\n}`,
    `:root[data-theme="dark"] {\n${indent(colorBlock("dark"))}\n}`,
    "",
  ].join("\n");
}

/** Categorical course colours as CSS colour strings, in a stable order. */
export const CATEGORICAL = tokens.color.categorical.values.map((_, index) => `hsl(var(--cat-${index}))`);

export default tokens;
