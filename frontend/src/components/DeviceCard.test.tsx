import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import type { Device } from '../types';
import { commandReboot } from '../services/api';
import { DeviceCard } from './DeviceCard';

vi.mock('../services/api', () => ({
  commandReboot: vi.fn(),
  commandShutdown: vi.fn(),
  commandUpdate: vi.fn(),
  getLatestMetric: vi.fn(),
}));

const auth = vi.hoisted(() => ({ isAdmin: true }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => auth }));

const device = {
  id: 'pi1', name: 'Pi 1', hostname: 'pi1', ip_vpn: '100.64.0.1', is_online: true, tags: [],
} as unknown as Device;

it.each([
  ['error', 'timeout SSH', 'Comando fallito: timeout SSH'],
  ['success', 'ok', 'Riavvio avviato'],
])('mostra il vero esito del comando (%s)', async (status, detail, expected) => {
  vi.mocked(commandReboot).mockResolvedValue({
    device_id: 'pi1', command: 'reboot', status, detail,
  } as Awaited<ReturnType<typeof commandReboot>>);
  render(<MemoryRouter><DeviceCard device={device} /></MemoryRouter>);
  fireEvent.click(screen.getByTitle('Riavvia'));
  fireEvent.click(screen.getByText('✓ Sì'));
  expect(await screen.findByText(expected)).toBeInTheDocument();
});

it('nasconde riavvio, spegnimento e aggiornamento ai non admin', () => {
  auth.isAdmin = false;
  render(<MemoryRouter><DeviceCard device={device} /></MemoryRouter>);
  expect(screen.queryByTitle('Riavvia')).toBeNull();
  expect(screen.queryByTitle('Spegni')).toBeNull();
  expect(screen.queryByTitle('Aggiorna pacchetti')).toBeNull();
});
