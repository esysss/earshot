import { ArrowRight, Check, RotateCcw } from 'lucide-react';
import { pct, today, useGet, type Book, type Chapter } from '../api';
import { Bar, go, Loading, Problem } from '../ui';

type Stats = { today: number; target: number; streak: number; due: number; wrong_sentences: number; last_chapter: { chapter_id: number; title: string } | null };

export default function Home({ book }: { book: Book }) {
  const ch = useGet<Chapter[]>(`/api/books/${book.id}/chapters`);
  const st = useGet<Stats>(`/api/stats?today=${today()}&book_id=${book.id}`);
  if (ch.error) return <Problem retry={ch.reload}>{ch.error}</Problem>;
  if (!ch.data || !st.data) return <Loading />;
  const s = st.data;
  const next = ch.data.find((c) => c.id === s.last_chapter?.chapter_id && c.completed < c.total) ?? ch.data.find((c) => c.completed < c.total) ?? ch.data[0];
  const done = ch.data.filter((c) => c.total && c.completed === c.total);
  const begun = !!next?.completed || !!next?.resume_id;
  return <>
    <section className="lead">
      <div><p className="muted">{book.author}</p><h1>{book.title}</h1></div>
      {next && <div className="resume">
        <div><b>{next.title}</b><p className="muted">{next.completed.toLocaleString()} of {next.total.toLocaleString()} sentences done</p></div>
        <button className="btn primary large" data-testid="button-resume" onClick={() => go(`/practice/${book.id}/${next.id}`)}>{begun ? 'Continue' : 'Start listening'}<ArrowRight /></button>
      </div>}
      <p className="today"><b>{s.today}</b> of {s.target} sentences today{s.streak > 0 && <> · {s.streak}-day streak</>}{s.due > 0 && <> · <a href={`#/words/${book.id}`}>{s.due} {s.due === 1 ? 'word' : 'words'} due</a></>}</p>
    </section>
    <section>
      <h2>Chapters</h2>
      <ol className="chapters">{ch.data.map((c) => {
        const full = c.completed === c.total;
        return <li key={c.id}><button onClick={() => go(`/practice/${book.id}/${c.id}`)} data-testid={`chapter-${c.id}`}>
          <span className="ct">{c.title}</span>
          <span className="cm">{full ? <><Check />Complete</> : `${c.completed.toLocaleString()} / ${c.total.toLocaleString()}`}{c.accuracy != null && <em>{pct(c.accuracy)} accuracy</em>}</span>
          <Bar value={c.completed / Math.max(1, c.total)} label={`${c.title} progress`} /></button>
          {c.completed > 0 && <button className="icon" aria-label={`Start ${c.title} again from the first sentence`} title="Whole chapter from the start" onClick={() => go(`/practice/${book.id}/${c.id}?mode=full`)}><RotateCcw /></button>}
        </li>;
      })}</ol>
    </section>
    <section>
      <h2>Revision</h2>
      <div className="modes">
        <Mode t="Difficult words" d="Type the words you have missed, scheduled by spaced repetition." n={`${s.due} due`} off={false} f={() => go(`/words/${book.id}?practice=1`)} />
        <Mode t="Words in context" d="Sentences that contain your difficult words." n="up to 20" off={!s.wrong_sentences} f={() => go(`/practice/${book.id}?mode=words`)} />
        <Mode t="Earlier mistakes" d="Sentences you got wrong at least once." n={`${s.wrong_sentences}`} off={!s.wrong_sentences} f={() => go(`/practice/${book.id}?mode=mistakes`)} />
        <Mode t="Random sentences" d="Twenty sentences from anywhere in the book, 25 words or shorter." n="20" off={false} f={() => go(`/practice/${book.id}?mode=random&max=25`)} />
        <Mode t="Finished chapters" d="Go through completed chapters once more." n={`${done.length}`} off={!done.length} f={() => go(`/practice/${book.id}?mode=revision`)} />
      </div>
    </section>
  </>;
}
const Mode = ({ t, d, n, off, f }: { t: string; d: string; n: string; off: boolean; f: () => void }) =>
  <button disabled={off} onClick={f}><b>{t}</b><span>{d}</span><small>{off ? 'Nothing here yet' : n}</small></button>;
