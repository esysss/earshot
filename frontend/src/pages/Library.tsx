import { useState, type FormEvent } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { send, type Book } from '../api';
import { Bar, Dialog, Empty, go, Problem } from '../ui';

const STATUS: Record<string, string> = { draft: 'Files needed', processing: 'Importing', review: 'Check the import', ready: 'Ready', failed: 'Import stopped' };

export default function Library({ books, reload }: { books: Book[]; reload: () => void }) {
  const [add, setAdd] = useState(false); const [del, setDel] = useState<Book>(); const [err, setErr] = useState('');
  const create = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault(); const f = new FormData(e.currentTarget);
    try { const r = await send('POST', '/api/books', { title: f.get('title'), author: f.get('author') }); await reload(); go(`/import/${r.id}`); } catch (x) { setErr((x as Error).message); }
  };
  return <>
    <div className="head"><h1>Library</h1><button className="btn primary" onClick={() => setAdd(true)}><Plus />Add a book</button></div>
    {!books.length && <Empty title="Your library is empty" action={<button className="btn primary" onClick={() => setAdd(true)}>Add a book</button>}>Bring a PDF and its audiobook. Earshot lines them up sentence by sentence.</Empty>}
    <ul className="books">{books.map((b) => <li key={b.id}>
      <div><h2>{b.title}</h2><p className="muted">{b.author || 'Author not set'} · {STATUS[b.status]}</p>
        {b.total > 0 && <><Bar value={b.completed / b.total} label="Book progress" /><small className="muted">{b.completed.toLocaleString()} of {b.total.toLocaleString()} sentences</small></>}</div>
      <div className="acts">{b.total > 0 && <button className="btn primary" onClick={() => go(`/book/${b.id}`)}>Practise</button>}
        <button className="btn" onClick={() => go(`/import/${b.id}`)}>{b.status === 'draft' ? 'Add files' : 'Import details'}</button>
        <button className="icon" aria-label={`Delete ${b.title}`} onClick={() => setDel(b)}><Trash2 /></button></div></li>)}</ul>
    {add && <Dialog title="Add a book" close={() => setAdd(false)}><form className="stack" onSubmit={create}>
      <label className="field">Title<input name="title" required autoFocus maxLength={300} /></label><label className="field">Author<input name="author" /></label>
      {err && <Problem>{err}</Problem>}<button className="btn primary">Continue to files</button></form></Dialog>}
    {del && <Dialog title="Delete this book?" close={() => { setDel(undefined); setErr(''); }}><p>“{del.title}” will be removed with its timings, progress, mistakes and word list. This cannot be undone.</p>
      {err && <Problem>{err}</Problem>}<button className="btn danger" onClick={async () => { try { await send('DELETE', `/api/books/${del.id}`); setDel(undefined); reload(); } catch (x) { setErr((x as Error).message); } }}>Delete book and progress</button></Dialog>}
  </>;
}
