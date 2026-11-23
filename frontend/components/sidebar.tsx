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
        <img src="/icon.svg" width="38" height="38" alt="" />
        <div>
          <strong>
            ATS<span> Terminal</span>
          </strong>
          <small>Research workspace</small>
        </div>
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
                <Icon size={17} />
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
                <Plus size={15} />
              </button>
            </div>
            <div className="symbols">
              {instruments.map(([symbol, name, color]) => (
                <button
                  key={symbol}
                  onClick={() => select(symbol)}
                  aria-pressed={symbol === s.symbol}
                  className={'symbolrow ' + (symbol === s.symbol ? 'chosen' : '')}
                >
                  <span className={'monogram ' + color}>{symbol.slice(0, 1)}</span>
                  <span>
                    <b>{symbol}</b>
                    <small>{name}</small>
                  </span>
                  {symbol === s.symbol && <i className="blue-dot" />}
                </button>
              ))}
            </div>
          </>
        )}
      </div>
      <div className="local">
        <span className="local-icon">
          <Monitor size={17} />
        </span>
        <div>
          <b>Local workspace</b>
          <small>Personal environment</small>
        </div>
      </div>
    </aside>
  );
}
