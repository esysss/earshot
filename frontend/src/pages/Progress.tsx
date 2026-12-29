import { useState } from 'react';
import { pct, span, today, useGet, type Book, type Chapter } from '../api';
import { Bar, Empty, go, Loading, Problem, Seg } from '../ui';

type Day = { date: string; sentences: number; accuracy: number | null; ms: number };
type St = { total: number; completed: number; attempts: number; accuracy: number | null; first_try: number | null; practice_ms: number; streak: number; today: number; target: number; daily: Day[]; words: { word: string; n: number; typed: string | null }[]; kinds: { type: string; n: number }[] };
const KIND: Record<string, string> = { misspelled: 'Misspelled', missing: 'Missing words', extra: 'Extra words', order: 'Word order', contraction: 'Contractions', homophone: 'Sound-alikes', form: 'Word forms', capitalization: 'Capitals', punctuation: 'Punctuation', spacing: 'Spacing', accent: 'Accents', wrong_word: 'Different word' };
const day = (d: string) => new Date(d + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

export default function Progress({ book }: { book: Book }) {
  const [n, setN] = useState(28);
  const s = useGet<St>(`/api/stats?today=${today()}&book_id=${book.id}`); const c = useGet<Chapter[]>(`/api/books/${book.id}/chapters`);
  if (s.error) return <Problem retry={s.reload}>{s.error}</Problem>;
  if (!s.data || !c.data) return <Loading />;
  const d = s.data, days = d.daily.slice(-n), max = Math.max(d.target, ...days.map((x) => x.sentences)), complete = c.data.filter((x) => x.total && x.completed === x.total).length;
  const W = 640, H = 150, step = W / n, line = days.map((x, i) => [i * step + step / 2, x.accuracy] as const).filter((p) => p[1] != null) as [number, number][];
  const low = Math.min(0.5, ...line.map((p) => p[1])), y = (a: number) => 8 + (1 - (a - low) / (1 - low)) * (H - 16);
  return <><h1>Progress</h1>
    <dl className="figures">{[['Sentences completed', d.completed.toLocaleString()], ['Remaining', (d.total - d.completed).toLocaleString()], ['Chapters complete', `${complete} of ${c.data.length}`], ['First-try accuracy', pct(d.accuracy, 1)], ['Practice time', span(d.practice_ms)], ['Streak', `${d.streak} ${d.streak === 1 ? 'day' : 'days'}`]].map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    <Bar value={d.completed / Math.max(1, d.total)} label="Book completion" /><p className="muted">{pct(d.completed / Math.max(1, d.total), 1)} of the book, {d.total.toLocaleString()} sentences in total</p>
    {!d.attempts ? <Empty title="Your charts start with the first sentence" action={<button className="btn primary" onClick={() => go(`/book/${book.id}`)}>Go to chapters</button>}>Daily activity, accuracy and your most missed words appear here.</Empty> : <>
      <section><div className="head"><h2>Daily activity</h2><Seg label="Period" value={n} set={setN} options={[[28, '4 weeks'], [84, '12 weeks']]} /></div>
        <figure><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Sentences completed per day"><line className="goal" x2={W} y1={H - (d.target / max) * (H - 8)} y2={H - (d.target / max) * (H - 8)} />{days.map((x, i) => <rect key={x.date} className="col" x={i * step + step * 0.15} width={step * 0.7} rx="2" y={H - (x.sentences / max) * (H - 8)} height={(x.sentences / max) * (H - 8)}><title>{day(x.date)}: {x.sentences} sentences</title></rect>)}</svg>
          <figcaption><span>{day(days[0].date)}</span><span>Dashed line: daily goal of {d.target}</span><span>Today</span></figcaption></figure></section>
      <section><h2>First-try accuracy over time</h2><figure><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Accuracy per day"><line className="grid" x2={W} y1={y(1)} y2={y(1)} /><line className="grid" x2={W} y1={y(low)} y2={y(low)} /><polyline className="ln" points={line.map((p) => `${p[0]},${y(p[1])}`).join(' ')} />{line.map((p) => <circle key={p[0]} cx={p[0]} cy={y(p[1])} r="3.5" className="dot"><title>{pct(p[1], 1)}</title></circle>)}</svg><figcaption><span>Top line 100%</span><span>Bottom line {pct(low)}</span></figcaption></figure></section>
      <div className="two"><section><h2>Most missed words</h2>{d.words.length ? <ol className="rank">{d.words.map((w) => <li key={w.word}><b className="serif">{w.word}</b><small className="red">{w.typed}</small><span>{w.n}</span></li>)}</ol> : <p className="muted">No spelling mistakes so far.</p>}</section>
        <section><h2>Kinds of mistakes</h2>{d.kinds.length ? <ol className="rank">{d.kinds.map((k) => <li key={k.type}><b>{KIND[k.type] ?? k.type}</b><small /><span>{k.n}</span></li>)}</ol> : <p className="muted">None yet.</p>}</section></div></>}
    <section><h2>Chapter by chapter</h2><div className="scroll"><table><thead><tr><th>Chapter</th><th className="n">Done</th><th className="wide">Completion</th><th className="n">Accuracy</th><th className="n">With mistakes</th><th /></tr></thead><tbody>{c.data.map((x) => <tr key={x.id}><td>{x.title}</td><td className="n nowrap">{x.completed} / {x.total}</td><td><Bar value={x.completed / Math.max(1, x.total)} label={x.title} /></td><td className="n">{pct(x.accuracy)}</td><td className="n">{x.mistakes}</td><td><a href={`#/practice/${book.id}/${x.id}`}>{x.completed ? 'Resume' : 'Start'}</a></td></tr>)}</tbody></table></div></section></>;
}
