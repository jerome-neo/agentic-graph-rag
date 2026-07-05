/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        // Instrument-console palette: warm near-black inks + one signature accent.
        ink: '#0A0A0C', // page background
        panel: '#111116', // primary surface
        'panel-2': '#17171D', // raised surface
        seam: '#26262E', // borders
        'seam-soft': 'rgba(255,255,255,0.055)',
        signal: '#BEF264', // signature chartreuse — brand, CTAs, user voice
        'signal-deep': '#a3e635',
        wire: '#38BDF8', // processing / active node
        ok: '#34D399', // completed path
        gate: '#FBBF24', // human-in-the-loop
        abort: '#FB7185', // rejection / error
      },
      fontFamily: {
        display: ['"Space Grotesk"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      keyframes: {
        'pulse-ring': {
          '0%': { transform: 'scale(1)', opacity: '0.6' },
          '100%': { transform: 'scale(1.9)', opacity: '0' },
        },
        'dash-flow': { to: { strokeDashoffset: '-14' } },
        'fade-up': {
          from: { opacity: '0', transform: 'translateY(6px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'value-flash': {
          '0%': { backgroundColor: 'rgba(190,242,100,0.22)' },
          '100%': { backgroundColor: 'transparent' },
        },
        blink: { '0%, 100%': { opacity: '1' }, '50%': { opacity: '0.25' } },
      },
      animation: {
        'pulse-ring': 'pulse-ring 1.2s cubic-bezier(0.2,0.6,0.4,1) infinite',
        'dash-flow': 'dash-flow 0.6s linear infinite',
        'fade-up': 'fade-up 220ms ease-out both',
        'value-flash': 'value-flash 700ms ease-out',
        blink: 'blink 1.6s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};
