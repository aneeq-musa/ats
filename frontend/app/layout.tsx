import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = {
  title: 'ATS · Research terminal',
  description: 'Historical market data and strategy research workspace.',
};
export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
