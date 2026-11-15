import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
export default defineConfig({ base: '/dashboard/', plugins: [react()], test: { environment: 'jsdom', setupFiles: ['./src/tests/setup.ts'], restoreMocks: true } });
