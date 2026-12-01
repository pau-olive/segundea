import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// La web la sirve la API en «/» y llama a /api del mismo origen.
// En desarrollo, /api se redirige a la API local (puerto 8740) salvo en modo simulado.
export default defineConfig({
  plugins: [react()],
  base: './',
  server: {
    host: true,
    proxy: { '/api': 'http://127.0.0.1:8740' },
  },
  build: {
    target: 'es2020',
    chunkSizeWarningLimit: 400,
  },
});
