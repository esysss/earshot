import { useEffect, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import { clock, pct, send, useGet } from '../api';
import { Dialog, Loading, PlayClip, Problem, Seg } from '../ui';
import { Wave } from './Check';

type S = { id: number; kind: string; page: number; text: string; original_text: string; edited: number; audio_file_id: number | null; start: number; end_file_id: number; end: number; confidence: number; status: string; file_seq: number | null };
type F = { id: number; filename: string; duration: number };
type Imp = { files: F[]; chapters: { id: number; title: string; audio: { audio_file_id: number; start: number; end: number }[] }[] };
const LABEL: Record<string, string> = { aligned: 'Matched', review: 'Check', unmatched: 'No audio', verified: 'Set by you' };

export default function Review({ chapter, book, from }: { chapter: number; book: number; from: string | null }) {
  const [filter, setFilter] = useState('all'); const [off, setOff] = useState(0); const [at, setAt] = useState(from); const [open, setOpen] = useState<number | null>(from ? +from : null); const [region, setRegion] = useState(false);
  const imp = useGet<Imp>(`/api/books/${book}/import`);
  const list = useGet<{ total: number; offset: number; items: S[] }>(`/api/chapters/${chapter}/sentences?filter=${filter}&offset=${off}&limit=50${at ? `&at=${at}` : ''}`);
  const d = list.data;
  useEffect(() => { if (at && d) document.getElementById(`s${at}`)?.scrollIntoView({ block: 'center' }); }, [!!d]);
  const ch = imp.data?.chapters.find((c) => c.id === chapter);
  const page = (n: number) => { setAt(null); setOff(n); scrollTo(0, 0); };
  return <>
    <a className="back" href={`#/import/${book}`}><ArrowLeft />Import details</a>
    <div className="head"><div><h1>{ch?.title ?? ' '}</h1><p className="muted">Compare the text with the sound. Changes are saved for this book only; the PDF and audio files stay as they are.</p></div><button className="btn" onClick={() => setRegion(true)} disabled={!ch}>Match chapter again</button></div>
    <Seg label="Show" value={filter} set={(v) => { setFilter(v); setAt(null); setOff(0); }} options={[['all', 'All'], ['flagged', 'To check'], ['edited', 'Edited text']]} />
    {list.error && <Problem retry={list.reload}>{list.error}</Problem>}{!d && !list.error && <Loading />}
    {d && !d.items.length && <p className="muted pad">{filter === 'flagged' ? 'Every sentence in this chapter is matched with confidence.' : 'Nothing here.'}</p>}
    <ol className="sents">{d?.items.map((s) => <li key={s.id} id={`s${s.id}`} className={`${s.status} ${s.kind}`}>
      <div className="line">{s.audio_file_id ? <PlayClip src={`/api/sentences/${s.id}/clip?v=${s.start}-${s.end}`} label="Play" /> : <span className="icon" />}
        <button className="serif st" onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}>{s.text}</button>
        <small className={`tag ${s.status}`}>{s.kind === 'heading' ? 'Heading' : s.kind === 'excluded' ? 'Left out' : LABEL[s.status] ?? '–'}</small></div>
      {open === s.id && imp.data && <Editor s={s} files={imp.data.files} chapter={chapter} saved={async (moved) => { await list.reload(); if (moved) setOpen(null); }} />}</li>)}</ol>
    {d && d.total > 50 && <div className="pager"><button className="btn" disabled={!d.offset} onClick={() => page(Math.max(0, d.offset - 50))}>Earlier</button><span>{d.offset + 1}–{Math.min(d.total, d.offset + 50)} of {d.total}</span><button className="btn" disabled={d.offset + 50 >= d.total} onClick={() => page(d.offset + 50)}>Later</button></div>}
    {region && ch && imp.data && <Region ch={ch} files={imp.data.files} close={() => setRegion(false)} done={() => { list.reload(); imp.reload(); }} />}
  </>;
}

function Editor({ s, files, chapter, saved }: { s: S; files: F[]; chapter: number; saved: (moved?: boolean) => void }) {
  const [text, setText] = useState(s.text); const [msg, setMsg] = useState(''); const [err, setErr] = useState('');
  const f0 = s.audio_file_id ?? files[0]?.id;
  const [t, setT] = useState({ file: f0, end2: s.end_file_id ?? f0, a: s.start ?? 0, b: s.end ?? 5 });
  const { file, end2, a, b } = t; const cross = end2 !== file;
  const run = async (f: () => Promise<unknown>, m: string, moved = false) => { setErr(''); setMsg(''); try { await f(); setMsg(m); saved(moved); } catch (e) { setErr((e as Error).message); } };
  return <div className="editor">
    <label className="field">Text<textarea className="serif" rows={3} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} /></label>
    <div className="acts"><button className="btn small" disabled={text === s.text || !text.trim()} onClick={() => run(() => send('PATCH', `/api/sentences/${s.id}`, { text }), 'Text saved')}>Save text</button>
      {s.edited ? <button className="btn small" onClick={() => { setText(s.original_text); run(() => send('PATCH', `/api/sentences/${s.id}`, { text: s.original_text }), 'PDF text restored'); }}>Restore PDF text</button> : null}
      <button className="btn small" onClick={() => run(() => send('PATCH', `/api/sentences/${s.id}`, { kind: s.kind === 'body' ? 'excluded' : 'body' }), 'Saved')}>{s.kind === 'body' ? 'Leave out of practice' : 'Use in practice'}</button>
      <button className="btn small" onClick={() => run(() => send('PATCH', `/api/chapters/${chapter}`, { first_sentence_id: s.id }), 'Chapter start moved', true)}>Chapter starts here</button></div>
    <Wave t={t} set={setT} files={files} />
    <div className="acts">{!cross && b > a && <PlayClip src={`/api/audio/${file}/clip?start=${a}&end=${b}`} label="Play selection" />}{!cross && <PlayClip src={`/api/audio/${file}/clip?start=${Math.max(0, a - 10)}&end=${b + 10}`} label="Play with ten seconds on each side" />}
      <small className="muted">Selection, then with 10 s on each side</small>
      <button className="btn primary small" data-testid="button-save-timing" onClick={() => run(() => send('PUT', `/api/sentences/${s.id}/timing`, { file_id: file, start: a, end: b, end_file_id: end2 }), 'Timing saved')}>{s.status === 'review' || s.status === 'unmatched' ? 'Confirm timing' : 'Save timing'}</button></div>
    <small className="muted">Page {s.page}. {s.audio_file_id ? `${clock(s.start, true)} in file ${s.file_seq}, match ${pct(s.confidence)}` : 'No matching narration found'}.</small>
    {msg && <small className="green" role="status">{msg}</small>}{err && <Problem>{err}</Problem>}
  </div>;
}

function Region({ ch, files, close, done }: { ch: Imp['chapters'][0]; files: F[]; close: () => void; done: () => void }) {
  const a = ch.audio[0], z = ch.audio.at(-1); const [msg, setMsg] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false);
  const secs = (v: string) => { const p = v.split(':').map(Number); return p.some(isNaN) ? NaN : p.reduce((x, y) => x * 60 + y, 0); };
  return <Dialog title="Match chapter again" close={close}><form className="stack" onSubmit={async (e) => {
    e.preventDefault(); const f = new FormData(e.currentTarget); const [s, t] = [secs(String(f.get('s'))), secs(String(f.get('t')))];
    if (isNaN(s) || isNaN(t)) { setErr('Write times as minutes:seconds, for example 12:30.'); return; }
    setBusy(true); setErr(''); try { const r = await send('POST', `/api/chapters/${ch.id}/realign`, { from_file: +f.get('f')!, from_time: s, to_file: +f.get('g')!, to_time: t }); setMsg(`${pct(r.match_rate)} of the sentences were found there.`); done(); } catch (x) { setErr((x as Error).message); } setBusy(false);
  }}><p className="muted">Tell Earshot where this chapter is spoken. Times you set by hand are kept.</p>
    {([['f', 's', 'Starts in file', a?.audio_file_id, a?.start], ['g', 't', 'Ends in file', z?.audio_file_id, z?.end]] as const).map(([n, m, l, fid, t]) => <div className="times" key={n}><label className="field">{l}<select name={n} defaultValue={fid}>{files.map((f, k) => <option key={f.id} value={f.id}>{k + 1}</option>)}</select></label><label className="field">at<input name={m} defaultValue={clock(t ?? 0)} /></label></div>)}
    {msg && <p className="green" role="status">{msg}</p>}{err && <Problem>{err}</Problem>}<button className="btn primary" disabled={busy}>{busy ? 'Matching' : 'Match again'}</button></form></Dialog>;
}
