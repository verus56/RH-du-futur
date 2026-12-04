import type { Config } from "tailwindcss";

/**
 * Design tokens « Quai de réception » (voir frontend/DESIGN.md).
 * Les valeurs vivent dans app/globals.css (variables CSS) : une seule source de vérité,
 * réutilisable par les pages candidat (partie B).
 */
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "var(--paper)",
        surface: "var(--surface)",
        sunken: "var(--sunken)",
        line: { DEFAULT: "var(--line)", strong: "var(--line-strong)" },
        ink: {
          DEFAULT: "var(--ink)",
          soft: "var(--ink-soft)",
          mute: "var(--ink-mute)",
          inverse: "var(--ink-inverse)",
        },
        signal: { DEFAULT: "var(--signal)", deep: "var(--signal-deep)" },
        ok: { DEFAULT: "var(--ok)", bg: "var(--ok-bg)", line: "var(--ok-line)" },
        warn: { DEFAULT: "var(--warn)", bg: "var(--warn-bg)", line: "var(--warn-line)" },
        danger: { DEFAULT: "var(--danger)", bg: "var(--danger-bg)", line: "var(--danger-line)" },
        info: { DEFAULT: "var(--info)", bg: "var(--info-bg)", line: "var(--info-line)" },
        neutral: { DEFAULT: "var(--neutral)", bg: "var(--neutral-bg)", line: "var(--neutral-line)" },
      },
      fontFamily: {
        display: ["var(--font-display)", "Arial Narrow", "Impact", "sans-serif"],
        sans: ["var(--font-body)", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Consolas", "monospace"],
      },
      fontSize: {
        // Échelle typographique (taille / interligne / approche)
        micro: ["0.75rem", { lineHeight: "1rem", letterSpacing: "0.06em" }],
        small: ["0.875rem", { lineHeight: "1.25rem" }],
        body: ["1rem", { lineHeight: "1.5rem" }],
        lead: ["1.125rem", { lineHeight: "1.75rem" }],
        h3: ["1.25rem", { lineHeight: "1.5rem", letterSpacing: "0.01em" }],
        h2: ["1.625rem", { lineHeight: "1.875rem", letterSpacing: "0.01em" }],
        h1: ["2.25rem", { lineHeight: "2.5rem", letterSpacing: "0.005em" }],
        numeral: ["3rem", { lineHeight: "1", letterSpacing: "0" }],
      },
      borderRadius: {
        sm: "3px", // étiquettes, pastilles : découpe nette
        DEFAULT: "6px", // contrôles
        lg: "10px", // cartes
      },
      boxShadow: {
        label: "0 1px 0 rgba(30,26,21,0.06), 0 3px 8px -4px rgba(30,26,21,0.18)",
        lift: "0 2px 0 rgba(30,26,21,0.08), 0 10px 20px -10px rgba(30,26,21,0.28)",
      },
      maxWidth: { page: "76rem", prose: "68ch" },
      minHeight: { touch: "2.75rem" },
      minWidth: { touch: "2.75rem" },
      keyframes: {
        sheen: { "0%": { backgroundPosition: "200% 0" }, "100%": { backgroundPosition: "-200% 0" } },
        rise: { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        // Carte qui change de couloir : arrive en glissant, avec un liseré signal qui s'efface
        settle: {
          "0%": { opacity: "0", transform: "translateY(-10px)", boxShadow: "0 0 0 3px var(--signal)" },
          "100%": { opacity: "1", transform: "none", boxShadow: "0 0 0 0 transparent" },
        },
        wave: { "0%, 100%": { transform: "scaleY(0.3)" }, "50%": { transform: "scaleY(1)" } },
        pulseRing: { "0%": { transform: "scale(1)", opacity: "0.45" }, "100%": { transform: "scale(1.35)", opacity: "0" } },
      },
      animation: {
        wave: "wave 900ms ease-in-out infinite",
        pulseRing: "pulseRing 1.6s ease-out infinite",
        sheen: "sheen 1.6s linear infinite",
        rise: "rise 180ms ease-out both",
        settle: "settle 320ms ease-out backwards",
      },
    },
  },
  plugins: [],
};
export default config;
