/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        // Compatibility aliases for existing components; semantic amber/red stay unchanged.
        orange: {50:"#f5faed",100:"#e9f7d8",200:"#d4edb5",300:"#b8ff5d",400:"#a5eb45",500:"#527d1e",600:"#42691a",700:"#365c13",800:"#29490f",900:"#203b0d",950:"#142019"},
        black: "#142019",
      },
    },
  },
  plugins: [],
};