import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/** Se compila una vez a `templates/frontend/dist/` y el motor la copia a cada proyecto (ADR-021). */
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../templates/frontend/dist",
    emptyOutDir: true,
    // Nombres estables: el árbol generado no debe cambiar si el código no cambió.
    rollupOptions: {
      output: {
        entryFileNames: "assets/app.js",
        chunkFileNames: "assets/[name].js",
        assetFileNames: "assets/[name][extname]",
      },
    },
  },
  server: {
    // En desarrollo, /api apunta a un backend generado levantado en el puerto 8000.
    proxy: { "/api": { target: "http://localhost:8000", rewrite: (ruta) => ruta.replace(/^\/api/, "") } },
  },
});
