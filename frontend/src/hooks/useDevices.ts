import { useCallback, useEffect, useRef, useState } from 'react';
import type { Device } from '../types';
import { getDevices } from '../services/api';
import { usePolling } from './usePolling';

interface UseDevicesResult {
  devices: Device[];
  loading: boolean;
  error: string | null;
  reload: () => Promise<void>;
}

// Hook per caricare i device (opzionalmente filtrati per luogo), con aggiornamento
// automatico. `loading` vale solo per il primo caricamento: i successivi sono
// silenziosi, altrimenti la pagina verrebbe smontata insieme ai modali aperti.
export function useDevices(luogoId?: string): UseDevicesResult {
  const [devices, setDevices] = useState<Device[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Scarta le risposte superate (es. cambio di luogo con richiesta in corso).
  const lastRequest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++lastRequest.current;
    try {
      const data = await getDevices(luogoId);
      if (request !== lastRequest.current) return;
      setDevices(data);
      setError(null);
    } catch (err) {
      if (request !== lastRequest.current) return;
      setError((err as Error)?.message ?? 'Errore di rete');
    }
    setLoading(false);
  }, [luogoId]);

  usePolling(() => void reload());

  useEffect(() => {
    setLoading(true);
    setDevices([]);
    void reload();
    // Ricarica quando un device/luogo viene creato, modificato o eliminato.
    const onChange = () => void reload();
    window.addEventListener('devices:changed', onChange);
    return () => window.removeEventListener('devices:changed', onChange);
  }, [reload]);

  return { devices, loading, error, reload };
}
