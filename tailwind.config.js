/** Feuille de style compilee une fois : `npx tailwindcss@3.4.17 -i static/input.css -o static/app.css --minify`. */
module.exports = {
  content: ["./templates/**/*.html"],
  safelist: [
    // Couleurs composees dans le gabarit (bg-{{ couleur }}-500) : invisibles pour l'analyse statique.
    { pattern: /^(bg|text|border)-(urgent|action|suivi|info|greg|ink)-(50|100|200|300|400|500|600|700|800|900)$/ },
  ],
  theme: {
    extend: {
      colors: {
        greg: { DEFAULT: '#1E6FB8', 50: '#EAF3FB', 100: '#E7F1FB', 200: '#D4E6F7', 300: '#A8CCEF', 400: '#5AA8FF', 500: '#3B9BE8', 600: '#1E6FB8', 700: '#185C99', 800: '#124A7A', 900: '#0E3A60' },
        ink: { DEFAULT: '#1A2332', 50: '#F6F8FB', 100: '#F0F2F5', 200: '#E3E7ED', 300: '#C9D1DC', 400: '#5B6573', 500: '#46505E', 600: '#2F3842', 700: '#1F2733', 800: '#1A2332', 900: '#111822' },
        urgent: { DEFAULT: '#D1352F', 50: '#FEF2F2', 100: '#FDE2E0', 500: '#D1352F', 700: '#A42924', 900: '#7F1D1D' },
        action: { DEFAULT: '#B45D09', 50: '#FDF6EC', 100: '#FAEAD1', 500: '#B45D09', 700: '#8F4807', 900: '#6B3505' },
        suivi: { DEFAULT: '#0F7B6C', 50: '#E3F4EA', 100: '#CEEAD9', 500: '#0F7B6C', 700: '#0C6256', 900: '#084A41' },
        info: { DEFAULT: '#5B6573', 50: '#F6F8FB', 100: '#F0F2F5', 500: '#5B6573', 700: '#46505E', 900: '#1A2332' },
        cyan: { DEFAULT: '#53BDEB', 50: '#EAF8FD', 500: '#53BDEB', 700: '#2F99C8' },
      },
      fontFamily: { sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'] },
    },
  },
};
