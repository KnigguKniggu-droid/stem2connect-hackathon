import type { Metadata, Viewport } from 'next';
import { preload } from 'react-dom';
import './fonts.css';
import '@/workbench/workbench.css';
import { PageRise } from '@/story/transitions/PageRise';

export const metadata: Metadata = {
  title: 'STEM2Connect AI Hackathon · Research workbench',
  description: 'Check a research claim against supporting and challenging studies, compare their methods, and turn the risks into experiment controls.',
};
export const viewport: Viewport = { width: 'device-width', initialScale: 1, themeColor: '#f4f6fa' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  // fonts.css uses font-display: optional; preloading the latin faces lets them arrive inside the block period.
  preload('/fonts/ibm-plex-sans-latin-wght-normal.woff2', { as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' });
  preload('/fonts/ibm-plex-mono-latin-400-normal.woff2', { as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' });
  // page-rise: every page change rises over the dimmed last page (src/story/transitions)
  return <html lang="en"><body><PageRise>{children}</PageRise></body></html>;
}
