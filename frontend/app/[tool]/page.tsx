import { notFound } from 'next/navigation';
import Entry, { type Search } from '@/components/entry';
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ tool: string }>;
  searchParams: Search;
}) {
  const { tool } = await params;
  if (tool !== 'strategy' && tool !== 'validation') notFound();
  return <Entry tool={tool} searchParams={searchParams} />;
}
