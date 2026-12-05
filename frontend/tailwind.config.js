import tokens from "./src/design/tokens.json";

/**
 * Tailwind reads the same tokens as the CSS variables (src/design/tokens.json): colours resolve to
 * the generated custom properties, while the type scale, radii, shadows and motion come straight
 * from the JSON so there is no second hand-kept copy.
 */
const v = (name) => `hsl(var(--${name}) / <alpha-value>)`;

const palette = Object.fromEntries(
  Object.entries(tokens.color.palette).map(([family, scale]) => [
    family,
    Object.fromEntries(Object.keys(scale).map((step) => [step, v(`${family}-${step}`)])),
  ]),
);

const fontFamily = (family) => [`"${tokens.font.family[family]}"`, ...tokens.font.fallback[family]];

const fontSize = Object.fromEntries(
  Object.entries(tokens.type).map(([name, t]) => [
    name,
    [`${t.size / 16}rem`, { lineHeight: `${t.lineHeight / 16}rem`, letterSpacing: `${t.tracking}em`, fontWeight: String(t.weight) }],
  ]),
);

const ease = Object.fromEntries(
  Object.entries(tokens.motion.easing).map(([name, p]) => [name, `cubic-bezier(${p.join(", ")})`]),
);
const duration = Object.fromEntries(Object.entries(tokens.motion.duration).map(([name, ms]) => [name, `${ms}ms`]));

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["selector", '[data-theme="dark"]'],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    container: {
      center: true,
      padding: "1rem",
      screens: { "2xl": "1400px" },
    },
    extend: {
      colors: {
        ...palette,
        border: { DEFAULT: v("border"), strong: v("border-strong") },
        input: v("input"),
        ring: v("ring"),
        background: v("background"),
        foreground: v("foreground"),
        surface: { DEFAULT: v("surface"), raised: v("surface-raised"), sunken: v("surface-sunken") },
        primary: {
          DEFAULT: v("primary"),
          foreground: v("on-primary"),
          emphasis: v("primary-emphasis"),
          subtle: v("primary-subtle"),
        },
        accent: {
          DEFAULT: v("accent"),
          foreground: v("on-accent"),
          emphasis: v("accent-emphasis"),
          subtle: v("accent-subtle"),
        },
        secondary: {
          DEFAULT: v("secondary"),
          foreground: v("on-secondary"),
          emphasis: v("secondary-emphasis"),
          subtle: v("secondary-subtle"),
        },
        destructive: {
          DEFAULT: v("danger"),
          foreground: v("on-danger"),
          emphasis: v("danger-emphasis"),
        },
        muted: { DEFAULT: v("surface-sunken"), foreground: v("foreground-muted") },
        success: { DEFAULT: v("success"), foreground: v("on-success") },
        warning: { DEFAULT: v("warning"), foreground: v("on-warning") },
        card: { DEFAULT: v("surface"), foreground: v("foreground") },
        popover: { DEFAULT: v("surface-raised"), foreground: v("foreground") },
        shell: {
          DEFAULT: v("shell"),
          foreground: v("on-shell"),
          muted: v("on-shell-muted"),
          border: v("shell-border"),
        },
        night: v("night"),
        inverse: { DEFAULT: v("inverse-foreground"), muted: v("inverse-foreground-muted") },
        brand: { ink: v("foreground"), teal: v("secondary"), amber: v("accent"), blue: v("primary") },
      },
      fontFamily: {
        sans: fontFamily("text"),
        display: fontFamily("display"),
        ledger: fontFamily("mono"),
        mono: fontFamily("mono"),
      },
      fontSize,
      borderRadius: {
        xs: `${tokens.radius.xs}px`,
        sm: `${tokens.radius.xs}px`,
        md: `${tokens.radius.sm}px`,
        lg: `${tokens.radius.md}px`,
        xl: `${tokens.radius.control}px`,
        "2xl": `${tokens.radius.card}px`,
        "3xl": `${tokens.radius.sheet}px`,
        "4xl": `${tokens.radius.hero}px`,
        control: `${tokens.radius.control}px`,
        card: `${tokens.radius.card}px`,
        sheet: `${tokens.radius.sheet}px`,
        hero: `${tokens.radius.hero}px`,
      },
      boxShadow: {
        xs: "var(--shadow-xs)",
        sm: "var(--shadow-sm)",
        md: "var(--shadow-md)",
        lg: "var(--shadow-lg)",
        xl: "var(--shadow-lg)",
        "2xl": "var(--shadow-lg)",
        primary: "var(--shadow-primary)",
      },
      transitionTimingFunction: ease,
      transitionDuration: duration,
      maxWidth: {
        prose: `${tokens.layout.container.prose}px`,
        page: `${tokens.layout.container.page}px`,
        wide: `${tokens.layout.container.wide}px`,
      },
      width: { rail: `${tokens.layout.rail}px` },
      height: { "title-bar": `${tokens.layout.titleBar}px`, "tab-bar": `${tokens.layout.tabBar}px` },
      keyframes: {
        "rise-in": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
        "dot-pulse": {
          "0%, 80%, 100%": { opacity: "0.25", transform: "scale(0.8)" },
          "40%": { opacity: "1", transform: "scale(1)" },
        },
      },
      animation: {
        "rise-in": `rise-in ${tokens.motion.duration.slow}ms ${ease.decelerate} both`,
        "fade-in": `fade-in ${tokens.motion.duration.base}ms ${ease.standard} both`,
        shimmer: "shimmer 1.6s linear infinite",
        "dot-pulse": "dot-pulse 1.2s ease-in-out infinite",
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};
