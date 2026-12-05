/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    container: {
      center: true,
      padding: "1rem",
      screens: {
        "2xl": "1400px",
      },
    },
    extend: {
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
          emphasis: "hsl(var(--primary-emphasis))",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
          emphasis: "hsl(var(--destructive-emphasis))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        success: {
          DEFAULT: "hsl(var(--success))",
          foreground: "hsl(var(--success-foreground))",
        },
        warning: {
          DEFAULT: "hsl(var(--warning))",
          foreground: "hsl(var(--warning-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
        shell: "hsl(var(--shell))",
        brand: {
          ink: "hsl(var(--brand-ink))",
          teal: "hsl(var(--brand-teal))",
          amber: "hsl(var(--brand-amber))",
        },
        // Sabancı palette
        sabanci: {
          blue: "#004B93",
          navy: "#003B73",
          gold: "#D6A13A",
          light: "#D8E6F3",
          // Same navy as the logo's own backdrop chip (`.theme-logo`) — used for utility-page
          // top bars so they read as one brand mark with the logo, not a separate blue.
          header: "#082447",
        },
        // Sign-in surface. A deeper, colder ink than the app chrome so the entry screen reads
        // as its own place; `teal` is lifted straight off the logo's book mark.
        ink: {
          DEFAULT: "#05101F",
          raised: "#0A1A2E",
          line: "#1B2E48",
          slate: "#7086A3",
          paper: "#EEF3F9",
          teal: "#4FA3A8",
        },
      },
      fontFamily: {
        sans: ['"Inter"', "ui-sans-serif", "system-ui", "-apple-system", "sans-serif"],
        display: ['"Bricolage Grotesque"', "ui-sans-serif", "system-ui", "sans-serif"],
        ledger: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      backgroundImage: {
        "sky-night":
          "radial-gradient(ellipse 90% 60% at 50% -10%, rgba(0, 75, 147, 0.45) 0%, rgba(0, 75, 147, 0) 65%), radial-gradient(ellipse 60% 40% at 100% 100%, rgba(0, 59, 115, 0.30) 0%, rgba(0, 59, 115, 0) 60%), linear-gradient(180deg, #0A1A33 0%, #0F2247 55%, #122A55 100%)",
      },
      keyframes: {
        "accordion-down": {
          from: { height: "0" },
          to: { height: "var(--radix-accordion-content-height)" },
        },
        "accordion-up": {
          from: { height: "var(--radix-accordion-content-height)" },
          to: { height: "0" },
        },
      },
      animation: {
        "accordion-down": "accordion-down 0.2s ease-out",
        "accordion-up": "accordion-up 0.2s ease-out",
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};
