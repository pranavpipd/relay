/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bx: {
          // Page paper — warm cream, institutional. Slightly more saturated
          // than #FAFAF7 so cards on top read as a distinct layer.
          bg: "#F4F1E8",
          // Card surface — a touch brighter than paper. Subtle tonal layer.
          surface: "#FBFAF4",
          // Soft "tinted" surface for muted panels.
          mist: "#EBE6D8",
          // Black ink — warm near-black, not pure #000.
          ink: "#15140F",
          // Mid ink — secondary body text.
          ink2: "#3A3733",
          // Mute — tertiary / labels.
          muted: "#7A766C",
          // Hairline border — warm gray-stone.
          line: "#D7D0BC",
          // Soft line for inner separators.
          lineSoft: "#E5DFCC",
          // Single accent — deep evergreen. Used sparingly: links, current
          // step, primary buttons, confirmed/approved state.
          accent: "#1E3A2E",
          accent2: "#2E5340",
          accentSoft: "#E7ECDE",
          // Reserved warm tint for "danger" only.
          alarm: "#7A2E2A",
          alarmSoft: "#F1E1DE",
        },
      },
      fontFamily: {
        serif: [
          '"Fraunces"',
          '"Source Serif 4"',
          "Georgia",
          "Cambria",
          "Times New Roman",
          "serif",
        ],
        sans: [
          '"Plus Jakarta Sans"',
          '"Inter Tight"',
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "sans-serif",
        ],
        mono: [
          '"JetBrains Mono"',
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "monospace",
        ],
      },
      letterSpacing: {
        tightest: "-0.035em",
        widestest: "0.22em",
      },
      maxWidth: {
        shell: "1180px",
      },
      keyframes: {
        fadeInUp: {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        caret: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0" },
        },
      },
      animation: {
        fadeInUp: "fadeInUp 400ms ease-out",
        caret: "caret 900ms ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
