import { useEffect, useState } from 'react';
import type { TelegramSettings as TelegramSettingsData } from '../types';
import {
  getTelegramSettings,
  sendTestNotification,
  updateTelegramSettings,
} from '../services/api';
import { CommandModal } from './CommandModal';

const inputClass =
  'mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm ' +
  'dark:border-gray-600 dark:bg-gray-700 dark:text-gray-100';
const secondaryButtonClass =
  'rounded-md border border-gray-300 px-4 py-2 text-sm font-medium hover:bg-gray-50 ' +
  'disabled:opacity-60 dark:border-gray-600 dark:hover:bg-gray-700';

// Impostazioni (solo admin) del bot Telegram che invia gli alert.
export function TelegramSettings() {
  const [saved, setSaved] = useState<TelegramSettingsData | null>(null);
  const [token, setToken] = useState('');
  const [chatId, setChatId] = useState('');
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    getTelegramSettings()
      .then((data) => {
        setSaved(data);
        setChatId(data.chat_id);
      })
      .catch(() =>
        setResult({ ok: false, text: 'Impostazioni non caricate: ricarica la pagina.' }),
      );
  }, []);

  const run = async (action: () => Promise<string>) => {
    setBusy(true);
    setResult(null);
    try {
      setResult({ ok: true, text: await action() });
    } catch (err) {
      const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })
        ?.response;
      const detail = response?.data?.detail;
      setResult({
        ok: false,
        text:
          typeof detail === 'string'
            ? detail
            : response?.status === 422
              ? 'Token o chat id non validi.'
              : 'Operazione non riuscita.',
      });
    } finally {
      setBusy(false);
    }
  };

  const save = (payload: { bot_token?: string; chat_id: string }, done: string) =>
    run(async () => {
      const data = await updateTelegramSettings(payload);
      setSaved(data);
      setChatId(data.chat_id);
      setToken('');
      return done;
    });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const newToken = token.trim();
    void save(
      { chat_id: chatId.trim(), ...(newToken && { bot_token: newToken }) },
      'Impostazioni salvate.',
    );
  };

  const active = Boolean(saved?.token_set && saved.chat_id);

  return (
    <div className="mt-6 rounded-lg border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-700 dark:bg-gray-800 sm:p-6">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Notifiche Telegram</h2>
        {saved && (
          <span className="text-xs font-medium uppercase tracking-wide text-gray-400">
            {active ? 'Attive' : 'Non attive'}
          </span>
        )}
      </div>
      <p className="mb-4 text-sm text-gray-500 dark:text-gray-400">
        Invia su Telegram gli alert nuovi e risolti. I device silenziati non inviano notifiche.
      </p>
      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <label className="block text-sm">
          <span className="text-gray-600 dark:text-gray-300">Token del bot</span>
          <input
            type="password"
            autoComplete="new-password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={saved?.token_set ? 'Già salvato: scrivi solo per cambiarlo' : 'Token da @BotFather'}
            required={saved?.token_set === false}
            className={inputClass}
          />
        </label>
        <label className="block text-sm">
          <span className="text-gray-600 dark:text-gray-300">Chat id</span>
          <input
            value={chatId}
            onChange={(e) => setChatId(e.target.value)}
            placeholder="Es. 123456789"
            required
            className={inputClass}
          />
        </label>
        <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
          {(saved?.token_set || saved?.chat_id) && (
            <button
              type="button"
              disabled={busy}
              onClick={() => setRemoving(true)}
              className={secondaryButtonClass}
            >
              Disattiva e rimuovi
            </button>
          )}
          <button
            type="button"
            disabled={busy || !active}
            onClick={() =>
              void run(async () => {
                await sendTestNotification();
                return 'Notifica inviata: controlla Telegram.';
              })
            }
            className={secondaryButtonClass}
          >
            Invia notifica di prova
          </button>
          <button
            type="submit"
            disabled={busy || !saved}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
          >
            Salva
          </button>
        </div>
      </form>
      {result && (
        <p role="status" className={`mt-2 text-sm ${result.ok ? 'text-green-600' : 'text-red-600'}`}>
          {result.text}
        </p>
      )}
      <CommandModal
        open={removing}
        title="Disattivare le notifiche Telegram?"
        description="Token e chat id verranno rimossi: per riattivarle andranno inseriti di nuovo."
        destructive
        confirmLabel="Disattiva"
        onConfirm={() => {
          setRemoving(false);
          void save({ bot_token: '', chat_id: '' }, 'Notifiche disattivate.');
        }}
        onCancel={() => setRemoving(false)}
      />
    </div>
  );
}
