import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  plugins: [vue()],
  server: {
    headers: {
      "Cross-Origin-Opener-Policy": "same-origin",
      "Cross-Origin-Embedder-Policy": "credentialless",
    },
    proxy: {
      "/api": { target: "http://127.0.0.1:4173", changeOrigin: false },
      "/settings/ai": "http://127.0.0.1:4173",
      "/assets/python-0.27.7.zip": "http://127.0.0.1:4173",
      "/assets/codelab-backend.js": "http://127.0.0.1:4173",
    },
  },
  build: {
    outDir: "../dist",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      output: {
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          if (/\/monaco-editor\/esm\/vs\/(base|platform)\//.test(id)) return "monaco-base";
        },
      },
    },
  },
});
