import type { NextConfig } from 'next';
import path from 'node:path';

const backend = (process.env.BACKEND_ORIGIN || 'http://127.0.0.1:8000').replace(/\/+$/, '');
const config: NextConfig = {
  poweredByHeader: false,
  agentRules: false,
  devIndicators: false,
  experimental: { proxyTimeout: 900_000 }, // live analysis on a laptop LLM measured up to ~10 min (M5, qwen3 4B)
  turbopack: { root: path.join(__dirname, '..') },
  async rewrites() {
    return [
      { source: '/api/:path*', destination: `${backend}/api/:path*` },
      { source: '/static/:path*', destination: `${backend}/static/:path*` },
    ];
  },
};

export default config;
