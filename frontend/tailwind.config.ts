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
        cream: {
          50: "#FFFDF9",
          100: "#F8F5EF",
          200: "#F1ECE2",
          300: "#E6DFD1",
          400: "#D7CEBC",
        },
        charcoal: {
          950: "#151A1F",
          900: "#1E252B",
          800: "#2C353E",
          700: "#3E4A56",
          600: "#546270",
          500: "#6E7B88",
        },
        sage: {
          50: "#F3F8F5",
          100: "#E6F0EA",
          200: "#C8DDD0",
          300: "#A1C3AF",
          400: "#74A088",
          500: "#547D67",
          600: "#426552",
          700: "#345142",
          800: "#294034",
        },
        terracotta: {
          50: "#FCF3F1",
          100: "#F8E3DF",
          200: "#ECC2BA",
          300: "#DFA197",
          400: "#CD7E73",
          500: "#B85A50",
          600: "#9E463D",
          700: "#823831",
        },
        amberwarm: {
          50: "#FCF8EE",
          100: "#F7ECD2",
          200: "#E8D29F",
          300: "#D9B973",
          500: "#B58230",
          600: "#9A6B21",
          700: "#7A5317",
        },
      },
      fontFamily: {
        sans: [
          '"Plus Jakarta Sans"',
          '"Inter"',
          '"Segoe UI"',
          "system-ui",
          "-apple-system",
          "sans-serif",
        ],
        serif: ['"Source Serif 4"', "Georgia", "Cambria", '"Times New Roman"', "serif"],
        mono: ['"JetBrains Mono"', '"Cascadia Code"', "Consolas", "monospace"],
      },
      boxShadow: {
        paper: "0 1px 2px rgba(21, 26, 31, 0.04), 0 4px 16px rgba(21, 26, 31, 0.04)",
        elevated: "0 4px 20px rgba(21, 26, 31, 0.08), 0 1px 3px rgba(21, 26, 31, 0.05)",
      },
    },
  },
  plugins: [],
};

export default config;
