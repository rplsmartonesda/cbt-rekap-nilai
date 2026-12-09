/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Palet resmi SMK Antartika 1 Sidoarjo (adaptasi langsung dari unlock/)
        school: {
          navy: "#0B1B33",
          "navy-2": "#13294B",
          "navy-3": "#1D3A66",
          yellow: "#F5BE00",
          "yellow-hover": "#E3AF00",
          "yellow-tint": "#FFF6D6",
          paper: "#F6F7F9",
          line: "#E3E7EE",
          muted: "#4B5A70",
        },
      },
      keyframes: {
        "dialog-in": {
          "0%": { opacity: "0", transform: "translateY(14px) scale(0.97)" },
          "100%": { opacity: "1", transform: "translateY(0) scale(1)" },
        },
        "backdrop-in": {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
        "view-enter": {
          "0%": { opacity: "0", transform: "translateY(6px)" },
          "100%": { opacity: "1", transform: "none" },
        },
      },
      animation: {
        "dialog-in": "dialog-in 280ms cubic-bezier(0.16, 1, 0.3, 1)",
        "backdrop-in": "backdrop-in 200ms ease-out",
        "view-enter": "view-enter 220ms cubic-bezier(0.16, 1, 0.3, 1) both",
      },
      fontFamily: {
        sans: [
          "'Plus Jakarta Sans'",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "'Segoe UI'",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "'JetBrains Mono'",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Consolas",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};
