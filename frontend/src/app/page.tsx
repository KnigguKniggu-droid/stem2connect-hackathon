import type { Metadata } from 'next';
import Story from '@/story/Story';

export const metadata: Metadata = { title: 'STEM2Connect AI Hackathon · Find the disagreement first' };

// The story page is the front door. To make the workbench the front door again, render <Workbench /> here
// (see src/app/workbench/page.tsx) and link to /story instead.
export default function Page() {
  return <Story />;
}
