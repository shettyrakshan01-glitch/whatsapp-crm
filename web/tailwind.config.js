/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#EFF6FF",
          100: "#DBEAFE",
          200: "#BFDBFE",
          500: "#3B82F6",
          600: "#2563EB",
          700: "#1D4ED8",
        },
        sidebar: {
          DEFAULT: "#0F172A",
          hover: "#1E293B",
        },
      },
      borderRadius: {
        card: "14px",
      },
    },
  },
  plugins: [],
};
