/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        agenticx: {
          navy: '#0B132B',
          midnight: '#0F172A',
          primary: '#1E3A8A',
          blue: '#2563EB',
          sky: '#38BDF8',
          cyan: '#06B6D4',
          accent: '#0066FF',
          surface: '#F8FAFC',
          card: '#FFFFFF',
          border: '#E2E8F0',
          darkBorder: '#1E293B',
          subtle: '#F1F5F9',
        }
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      boxShadow: {
        'brand': '0 4px 20px -2px rgba(37, 99, 235, 0.12)',
        'brand-lg': '0 10px 30px -4px rgba(37, 99, 235, 0.18)',
        'glass': '0 8px 32px 0 rgba(15, 23, 42, 0.08)',
      }
    },
  },
  plugins: [],
}

