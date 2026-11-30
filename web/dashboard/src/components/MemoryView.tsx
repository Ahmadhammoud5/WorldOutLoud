import { useEffect, useState } from 'react';
import type { BackendSessionClient, StoredFrame } from '../services/backendServices';
import type { CameraFeedFrame, Question } from '../models/types';
import type { AppStrings } from '../appStrings';
import { CameraFrameImage } from './CameraFrameImage';
import { Icon } from './Icons';

/** A remembered sign (GET /sessions/{id}/events): actual OCR memory of this session only. */
export interface SignEvent {
  id: number; frame_id: number | null; text: string; kind: string; confidence: number; language: string | null;
  door: string; room_numbers: string[]; first_seen: string; last_seen: string;
}
export function validEvents(rows: unknown): SignEvent[] {
  if (!Array.isArray(rows)) throw new Error('Invalid memory response.');
  return rows.filter((row): row is SignEvent => !!row && typeof row === 'object' && Number.isSafeInteger((row as SignEvent).id)
    && typeof (row as SignEvent).text === 'string' && Number.isFinite(Date.parse((row as SignEvent).last_seen)));
}
/** GET /memory/visual or /frames/{id}/similar: stored views ranked by appearance (no pixels, no vectors). */
export interface VisualMatch { frame_id: number; similarity: number; sampled_at: string; objects: string[]; ocr_text: string }
export interface VisualSearch { results: VisualMatch[]; answered: boolean; coverage: { stored_views: number; embedded: number; waiting: number } }
export function validVisualSearch(value: unknown): VisualSearch {
  const data = value as VisualSearch;
  if (!data || !Array.isArray(data.results) || !data.coverage) throw new Error('Invalid appearance search response.');
  return { answered: data.answered !== false, coverage: data.coverage,
    results: data.results.filter(r => Number.isSafeInteger(r?.frame_id) && Number.isFinite(r?.similarity) && Number.isFinite(Date.parse(r?.sampled_at))) };
}
const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

export interface MemoryViewProps {
  a: AppStrings; client?: BackendSessionClient; events: SignEvent[]; frames: StoredFrame[]; questions: Question[];
  historical?: number; onHistorical: (frameId: number | undefined) => void; headingRef?: React.Ref<HTMLHeadingElement>;
}

/** Visual memory for the user (ask by voice) and a sighted supervisor (lists). Nothing here is sample data. */
export function MemoryView({ a, client, events, frames, questions, historical, onHistorical, headingRef }: MemoryViewProps) {
  const [search, setSearch] = useState(''), [selected, setSelected] = useState<StoredFrame>(), [preview, setPreview] = useState<CameraFeedFrame>();
  const [error, setError] = useState('');
  const query = search.trim().toLowerCase();
  const signs = events.filter(e => !query || e.text.toLowerCase().includes(query));
  const views = frames.filter(f => !query || `${f.ocr_text} ${f.objects.map(o => o.label).join(' ')}`.toLowerCase().includes(query));
  useEffect(() => {
    setPreview(undefined); setError('');
    if (!client || !selected) return;
    const abort = new AbortController();
    client.request(`/frames/${selected.id}/image`, abort.signal).then(r => r.blob()).then(jpeg => {
      if (!abort.signal.aborted) setPreview({ id: String(selected.id), sequence: selected.id, receivedAt: selected.sampled_at, jpeg });
    }).catch(e => { if (!abort.signal.aborted) setError(e instanceof Error ? e.message : 'Image unavailable'); });
    return () => abort.abort();
  }, [client, selected]);
  useEffect(() => { if (!client) setSelected(undefined); }, [client]);
  const show = (frameId: number | null) => { const frame = frames.find(f => f.id === frameId); if (frame) setSelected(frame); };
  // Appearance search (image embeddings of stored views; GET /memory/visual, /frames/{id}/similar). Similarity only
  // proposes views: the supervisor (or Qwen, for spoken questions) judges what the image really shows.
  const [looks, setLooks] = useState<VisualSearch>(), [looking, setLooking] = useState(false);
  const lookFor = async (path: string) => {
    if (!client) return;
    setLooking(true); setError('');
    try { setLooks(validVisualSearch(await (await client.request(path, new AbortController().signal)).json())); }
    catch (e) { setLooks(undefined); setError((e as { status?: number })?.status === 503 ? a.lookUnavailable : e instanceof Error && e.message ? e.message : a.lookUnavailable); }
    finally { setLooking(false); }
  };

  return <article className="wl-page" aria-labelledby="wl-memory-title">
    <h1 id="wl-memory-title" tabIndex={-1} ref={headingRef}>{a.memoryTitle}</h1>
    <p className="wl-lead">{a.memoryIntro}</p>
    {!client ? <p className="wl-card wl-empty-card">{a.memoryIdle}</p> : <>
      {historical !== undefined && <p className="wl-note" role="status">{a.historicalNote}
        <button className="wl-button" onClick={() => onHistorical(undefined)}>{a.useCurrent}</button></p>}
      <label className="wl-search"><span>{a.search}</span><input type="search" value={search} onChange={e => setSearch(e.target.value)}/></label>
      <div className="wl-actions">
        <button className="wl-button" disabled={!search.trim() || looking}
          onClick={() => lookFor(`/memory/visual?q=${encodeURIComponent(search.trim())}`)}>{a.findLooks}</button>
      </div>
      {looks && <section className="wl-card" aria-labelledby="wl-looks-title" aria-live="polite">
        <h2 id="wl-looks-title">{a.looksLike} <span className="wl-count">{looks.answered ? looks.results.length : 0}</span></h2>
        <p className="wl-muted">{looks.coverage.embedded}/{looks.coverage.stored_views} {a.indexed}</p>
        {!looks.answered || looks.results.length === 0 ? <p className="wl-muted">{a.noLookalike}</p> :
          <ol className="wl-frames">{looks.results.map(r => <li key={r.frame_id}>
            <button className="wl-link" disabled={!frames.some(f => f.id === r.frame_id)} onClick={() => show(r.frame_id)}>{time(r.sampled_at)}</button>
            <span>{a.similarity} {r.similarity.toFixed(3)} · {r.objects.join(', ') || '—'}{r.ocr_text ? ` · “${r.ocr_text}”` : ''}</span>
          </li>)}</ol>}
      </section>}
      {error && <p className="wl-error" role="alert">{error}</p>}
      <div className="wl-memory-grid">
        <section className="wl-card" aria-labelledby="wl-signs-title">
          <h2 id="wl-signs-title">{a.signs} <span className="wl-count">{signs.length}</span></h2>
          {signs.length === 0 ? <p className="wl-muted">{a.noSigns}</p> :
            <ol className="wl-signs">{signs.map(e => <li key={e.id}>
              <p className="wl-sign-text" lang={e.language ?? undefined} dir="auto">{e.text}</p>
              <p className="wl-muted">{time(e.last_seen)}{e.door === 'text_on_door' ? ` · ${a.onDoor}` : e.door === 'door_in_view' ? ` · ${a.nearDoor}` : ''} · OCR {Math.round(e.confidence * 100)}%</p>
              {e.frame_id !== null && frames.some(f => f.id === e.frame_id) &&
                <button className="wl-link" onClick={() => show(e.frame_id)}>{a.viewImage}<span className="wl-visually-hidden">: {e.text}</span></button>}
            </li>)}</ol>}
        </section>
        <section className="wl-card" aria-labelledby="wl-views-title">
          <h2 id="wl-views-title">{a.framesTitle} <span className="wl-count">{views.length}</span></h2>
          {views.length === 0 ? <p className="wl-muted">{a.noFrames}</p> :
            <ul className="wl-frames">{views.map(f => <li key={f.id}>
              <button className="wl-link" aria-pressed={selected?.id === f.id} onClick={() => setSelected(f)}>{time(f.sampled_at)}</button>
              <span>{f.objects.map(o => o.label).join(', ') || '—'}{f.ocr_text ? ` · “${f.ocr_text}”` : ''}</span>
            </li>)}</ul>}
        </section>
      </div>
      {selected && <section className="wl-card" aria-labelledby="wl-selected-title">
        <h2 id="wl-selected-title">{a.framesTitle}: {time(selected.sampled_at)}</h2>
        {preview && <div className="wl-stored" style={{ aspectRatio: `${selected.width}/${selected.height}` }}>
          <CameraFrameImage frame={preview} description={`Stored view ${selected.id} (faces covered)`}/>
          <svg viewBox={`0 0 ${selected.width} ${selected.height}`} aria-hidden="true">
            {selected.objects.map((o, index) => <g key={index}><rect x={o.x1} y={o.y1} width={o.x2 - o.x1} height={o.y2 - o.y1} fill="none" stroke="#00ff88" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
              <text x={o.x1} y={Math.max(18, o.y1 - 5)} fill="#fff" stroke="#111" strokeWidth="3" paintOrder="stroke" fontSize="18">{o.label} {(o.confidence * 100).toFixed(0)}%</text></g>)}
            {selected.ocr_evidence?.lines.map((value, index) => {
              const line = value as { coordinates?: number[][] };
              return Array.isArray(line?.coordinates) && line.coordinates.length === 4 && line.coordinates.every(point => point.length === 2 && point.every(Number.isFinite)) ?
                <polygon key={index} points={line.coordinates.map(point => point.join(',')).join(' ')} fill="none" stroke="#ffd166" strokeWidth="2" vectorEffect="non-scaling-stroke"/> : null;
            })}
          </svg>
        </div>}
        <p className="wl-muted">{selected.objects.map(o => `${o.label} ${(100 * o.confidence).toFixed(0)}%`).join(', ') || '—'}{selected.ocr_text ? ` · “${selected.ocr_text}”` : ''}</p>
        <div className="wl-actions">
          <button className="wl-button wl-primary" disabled={!preview} onClick={() => onHistorical(selected.id)}><Icon name="mic"/>{a.askAbout}</button>
          <button className="wl-button" disabled={looking} onClick={() => lookFor(`/frames/${selected.id}/similar`)}>{a.similarViews}</button>
        </div>
        <details><summary>Stored evidence and coordinates</summary><pre className="wl-pre">{JSON.stringify({ objects: selected.objects, ocr: selected.ocr_evidence }, null, 2)}</pre></details>
      </section>}
      <section className="wl-card" aria-labelledby="wl-questions-title">
        <h2 id="wl-questions-title">{a.questions} <span className="wl-count">{questions.length}</span></h2>
        {questions.length === 0 ? <p className="wl-muted">{a.noQuestions}</p> :
          <ol className="wl-qa">{questions.map(q => <li key={q.id} lang={q.language ?? undefined} dir="auto">
            <p className="wl-q">{q.question}</p><p>{q.answer}</p>
            <p className="wl-muted">{new Date(q.timestamp).toLocaleTimeString()} · {q.evidenceMode === 'historical' ? 'saved view' : 'live view'}</p>
          </li>)}</ol>}
      </section>
    </>}
  </article>;
}
