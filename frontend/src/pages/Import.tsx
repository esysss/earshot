import { useRef, useState } from 'react';
import { ArrowDown, ArrowUp, Check, FileAudio, FileText, Trash2, TriangleAlert, Upload } from 'lucide-react';
import { clock, pct, send, uploadFile, useGet, type Job } from '../api';
import { Bar, Dialog, go, Loading, PlayClip, Problem } from '../ui';

type Span = { audio_file_id: number; start: number; end: number };
type F = { id: number; filename: string; size: number; codec: string | null; sample_rate: number; channels: number; bitrate: number; duration: number | null; status: string; error: string | null; words: number | null; matched_words: number | null; tag_seq: number | null; markers: { title: string; start: number }[]; chapters: { id: number; title: string; start: number; end: number }[] };
type Ch = { id: number; title: string; page_start: number; page_end: number; included: number; sentences: number; aligned: number; verified: number; review: number; unmatched: number; confidence: number | null; audio: Span[] };
type Gap = { file_id: number; end_file_id: number; start: number; end: number; words: number; excerpt: string; kind: string };
type PGap = { chapter_id: number; sentence_id: number; page: number; to_page: number; words: number; excerpt: string; included: number };
type R = { book: { id: number; title: string; status: string; verified_at: string | null }; document: { filename: string; pages: number | null; report: { issues: { detail: string }[]; dropped: Record<string, { count: number; examples: string[] }>; ocr_pages: number[] } | null } | null;
  files: F[]; chapters: Ch[]; coverage: { audio_only: Gap[]; pdf_only: PGap[]; pdf_words: number; pdf_matched: number } | null; wording: { match: number; differs: number; review: number }; checks: { ok: boolean; label: string; detail: string }[]; job: Job };
const DROPPED: Record<string, string> = { header_footer: 'running headers or watermarks', page_number: 'page numbers', footnote: 'footnote lines', ornament: 'ornaments' };
type Up = { name: string; p: number; state: string };

export default function Import({ id, changed }: { id: number; changed: () => void }) {
  const running = (r: R) => ['queued', 'running'].includes(r.job?.status ?? '');
  const [poll, setPoll] = useState(0);
  const d = useGet<R>(`/api/books/${id}/import?n=${poll}`, (r) => (running(r) ? 2500 : false));
  const last = useRef<R>(undefined); if (d.data) last.current = d.data;
  const r = last.current;
  const [ups, setUps] = useState<Up[]>([]); const [err, setErr] = useState(''); const [edit, setEdit] = useState<Ch>(); const [drag, setDrag] = useState(false);
  const pick = useRef<HTMLInputElement>(null);
  const refresh = () => { setPoll((x) => x + 1); changed(); };
  const act = async (m: string, p: string, b?: unknown) => { setErr(''); try { await send(m, p, b); refresh(); return true; } catch (e) { setErr((e as Error).message); return false; } };
  const add = async (list: FileList | File[]) => {
    const fs = [...list].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    setUps(fs.map((f) => ({ name: f.name, p: 0, state: '' })));
    const set = (k: number, u: Partial<Up>) => setUps((o) => o.map((x, j) => (j === k ? { ...x, ...u } : x)));
    for (let k = 0; k < fs.length; k++) {
      try { const j = await uploadFile(id, fs[k], (p) => set(k, { p })); set(k, { p: 1, state: j.duplicate_of ? `Same recording as ${j.duplicate_of}, not added` : 'Added' }); } catch (e) { set(k, { state: (e as Error).message }); }
    }
    refresh();
  };
  if (!r) return d.error ? <Problem retry={d.reload}>{d.error}</Problem> : <Loading />;
  const busy = running(r), cov = r.coverage;
  const move = (k: number, n: number) => { const ids = r.files.map((f) => f.id); [ids[k], ids[k + n]] = [ids[k + n], ids[k]]; act('PUT', `/api/books/${id}/order`, { ids }); };
  const inc = r.chapters.filter((c) => c.included), flagged = inc.reduce((a, c) => a + (c.review || 0) + (c.unmatched || 0), 0);
  const total = r.files.reduce((a, f) => a + (f.duration || 0), 0);
  const chapterNo = new Map(inc.map((c, k) => [c.id, k]));
  const uploading = ups.some((u) => !u.state);
  return <>
    <div className="head"><div><h1>{r.book.title}</h1><p className="muted">{r.book.verified_at ? 'Import confirmed' : cov ? 'Check the match, then confirm it' : 'Add the PDF and every audiobook file'}</p></div>
      {cov && !busy && <div className="acts"><button className="btn" onClick={() => act('POST', `/api/books/${id}/process`)}>Match again</button>
        {r.book.verified_at ? <button className="btn primary" onClick={() => go(`/book/${id}`)}>Start practising</button> : <button className="btn primary" data-testid="button-confirm" onClick={() => act('POST', `/api/books/${id}/verify`)}>Confirm import</button>}</div>}</div>
    {err && <Problem>{err}</Problem>}
    {busy && <section className="job"><b>{r.job!.message || 'Waiting to start'}</b><Bar value={r.job!.progress} label="Import progress" /><p className="muted">{pct(r.job!.progress)}. You can close this page; the import continues on the server. Long audiobooks take a while the first time.</p></section>}
    {r.job?.status === 'failed' && <Problem retry={() => act('POST', `/api/books/${id}/process`)}>The import stopped: {r.job.error}</Problem>}
    {!cov && !busy && <section>
      <div className={`drop ${drag ? 'over' : ''}`} onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}>
        <Upload aria-hidden /><b>Drop the PDF and all audio files here</b><p className="muted">M4B, M4A, MP3 and other common formats. Files may cut across chapters.</p>
        <button className="btn" onClick={() => pick.current?.click()} disabled={uploading}>Choose files</button><input ref={pick} hidden type="file" multiple accept=".pdf,.m4b,.m4a,.mp3,.aac,.flac,.ogg,.opus,.wav" onChange={(e) => e.target.files && add(e.target.files)} /></div>
      {ups.map((u) => <div className="up" key={u.name}><span>{u.name}</span>{u.state ? <small>{u.state}</small> : <Bar value={u.p} label={u.name} />}</div>)}
      <ul className="filelist">{r.document && <li><FileText /><span>{r.document.filename}</span></li>}{r.files.map((f) => <li key={f.id}><FileAudio /><span>{f.filename}</span>{f.error && <small className="red">{f.error}</small>}<button className="icon" aria-label={`Remove ${f.filename}`} onClick={() => act('DELETE', `/api/audio/${f.id}`)}><Trash2 /></button></li>)}</ul>
      <button className="btn primary" disabled={!r.document || !r.files.length || uploading} onClick={() => act('POST', `/api/books/${id}/process`)}>Import {r.files.length || ''} audio {r.files.length === 1 ? 'file' : 'files'}</button></section>}
    {cov && <>
      <section><h2>Checks</h2><ul className="checks">{r.checks.map((c) => <li key={c.label} className={c.ok ? 'ok' : 'warn'}>{c.ok ? <Check aria-label="Passed" /> : <TriangleAlert aria-label="Needs a look" />}<span>{c.label}{c.detail && <small>{c.detail}</small>}</span></li>)}</ul></section>
      <section><h2>Printed text and narration</h2><dl className="three"><div><dt>Verified match</dt><dd>{r.wording.match.toLocaleString()}</dd></div><div><dt>Narration differs from printed text</dt><dd>{r.wording.differs.toLocaleString()}</dd></div><div><dt>Requires manual review</dt><dd>{r.wording.review.toLocaleString()}</dd></div></dl>
        <a className={`btn ${r.wording.review ? 'primary' : ''}`} href={`#/check/${id}`} data-testid="link-review">{r.wording.review ? `Review ${r.wording.review} sentences` : 'Open sentence review'}</a></section>
      <section><h2>Where each chapter is spoken</h2><p className="muted">Each line is one audio file. Colours change where a new chapter begins, based on the spoken words.</p>
        <div className="map">{r.files.map((f, k) => <div key={f.id}><span>{k + 1}</span><div style={{ width: `${((f.duration || 0) / Math.max(...r.files.map((x) => x.duration || 1))) * 100}%` }}>
          {f.chapters.filter((c) => chapterNo.has(c.id)).map((c) => <button key={c.id} className={`c${chapterNo.get(c.id)! % 2}`} style={{ left: `${(c.start / f.duration!) * 100}%`, width: `${((c.end - c.start) / f.duration!) * 100}%` }} title={`${c.title}: ${clock(c.start)} to ${clock(c.end)}`} onClick={() => go(`/review/${c.id}/${id}`)}><em>{c.title}</em></button>)}</div></div>)}</div></section>
      <section><h2>Chapters</h2><div className="scroll"><table><thead><tr><th>Use</th><th>Chapter</th><th>Pages</th><th>Audio</th><th className="n">Sentences</th><th className="n">To check</th><th className="n">Match</th><th /></tr></thead>
        <tbody>{r.chapters.map((c) => { const a = c.audio[0], z = c.audio.at(-1), no = (x?: Span) => r.files.findIndex((f) => f.id === x?.audio_file_id) + 1; return <tr key={c.id} className={c.included ? '' : 'off'}>
          <td><input type="checkbox" checked={!!c.included} aria-label={`Use ${c.title}`} onChange={(e) => act('PATCH', `/api/chapters/${c.id}`, { included: e.target.checked })} /></td>
          <td><button className="link" onClick={() => setEdit(c)} title="Rename">{c.title}</button></td><td className="nowrap">{c.page_start}–{c.page_end}</td>
          <td className="nowrap">{a ? <>File {no(a)}, {clock(a.start)} to {no(z) !== no(a) && `file ${no(z)}, `}{clock(z!.end)}</> : 'Not found'}</td><td className="n">{c.sentences}</td>
          <td className="n">{(c.review || 0) + (c.unmatched || 0)}</td><td className="n">{pct(c.confidence, 1)}</td><td><a href={`#/review/${c.id}/${id}`}>Text and timing</a></td></tr>; })}</tbody></table></div>
        {flagged > 0 && <p className="muted">{flagged} sentences have an uncertain position. Those without audio stay out of practice until you set their time.</p>}</section>
      {(cov.audio_only.length > 0 || cov.pdf_only.some((g) => g.included)) && <section><h2>Passages without a partner</h2>
        <ul className="gaps">{cov.audio_only.map((g, k) => <li key={k}><PlayClip src={`/api/audio/${g.file_id}/clip?start=${g.start}&end=${g.end_file_id === g.file_id ? Math.min(g.end + 1, g.start + 290) : g.start + 30}`} label="Play this passage" /><div><b>{g.kind === 'duplicate' ? 'Spoken twice' : 'Spoken, not in the PDF'}</b><p>“{g.excerpt} …”</p><small>File {r.files.findIndex((f) => f.id === g.file_id) + 1} at {clock(g.start)}, {g.words} words</small></div></li>)}
          {cov.pdf_only.filter((g) => g.included).map((g, k) => <li key={`p${k}`}><FileText aria-hidden /><div><b>In the PDF, not spoken</b><p>“{g.excerpt} …”</p><small>Page {g.page}, {g.words} words. <a href={`#/review/${g.chapter_id}/${id}?at=${g.sentence_id}`}>Open</a></small></div></li>)}</ul></section>}
      <section><h2>Audio files</h2><div className="acts"><button className="btn small" onClick={() => act('PUT', `/api/books/${id}/order`, { by: 'name' })}>Order by file name</button><button className="btn small" onClick={() => act('PUT', `/api/books/${id}/order`, { by: 'content' })}>Order by spoken text</button></div>
        <div className="scroll"><table><thead><tr><th>#</th><th>File</th><th>Format</th><th className="n">Length</th><th className="n">Track tag</th><th className="n">Markers</th><th className="n">Words matched</th><th>Chapters</th><th>Move</th></tr></thead>
          <tbody>{r.files.map((f, k) => <tr key={f.id}><td>{k + 1}</td><td>{f.filename}{f.error && <small className="red">{f.error}</small>}</td><td className="nowrap">{f.codec?.toUpperCase()} {f.sample_rate / 1000} kHz</td><td className="n">{clock(f.duration || 0)}</td><td className="n">{f.tag_seq ?? '–'}</td><td className="n">{f.markers.length || 'None'}</td><td className="n">{f.words ? pct((f.matched_words || 0) / f.words, 1) : '–'}</td>
            <td>{f.chapters.filter((c) => chapterNo.has(c.id)).map((c) => c.title.split(/[:/]/)[0]).join(', ')}</td><td className="nowrap"><button className="icon" disabled={!k} aria-label="Move up" onClick={() => move(k, -1)}><ArrowUp /></button><button className="icon" disabled={k === r.files.length - 1} aria-label="Move down" onClick={() => move(k, 1)}><ArrowDown /></button></td></tr>)}</tbody></table></div>
        <p className="muted">{r.files.length} files, {clock(total)} in total. After changing the order, use “Match again”.</p></section>
      {r.document?.report && <section><h2>PDF text</h2><p className="muted">{r.document.filename}, {r.document.pages} pages{r.document.report.ocr_pages.length ? `, ${r.document.report.ocr_pages.length} read with OCR` : ', read from its text layer'}. {pct(cov.pdf_matched / cov.pdf_words, 1)} of its words were heard in the audio.</p>
        <ul className="plain">{r.document.report.issues.map((x) => <li key={x.detail}>{x.detail}</li>)}{Object.entries(r.document.report.dropped).map(([k, v]) => <li key={k}><details><summary>{v.count} {DROPPED[k] ?? k} left out of the sentences</summary>{v.examples.map((x) => <p className="muted" key={x}>{x}</p>)}</details></li>)}</ul></section>}
    </>}
    {edit && <Dialog title="Rename chapter" close={() => setEdit(undefined)}><form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await act('PATCH', `/api/chapters/${edit.id}`, { title: new FormData(e.currentTarget).get('t') })) setEdit(undefined); }}><label className="field">Title<input name="t" defaultValue={edit.title} required /></label><button className="btn primary">Save title</button></form></Dialog>}
  </>;
}
