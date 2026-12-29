import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Loader2, Pause, Play, Repeat, RotateCcw, Settings as Cog, Volume2, X } from 'lucide-react';
import { blob, get, pct, send, today, type Prefs, type Result } from '../api';
import { Bar, go, Loading, Problem } from '../ui';
import { combo, showKey } from './Settings';
import { say } from './Check';

type Q = { id: number; status: string | null };
type Start = { session_id: number | null; queue: Q[]; index: number; draft: string; book: { title: string } };
type Info = { id: number; chapter_id: number; chapter: string; page: number; words: number; duration: number; uncertain: boolean; wording: { status: string; omitted: number; added: number; changed: number } | null; phrases: [number, number][] };
type Loaded = { info: Info; url: string };
type P = { book: number; chapter: number | null; mode: string; limit: number; maxWords: number; prefs: Prefs; save: (p: Partial<Prefs>) => void };
const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5];
const many = (n: number, t: string) => `${n} ${n === 1 ? 'word or phrase' : 'words or phrases'} ${t}`;
/** Counts only: which words differ is not shown before an answer. */
const hint = (w: NonNullable<Info['wording']>) => {
  const p = [w.omitted && many(w.omitted, 'on the page not spoken'), w.added && many(w.added, 'spoken but not on the page'), w.changed && many(w.changed, 'spoken differently')].filter(Boolean).join(', ');
  return w.status === 'differs' ? `The narrator departs from the printed text here: ${p}. The printed text is the answer.` : `The narrator may depart from the printed text here: ${p}. This has not been confirmed. The printed text is the answer.`;
};
const MODES: Record<string, string> = { full: 'Whole chapter', revision: 'Finished chapters', mistakes: 'Earlier mistakes', random: 'Random sentences', words: 'Words in context' };

export default function Dictation({ book, chapter, mode, limit, maxWords, prefs, save }: P) {
  const [run, setRun] = useState<Start>();
  const [i, setI] = useState(0);
  const [cur, setCur] = useState<Loaded>();
  const [text, setText] = useState('');
  const [res, setRes] = useState<Result>();
  const [seen, setSeen] = useState('');           // the full sentence, only after an answer or a skip
  const [err, setErr] = useState('');
  const [state, setState] = useState<'idle' | 'playing' | 'blocked'>('idle');
  const [t, setT] = useState(0);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [scores, setScores] = useState<number[]>([]);
  const [missed, setMissed] = useState<string[]>([]);
  const [held, setHeld] = useState(false);
  const [added, setAdded] = useState<string[]>([]);
  const audio = useRef<HTMLAudioElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const cache = useRef(new Map<number, Promise<Loaded>>());
  const stop = useRef<number | null>(null);       // end of the phrase being played
  const phrase = useRef(-1);
  const loopT = useRef<ReturnType<typeof setTimeout>>(undefined);
  const draftT = useRef<ReturnType<typeof setTimeout>>(undefined);
  const tries = useRef(0); const replays = useRef(0);
  const active = useRef(0); const lastBeat = useRef(Date.now());
  const pr = useRef(prefs); pr.current = prefs;
  const live = useRef({ id: 0, text: '', dirty: false });
  const sid = run?.queue[i]?.id;
  const chapterMode = mode === 'chapter';
  const correct = !!res?.correct;
  const over = correct || !!res?.out_of_tries;

  const beat = () => { const n = Date.now(); active.current += Math.min(n - lastBeat.current, 15000); lastBeat.current = n; };
  const load = useCallback((id: number) => {
    let p = cache.current.get(id);
    if (!p) {
      p = Promise.all([get<Info>(`/api/practice/item/${id}`), blob(`/api/sentences/${id}/clip`)]).then(([info, b]) => ({ info, url: URL.createObjectURL(b) }));
      p.catch(() => cache.current.delete(id));
      cache.current.set(id, p);
    }
    return p;
  }, []);

  useEffect(() => {
    let on = true;
    send<Start>('POST', '/api/practice/start', { book_id: book, chapter_id: chapter, mode, limit, max_words: maxWords })
      .then((r) => { if (on) { setRun(r); setI(r.index); setText(r.draft); } }).catch((e) => on && setErr(e.message));
    const c = cache.current;
    return () => { on = false; c.forEach((p) => p.then((x) => URL.revokeObjectURL(x.url)).catch(() => {})); c.clear(); };
  }, [book, chapter, mode, limit, maxWords]);

  // Leaving the page keeps unfinished typing.
  const flush = useCallback(() => {
    clearTimeout(draftT.current); draftT.current = undefined;
    const l = live.current;
    if (chapterMode && l.id && l.dirty) { l.dirty = false; send('POST', '/api/practice/position', { sentence_id: l.id, draft: l.text }).catch(() => { l.dirty = true; }); }
  }, [chapterMode]);
  useEffect(() => {
    const f = () => document.visibilityState === 'hidden' && flush();
    document.addEventListener('visibilitychange', f); addEventListener('pagehide', flush);
    return () => { document.removeEventListener('visibilitychange', f); removeEventListener('pagehide', flush); flush(); };
  }, [flush]);

  const play = useCallback(async (from = 0, to: number | null = null) => {
    const a = audio.current; if (!a) return;
    clearTimeout(loopT.current);
    stop.current = to; a.currentTime = from; a.playbackRate = pr.current.speed;
    try { await a.play(); } catch (e) { if ((e as Error).name === 'NotAllowedError') setState('blocked'); }
  }, []);

  useEffect(() => {
    if (!sid) return;
    let on = true;
    clearTimeout(loopT.current); audio.current?.pause();
    setCur(undefined); setErr(''); setT(0); setState('idle'); phrase.current = -1; tries.current = 0; replays.current = 0; active.current = 0; lastBeat.current = Date.now();
    live.current = { id: sid, text: live.current.id ? '' : text, dirty: false };
    if (chapterMode) send('POST', '/api/practice/position', { sentence_id: sid, draft: live.current.text }).catch(() => {});
    load(sid).then((x) => {
      if (!on) return;
      setCur(x); const a = audio.current!; a.src = x.url; a.volume = pr.current.volume; a.playbackRate = pr.current.speed;
      if (pr.current.auto_play) play();
      box.current?.focus();
      const next = run!.queue[i + 1]; if (next) load(next.id).catch(() => {});
    }).catch((e) => on && setErr(e.message));
    return () => { on = false; };
  }, [sid]);
  useEffect(() => { if (audio.current) { audio.current.playbackRate = prefs.speed; audio.current.volume = prefs.volume; } }, [prefs.speed, prefs.volume]);
  useEffect(() => { // smooth progress and exact phrase ends
    if (state !== 'playing') return;
    let id = 0;
    const f = () => { const a = audio.current!; setT(a.currentTime); if (stop.current != null && a.currentTime >= stop.current) { stop.current = null; a.pause(); } id = requestAnimationFrame(f); };
    id = requestAnimationFrame(f); return () => cancelAnimationFrame(id);
  }, [state]);

  const move = useCallback((d: number) => {
    if (!run) return;
    flush();
    const n = i + d;
    if (n < 0) return;
    audio.current?.pause(); clearTimeout(loopT.current);
    setRes(undefined); setSeen(''); setText(''); setHeld(false);
    if (n >= run.queue.length) { live.current.id = 0; setDone(true); return; }
    setI(n);
  }, [run, i, flush]);

  const replay = () => { replays.current++; beat(); play(); box.current?.focus(); };
  const toggle = () => { const a = audio.current!; if (state === 'playing') { a.pause(); clearTimeout(loopT.current); } else if (a.ended || !a.currentTime) replay(); else a.play(); };
  const playPhrase = (k: number) => { const p = cur?.info.phrases; if (!p?.length) return replay(); phrase.current = k % p.length; replays.current++; play(...p[phrase.current]); box.current?.focus(); };
  const speed = (d: number) => { const k = SPEEDS.indexOf(prefs.speed); save({ speed: SPEEDS[Math.max(0, Math.min(SPEEDS.length - 1, (k < 0 ? 2 : k) + d))] }); };

  const submit = async () => {
    if (busy || !cur || !run || over || !text.trim()) return;
    beat(); clearTimeout(draftT.current); draftT.current = undefined; live.current.dirty = false; setBusy(true); setErr('');
    try {
      const r = await send<Result>('POST', '/api/practice/submit', { sentence_id: sid, session_id: run.session_id, typed: text, attempt_no: tries.current + 1, duration_ms: Math.round(active.current), replays: replays.current, local_date: today(), mode });
      active.current = 0;
      if (r.narration_only) { setRes(r); setHeld(false); setSeen(r.text); setBusy(false); box.current?.focus(); return; }
      if (!tries.current) setScores((s) => [...s, r.accuracy]);
      tries.current++;
      setRes(r); setHeld(false); setSeen(r.correct || r.out_of_tries ? r.text : '');
      if (r.correct) { clearTimeout(loopT.current); setRun((o) => o && { ...o, queue: o.queue.map((q) => (q.id === sid ? { ...q, status: 'completed' } : q)) }); }
      else { setMissed((m) => [...new Set([...m, ...r.errors.filter((e) => ['misspelled', 'contraction', 'homophone', 'form', 'accent', 'spacing'].includes(e.type)).map((e) => e.expected)])]); if (pr.current.replay_after_mistake) play(); }
    } catch (e) { setErr((e as Error).message); live.current.dirty = true; }
    setBusy(false); box.current?.focus();
  };
  useEffect(() => {
    if (!correct || !prefs.auto_advance || held) return;
    const x = setTimeout(() => move(1), prefs.advance_delay * 1000);
    return () => clearTimeout(x);
  }, [correct, held, prefs.auto_advance, prefs.advance_delay, move]);

  const clear = () => { edit(''); box.current?.focus(); };
  const edit = (v: string) => {
    beat(); setText(v); live.current = { id: sid!, text: v, dirty: true };
    if (chapterMode && !draftT.current) draftT.current = setTimeout(flush, 350);
  };
  const skip = async () => { if (!sid) return; if (!over) await send('POST', '/api/practice/skip', { sentence_id: sid }).catch(() => {}); live.current.dirty = false; move(1); };

  const acts: Record<string, () => void> = { replay, playpause: toggle, phrase: () => playPhrase(phrase.current + 1), slower: () => speed(-1), faster: () => speed(1), loop: () => save({ loop: !prefs.loop }), clear, skip, previous: () => move(-1), next: () => move(1) };
  const actsRef = useRef(acts); actsRef.current = acts;
  useEffect(() => {
    const f = (e: KeyboardEvent) => { const c = combo(e); const k = Object.entries(pr.current.shortcuts).find(([, v]) => v === c)?.[0]; if (k) { e.preventDefault(); actsRef.current[k]?.(); } };
    addEventListener('keydown', f); return () => removeEventListener('keydown', f);
  }, []);

  const exit = () => { flush(); go(`/book/${book}`); };
  if (err && !run) return <main className="page"><Problem>{err}</Problem><button className="btn" onClick={exit}>Back</button></main>;
  if (!run) return <main className="page"><Loading /></main>;
  if (!run.queue.length) return <main className="page narrow finish"><h1>Nothing to practise here</h1><p>There are no sentences in this set yet.</p><button className="btn primary" onClick={exit}>Back to chapters</button></main>;
  const acc = scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : null;
  const left = run.queue.filter((q) => q.status !== 'completed').length;
  if (done) return <main className="page narrow finish">
    <h1>{chapterMode ? (left ? 'You reached the end of the chapter' : 'Chapter complete') : 'Session finished'}</h1>
    <p>{scores.length ? <>You answered {scores.length} {scores.length === 1 ? 'sentence' : 'sentences'} with {pct(acc)} accuracy on the first try.</> : 'No sentences answered this time.'}{chapterMode && left > 0 && <> {left} {left === 1 ? 'sentence is' : 'sentences are'} still open.</>}</p>
    {missed.length > 0 && <><h2>Added to your word list</h2><p className="serif words-inline">{missed.map((w) => <span key={w}>{w}</span>)}</p></>}
    <div className="acts">{chapterMode && left > 0 && <button className="btn primary" onClick={() => go(`/practice/${book}/${chapter}?again=${Date.now()}`)}>Go to open sentences</button>}<button className="btn" onClick={exit}>Back to chapters</button></div></main>;

  const info = cur?.info; const total = run.queue.length;
  const dur = info?.duration || 1;
  const n = text.trim() ? text.trim().split(/\s+/).length : 0;
  return <div className="stage">
    <header className="bar-top">
      <button className="icon" onClick={exit} aria-label="Leave practice"><X /></button>
      <div className="where"><b>{info?.chapter ?? (MODES[mode] || ' ')}</b><span>{run.book.title}{!chapterMode && ` · ${MODES[mode]}`}</span></div>
      <dl><div><dt>Sentence</dt><dd data-testid="text-position">{i + 1} <small>of {total.toLocaleString()}</small></dd></div><div><dt>Accuracy</dt><dd>{pct(acc)}</dd></div></dl>
      <button className="icon" onClick={() => { flush(); go('/settings'); }} aria-label="Settings"><Cog /></button>
      <Bar value={(chapterMode ? total - left : i) / total} label="Progress in this set" />
    </header>
    <main>
      <audio ref={audio} preload="auto" onPlay={() => { setState('playing'); beat(); }} onPause={() => { setState((s) => (s === 'blocked' ? s : 'idle')); beat(); }}
        onEnded={() => { setT(dur); if (pr.current.loop && !over) loopT.current = setTimeout(() => play(), 1200); }} />
      <section className="player" aria-label="Audio">
        <button className="icon" onClick={replay} disabled={!cur} aria-label="Replay sentence" title={`Replay (${showKey(prefs.shortcuts.replay)})`}><RotateCcw /></button>
        <button className="play" onClick={toggle} disabled={!cur} aria-label={state === 'playing' ? 'Pause' : 'Play'} data-testid="button-play">{!cur && !err ? <Loader2 className="spin" /> : state === 'playing' ? <Pause /> : <Play />}</button>
        <button className="icon" onClick={() => save({ loop: !prefs.loop })} aria-pressed={prefs.loop} aria-label="Repeat continuously" title={`Repeat (${showKey(prefs.shortcuts.loop)})`}><Repeat /></button>
        <div className="track" aria-label="Phrases">{(info?.phrases.length ? info.phrases : [[0, dur] as [number, number]]).map(([a, b], k) =>
          <button key={k} style={{ flexGrow: b - a }} onClick={() => (info?.phrases.length ? playPhrase(k) : replay())} disabled={!cur} aria-label={info?.phrases.length ? `Play phrase ${k + 1} of ${info.phrases.length}` : 'Play sentence'}>
            <i style={{ width: `${Math.max(0, Math.min(1, (t - a) / (b - a))) * 100}%` }} /></button>)}</div>
        <select aria-label="Speed" value={prefs.speed} onChange={(e) => save({ speed: +e.target.value })}>{SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}</select>
        <label className="vol"><Volume2 aria-hidden /><input type="range" min={0} max={1} step={0.05} value={prefs.volume} aria-label="Volume" onChange={(e) => save({ volume: +e.target.value })} /></label>
      </section>
      {state === 'blocked' && <p className="notice">Your browser waits for a tap before playing sound. Press play to begin.</p>}
      {info?.uncertain && <p className="notice">The match for this sentence is uncertain, so a slightly longer piece plays. <a href={`#/review/${info.chapter_id}/${book}?at=${sid}`}>Fix the timing (shows the sentence)</a></p>}
      {info?.wording && !res && <p className="notice" data-testid="text-wording-hint">{hint(info.wording)}</p>}
      {err && <Problem retry={cur ? submit : () => { const s = i; setI(-1); setTimeout(() => setI(s)); }}>{err}</Problem>}
      <form className={`answer ${res ? (correct ? 'good' : res.narration_only ? 'near' : 'bad') : ''}`} onSubmit={(e) => { e.preventDefault(); correct || over ? move(1) : submit(); }}>
        <textarea ref={box} className={`serif size-${prefs.typing_size}`} data-testid="input-answer" value={text} readOnly={over} onChange={(e) => edit(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); if (!e.repeat) over ? move(1) : submit(); } }}
          placeholder="Write what you hear" aria-label="Write what you hear" spellCheck={false} autoCorrect="off" autoCapitalize="off" autoComplete="off" data-gramm="false" data-lt-active="false" rows={4} autoFocus />
        <div className="under"><small>{info ? `${n} of ${info.words} words` : ' '}</small>
          <div className="acts"><button type="button" className="btn quiet" onClick={() => move(-1)} disabled={!i} aria-label="Previous sentence"><ArrowLeft /></button>
            {!over && <><button type="button" className="btn quiet" onClick={clear} disabled={!text}>Clear</button><button type="button" className="btn quiet" onClick={skip} data-testid="button-skip">Skip</button></>}
            {over ? <button className="btn primary" data-testid="button-next">Next<ArrowRight /></button> : <button className="btn primary" disabled={!text.trim() || busy || !cur} data-testid="button-check">{busy ? 'Checking' : 'Check'}</button>}</div></div>
      </form>
      <section className="feedback" aria-live="polite" data-testid="feedback">
        {correct && <div className="ok-line"><b>Correct</b>{prefs.auto_advance && !held && <><span className="count" style={{ animationDuration: `${prefs.advance_delay}s` }} /><button className="btn quiet small" onClick={() => setHeld(true)}>Stay here</button></>}</div>}
        {res?.narration_only && <><p><b>You wrote what the narrator says.</b> This is not a mistake and is not counted. Now write the printed wording to finish the sentence.</p></>}
        {res && !correct && !res.narration_only && <><Marked r={res} /><ul className="errs">{res.errors.slice(0, 6).map((e, k) => <li key={k}>{e.message}</li>)}{res.errors.length > 6 && <li>{res.errors.length - 6} more, marked in the sentence</li>}</ul>
          {!res.out_of_tries ? <p className="muted">Correct your answer above and check again.{!seen && <button className="btn quiet small" onClick={() => setSeen(res.text)}>Show the sentence</button>}</p> : <p className="muted">No tries left. This sentence stays open for revision.</p>}</>}
        {res && !correct && !res.narration_only && res.narration.map((n, k) => <p className="muted" key={k}>{say(n as never)}. Not counted as a mistake.</p>)}
        {res?.notes.map((x) => <p className="muted" key={x}>{x}</p>)}
        {seen && res?.spoken && <p className="ref">Printed page {res.page}</p>}
        {seen && <><p className="serif truth" data-testid="text-original">{seen.split(/(\s+)/).map((w, k) => { const c = w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ''); return !c ? w : <button key={k} className={added.includes(c) ? 'on' : ''} title={`Add “${c}” to your word list`} onClick={() => send('POST', '/api/vocabulary', { word: c, sentence_id: sid, local_date: today() }).then(() => setAdded((a) => [...a, c])).catch((e) => setErr(e.message))}>{w}</button>; })}</p>
          {res?.spoken && <div data-testid="text-spoken"><p className="ref">{res.spoken.decided_by === 'user' ? 'Narration, checked by you' : res.spoken.status === 'differs' ? 'Narration, recognised automatically' : 'Narration, not confirmed'}</p><p className="serif spoken">{res.spoken.text}</p><ul className="errs why">{res.spoken.diffs.map((x, k) => <li key={k}>{say(x)}</li>)}</ul></div>}
          <p className="muted small">Page {info?.page}. Select a word to add it to your list{added.length > 0 && `: ${added.join(', ')} added`}. <a href={`#/review/${info?.chapter_id}/${book}?at=${sid}`}>Audio cut in the wrong place?</a></p></>}
      </section>
    </main>
  </div>;
}

function Marked({ r }: { r: Result }) {
  return <p className="serif marked" data-testid="marked">{r.items.map((x, k) => {
    if (x.type === 'ok' && !x.punct) return <span key={k}>{x.typed} </span>;
    if (x.type === 'ok' && x.punct) return <span key={k}><del>{x.punct.typed[0]}{x.typed}{x.punct.typed[1]}</del> <ins>{x.punct.expected[0]}{x.expected}{x.punct.expected[1]}</ins> </span>;
    if (x.type === 'narration') return <span key={k}><mark>{x.typed}{x.typed && x.expected && ' '}{x.expected && <b>{x.expected}</b>}</mark> </span>;
    if (x.type === 'missing' || x.type === 'order_gap') return <span key={k}><ins className="gap">{x.expected}</ins> </span>;
    if (x.type === 'extra' || (x.type === 'order' && !x.expected)) return <span key={k}><del>{x.typed}</del> </span>;
    return <span key={k}><del>{x.typed}</del> <ins>{x.expected}</ins> </span>;
  })}</p>;
}

