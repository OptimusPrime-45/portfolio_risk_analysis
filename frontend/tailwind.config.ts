import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Severity tokens mirror the backend's severity_bands colour_token
        // values, so a card's colour always traces to a configured band rather
        // than a frontend opinion.
        severity: {
          critical: "#dc2626",
          high: "#ea580c",
          medium: "#d97706",
          low: "#64748b",
        },
      },
    },
  },
  plugins: [],
};

export default config;
