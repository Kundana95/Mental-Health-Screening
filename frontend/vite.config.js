import { defineConfig } from 'vite';

export default defineConfig({
  esbuild: {
    jsx: 'automatic',
  },
  server: {
    proxy: {
      '/api/schizophrenia/eeg': 'http://127.0.0.1:8001',
      '/api': 'http://127.0.0.1:8000',
    },
  },
});
