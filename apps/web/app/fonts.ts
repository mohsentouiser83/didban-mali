import localFont from 'next/font/local';

// IRANYekanX is proprietary. Keep FontLicense.txt beside the files with the license code.
export const iranYekanX = localFont({
  src: [
    { path: './fonts/iranyekanx/IRANYekanX-Regular.woff2', weight: '400', style: 'normal' },
    { path: './fonts/iranyekanx/IRANYekanX-Medium.woff2', weight: '500', style: 'normal' },
    { path: './fonts/iranyekanx/IRANYekanX-DemiBold.woff2', weight: '600', style: 'normal' },
    { path: './fonts/iranyekanx/IRANYekanX-Bold.woff2', weight: '700', style: 'normal' },
    { path: './fonts/iranyekanx/IRANYekanX-ExtraBold.woff2', weight: '800', style: 'normal' },
  ],
  variable: '--font-iranyekanx',
  display: 'swap',
  fallback: [],
  adjustFontFallback: false,
});
