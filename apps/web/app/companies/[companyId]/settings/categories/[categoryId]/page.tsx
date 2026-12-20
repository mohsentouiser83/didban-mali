import { notFound } from 'next/navigation';
import type { Metadata } from 'next';

import { SettingsCategoryView } from '@/components/workspace/settings-category-view';
import { settingsCategories } from '@/lib/settings-catalog';

export async function generateMetadata({ params }: { params: Promise<{ categoryId: string }> }): Promise<Metadata> {
  const { categoryId } = await params;
  return { title: settingsCategories.find(category => category.id === categoryId)?.label ?? 'تنظیمات' };
}

export default async function SettingsCategoryPage({ params }: { params: Promise<{ categoryId: string }> }) {
  const { categoryId } = await params;
  const category = settingsCategories.find(item => item.id === categoryId);
  if (!category) notFound();
  return <SettingsCategoryView category={category} />;
}
