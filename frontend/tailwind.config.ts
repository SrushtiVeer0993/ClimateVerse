import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Professional dark-slate corporate palette. "emerald" and "accent" are
        // kept as aliases of the same blues so existing component classes
        // (written against the emerald token) and new ones (accent token)
        // render identically without a mass rename across the codebase.
        base: {
          950: "#070b12",
          900: "#0b101a",
          850: "#0f1524",
          800: "#141c2e",
          700: "#1c2740",
        },
        emerald: {
          300: "#7db4f8",
          400: "#4c8ef7",
          500: "#2f6fee",
          600: "#2557c7",
        },
        accent: {
          300: "#7db4f8",
          400: "#4c8ef7",
          500: "#2f6fee",
          600: "#2557c7",
        },
        signal: {
          amber: "#e8a33d",
          coral: "#ee6c62",
          sky: "#4cc3f0",
        },
        ink: {
          100: "#eef2f8",
          300: "#a6b3c9",
          500: "#6b7994",
        },
      },
      fontFamily: {
        display: ["var(--font-display)", "serif"],
        body: ["var(--font-body)", "sans-serif"],
        mono: ["var(--font-mono)", "monospace"],
      },
      backgroundImage: {
        "grid-glow": "radial-gradient(circle at 20% -10%, rgba(47,111,238,0.14), transparent 45%), radial-gradient(circle at 90% 10%, rgba(76,195,240,0.09), transparent 40%)",
      },
      keyframes: {
        rise: { "0%": { opacity: "0", transform: "translateY(16px)" }, "100%": { opacity: "1", transform: "translateY(0)" } },
        pulseSlow: { "0%,100%": { opacity: "0.6" }, "50%": { opacity: "1" } },
      },
      animation: {
        rise: "rise 0.6s ease-out both",
        pulseSlow: "pulseSlow 3s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
export default config;
