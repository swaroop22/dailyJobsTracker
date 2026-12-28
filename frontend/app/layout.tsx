import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import './globals.css';

export const metadata: Metadata = {
  title: 'Daily Jobs Tracker',
  description: 'New Java, Data Engineer, Python and AI/ML postings from LinkedIn, Indeed, Dice and Monster.',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">{children}</body>
    </html>
  );
}
