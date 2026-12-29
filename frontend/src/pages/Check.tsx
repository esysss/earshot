import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Check as Tick } from 'lucide-react';
import { clock, get, pct, send, useGet } from '../api';
import { go, Loading, PlayClip, Problem, Seg } from '../ui';

type Near = { text: string; audio_file_id: number | null; start: number; end_file_id: number; end: number } | null;
export type Diff = { kind: 'omitted' | 'added' | 'changed'; at: number; to: number; printed: string; heard: string; sure: boolean; second?: string; show_printed?: string; show_heard?: string };
type Queue = 'timing' | 'wording' | 'no_audio' | 'differs' | 'approved';
type Q = { queues: Record<Queue, number[]>; status: { match: number; differs: number; review: number }; flagged: Partial<Record<Queue, number>> };
type D = { id: number; chapter_id: number; chapter: string; page: number; text: string; original_text: string; edited: number; audio_file_id: number | null; start: number; end_file_id: number; end: number; confidence: number; timing_status: string;
  status: string | null; transcript: string; second_transcript: string | null; diffs: Diff[]; reasons: string[]; queue: Queue | null; decided_by: string | null; moved: boolean; before: Near; after: Near; files: { id: number; seq: number; duration: number }[] };
const TABS: [Queue, string][] = [['timing', 'Uncertain match'], ['wording', 'Unclear wording'], ['no_audio', 'No audio found'], ['differs', 'Narration differs'], ['approved', 'Approved by you']];
const EMPTY: Record<Queue, string> = { timing: 'Every uncertain match has been decided.', wording: 'No wording is left to decide.', no_audio: 'Every sentence has audio.', differs: 'No narration differences are known.', approved: 'You have not approved any sentence yet.' };
export const STATUS: Record<string, string> = { match: 'Verified match', differs: 'Narration differs from printed text', review: 'Requires manual review' };
export const say = (d: Diff, cut = false) => { const p = d.show_printed || d.printed, h = d.show_heard || d.heard;
  return d.kind === 'omitted' ? <>The page has “{p}”, which {cut ? 'was not recognised in this selection' : 'is not spoken'}</> : d.kind === 'added' ? <>The narrator adds “{h}”</> : <>The page has “{p}”, the narrator says “{h}”</>; };

export default function Check({ book, at }: { book: number; at: Queue | null }) {
  const q = useGet<Q>(`/api/books/${book}/review`);
  const [tab, setTab] = useState<Queue>(at ?? 'timing'); const [list, setList] = useState<number[]>(); const [i, setI] = useState(0);
  // The list stays fixed while you work through it, so an approved sentence does not shift the numbering.
  useEffect(() => { if (q.data && !list) setList(q.data.queues[tab]); }, [q.data, list, tab]);
  const pick = (t: Queue) => { setTab(t); setI(0); setList(q.data!.queues[t]); };
  if (!q.data) return q.error ? <Problem retry={q.reload}>{q.error}</Problem> : <Loading />;
  const c = q.data.queues, left = c.timing.length + c.wording.length + c.no_audio.length, id = list?.[i];
  return <>
    <a className="back" href={`#/import/${book}`}><ArrowLeft />Import details</a>
    <div className="head"><div><h1>Sentence review</h1><p className="muted">{left ? `${left} sentences need your ear. Nothing here counts as verified until you approve it.` : 'Nothing is waiting for you.'}</p></div></div>
    <Seg label="Sentences to show" value={tab} set={pick} options={TABS.map(([k, t]) => [k, `${t} (${c[k].length})`])} />
    {list && !list.length && <p className="muted pad">{EMPTY[tab]}</p>}
    {id && <>
      <div className="stepper"><button className="btn" disabled={!i} onClick={() => setI(i - 1)}><ArrowLeft />Previous</button><span data-testid="text-review-position">{i + 1} of {list!.length}</span>
        <button className="btn" disabled={i + 1 >= list!.length} onClick={() => setI(i + 1)} data-testid="button-review-next">Next<ArrowRight /></button></div>
      <One key={id} id={id} book={book} changed={q.reload} next={() => i + 1 < list!.length && setI(i + 1)} /></>}
  </>;
}

function Text({ d }: { d: D }) {   // mark printed words that take part in a difference
  const norm = (w: string) => w.split(/[-‐‑–—/…]+/).filter((x) => /[\p{L}\p{N}]/u.test(x)).length;
  let k = 0; const digits = /\d/.test(d.text);
  return <p className="serif truth" data-testid="text-review-original">{d.text.split(/(\s+)/).map((w, n) => { if (!w.trim()) return w; const a = k; k += norm(w); const hit = !digits && d.diffs.some((x) => x.at < x.to && a < x.to && k > x.at); return hit ? <mark key={n}>{w}</mark> : w; })}</p>;
}

function One({ id, book, changed, next }: { id: number; book: number; changed: () => void; next: () => void }) {
  const g = useGet<D>(`/api/sentences/${id}/review`); const d = g.data;
  const [err, setErr] = useState(''); const [busy, setBusy] = useState(false); const [said, setSaid] = useState<string>();
  const [t, setT] = useState<{ file: number; end2: number; a: number; b: number }>();
  useEffect(() => { if (d) { const near = d.before?.audio_file_id ? d.before : null; const f = d.audio_file_id ?? near?.end_file_id ?? d.files[0].id; const a = d.audio_file_id ? d.start : near?.end ?? 0;
    setT({ file: f, end2: d.audio_file_id ? d.end_file_id : f, a: +a.toFixed(2), b: +(d.audio_file_id ? d.end : a + 5).toFixed(2) }); setSaid(undefined); } }, [d]);
  if (!d || !t) return g.error ? <Problem retry={g.reload}>{g.error}</Problem> : <Loading />;
  const act = async (f: () => Promise<unknown>, go_ = false) => { setBusy(true); setErr(''); try { await f(); changed(); await g.reload(); if (go_) next(); } catch (e) { setErr((e as Error).message); } setBusy(false); };
  const timing = { file_id: t.file, start: t.a, end: t.b, end_file_id: t.end2 };
  const approve = (result: string, transcript?: string) => act(() => send('POST', `/api/sentences/${id}/approve`, { result, transcript, timing }), true);
  const cross = t.file !== t.end2, no = (f: number) => d.files.findIndex((x) => x.id === f) + 1, mine = d.decided_by === 'user';
  const around = (n: number) => `/api/audio/${t.file}/clip?start=${Math.max(0, t.a - n)}&end=${t.b + n}`;
  return <article className="review">
    <p className="muted">{d.chapter}, page {d.page}</p>
    <p className={`status ${d.status}`} data-testid="text-review-status">{STATUS[d.status ?? 'review']}{mine ? ', approved by you' : d.status === 'review' ? '' : ', decided automatically'}</p>
    {d.before && <p className="ctx serif">{d.before.text}</p>}<Text d={d} />{d.after && <p className="ctx serif">{d.after.text}</p>}
    {!!d.edited && <p className="muted small">You edited this text. The PDF has: {d.original_text}</p>}

    <h2>Listen</h2>
    <div className="listen">{cross ? <><span><PlayClip src={`/api/sentences/${id}/clip?v=${t.a}`} label="Play sentence" />Sentence</span><span><PlayClip src={`/api/sentences/${id}/clip?pad=10`} label="Play with ten seconds before and after" />With 10 s before and after</span></>
      : <><span><PlayClip src={`/api/audio/${t.file}/clip?start=${t.a}&end=${t.b}`} label="Play selection" />Selection</span><span><PlayClip src={around(4)} label="Play with four seconds before and after" />With 4 s before and after</span><span><PlayClip src={around(15)} label="Play with fifteen seconds before and after" />With 15 s before and after</span></>}</div>
    <Wave t={t} set={setT} files={d.files} />
    <p className="muted small">{d.audio_file_id ? `Match confidence ${pct(d.confidence)}. Automatic position ${d.moved ? 'changed by you' : `${clock(d.start, true)} in file ${no(d.audio_file_id)}`}.` : 'No position was found. The selection starts where the previous sentence ends.'}</p>

    {!!d.reasons.length && !mine && <><h2>Why it needs you</h2><ul className="errs why">{d.reasons.map((r) => <li key={r}>{r}</li>)}</ul></>}
    {!!d.diffs.length && <><h2>Wording</h2><ul className="errs why">{d.diffs.map((x, k) => <li key={k}>{say(x, d.status === 'review')}{x.sure ? '' : x.second !== undefined ? `. The second recogniser heard ${x.second ? `“${x.second}”` : 'nothing here'}` : ' (not confirmed)'}</li>)}</ul></>}
    {(d.transcript || d.second_transcript) && <dl className="heard"><dt>{mine ? 'Narration, as you approved it' : 'Narration as recognised'}</dt><dd className="serif">{d.transcript || 'Nothing recognised'}</dd>{d.second_transcript && !mine && <><dt>Second, independent recogniser</dt><dd className="serif">{d.second_transcript}</dd></>}</dl>}

    {err && <Problem>{err}</Problem>}
    {said === undefined ? <div className="acts decide">
      {mine ? <button className="btn" disabled={busy} onClick={() => act(() => send('POST', `/api/sentences/${id}/reopen`))} data-testid="button-reopen">Undo approval</button> : <>
        <button className="btn primary" disabled={busy} onClick={() => approve('match')} data-testid="button-approve"><Tick />Approve, same words as the page</button>
        <button className="btn" disabled={busy} onClick={() => setSaid(d.transcript || d.text)} data-testid="button-approve-differs">Approve, narrator differs</button></>}
      <button className="btn quiet" disabled={busy} onClick={() => act(() => send('PATCH', `/api/sentences/${id}`, { kind: 'excluded' }), true)}>Leave out of practice</button>
      <button className="btn quiet" onClick={() => go(`/review/${d.chapter_id}/${book}?at=${id}`)}>Open in chapter</button></div>
      : <form className="stack said" onSubmit={(e) => { e.preventDefault(); approve('differs', said); }}><label className="field">Write exactly what the narrator says<textarea className="serif" rows={3} autoFocus spellCheck={false} value={said} onChange={(e) => setSaid(e.target.value)} data-testid="input-narration" /></label>
        <p className="muted small">The page text stays the answer to type. This version is only shown for comparison.</p>
        <div className="acts"><button className="btn primary" disabled={busy || !said.trim()} data-testid="button-save-narration">Approve with this wording</button><button type="button" className="btn quiet" onClick={() => setSaid(undefined)}>Cancel</button></div></form>}
  </article>;
}

type T = { file: number; end2: number; a: number; b: number };
/** Waveform with draggable ends; shared by the review queue and the chapter editor. */
export function Wave({ t, set, files }: { t: T; set: (t: T) => void; files: { id: number }[] }) {
  const { file, end2, a, b } = t; const cross = end2 !== file;
  const [peaks, setPeaks] = useState<number[]>([]); const [win, setWin] = useState<[number, number]>([Math.max(0, a - 4), b + 4]);
  const svg = useRef<SVGSVGElement>(null); const grab = useRef<'a' | 'b' | null>(null);
  useEffect(() => { if (cross) return; let on = true; get<{ peaks: number[] }>(`/api/audio/${file}/peaks?start=${win[0]}&end=${win[1]}`).then((r) => on && setPeaks(r.peaks)).catch(() => on && setPeaks([])); return () => { on = false; }; }, [file, win, cross]);
  const x = (v: number) => ((v - win[0]) / (win[1] - win[0])) * 600;
  const time = (e: React.PointerEvent) => { const r = svg.current!.getBoundingClientRect(); return +(win[0] + ((e.clientX - r.left) / r.width) * (win[1] - win[0])).toFixed(2); };
  const drag = (e: React.PointerEvent) => { if (!grab.current) return; const v = time(e); set(grab.current === 'a' ? { ...t, a: Math.max(0, Math.min(v, b - 0.1)) } : { ...t, b: Math.max(v, a + 0.1) }); };
  const start = (e: React.PointerEvent) => { const v = time(e); grab.current = Math.abs(v - a) < Math.abs(v - b) ? 'a' : 'b'; svg.current!.setPointerCapture(e.pointerId); drag(e); };
  const centre = (from: number, to: number) => { const len = to - from > 0 && to - from < 60 ? to - from : 5; set({ ...t, a: from, b: +(from + len).toFixed(2) }); setWin([Math.max(0, from - 4), from + len + 4]); };
  const no = (f: number) => files.findIndex((k) => k.id === f) + 1;
  return <>
    {cross ? <p className="muted">This sentence runs from file {no(file)} into file {no(end2)}. <button className="link" onClick={() => set({ ...t, end2: file, b: a + 5 })}>Place it in one file</button></p>
      : <svg ref={svg} className="wave" viewBox="0 0 600 80" preserveAspectRatio="none" onPointerDown={start} onPointerMove={drag} onPointerUp={() => (grab.current = null)} role="img" aria-label="Waveform with start and end handles">
        <rect x={x(a)} width={Math.max(0, x(b) - x(a))} height="80" className="sel" />{peaks.map((p, k) => <rect key={k} x={(k * 600) / peaks.length} width={(600 / peaks.length) * 0.7} y={40 - p * 36} height={p * 72} className="pk" />)}
        <line x1={x(a)} x2={x(a)} y2="80" /><line x1={x(b)} x2={x(b)} y2="80" /></svg>}
    <div className="times"><label className="field">File<select value={file} onChange={(e) => set({ ...t, file: +e.target.value, end2: +e.target.value })}>{files.map((f, k) => <option key={f.id} value={f.id}>{k + 1}</option>)}</select></label>
      <label className="field">Start (seconds)<input type="number" step="0.05" min="0" value={a} onChange={(e) => set({ ...t, a: +e.target.value })} data-testid="input-start" /></label><label className="field">End (seconds)<input type="number" step="0.05" min="0" value={b} onChange={(e) => set({ ...t, b: +e.target.value })} data-testid="input-end" /></label>
      <button type="button" className="btn small" onClick={() => centre(a, b)}>Centre on start</button></div></>;
}
