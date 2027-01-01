import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Device } from '../types';
import { getDevices } from '../services/api';
import { useDevices } from './useDevices';

vi.mock('../services/api', () => ({ getDevices: vi.fn() }));
const mocked = vi.mocked(getDevices);
const dev = (id: string) => ({ id }) as Device;

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => {
  vi.useRealTimers();
  mocked.mockReset();
});

it('si aggiorna da solo senza tornare in caricamento e tiene i dati se fallisce', async () => {
  mocked.mockResolvedValueOnce([dev('a')]);
  const { result } = renderHook(() => useDevices());
  await waitFor(() => expect(result.current.loading).toBe(false));

  mocked.mockResolvedValueOnce([dev('a'), dev('b')]);
  act(() => void vi.advanceTimersByTime(60_000));
  expect(result.current.loading).toBe(false); // i modali aperti non vengono smontati
  await waitFor(() => expect(result.current.devices).toHaveLength(2));

  mocked.mockRejectedValueOnce(new Error('rete assente'));
  act(() => void vi.advanceTimersByTime(60_000));
  await waitFor(() => expect(result.current.error).toBe('rete assente'));
  expect(result.current.devices).toHaveLength(2);

  mocked.mockResolvedValueOnce([dev('a')]);
  act(() => void vi.advanceTimersByTime(60_000));
  await waitFor(() => expect(result.current.error).toBeNull());
});

it('ignora la risposta del luogo precedente se arriva in ritardo', async () => {
  let resolveOld: (d: Device[]) => void = () => undefined;
  mocked.mockReturnValueOnce(new Promise((r) => (resolveOld = r)));
  mocked.mockResolvedValueOnce([dev('nuovo')]);
  const { result, rerender } = renderHook(({ id }) => useDevices(id), {
    initialProps: { id: 'vecchio' },
  });
  rerender({ id: 'nuovo' });
  await waitFor(() => expect(result.current.devices).toEqual([dev('nuovo')]));
  await act(async () => resolveOld([dev('vecchio')]));
  expect(result.current.devices).toEqual([dev('nuovo')]);
});
