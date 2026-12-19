import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/health': 'http://127.0.0.1:8000',
      '/collection-points': 'http://127.0.0.1:8000',
      '/shelter-requests': 'http://127.0.0.1:8000',
      '/allocation-proposals': 'http://127.0.0.1:8000',
      '/allocation-approvals': 'http://127.0.0.1:8000',
      '/assignments': 'http://127.0.0.1:8000',
      '/seed-data': 'http://127.0.0.1:8000',
    },
  },
});
