import { useEffect, useState } from 'react';
import { getHistoryEnabled, updateHistoryEnabled } from '../services/api';

// Impostazione (solo admin): mostra o nasconde lo storico nel dettaglio device.
export function HistorySettings() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getHistoryEnabled()
      .then(setEnabled)
      .catch(() => setError('Impostazione non caricata: ricarica la pagina.'));
  }, []);

  const handleChange = async (next: boolean) => {
    setSaving(true);
    setError(null);
    try {
      await updateHistoryEnabled(next);
      setEnabled(next);
    } catch {
      setError('Salvataggio non riuscito.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-6 rounded-lg border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-700 dark:bg-gray-800 sm:p-6">
      <h2 className="text-lg font-semibold">Storico metriche</h2>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={enabled ?? false}
          disabled={enabled === null || saving}
          onChange={(e) => void handleChange(e.target.checked)}
        />
        Mostra lo storico nel dettaglio dei device
      </label>
      <p className="mt-2 text-xs text-gray-500 dark:text-gray-400">
        Vale per tutti gli utenti. Le metriche vengono raccolte anche quando è disattivato.
      </p>
      {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
    </div>
  );
}
