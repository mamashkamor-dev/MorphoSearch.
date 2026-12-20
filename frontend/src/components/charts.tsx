import { useId } from "react";

export interface Series {
  name: string;
  color: string;
  values: number[];
}

const WIDTH = 640;
const PAD = { top: 16, right: 16, bottom: 44, left: 52 };

// подбираем шаг оси (1, 2, 5, 10...), чтобы подписи были круглыми числами
function niceScale(value: number, count = 4): { top: number; ticks: number[] } {
  if (!(value > 0)) return { top: 1, ticks: [0, 0.25, 0.5, 0.75, 1] };
  const raw = value / count;
  const exponent = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = ([1, 2, 5, 10].find((s) => s * exponent >= raw) ?? 10) * exponent;
  const top = Math.ceil(value / step - 1e-9) * step;
  return { top, ticks: Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step) };
}

function Legend({ series }: { series: Series[] }) {
  return (
    <ul className="chart-legend">
      {series.map((s) => (
        <li key={s.name}>
          <span className="legend-swatch" style={{ background: s.color }} aria-hidden="true" />
          {s.name}
        </li>
      ))}
    </ul>
  );
}

export function BarChart({ title, categories, series, max, format, height = 240 }: {
  title: string;
  categories: string[];
  series: Series[];
  max?: number;
  format: (v: number) => string;
  height?: number;
}) {
  const titleId = useId();
  const { top, ticks } = max ? { top: max, ticks: [0, 0.25, 0.5, 0.75, 1].map((t) => t * max) } : niceScale(Math.max(0, ...series.flatMap((s) => s.values)));
  const plotW = WIDTH - PAD.left - PAD.right;
  const plotH = height - PAD.top - PAD.bottom;
  const groupW = plotW / categories.length;
  const barW = Math.min(26, (groupW - 16) / series.length);
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-labelledby={titleId}>
        <title id={titleId}>{title}</title>
        {ticks.map((tick) => {
          const y = PAD.top + plotH - (tick / top) * plotH;
          return (
            <g key={tick}>
              <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y} y2={y} className="chart-grid" />
              <text x={PAD.left - 8} y={y + 4} className="chart-tick" textAnchor="end">{format(tick)}</text>
            </g>
          );
        })}
        {categories.map((category, ci) => {
          const x0 = PAD.left + ci * groupW + (groupW - barW * series.length) / 2;
          return (
            <g key={category}>
              {series.map((s, si) => {
                const value = s.values[ci] ?? 0;
                const h = (Math.min(value, top) / top) * plotH;
                return (
                  <rect key={s.name} x={x0 + si * barW} y={PAD.top + plotH - h} width={barW - 3} height={h} fill={s.color} rx={2}>
                    <title>{`${s.name}, ${category}: ${format(value)}`}</title>
                  </rect>
                );
              })}
              <text x={PAD.left + ci * groupW + groupW / 2} y={height - PAD.bottom + 18} className="chart-label" textAnchor="middle">
                {category}
              </text>
            </g>
          );
        })}
        <line x1={PAD.left} x2={WIDTH - PAD.right} y1={PAD.top + plotH} y2={PAD.top + plotH} className="chart-axis" />
      </svg>
      <Legend series={series} />
    </figure>
  );
}

export function LineChart({ title, categories, series, format, yLabel, height = 240 }: {
  title: string;
  categories: string[];
  series: Series[];
  format: (v: number) => string;
  yLabel: string;
  height?: number;
}) {
  const titleId = useId();
  const { top, ticks } = niceScale(Math.max(0, ...series.flatMap((s) => s.values)));
  const inset = 40;
  const plotW = WIDTH - PAD.left - PAD.right - 2 * inset;
  const plotH = height - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + inset + (categories.length === 1 ? plotW / 2 : (i / (categories.length - 1)) * plotW);
  const y = (v: number) => PAD.top + plotH - (v / top) * plotH;
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-labelledby={titleId}>
        <title id={titleId}>{title}</title>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(tick)} y2={y(tick)} className="chart-grid" />
            <text x={PAD.left - 8} y={y(tick) + 4} className="chart-tick" textAnchor="end">{format(tick)}</text>
          </g>
        ))}
        <text x={14} y={PAD.top + plotH / 2} className="chart-tick" textAnchor="middle" transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}>{yLabel}</text>
        {categories.map((category, i) => (
          <text key={category} x={x(i)} y={height - PAD.bottom + 18} className="chart-label" textAnchor="middle">{category}</text>
        ))}
        {series.map((s) => (
          <g key={s.name}>
            <polyline fill="none" stroke={s.color} strokeWidth={2} points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} />
            {s.values.map((v, i) => (
              <circle key={i} cx={x(i)} cy={y(v)} r={3.5} fill={s.color}>
                <title>{`${s.name}, ${categories[i]}: ${format(v)}`}</title>
              </circle>
            ))}
          </g>
        ))}
        <line x1={PAD.left} x2={WIDTH - PAD.right} y1={PAD.top + plotH} y2={PAD.top + plotH} className="chart-axis" />
      </svg>
      <Legend series={series} />
    </figure>
  );
}

export const CONFIG_COLORS: Record<string, string> = {
  "surface/tfidf": "#A9B8C6",
  "surface/bm25": "#6E8499",
  "lemma/tfidf": "#7FB3A8",
  "lemma/bm25": "#245B78",
};
