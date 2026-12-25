import { notFound } from 'next/navigation';
import type { ReactNode } from 'react';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function JournalLayout({ children, params }: {
  children: ReactNode;
  params: Promise<{ journalId: string }>;
}) {
  const { journalId } = await params;
  if (!UUID.test(journalId)) notFound();
  return children;
}
