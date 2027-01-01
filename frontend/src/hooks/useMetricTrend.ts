import { useCallback, useEffect, useRef, useState } from 'react';
import type { MetricTrendPoint } from '../types';
import { getMetricTrend } from '../services/api';
import { usePolling } from './usePolling';

interface UseMetricTrendResult {
  points: MetricTrendPoint[] | null;
  error: string | null;
}

// Hook per lo storico aggregato di un device sulle ultime `hours` ore.
export function useMetricTrend(deviceId: string, hours: number): UseMetricTrendResult {
  const [points, setPoints] = useState<MetricTrendPoint[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Scarta le risposte superate: 30 giorni puo' arrivare dopo 24 ore.
  const lastRequest = useRef(0);

  const load = useCallback(async () => {
    const request = ++lastRequest.current;
    try {
      const data = await getMetricTrend(deviceId, hours);
      if (request !== lastRequest.current) return;
      setPoints(data);
      setError(null);
    } catch (err) {
      if (request !== lastRequest.current) return;
      setError((err as Error)?.message ?? 'Errore di rete');
    }
  }, [deviceId, hours]);

  useEffect(() => {
    setPoints(null);
    void load();
  }, [load]);
  usePolling(() => void load());

  return { points, error };
}
