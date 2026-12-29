import { useEffect, useRef, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { send, today, useGet, type Book } from '../api';
import { Empty, go, Loading, PlayClip, Problem } from '../ui';

type V = { id: number; word: string; word_key: string; sentence_id: number | null; example: string | null; chapter: string | null; mistakes: number; successes: number; due: boolean; due_date: string; ipa: string | null; definitions: { pos?: string; text?: string; definition?: string }[]; misspellings: string[] };
const def = (d: V['definitions'][0] | string) => (typeof d === 'string' ? d : [d.pos, d.text ?? d.definition].filter(Boolean).join(': '));
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const hide = (s: string, w: string) => s.replace(new RegExp(`(?<![\\p{L}])${esc(w).replace(/'/g, "['’]")}(?![\\p{L}])`, 'giu'), '______');

export default function Words({ book }: { book: Book }) {
  const [practice, setPractice] = useState(location.hash.includes('practice=1')); const [q, setQ] = useState('');
  const all = useGet<V[]>(`/api/books/${book.id}/vocabulary?today=${today()}`);
  if (all.error) return <Problem retry={all.reload}>{all.error}</Problem>;
  if (!all.data) return <Loading />;
  const due = all.data.filter((v) => v.due).length;
  if (practice && all.data.length) return <Trainer book={book.id} words={all.data} leave={() => { setPractice(false); history.replaceState(null, '', `#/words/${book.id}`); all.reload(); }} />;
  if (!all.data.length) return <><h1>Words</h1><Empty title="No difficult words yet" action={<button className="btn primary" onClick={() => go(`/book/${book.id}`)}>Go to chapters</button>}>Words you misspell are collected here with their meaning, sound and the sentence they came from.</Empty></>;
  const list = all.data.filter((v) => v.word_key.includes(q.toLowerCase()));
  return <><div className="head"><div><h1>Words</h1><p className="muted">{all.data.length} collected, {due} due today</p></div><button className="btn primary" onClick={() => setPractice(true)} data-testid="button-practise-words">{due ? `Practise ${Math.min(due, 30)} due` : 'Practise anyway'}</button></div>
    <input className="search" type="search" placeholder="Find a word" aria-label="Find a word" value={q} onChange={(e) => setQ(e.target.value)} />
    <ul className="vocab">{list.map((v) => <li key={v.id}><PlayClip src={`/api/vocabulary/${v.id}/clip`} label={`Hear “${v.word}”`} /><div><h2 className="serif">{v.word} {v.ipa && <small>/{v.ipa.replace(/^\/|\/$/g, '')}/</small>}</h2>
      {v.definitions.length ? <p>{def(v.definitions[0])}</p> : <p className="muted">No dictionary entry for this form.</p>}
      {v.example && <p className="serif ex">{v.example}</p>}
      <small className="muted">{v.chapter}{v.misspellings.length > 0 && <> · you wrote <span className="red">{v.misspellings.join(', ')}</span></>} · {v.mistakes} missed, {v.successes} right · {v.due ? 'due now' : `due ${v.due_date}`}</small></div>
      {v.sentence_id && <PlayClip src={`/api/sentences/${v.sentence_id}/clip`} label="Hear the sentence" />}<button className="icon" aria-label={`Remove ${v.word}`} onClick={() => send('DELETE', `/api/vocabulary/${v.id}`).then(all.reload)}><Trash2 /></button></li>)}</ul>{!list.length && <p className="muted">No word matches “{q}”.</p>}</>;
}

function Trainer({ book, words, leave }: { book: number; words: V[]; leave: () => void }) {
  const [queue, setQueue] = useState(() => { const d = words.filter((w) => w.due); return (d.length ? d : words).slice(0, 30); });
  const [i, setI] = useState(0); const [text, setText] = useState(''); const [res, setRes] = useState<{ correct: boolean; interval_days: number }>(); const [err, setErr] = useState(''); const [right, setRight] = useState(0);
  const t0 = useRef(Date.now()); const box = useRef<HTMLInputElement>(null); const first = useRef(queue.length);
  const v = queue[i];
  useEffect(() => { t0.current = Date.now(); box.current?.focus(); const b = document.querySelector<HTMLButtonElement>('.trainer .play'); const t = setTimeout(() => b?.click(), 150); return () => clearTimeout(t); }, [i]);
  if (!v) return <div className="narrow finish"><h1>Word session finished</h1><p>{right} of {first.current} spelled right on the first try.</p><div className="acts"><button className="btn primary" onClick={leave}>Back to the word list</button><button className="btn" onClick={() => go(`/practice/${book}?mode=words`)}>Hear them in sentences</button></div></div>;
  const next = () => { setText(''); setRes(undefined); setI(i + 1); };
  const submit = async () => {
    if (res) { next(); return; } if (!text.trim()) return;
    try { const r = await send('POST', `/api/vocabulary/${v.id}/review`, { typed: text, duration_ms: Date.now() - t0.current, local_date: today() }); setErr(''); setRes(r);
      if (r.correct) { if (i < first.current) setRight((x) => x + 1); } else setQueue((q) => [...q, v]); } catch (e) { setErr((e as Error).message); }
  };
  return <div className="narrow trainer"><div className="head"><p className="muted">Word {i + 1} of {queue.length}</p><button className="btn quiet" onClick={leave}>Stop</button></div>
    <div className="hear"><PlayClip key={v.id + '-' + i} src={`/api/vocabulary/${v.id}/clip`} label="Hear the word" big />{v.sentence_id && <PlayClip key={'s' + i} src={`/api/sentences/${v.sentence_id}/clip`} label="Hear the sentence" />}<small className="muted">The word, then its sentence</small></div>
    {v.definitions[0] && <p>{hide(def(v.definitions[0]), v.word)}</p>}{v.example && <p className="serif ex">{hide(v.example, v.word)}</p>}
    <form className={`answer ${res ? (res.correct ? 'good' : 'bad') : ''}`} onSubmit={(e) => { e.preventDefault(); submit(); }}><input ref={box} className="serif size-large" value={text} readOnly={!!res} onChange={(e) => setText(e.target.value)} aria-label="Spell the word" placeholder="Spell the word" spellCheck={false} autoCorrect="off" autoCapitalize="off" autoComplete="off" data-testid="input-word" /><div className="under"><span /><button className="btn primary">{res ? 'Next' : 'Check'}</button></div></form>
    <div aria-live="polite" className="feedback">{res && (res.correct ? <p className="green"><b>Correct.</b> Back in {Math.round(res.interval_days)} {Math.round(res.interval_days) === 1 ? 'day' : 'days'}.</p> : <p className="serif marked"><del>{text}</del> <ins>{v.word}</ins></p>)}</div>{err && <Problem>{err}</Problem>}</div>;
}
