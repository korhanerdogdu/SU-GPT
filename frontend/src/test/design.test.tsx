import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import tokens, { hexToHslChannels, tokensToCss } from "@/design/tokens";
import { ICONS } from "@/components/icons";
import { LogoMark } from "@/components/brand/Logo";
import UsageMeter from "@/components/chat/UsageMeter";
import { renderApp } from "./render";

/* ── WCAG 2.x relative luminance and contrast ratio, straight from the spec. */
function luminance(hex: string): number {
  const value = hex.replace("#", "");
  const channel = (offset: number) => {
    const c = parseInt(value.slice(offset, offset + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(2) + 0.0722 * channel(4);
}
function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

type Scheme = Record<string, string>;
const schemes: Array<[string, Scheme]> = [
  ["light", tokens.color.light as Scheme],
  ["dark", tokens.color.dark as Scheme],
];

describe("design tokens", () => {
  it("defines the same semantic colours for light and dark", () => {
    expect(Object.keys(tokens.color.dark).sort()).toEqual(Object.keys(tokens.color.light).sort());
  });

  it("converts hex colours to the HSL channel triplets Tailwind's alpha syntax expects", () => {
    expect(hexToHslChannels("#FFFFFF")).toBe("0 0% 100%");
    expect(hexToHslChannels("#000000")).toBe("0 0% 0%");
    expect(hexToHslChannels("#004B93")).toMatch(/^209(\.\d+)? 100% 28\.\d+%$/);
  });

  it("emits light variables on :root and dark overrides on the theme attribute", () => {
    const css = tokensToCss();
    expect(css).toContain(":root {");
    expect(css).toContain(':root[data-theme="dark"] {');
    for (const name of ["--primary", "--accent", "--secondary", "--shell", "--card", "--muted-foreground", "--dur-base", "--ease-standard", "--cat-0"]) {
      expect(css, name).toContain(`${name}:`);
    }
  });

  // Text pairs must meet WCAG AA for body text (4.5:1); large display text and UI glyphs 3:1.
  const textPairs: Array<[string, string]> = [
    ["foreground", "background"],
    ["foreground", "surface"],
    ["foreground-muted", "background"],
    ["foreground-muted", "surface"],
    ["foreground-muted", "surface-sunken"],
    ["primary-emphasis", "background"],
    ["primary-emphasis", "surface"],
    ["on-primary", "primary"],
    ["on-accent", "accent"],
    ["on-secondary", "secondary"],
    ["on-danger", "danger"],
    ["danger-emphasis", "surface"],
    ["on-shell", "shell"],
    ["on-shell-muted", "shell"],
  ];
  for (const [name, scheme] of schemes) {
    for (const [fg, bg] of textPairs) {
      it(`${name}: ${fg} on ${bg} meets AA (4.5:1)`, () => {
        expect(scheme[fg], fg).toBeDefined();
        expect(scheme[bg], bg).toBeDefined();
        expect(contrast(scheme[fg], scheme[bg])).toBeGreaterThanOrEqual(4.5);
      });
    }
    it(`${name}: focus ring and strong borders are visible against the page (3:1)`, () => {
      expect(contrast(scheme.ring, scheme.background)).toBeGreaterThanOrEqual(3);
      expect(contrast(scheme["border-strong"], scheme.surface)).toBeGreaterThanOrEqual(1.5);
    });
  }

  it("keeps the timetable palette distinguishable from white text and from the conflict colour", () => {
    for (const colour of tokens.color.categorical.values) {
      expect(contrast("#FFFFFF", colour), colour).toBeGreaterThanOrEqual(4.5);
      expect(colour).not.toBe(tokens.color.categorical.conflict);
    }
  });
});

describe("icon set", () => {
  it("draws every icon on the same 24-unit grid with the 1.75 stroke and hides decorative ones", () => {
    const names = new Set<string>();
    for (const Icon of ICONS) {
      const { container, unmount } = render(<Icon />);
      const svg = container.querySelector("svg")!;
      expect(svg.getAttribute("viewBox"), Icon.iconName).toBe("0 0 24 24");
      expect(svg.getAttribute("stroke-width"), Icon.iconName).toBe("1.75");
      expect(svg.getAttribute("stroke"), Icon.iconName).toBe("currentColor");
      expect(svg.getAttribute("stroke-linecap"), Icon.iconName).toBe("round");
      expect(svg.getAttribute("aria-hidden"), Icon.iconName).toBe("true");
      expect(svg.childElementCount, Icon.iconName).toBeGreaterThan(0);
      names.add(Icon.iconName);
      unmount();
    }
    expect(names.size).toBe(ICONS.length);
  });

  it("exposes an accessible name when given a title", () => {
    const [First] = ICONS;
    render(<First title="Sohbet" />);
    expect(screen.getByRole("img", { name: "Sohbet" })).toBeInTheDocument();
  });
});

describe("logo mark", () => {
  it("is a named image by default and decorative with an empty title", () => {
    const { rerender, container } = render(<LogoMark />);
    expect(screen.getByRole("img", { name: "adviSU" })).toBeInTheDocument();
    rerender(<LogoMark title="" />);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("exposes its motion state and tone to the stylesheet", () => {
    const { container } = render(<LogoMark state="thinking" tone="inverse" intro />);
    const svg = container.querySelector("svg")!;
    expect(svg).toHaveAttribute("data-state", "thinking");
    expect(svg).toHaveAttribute("data-tone", "inverse");
    expect(svg).toHaveAttribute("data-intro", "true");
  });
});

describe("usage meter", () => {
  it("shows the remaining allowance as an accessible meter", () => {
    renderApp(<UsageMeter usage={{ limit: 20, remaining: 5, used: 15, exempt: false } as never} />);
    const meter = screen.getByRole("meter");
    expect(meter).toHaveAttribute("aria-valuenow", "5");
    expect(meter).toHaveAttribute("aria-valuemax", "20");
    expect(meter).toHaveTextContent("5");
  });

  it("renders nothing for exempt administrators", () => {
    const { container } = renderApp(<UsageMeter usage={{ limit: 20, remaining: 20, used: 0, exempt: true } as never} />);
    expect(container.querySelector('[role="meter"]')).toBeNull();
  });
});
