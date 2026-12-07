import Link from 'next/link';
import { ChartCandlestick, SlidersHorizontal, FlaskConical, Plus, Monitor } from 'lucide-react';
import { strategySession, sessionQuery, type Session } from '@/lib/market';
import { modules, type ModuleId } from '@/modules/registry';
const icons = {
  workbench: ChartCandlestick,
  strategy: SlidersHorizontal,
  validation: FlaskConical,
};
type Props = {
  shown: boolean;
  tool: ModuleId;
  session: Session;
  enabled: ModuleId[];
  instruments: readonly (readonly [string, string, string])[];
  close: () => void;
  search: () => void;
  select: (symbol: string) => void;
};
export default function Sidebar({
  shown,
  tool,
  session: s,
  enabled,
  instruments,
  close,
  search,
  select,
}: Props) {
  return (
    <aside className={'sidebar' + (shown ? ' shown' : '')}>
      <div className="brand">
        <img src="/icon.svg" width="20" height="20" alt="" />
        <strong>
          ATS<span> Terminal</span>
        </strong>
      </div>
      <div className="sidebody">
        <p className="section-label">Workspace</p>
        <nav aria-label="Workspace">
          {enabled.map((id) => {
            const Icon = icons[id];
            return (
              <Link
                prefetch={false}
                key={id}
                href={
                  modules[id].path + '?' + sessionQuery(id === 'strategy' ? strategySession(s) : s)
                }
                className={'navitem ' + (id === tool ? 'current' : '')}
                aria-current={id === tool ? 'page' : undefined}
                onClick={close}
              >
                <Icon />
                {modules[id].label}
              </Link>
            );
          })}
        </nav>
        {tool !== 'validation' && (
          <>
            <div className="sidelabel">
              <span className="section-label">Instruments</span>
              <button className="iconicon" aria-label="Find an instrument" onClick={search}>
                <Plus />
              </button>
            </div>
            <div className="symbols">
              {instruments.map(([symbol, name]) => (
                <button
                  key={symbol}
                  onClick={() => select(symbol)}
                  aria-pressed={symbol === s.symbol}
                  className={'symbolrow ' + (symbol === s.symbol ? 'chosen' : '')}
                >
                  <b>{symbol}</b>
                  <span>{name}</span>
                </button>
              ))}
            </div>
          </>
        )}
      </div>
      <div className="local">
        <Monitor />
        Local workspace
      </div>
    </aside>
  );
}
