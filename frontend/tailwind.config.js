/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        canvas: '#0B1120',
        surface: '#111827',
        elevated: '#162033',
        borderSubtle: 'rgba(148,163,184,0.14)',
        ink: '#F8FAFC',
        inkMuted: '#94A3B8',
        emeraldAccent: '#10B981',
        cyanAccent: '#38BDF8',
        amberAccent: '#F59E0B',
        roseAccent: '#F43F5E',
      },
    },
  },
  plugins: [],
};
