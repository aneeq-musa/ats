import { loadChart, loadHistoryMetadata } from '@/lib/foundation';
import { defaultSession, parseSession } from '@/lib/market';
import { modules, type ModuleId } from '@/modules/registry';
import { notFound } from 'next/navigation';
import Terminal from './terminal';
import { loadIndicatorCatalog } from '@/lib/research/indicator-catalog';
export type Search = Promise<Record<string, string | string[] | undefined>>;
export default async function Entry({
  tool,
  searchParams,
}: {
  tool: ModuleId;
  searchParams: Search;
}) {
  const configured = (process.env.ATS_RESEARCH_MODULES ?? 'strategy,validation')
    .split(',')
    .map((s) => s.trim());
  const enabled = (Object.keys(modules) as ModuleId[]).filter(
    (id) => id === 'workbench' || configured.includes(id),
  );
  if (!enabled.includes(tool)) notFound();
  const raw = await searchParams;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(raw))
    if (typeof value === 'string') query.set(key, value);
  const parsed = parseSession(query);
  const session = parsed ?? defaultSession();
  const [initial, catalog, historyMetadata] = tool === 'validation' ? [undefined, [], {}] as const : await Promise.all([
    loadChart(session, true),
    loadIndicatorCatalog(),
    loadHistoryMetadata(session.symbol, session.interval),
  ]);
  return (
    <Terminal
      tool={tool}
      catalog={catalog.slice()}
      historyMetadata={historyMetadata}
      session={session}
      enabled={enabled}
      initial={initial}
      idea={query.get('idea') ?? ''}
      versionId={query.get('version') ?? ''}
      invalid={!parsed}
    />
  );
}
