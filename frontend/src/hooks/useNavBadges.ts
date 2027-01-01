import { useCallback, useEffect, useMemo, useState } from 'react';
import { useLocation } from 'react-router-dom';
import type { Alert, DashboardEvent } from '../types';
import { clearEvents, getAlerts, getEvents, getEventsCount } from '../services/api';
import { useDevices } from './useDevices';
import { useLuoghi } from './useLuoghi';
import { usePolling } from './usePolling';
import type { EventsScope } from './useScopedEvents';

interface NavBadges {
  alertCount: number;
  events: DashboardEvent[];
  eventsCount24h: number;
  scope: EventsScope;
  handleClearEvents: () => Promise<void>;
}

// Hook che espone contatori di alert ed eventi contestuali alla rotta corrente.
// - /                  → tutti i device
// - /luoghi/:luogoId   → device del luogo
// - /devices/:deviceId → singolo device
export function useNavBadges(): NavBadges {
  const location = useLocation();
  const { devices } = useDevices();
  const { luoghi } = useLuoghi();

  const deviceMatch = location.pathname.match(/^\/devices\/([^/]+)/);
  const luogoMatch = location.pathname.match(/^\/luoghi\/([^/]+)/);
  const deviceId = deviceMatch?.[1];
  const luogoId = luogoMatch?.[1];

  const scope = useMemo((): EventsScope => {
    if (deviceId) {
      const dev = devices.find((d) => d.id === deviceId);
      return { kind: 'device', deviceId, deviceName: dev?.name ?? deviceId };
    }
    if (luogoId) {
      const luogo = luoghi.find((l) => l.id === luogoId);
      const deviceIds = devices.filter((d) => d.luogo_id === luogoId).map((d) => d.id);
      return { kind: 'luogo', luogoName: luogo?.name ?? luogoId, deviceIds };
    }
    return { kind: 'all' };
  }, [deviceId, luogoId, devices, luoghi]);

  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [events, setEvents] = useState<DashboardEvent[]>([]);
  const [eventsCount24h, setEventsCount24h] = useState(0);

  // Alert: caricati tutti, poi contati lato client per contesto.
  const alertCount = useMemo(() => {
    if (deviceId) return alerts.filter((a) => a.device_id === deviceId).length;
    if (!luogoId) return alerts.length;
    const ids = new Set(devices.filter((d) => d.luogo_id === luogoId).map((d) => d.id));
    return alerts.filter((a) => ids.has(a.device_id)).length;
  }, [alerts, devices, deviceId, luogoId]);

  const load = useCallback(async () => {
    // Se una richiesta fallisce restano gli ultimi valori noti: azzerare il badge
    // farebbe credere che non ci siano alert.
    const keep = () => undefined;
    await Promise.all([
      getAlerts(true).then(setAlerts).catch(keep),
      getEvents(200, { deviceId, luogoId }).then(setEvents).catch(keep),
      getEventsCount({ deviceId, luogoId, sinceHours: 24 }).then(setEventsCount24h).catch(keep),
    ]);
  }, [deviceId, luogoId]);

  useEffect(() => {
    void load();
  }, [load]);
  usePolling(() => void load());

  const handleClearEvents = useCallback(async () => {
    await clearEvents({ deviceId, luogoId });
    setEvents([]);
    setEventsCount24h(0);
  }, [deviceId, luogoId]);

  return { alertCount, events, eventsCount24h, scope, handleClearEvents };
}
