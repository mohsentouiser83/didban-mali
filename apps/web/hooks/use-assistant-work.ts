'use client';

import { useState } from 'react';
import { usePathname, useSearchParams } from 'next/navigation';
import { useCompany } from '@/components/workspace/company-access-provider';

export function useAssistantWork(startOnDashboard: boolean) {
  const { company } = useCompany();
  const path = usePathname();
  const query = useSearchParams();
  const location = path + '?' + query.toString();
  const home = path === '/companies/' + company.company_id;
  const requestedPanel = query.get('assistant');
  const showChat = requestedPanel === 'full' || query.has('assistant_thread') ||
    (home && requestedPanel !== 'work' && !startOnDashboard);
  const [lastLocation, setLocation] = useState(location);
  const [panel, setPanel] = useState<'chat' | 'work'>(showChat ? 'chat' : 'work');
  if (lastLocation !== location) {
    setLocation(location);
    setPanel(showChat ? 'chat' : 'work');
  }
  return { home, panel, setPanel };
}
