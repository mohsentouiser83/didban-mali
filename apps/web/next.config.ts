import type { NextConfig } from 'next';
import { join } from 'node:path';

const apiUrl = process.env.DIDBAN_API_URL || 'http://127.0.0.1:8000';

const config: NextConfig = {
  ...(process.env.DIDBAN_STANDALONE === '1' && {
    output: 'standalone',
    outputFileTracingRoot: join(__dirname, '../..'),
  }),
  poweredByHeader: false,
  devIndicators: false,
  experimental: {
    turbopackFileSystemCacheForDev: process.env.DIDBAN_WEB_LIGHT !== '1',
    turbopackFileSystemCacheForBuild: process.env.DIDBAN_STANDALONE !== '1',
    turbopackMemoryEviction: 'auto',
  },
  async redirects() {
    return [
      { source: '/companies/:companyId/treasury/channels', destination: '/companies/:companyId/settings/channels', permanent: false },
      { source: '/companies/:companyId/treasury/channels/:channelId', destination: '/companies/:companyId/settings/channels/:channelId', permanent: false },
      { source: '/companies/:companyId/sales/settlements', destination: '/companies/:companyId/treasury/receipts', permanent: false },
      { source: '/companies/:companyId/purchases/settlements', destination: '/companies/:companyId/treasury/payments', permanent: false },
      { source: '/companies/:companyId/sales/open-items', destination: '/companies/:companyId/treasury/receivables', permanent: false },
      { source: '/companies/:companyId/purchases/open-items', destination: '/companies/:companyId/treasury/payables', permanent: false },
    ];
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
