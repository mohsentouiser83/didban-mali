import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';

import { ToastProvider } from '@/components/ui/toast';
import { NavigationMotion } from '@/components/ui/navigation-motion';

import { iranYekanX } from './fonts';
import './globals.css';

export const metadata: Metadata = {
  title: { default: 'دیدبان مالی', template: '%s | دیدبان مالی' },
  description: 'نرم‌افزار جامع حسابداری',
};

export const viewport: Viewport = { width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fa" dir="rtl" className={iranYekanX.variable}>
      <body className="min-h-dvh">
        <NavigationMotion><ToastProvider>{children}</ToastProvider></NavigationMotion>
      </body>
    </html>
  );
}
