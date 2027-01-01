import { useState } from 'react';
import type { ComponentProps } from 'react';
import { useMetricTrend } from '../hooks/useMetricTrend';
import { MetricChart } from './MetricChart';

const RANGES = [
  { hours: 24, label: '24 ore' },
  { hours: 24 * 7, label: '7 giorni' },
  { hours: 24 * 30, label: '30 giorni' },
];

interface DeviceHistoryProps {
  deviceId: string;
  series: (Pick<ComponentProps<typeof MetricChart>, 'dataKey' | 'color' | 'unit'> & {
    label: string;
  })[];
}

// Storico delle metriche con intervallo selezionabile, un grafico per metrica.
export function DeviceHistory({ deviceId, series }: DeviceHistoryProps) {
  const [hours, setHours] = useState(RANGES[0].hours);
  const { points, error } = useMetricTrend(deviceId, hours);
  // Niente riquadri vuoti per i sensori assenti (es. ventola sui sistemi passivi).
  const visible = series.filter((s) => points?.some((p) => p[s.dataKey] != null));

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">Storico</h3>
        <div role="group" aria-label="Intervallo dello storico" className="flex gap-1">
          {RANGES.map((r) => (
            <button
              key={r.hours}
              onClick={() => setHours(r.hours)}
              aria-pressed={r.hours === hours}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                r.hours === hours
                  ? 'bg-blue-600 text-white'
                  : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-600 dark:hover:bg-gray-700'
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="mb-2 text-sm text-red-600">Storico non aggiornato: {error}</p>}
      {!points && !error && <p className="text-sm text-gray-500">Caricamento…</p>}
      {points && visible.length === 0 && (
        <p className="text-sm text-gray-500">Nessuna metrica raccolta in questo intervallo.</p>
      )}
      {points && visible.length > 0 && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((s) => (
            <MetricChart
              key={s.dataKey}
              title={s.label}
              metrics={points}
              dataKey={s.dataKey}
              color={s.color}
              unit={s.unit}
            />
          ))}
        </div>
      )}
    </section>
  );
}
