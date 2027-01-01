import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { TelegramSettings } from './TelegramSettings';

const update = vi.hoisted(() => vi.fn(async () => ({ token_set: true, chat_id: '8' })));
vi.mock('../services/api', async (original) => ({
  ...(await original<typeof import('../services/api')>()),
  getTelegramSettings: async () => ({ token_set: true, chat_id: '7' }),
  updateTelegramSettings: update,
}));

afterEach(cleanup);

it('cambiando solo il chat id non tocca il token; la rimozione chiede conferma', async () => {
  render(<TelegramSettings />);
  fireEvent.change(await screen.findByDisplayValue('7'), { target: { value: ' 8 ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Salva' }));
  await waitFor(() => expect(update).toHaveBeenCalledWith({ chat_id: '8' }));
  await screen.findByText('Impostazioni salvate.');

  fireEvent.click(screen.getByRole('button', { name: 'Disattiva e rimuovi' }));
  expect(update).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button', { name: 'Disattiva' }));
  await waitFor(() => expect(update).toHaveBeenLastCalledWith({ bot_token: '', chat_id: '' }));
});
