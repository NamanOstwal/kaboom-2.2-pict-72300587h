import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        kaboom: {
          bg: "#fdfdfd",
          surface: "#ffffff",
          subtle: "#f8f8f8",
          muted: "#f1f1f1",
          ink: "#16121a",
          magenta: "#ad30a5",
          magentaSoft: "#b749b0",
          purple: "#83247d",
          deep: "#6f1f6a",
          green: "#0e9e54",
          blue: "#2a6fdb",
          red: "#b3261e",
        },
      },
      fontFamily: {
        display: ['"degular-display"', '"Inter"', "system-ui", "sans-serif"],
        sans: ['"Inter"', "system-ui", "-apple-system", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
