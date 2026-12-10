/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        panel: "var(--color-panel)",
        page: "var(--color-page)",
        accent: "var(--color-accent)",
        moss: "var(--color-success-surface)",
        border: "var(--color-panel-border)",
        board: {
          light: "var(--board-light-square)",
          dark: "var(--board-dark-square)",
        },
      },
      fontFamily: {
        display: "var(--font-display)",
        mono: "var(--font-mono)",
      },
      borderRadius: {
        sm: "var(--radius-small)",
        md: "var(--radius-medium)",
        lg: "var(--radius-large)",
      },
      boxShadow: {
        panel: "var(--shadow-panel)",
      },
      spacing: {
        1: "var(--space-1)",
        2: "var(--space-2)",
        3: "var(--space-3)",
        4: "var(--space-4)",
        5: "var(--space-5)",
        6: "var(--space-6)",
        7: "var(--space-7)",
      },
    },
  },
  plugins: [],
};
