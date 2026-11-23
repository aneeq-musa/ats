import Entry, { type Search } from '@/components/entry';
export default function Page({ searchParams }: { searchParams: Search }) {
  return <Entry tool="workbench" searchParams={searchParams} />;
}
