/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      keyframes: {
        'pulse-ring': {
          '0%': { transform: 'scale(1)', opacity: '0.6' },
          '100%': { transform: 'scale(1.9)', opacity: '0' },
        },
        'dash-flow': {
          to: { strokeDashoffset: '-14' },
        },
        'fade-up': {
          from: { opacity: '0', transform: 'translateY(6px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'value-flash': {
          '0%': { backgroundColor: 'rgba(59,130,246,0.35)' },
          '100%': { backgroundColor: 'transparent' },
        },
      },
      animation: {
        'pulse-ring': 'pulse-ring 1.2s cubic-bezier(0.2,0.6,0.4,1) infinite',
        'dash-flow': 'dash-flow 0.6s linear infinite',
        'fade-up': 'fade-up 220ms ease-out both',
        'value-flash': 'value-flash 700ms ease-out',
      },
    },
  },
  plugins: [],
};
