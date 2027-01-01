// Helper per la shell web: apertura del WebSocket autenticato.
// I WebSocket del browser non inviano l'header Authorization: il JWT viaggia come
// sotto-protocollo (Sec-WebSocket-Protocol). Non va messo nell'URL, che finisce
// in chiaro nei log di nginx e uvicorn.
import { TOKEN_KEY } from './api';

// Deriva l'URL WebSocket dall'host corrente della pagina (LAN, Tailscale, localhost).
// In questo modo il WebSocket funziona su qualsiasi indirizzo senza configurazione.
function wsOrigin(): string {
  const explicit = import.meta.env.VITE_API_WS_URL as string | undefined;
  if (explicit) return explicit.replace(/\/$/, '');
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}`;
}

export interface ShellSocketOptions {
  cols?: number;
  rows?: number;
}

// Apre il WebSocket della shell di un device con le dimensioni indicate.
export function openShellSocket(
  deviceId: string,
  opts: ShellSocketOptions = {},
): WebSocket {
  const token = localStorage.getItem(TOKEN_KEY) ?? '';
  const params = new URLSearchParams();
  if (opts.cols) params.set('cols', String(opts.cols));
  if (opts.rows) params.set('rows', String(opts.rows));
  const url = `${wsOrigin()}/api/ws/devices/${encodeURIComponent(deviceId)}/shell?${params.toString()}`;
  return new WebSocket(url, ['bearer', token]);
}
