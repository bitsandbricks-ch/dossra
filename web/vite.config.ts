/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev: `npm run dev` serves the UI on :5173 and passes /api to the Python server on :8000.
// Build: `npm run build` writes web/dist, which the server serves when DOSSRA_WEB_DIR points at it.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': { target: process.env.DOSSRA_API ?? 'http://localhost:8000', changeOrigin: false } },
  },
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 1000 },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // One jsdom per worker instead of one per test file (vitest's own advice); each file still gets a fresh context.
    pool: 'vmThreads',
  },
});
