import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import type { Alert } from '../types';
import { StaleBanner } from '../components/StaleBanner';
import { useDevices } from '../hooks/useDevices';
import { usePolling } from '../hooks/usePolling';
import { getAlerts } from '../services/api';
import { formatDateTime } from '../utils/format';

const severityStyles: Record<string, string> = {
  info: 'border-blue-400 bg-blue-50 dark:bg-blue-900/20',
  warning: 'border-amber-400 bg-amber-50 dark:bg-amber-900/20',
  critical: 'border-red-400 bg-red-50 dark:bg-red-900/20',
};

// Pagina con l'elenco degli alert attivi.
export function AlertsPage() {
  const { devices } = useDevices();
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAlerts(await getAlerts(true));
      setError(null);
    } catch (err) {
      setError((err as Error)?.message ?? 'Errore');
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);
  usePolling(() => void load());

  if (!alerts) {
    return error ? (
      <p className="text-red-600">Errore: {error}</p>
    ) : (
      <p className="text-gray-500">Caricamento…</p>
    );
  }

  return (
    <div>
      <StaleBanner error={error} />
      <h1 className="mb-6 text-2xl font-bold">Alert attivi</h1>
      {alerts.length === 0 ? (
        <p className="text-sm text-gray-500">Nessun alert attivo. Tutto ok. ✅</p>
      ) : (
        <div className="space-y-3">
          {alerts.map((a) => (
            <div
              key={a.id}
              className={`rounded-lg border-l-4 p-4 ${
                severityStyles[a.severity] ?? severityStyles.warning
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="break-words font-semibold text-gray-900 dark:text-gray-100">
                  {a.type.toUpperCase()} ·{' '}
                  <Link to={`/devices/${a.device_id}`} className="hover:underline">
                    {devices.find((d) => d.id === a.device_id)?.name ?? a.device_id}
                  </Link>
                </span>
                <span className="text-xs uppercase text-gray-500">{a.severity}</span>
              </div>
              <p className="mt-1 text-sm text-gray-700 dark:text-gray-300">
                {a.message}
              </p>
              <p className="mt-1 text-xs text-gray-400">
                {formatDateTime(a.created_at)}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
