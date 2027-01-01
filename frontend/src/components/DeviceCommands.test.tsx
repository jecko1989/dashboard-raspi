import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { DeviceCommands } from './DeviceCommands';
import { DeviceServicesPanel } from './DeviceServicesPanel';

const auth = vi.hoisted(() => ({ isAdmin: false }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('./ShellModal', () => ({ ShellModal: () => null }));
vi.mock('../services/api', async (original) => ({
  ...(await original<typeof import('../services/api')>()),
  getAvailableServices: async () => ['tailscaled.service', 'mysterium-node.service'],
  getMystNodeInfo: async () => ({ docker: false }),
  getServices: async () => [{ name: 'ssh.service', active: true }],
}));

const COMANDI = ['Applica ventola', 'Exit node', '⬇️ Backup nodo', 'Ferma ssh.service', 'Riavvia ssh.service'];

const mostra = async () => {
  render(
    <>
      <DeviceCommands deviceId="pi" />
      <DeviceServicesPanel deviceId="pi" />
    </>,
  );
  await screen.findByRole('button', { name: 'Mostra log ssh.service' });
};

afterEach(cleanup);

describe('comandi remoti e ruolo admin', () => {
  it("mostra i comandi all'admin", async () => {
    auth.isAdmin = true;
    await mostra();
    for (const name of COMANDI) expect(await screen.findByRole('button', { name })).toBeTruthy();
  });

  it('li nasconde agli altri utenti, lasciando i log', async () => {
    auth.isAdmin = false;
    await mostra();
    for (const name of COMANDI) expect(screen.queryByRole('button', { name })).toBeNull();
  });
});
