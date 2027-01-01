import {
  Area,
  AreaChart,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
} from 'recharts';
import type { Metric, MetricTrendPoint } from '../types';
import { toUtcIso } from '../utils/format';

function formatCompactTooltipValue(value: number, unit?: string): string {
  const formatted = Number.isInteger(value) ? String(value) : value.toFixed(1);
  return `${formatted}${unit ?? ''}`;
}

const DAY_MS = 24 * 3600 * 1000;

function formatTime(ms: number, options: Intl.DateTimeFormatOptions): string {
  return new Date(ms).toLocaleString('it-IT', { timeZone: 'Europe/Rome', ...options });
}

const tooltipStyle = {
  contentStyle: {
    fontSize: 11,
    padding: '6px 8px',
    borderRadius: 8,
    border: '1px solid rgba(148, 163, 184, 0.28)',
    background: 'rgba(15, 23, 42, 0.92)',
    color: '#e5e7eb',
  },
  itemStyle: { color: '#e5e7eb', paddingTop: 0, paddingBottom: 0 },
  labelStyle: { color: '#94a3b8', fontSize: 10, marginBottom: 2 },
  wrapperStyle: { zIndex: 30 },
};

// Grafico a linea per una singola metrica nel tempo.
interface MetricChartProps {
  title?: string;
  metrics: (Metric | MetricTrendPoint)[];
  dataKey: Exclude<keyof MetricTrendPoint, 'collected_at'>;
  color: string;
  unit?: string;
  compact?: boolean;
}

export function MetricChart({
  title,
  metrics,
  dataKey,
  color,
  unit,
  compact = false,
}: MetricChartProps) {
  const points = metrics.map((m) => ({
    time: new Date(toUtcIso(m.collected_at)).getTime(),
    value: m[dataKey],
  }));
  const hasData = points.some((p) => p.value != null);

  if (compact) {
    if (!hasData) {
      return null;
    }
    const data = points.filter((p) => p.value != null);

    return (
      <div className="h-20 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 4, right: 0, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id={`trend-${String(dataKey)}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor={color} stopOpacity={0.22} />
                <stop offset="95%" stopColor={color} stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <Tooltip
              {...tooltipStyle}
              formatter={(v: number) => [formatCompactTooltipValue(v, unit), title ?? String(dataKey)]}
              labelFormatter={() => 'Trend recente'}
              cursor={{ stroke: color, strokeOpacity: 0.25, strokeWidth: 1 }}
            />
            <Area
              type="monotone"
              dataKey="value"
              stroke={color}
              fill={`url(#trend-${String(dataKey)})`}
              strokeWidth={1.75}
              dot={false}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    );
  }

  // Asse temporale reale: i periodi senza raccolte (device offline) restano buchi.
  const span = hasData ? points[points.length - 1].time - points[0].time : 0;
  const tick = (ms: number) =>
    formatTime(
      ms,
      span > DAY_MS * 1.1
        ? { day: '2-digit', month: '2-digit' }
        : { hour: '2-digit', minute: '2-digit' },
    );

  return (
    <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-700 dark:bg-gray-800">
      {title && (
        <h4 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-200">
          {title}
        </h4>
      )}
      {!hasData ? (
        <p className="py-8 text-center text-sm text-gray-400">Nessun dato</p>
      ) : (
        <div className="h-44 w-full sm:h-48">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 5, right: 10, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#88888822" />
              <XAxis
                dataKey="time"
                type="number"
                scale="time"
                domain={['dataMin', 'dataMax']}
                tickFormatter={tick}
                tick={{ fontSize: 10, fill: '#808a99' }}
                minTickGap={24}
              />
              <YAxis tick={{ fontSize: 10, fill: '#808a99' }} width={52} unit={unit} />
              <Tooltip
                {...tooltipStyle}
                formatter={(v: number) => [formatCompactTooltipValue(v, unit), title ?? String(dataKey)]}
                labelFormatter={(ms: number) =>
                  formatTime(ms, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
                }
              />
              <Line
                type="monotone"
                dataKey="value"
                stroke={color}
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
