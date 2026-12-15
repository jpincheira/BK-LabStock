/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        primary: "rgb(var(--primary) / <alpha-value>)",
        secondary: "rgb(var(--secondary) / <alpha-value>)",
        navy: "rgb(var(--navy) / <alpha-value>)",
        accent: "rgb(var(--accent) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
      },
      // Jerarquía de capas: una sola definición, en src/index.css (--z-*). Ver docs/00_ARQUITECTURA.md § 7.1.
      zIndex: Object.fromEntries(["raised", "sticky", "dropdown", "overlay", "tour", "popover", "modal"].map((k) => [k, `var(--z-${k})`])),
      fontFamily: { sans: ["Roboto", "Inter", "system-ui", "Segoe UI", "sans-serif"] },
    },
  },
  plugins: [],
};
