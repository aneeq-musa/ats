import { price, volume, type Bar } from '@/lib/market';
import type { Layer, Series, Trace } from '@/lib/research/studies';

type Project = {
  bars: Bar[];
  start: number;
  x: (bar: Bar) => number;
  y: (value: number) => number;
  width: number;
};

export function range(values: number[], lines: Series[], start: number, count: number) {
  let lo = Infinity,
    hi = -Infinity;
  function add(value: number) {
    if (Number.isFinite(value)) {
      lo = Math.min(lo, value);
      hi = Math.max(hi, value);
    }
  }
  values.forEach(add);
  for (const line of lines) for (let i = start; i < start + count; i++) add(line[i]);
  return [lo, hi];
}

export function StudyTrace({ trace, bars, start, x, y, width }: Project & { trace: Trace }) {
  const values = trace.values;
  if (trace.histogram || trace.style === 'dots') {
    return (
      <g fill={trace.color}>
        {bars.map((b, i) => {
          const v = values[i + start];
          if (!Number.isFinite(v)) return null;
          return trace.histogram ? (
            <rect
              key={b.t}
              x={x(b) - width / 2}
              y={Math.min(y(0), y(v))}
              width={width}
              height={Math.abs(y(v) - y(0))}
              opacity=".57"
            />
          ) : (
            <circle key={b.t} cx={x(b)} cy={y(v)} r="2.2" />
          );
        })}
      </g>
    );
  }
  let segments = '',
    drawing = false;
  for (const [i, b] of bars.entries()) {
    const v = values[i + start];
    if (!Number.isFinite(v)) {
      drawing = false;
      continue;
    }
    segments += `${drawing ? 'L' : 'M'}${x(b).toFixed(2)},${y(v).toFixed(2)}`;
    if (!drawing && !Number.isFinite(values[i + start + 1])) segments += 'h.01';
    drawing = true;
  }
  return (
    <path
      d={segments}
      fill="none"
      stroke={trace.color}
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  );
}

export function StudyPane({
  layer,
  top,
  height,
  left,
  right,
  selectedIndex,
  ...project
}: Omit<Project, 'y'> & {
  layer: Layer;
  top: number;
  height: number;
  left: number;
  right: number;
  selectedIndex: number;
}) {
  const [low, high] = range(
    [...(layer.bounds ?? []), ...(layer.traces.some((trace) => trace.histogram) ? [0] : [])],
    layer.traces.map((trace) => trace.values),
    project.start,
    project.bars.length,
  );
  const pad = Math.max(
    (high - low) * 0.09,
    Number.isFinite(high) ? Math.abs(high) * 0.001 : 0,
    0.001,
  );
  const lo = layer.bounds?.[0] ?? low - pad,
    hi = layer.bounds?.[1] ?? high + pad;
  const y = (v: number) => top + 26 + ((hi - v) / (hi - lo)) * (height - 36);
  const format = (v: number) => (Math.abs(v) >= 10000 ? volume(v) : price(v));
  const available =
    Number.isFinite(low) &&
    layer.traces.some((trace) =>
      project.bars.some((_, i) => Number.isFinite(trace.values[project.start + i])),
    );
  return (
    <g>
      <rect x={0} y={top} width={right} height={height} fill="#f8fafc" />
      <line className="grid" x1={0} x2={right} y1={top} y2={top} />
      {available ? (
        <>
          {[hi, (hi + lo) / 2, lo].map((v) => (
            <g key={v}>
              <line className="grid" x1={0} x2={right} y1={y(v)} y2={y(v)} />
              <text className="axislabel" x={right + 9} y={y(v) + 4}>
                {format(v)}
              </text>
            </g>
          ))}
          {layer.traces.map((trace, i) => (
            <StudyTrace key={i} trace={trace} {...project} y={y} />
          ))}
        </>
      ) : (
        <text className="axislabel" x={left} y={top + 58}>
          More candles needed for this indicator.
        </text>
      )}
      <text className="pane-legend" x={left} y={top + 16}>
        {layer.label}
        {layer.traces.map((t, i) => {
          const value = t.values[selectedIndex];
          return Number.isFinite(value) ? (
            <tspan key={i} dx={10} fill={t.color}>
              {format(value)}
            </tspan>
          ) : null;
        })}
      </text>
    </g>
  );
}

export function VolumeProfile({
  layer,
  right,
  top,
  bottom,
  y,
}: {
  layer: Layer;
  right: number;
  top: number;
  bottom: number;
  y: Project['y'];
}) {
  const bins = layer.profile?.bins ?? [];
  const max = Math.max(...bins.map((bin) => bin.volume), 0);
  if (!max) return null;
  return (
    <g>
      {bins.map((bin, i) => {
        const width = (bin.volume / max) * Math.min(125, right * 0.22);
        const start = Math.max(top, y(bin.high)),
          end = Math.min(bottom, y(bin.low));
        if (!width || end <= start) return null;
        return (
          <rect
            key={i}
            x={right - width}
            y={start}
            width={width}
            height={Math.max(1, end - start - 1)}
            fill={layer.profile?.color}
            opacity={bin.volume === max ? 0.36 : 0.17}
          >
            <title>
              {price(bin.low)}–{price(bin.high)} · Estimated volume {volume(bin.volume)}
            </title>
          </rect>
        );
      })}
    </g>
  );
}
