import type { Metadata } from 'next';
import Workbench from '@/workbench/Workbench';

export const metadata: Metadata = { title: 'Workbench · STEM2Connect AI Hackathon' };

// The preset of a deep link (/workbench?preset=<id>) is read here, so the first paint is already its Evidence view.
export default async function WorkbenchPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { preset } = await searchParams;
  return <Workbench initialPreset={typeof preset === 'string' ? preset : undefined} />;
}
