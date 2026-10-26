/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

/**
 * Backend origin used by the dev/preview proxy. The browser only ever talks to the
 * Vite origin (same-origin cookies, SameSite=Strict), Vite forwards `/api` to FastAPI.
 */
const API_PROXY_TARGET = process.env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000';

/**
 * Content-Security-Policy injected as a <meta> tag into the production build only.
 * It mirrors the policy the backend/reverse proxy sends as an HTTP header (spec §4) and acts
 * as defense in depth if the static host forgets the header. `frame-ancestors` is not
 * honoured in <meta> CSP, so clickjacking protection must stay in the HTTP header.
 * Dev mode is excluded because the React Fast Refresh preamble is an inline script.
 */
const PRODUCTION_CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "base-uri 'none'",
  "form-action 'self'",
  "object-src 'none'",
].join('; ');

function contentSecurityPolicyMeta(): Plugin {
  return {
    name: 'verdictum:csp-meta',
    apply: 'build',
    transformIndexHtml() {
      return [
        {
          tag: 'meta',
          attrs: { 'http-equiv': 'Content-Security-Policy', content: PRODUCTION_CSP },
          injectTo: 'head-prepend',
        },
      ];
    },
  };
}

const apiProxy = {
  '/api': {
    target: API_PROXY_TARGET,
    // Keep the browser's Host/Origin so the backend Origin check sees the Vite origin,
    // which is listed in VERDICTUM_ALLOWED_ORIGINS.
    changeOrigin: false,
    secure: true,
  },
};

export default defineConfig({
  plugins: [react(), contentSecurityPolicyMeta()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: apiProxy,
  },
  // Preview uses the same port so the default backend allowed-origins list works for E2E runs.
  preview: {
    port: 5173,
    strictPort: true,
    proxy: apiProxy,
  },
  build: {
    target: 'es2022',
    sourcemap: false,
    chunkSizeWarningLimit: 1500,
  },
  test: {
    environment: 'jsdom',
    environmentOptions: {
      jsdom: { url: 'http://localhost:5173/' },
    },
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.{test,spec}.{ts,tsx}'],
    css: false,
    restoreMocks: true,
    unstubGlobals: true,
    testTimeout: 15_000,
    // Half the CPU threads: with one jsdom worker per thread, typing-heavy form tests (2-8 s alone) were starved
    // past the 15 s limit in full runs on an 8-thread machine; the total run time stays about the same.
    maxWorkers: '50%',
  },
});
