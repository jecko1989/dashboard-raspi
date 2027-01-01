import { useEffect, useRef } from 'react';

// Intervallo di aggiornamento automatico (ms), allineato al ciclo dello scheduler.
const POLL_MS = 60_000;

// Richiama `callback` ogni minuto e quando la scheda torna in primo piano.
// Con la scheda nascosta non fa richieste.
export function usePolling(callback: () => void): void {
  const latest = useRef(callback);
  useEffect(() => {
    latest.current = callback;
  });

  useEffect(() => {
    const tick = () => {
      if (!document.hidden) latest.current();
    };
    const id = setInterval(tick, POLL_MS);
    document.addEventListener('visibilitychange', tick);
    return () => {
      clearInterval(id);
      document.removeEventListener('visibilitychange', tick);
    };
  }, []);
}
