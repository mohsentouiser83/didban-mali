import type { NextConfig } from 'next';

const apiUrl = process.env.DIDBAN_API_URL || 'http://127.0.0.1:8000';

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  experimental: {
    turbopackFileSystemCacheForDev: true,
    turbopackMemoryEviction: 'auto',
  },
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${apiUrl}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'same-origin' },
          { key: 'X-Frame-Options', value: 'DENY' },
        ],
      },
    ];
  },
};

export default config;
