import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryView, validVisualSearch } from '../components/MemoryView';
import { APP } from '../appStrings';
import { BackendSessionClient, type StoredFrame } from '../services/backendServices';

const SID = '00000000-0000-4000-8000-000000000001';
const frame = (id: number, label: string): StoredFrame => ({
  id, sampled_at: '2026-11-28T10:00:0' + id + 'Z', width: 640, height: 360, objects: [{ label, confidence: 0.9, x1: 1, y1: 1, x2: 9, y2: 9 }],
  ocr_text: '', ocr_evidence: null,
} as unknown as StoredFrame);

function client(reply: (path: string) => Response) {
  const fetcher = vi.fn(async (input: RequestInfo | URL) => reply(String(input).replace(`/sessions/${SID}`, '')));
  return { client: new BackendSessionClient(SID, 't'.repeat(40), fetcher as unknown as typeof fetch), fetcher };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('appearance search in visual memory', () => {
  it('searches stored views by a description and lists them with their similarity', async () => {
    const { client: c, fetcher } = client(path => path.startsWith('/memory/visual')
      ? json({ answered: true, coverage: { stored_views: 2, embedded: 2, waiting: 0 },
               results: [{ frame_id: 2, similarity: 0.312, sampled_at: '2026-11-28T10:00:02Z', objects: ['chair'], ocr_text: '' }] })
      : json([]));
    render(<MemoryView a={APP.en} client={c} events={[]} frames={[frame(1, 'car'), frame(2, 'chair')]} questions={[]} onHistorical={() => {}}/>);
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'a red chair' } });
    fireEvent.click(screen.getByRole('button', { name: APP.en.findLooks }));
    await screen.findByText(/similarity 0\.312/);
    expect(String(fetcher.mock.calls[0][0])).toContain('/memory/visual?q=a%20red%20chair');
    expect(screen.getByText(/2\/2 saved views indexed/)).toBeTruthy();
  });

  it('says honestly when nothing clearly matches (never shows a guess)', async () => {
    const { client: c } = client(() => json({ answered: false, coverage: { stored_views: 3, embedded: 3, waiting: 0 },
      results: [{ frame_id: 1, similarity: 0.21, sampled_at: '2026-11-28T10:00:01Z', objects: [], ocr_text: '' }] }));
    render(<MemoryView a={APP.fr} client={c} events={[]} frames={[frame(1, 'car')]} questions={[]} onHistorical={() => {}}/>);
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'un cheval' } });
    fireEvent.click(screen.getByRole('button', { name: APP.fr.findLooks }));
    await screen.findByText(APP.fr.noLookalike);
    expect(screen.queryByText(/similarité 0\.210/)).toBeNull();
  });

  it('reports an unavailable feature without breaking the rest of the screen', async () => {
    const { client: c } = client(path => path.startsWith('/memory/visual') ? json({ detail: 'off' }, 503) : json([]));
    render(<MemoryView a={APP.ar} client={c} events={[]} frames={[]} questions={[]} onHistorical={() => {}}/>);
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'سيارة' } });
    fireEvent.click(screen.getByRole('button', { name: APP.ar.findLooks }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe(APP.ar.lookUnavailable));
  });

  it('validates responses', () => {
    expect(() => validVisualSearch({})).toThrow();
    expect(validVisualSearch({ coverage: { stored_views: 1, embedded: 0, waiting: 1 }, results: [{ frame_id: 'x' }] }).results).toEqual([]);
  });
});
