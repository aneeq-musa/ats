'use client';
import { useEffect, useId, useRef, useState } from 'react';
import {
  price,
  seconds,
  timeLabel,
  trend,
  isCalendar,
  volume,
  type Bar,
  type Interval,
} from '@/lib/market';
import type { Layer, Marker } from '@/lib/research/studies';
import { range, StudyPane, StudyTrace, VolumeProfile } from './study-plot';

export default function PricePlot({
  bars,
  interval,
  line,
  large,
  markedTime,
  onZoom,
  onPan,
  onDrill,
  layers = [],
  markers = [],
  start = 0,
  research = false,
}: {
  bars: Bar[];
  interval: Interval;
  line: boolean;
  large: boolean;
  markedTime?: number;
  onZoom: (factor: number, anchor: number) => void;
  onPan: (bars: number) => void;
  layers?: Layer[];
  markers?: Marker[];
  start?: number;
  research?: boolean;
  onDrill?: (bar: Bar) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(760);
  const [active, setActive] = useState<number | null>(null);
  useEffect(() => {
    if (!host.current) return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.max(250, entry.contentRect.width)),
    );
    observer.observe(host.current);
    return () => observer.disconnect();
  }, []);
  const surface = useRef<SVGSVGElement>(null);
  const drag = useRef<number | null>(null);
  useEffect(() => {
    const svg = surface.current;
    if (!svg) return;
    let lastWheel = 0;
    const wheel = (e: WheelEvent) => {
      if (research && !e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      if (performance.now() - lastWheel < 55 || !e.deltaY) return;
      lastWheel = performance.now();
      const anchor = Math.max(
        0,
        Math.min(1, (e.clientX - svg.getBoundingClientRect().left - 9) / (svg.clientWidth - 76)),
      );
      onZoom(e.deltaY < 0 ? 0.75 : 1.5, anchor);
    };
    svg.addEventListener('wheel', wheel, { passive: false });
    return () => svg.removeEventListener('wheel', wheel);
  }, [onZoom, research]);
  const tipId = useId();
  const marked = bars.find((b) => b.t === markedTime);
  const last = bars[bars.length - 1];
  const selected = active === null ? (marked ?? last) : (bars[active] ?? last);
  const overlays = layers.filter((layer) => layer.overlay);
  const panes = layers.filter((layer) => !layer.overlay);
  const mainHeight = research ? 350 : large ? 460 : 292;
  const paneHeight = 96;
  const height = mainHeight + panes.length * paneHeight;
  const intrinsicVolume = !layers.some((layer) => layer.id === 'volume');
  const axis = 62,
    left = 9,
    right = width - axis - 5,
    bottom = mainHeight - (intrinsicVolume ? 71 : 36),
    top = 17;
  const [min, max] = range(
    bars.flatMap((b) => [b.low, b.high]),
    overlays.flatMap((layer) => layer.traces.map((trace) => trace.values)), start, bars.length,
  );
  const pad = Math.max((max - min) * 0.13, max * 0.00006, 0.01),
    lo = min - pad,
    hi = max + pad;
  const slot = seconds[interval] * 1000;
  const span = Math.max(slot, last.t - bars[0].t + slot);
  const calendar = isCalendar(interval);
  const positions = new Map(bars.map((bar, i) => [bar.t, i]));
  const x = (b: Bar) =>
    calendar
      ? left + (((positions.get(b.t) ?? 0) + 0.5) / bars.length) * (right - left)
      : left + ((b.t - bars[0].t + slot / 2) / span) * (right - left);
  const y = (v: number) => top + ((hi - v) / (hi - lo)) * (bottom - top);
  const overlayY = (v: number) => Math.max(top, Math.min(bottom, y(v)));
  const maxVol = bars.reduce((max, b) => Math.max(max, b.volume), 1);
  const w = Math.max(
    1,
    Math.min(15, (right - left) * (calendar ? 1 / bars.length : slot / span) * 0.64),
  );
  const ticks = Math.min(bars.length, width < 450 ? 3 : 6);
  const tickBars = Array.from(
    { length: ticks },
    (_, i) => bars[Math.round((i * (bars.length - 1)) / Math.max(1, ticks - 1))],
  );
  const color = (b: Bar) => (b.close >= b.open ? '#108c80' : '#dd696b');
  const path = bars
    .map(
      (b, i) =>
        (i === 0 || (!calendar && b.t - bars[i - 1].t > slot) ? 'M' : 'L') +
        x(b) +
        ',' +
        y(b.close),
    )
    .join(' ');
  function nearest(clientX: number) {
    if (!host.current) return 0;
    const at = clientX - host.current.getBoundingClientRect().left;
    let best = 0;
    for (let i = 1; i < bars.length; i++)
      if (Math.abs(x(bars[i]) - at) < Math.abs(x(bars[best]) - at)) best = i;
    return best;
  }
  return (
    <div className="plotwrap" ref={host}>
      <div className="ohlc">
        <span>
          {active === null && !marked
            ? 'Last bar'
            : (active === null ? 'Selected candle · ' : '') + timeLabel(selected.t, interval)}
        </span>
        {(['open', 'high', 'low', 'close'] as const).map((k) => (
          <span key={k}>
            <i>{k[0].toUpperCase() + k.slice(1)}</i> {price(selected[k])}
          </span>
        ))}
        <span>
          <i>Volume</i> {volume(selected.volume)}
        </span>
        <span className={selected.close >= selected.open ? 'pos' : 'neg'}>{trend(selected)}</span>
      </div>
      <div className="plotstage">
        <svg
          ref={surface}
          className="plot"
          role="img"
          aria-describedby={active !== null ? tipId : undefined}
          aria-label={
            'Price and volume chart, ' +
            bars.length +
            ' bars. Use left and right arrows to inspect candles.'
          }
          tabIndex={0}
          width="100%"
          height={height}
          viewBox={'0 0 ' + width + ' ' + height}
          onFocus={() => setActive((i) => i ?? bars.length - 1)}
          onPointerDown={(e) => {
            drag.current = e.clientX;
            e.currentTarget.setPointerCapture(e.pointerId);
            setActive(nearest(e.clientX));
          }}
          onPointerUp={() => {
            drag.current = null;
          }}
          onPointerCancel={() => {
            drag.current = null;
          }}
          onDoubleClick={(e) => onDrill?.(bars[nearest(e.clientX)])}
          onPointerMove={(e) => {
            if (drag.current !== null) {
              const stride = (right - left) / bars.length;
              const by = Math.trunc((drag.current - e.clientX) / stride);
              if (by) {
                drag.current -= by * stride;
                onPan(by);
              }
            }
            setActive(nearest(e.clientX));
          }}
          onPointerLeave={() => setActive(null)}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && onDrill) {
              e.preventDefault();
              onDrill(selected);
            }
            if (e.key === 'Escape') setActive(null);
            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
              e.preventDefault();
              setActive((i) =>
                Math.max(
                  0,
                  Math.min(
                    bars.length - 1,
                    (i ?? bars.length - 1) + (e.key === 'ArrowLeft' ? -1 : 1),
                  ),
                ),
              );
            }
          }}
        >
          {Array.from({ length: 5 }, (_, i) => {
            const v = hi - (i * (hi - lo)) / 4;
            return (
              <g key={i}>
                <line className="grid" x1={0} x2={right} y1={y(v)} y2={y(v)} />
                <text className="axislabel" x={right + 9} y={y(v) + 4}>
                  {price(v)}
                </text>
              </g>
            );
          })}
          {tickBars.map((b, i) => (
            <g key={b.t}>
              <line className="grid vertical" x1={x(b)} x2={x(b)} y1={top} y2={height - 23} />
              <text
                className="axislabel"
                x={x(b)}
                y={height - 6}
                textAnchor={i === 0 ? 'start' : i === ticks - 1 ? 'end' : 'middle'}
              >
                {timeLabel(b.t, interval)}
              </text>
            </g>
          ))}
          {marked && (
            <rect
              x={x(marked) - Math.max(4, w / 2 + 2)}
              width={Math.max(8, w + 4)}
              y={top}
              height={height - top - 23}
              fill="#3c65c0"
              opacity=".16"
            />
          )}
          {overlays.filter((layer) => layer.profile).map((layer) => <VolumeProfile key={layer.id} layer={layer} right={right} top={top} bottom={bottom} y={y} />)}
          {bars.map((b) => (
            <g key={b.t} opacity={b.partial ? 0.55 : 1}>
              {!line && (
                <>
                  <line
                    x1={x(b)}
                    x2={x(b)}
                    y1={y(b.high)}
                    y2={y(b.low)}
                    stroke={color(b)}
                    strokeWidth={1.2}
                  />
                  <rect
                    x={x(b) - w / 2}
                    y={Math.min(y(b.open), y(b.close))}
                    width={w}
                    height={Math.max(1.4, Math.abs(y(b.open) - y(b.close)))}
                    fill={color(b)}
                  />
                </>
              )}
              {intrinsicVolume && <rect
                x={x(b) - w / 2}
                y={mainHeight - 24 - (b.volume / maxVol) * 35}
                width={w}
                height={(b.volume / maxVol) * 35}
                fill={color(b)}
                opacity=".39"
              />}
            </g>
          ))}
          {line && (
            <path d={path} fill="none" stroke="#365fed" strokeWidth="2.4" strokeLinejoin="round" />
          )}
          {overlays.flatMap((layer) => layer.traces.map((trace, i) => (
            <StudyTrace key={`${layer.id}-${i}`} trace={trace} bars={bars} start={start} x={x} y={overlayY} width={w} />
          )))}
          {markers.map((marker, i) => {
            const index = positions.get(marker.t);
            if (index === undefined) return null;
            const bar = bars[index];
            const beneath = marker.kind === 'buy';
            const mx = x(bar), my = beneath ? y(bar.low) + 8 : y(bar.high) - (marker.kind === 'exit' ? 17 : 8);
            return (
              <g key={i} role="img" aria-label={marker.label}>
                <title>{marker.label}</title>
                {marker.kind === 'exit'
                  ? <circle cx={mx} cy={my} r={4} fill="#a35317" stroke="white" />
                  : <path d={`M${mx},${my + (beneath ? -5 : 5)} l-5,${beneath ? 8 : -8} h10 Z`} fill={beneath ? '#087e6f' : '#bd403f'} stroke="white" />}
              </g>
            );
          })}
          {panes.map((layer, index) => (
            <StudyPane key={layer.id} layer={layer} top={mainHeight - 23 + index * paneHeight} height={paneHeight}
              bars={bars} start={start} x={x} width={w} left={left} right={right}
              selectedIndex={start + (positions.get(selected.t) ?? bars.length - 1)} />
          ))}
          <line
            x1={0}
            x2={right + 2}
            y1={y(last.close)}
            y2={y(last.close)}
            stroke={color(last)}
            strokeDasharray="4 4"
            opacity=".8"
          />
          <rect
            x={right + 1}
            y={y(last.close) - 9}
            width={axis}
            height={18}
            rx={3}
            fill={color(last)}
          />
          <text
            className="price-label"
            x={right + axis / 2 + 1}
            y={y(last.close) + 3.8}
            textAnchor="middle"
          >
            {price(last.close)}
          </text>
          {active !== null && (
            <g>
              <line
                x1={x(selected)}
                x2={x(selected)}
                y1={top}
                y2={height - 23}
                stroke="#738298"
                strokeDasharray="3 3"
              />
              <circle
                cx={x(selected)}
                cy={y(selected.close)}
                r="3.8"
                fill="#284ed3"
                stroke="white"
                strokeWidth="1.5"
              />
            </g>
          )}
        </svg>
        {active !== null && (
          <div
            className="candle-tip"
            role="tooltip"
            id={tipId}
            style={{ [x(selected) > width / 2 ? 'left' : 'right']: width < 420 ? 8 : 54 }}
          >
            <strong>
              {new Date(selected.t).toLocaleDateString('en-US', {
                month: 'short',
                day: 'numeric',
                year: 'numeric',
                timeZone: 'America/New_York',
              })}
              {selected.endT && selected.endT !== selected.t
                ? ' – ' + timeLabel(selected.endT, interval)
                : ''}
              {!calendar && ' · ' + timeLabel(selected.t, interval) + ' ET'}
            </strong>
            <dl>
              {(['open', 'high', 'low', 'close', 'volume'] as const).map((key) => (
                <div key={key}>
                  <dt>{key[0].toUpperCase() + key.slice(1)}</dt>
                  <dd>
                    {key === 'volume'
                      ? selected.volume.toLocaleString('en-US')
                      : price(selected[key])}
                  </dd>
                </div>
              ))}
              <div>
                <dt>Trend</dt>
                <dd>{trend(selected)}</dd>
              </div>
            </dl>
            {selected.partial && <small>Partial candle</small>}
          </div>
        )}
      </div>
      <div className="plotfoot">
        <span>
          <i className="square sea" />
          Price <i className="square pale" />
          Volume
        </span>
        <span>{active !== null ? 'Vol ' + volume(selected.volume) + ' · ' : ''}Eastern time</span>
      </div>
      {onDrill && (
        <p className="drill-hint">
          Double-click a candle to see{' '}
          {interval === '1d' ? 'the trading day in minutes' : 'its daily bars'}.
        </p>
      )}
      <details className="chart-guide">
        <summary>How to read this chart</summary>
        <p>
          Each candle covers one selected interval. Open and Close are its first and last prices.
          The wick spans the Low to the High. The column below counts shares traded. Hover, tap, or
          use the arrow keys on the chart to inspect a candle.
          {research ? ' Use the zoom buttons or hold Ctrl or Command while scrolling.' : ' Scroll to zoom at the pointer.'}
          {' Drag to move through the loaded range.'}
          {onDrill &&
            ' Double-click a candle or press Enter on it to open its daily or minute bars.'}
        </p>
      </details>
    </div>
  );
}
