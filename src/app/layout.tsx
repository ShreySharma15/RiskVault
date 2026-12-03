import type { Metadata } from 'next';
import './globals.css';
import './live.css';
import './v2.css';
export const metadata: Metadata = { title: 'RiskVault — Commercial Submission Intelligence', description: 'Turn fragmented submissions into an evidence-backed risk record.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
