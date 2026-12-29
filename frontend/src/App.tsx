import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { BarChart3, BookOpen, Library as LibIcon, Settings as Cog, SpellCheck } from 'lucide-react';
import { get, send, setToken, useGet, type Book, type Prefs } from './api';
import { go, Loading, Problem } from './ui';
import Check from './pages/Check';
import Dictation from './pages/Dictation';
import Home from './pages/Home';
import Import from './pages/Import';
import Library from './pages/Library';
import Progress from './pages/Progress';
import Review from './pages/Review';
import Settings from './pages/Settings';
import Words from './pages/Words';

const useHash = () => {
  const [h, set] = useState(location.hash.slice(1) || '/');
  useEffect(() => { const f = () => { set(location.hash.slice(1) || '/'); window.scrollTo(0, 0); }; addEventListener('hashchange', f); return () => removeEventListener('hashchange', f); }, []);
  return h;
};

export default function App() {
  const path = useHash();
  const [locked, setLocked] = useState(false);
  const [prefs, setPrefs] = useState<Prefs>();
  const [err, setErr] = useState('');
  const books = useGet<Book[]>('/api/books');
  const loadPrefs = useCallback(() => get<Prefs>('/api/settings').then((p) => { setPrefs(p); setErr(''); }).catch((e) => setErr(e.message)), []);
  useEffect(() => { loadPrefs(); const f = () => setLocked(true); addEventListener('need-token', f); return () => removeEventListener('need-token', f); }, [loadPrefs]);
  useEffect(() => {
    const mq = matchMedia('(prefers-color-scheme: dark)');
    const f = () => { document.documentElement.dataset.theme = !prefs || prefs.theme === 'system' ? (mq.matches ? 'dark' : 'light') : prefs.theme; };
    f(); mq.addEventListener('change', f); return () => mq.removeEventListener('change', f);
  }, [prefs?.theme]);
  const save = useCallback((p: Partial<Prefs>) => {
    setPrefs((o) => o && { ...o, ...p });
    return send<Prefs>('PUT', '/api/settings', p).catch((e) => { setErr(e.message); loadPrefs(); });
  }, [loadPrefs]);

  if (locked) return <Lock done={() => { setLocked(false); loadPrefs(); books.reload(); }} />;
  if (err && !prefs) return <main className="page"><Problem retry={() => { loadPrefs(); books.reload(); }}>{err}</Problem></main>;
  if (!prefs || !books.data) return <main className="page"><Loading /></main>;

  const [route, query] = path.split('?');
  const [, a, b, c] = route.split('/');
  const q = new URLSearchParams(query);
  if (a === 'practice') return <Dictation key={path} book={+b} chapter={c ? +c : null} mode={q.get('mode') || 'chapter'} limit={+(q.get('limit') || 20)} maxWords={+(q.get('max') || 0)} prefs={prefs} save={save} />;

  const usable = books.data.filter((x) => x.total > 0);
  const id = a === 'book' || a === 'words' || a === 'progress' ? +b || usable[0]?.id : usable[0]?.id;
  const book = books.data.find((x) => x.id === id);
  const page =
    a === 'library' ? <Library books={books.data} reload={books.reload} />
    : a === 'import' ? <Import key={b} id={+b} changed={books.reload} />
    : a === 'review' ? <Review key={b} chapter={+b} book={+c} from={q.get('at')} />
    : a === 'check' ? <Check key={path} book={+b} at={q.get('show') as never} />
    : a === 'settings' ? <Settings prefs={prefs} save={save} />
    : !book ? <Library books={books.data} reload={books.reload} />
    : a === 'words' ? <Words book={book} />
    : a === 'progress' ? <Progress book={book} />
    : <Home book={book} />;
  const tab = (p: string, on: boolean, icon: React.ReactNode, t: string) => <a href={`#${p}`} aria-current={on ? 'page' : undefined}>{icon}<span>{t}</span></a>;
  return <>
    <header className="top">
      <button className="wordmark" onClick={() => go('/')}>Earshot</button>
      <nav aria-label="Main">
        {book && tab(`/book/${book.id}`, !a || a === 'book', <BookOpen />, 'Practice')}
        {book && tab(`/words/${book.id}`, a === 'words', <SpellCheck />, 'Words')}
        {book && tab(`/progress/${book.id}`, a === 'progress', <BarChart3 />, 'Progress')}
        {tab('/library', ['library', 'import', 'review', 'check'].includes(a), <LibIcon />, 'Library')}
        {tab('/settings', a === 'settings', <Cog />, 'Settings')}
      </nav>
    </header>
    <main className="page">{err && <Problem>{err}</Problem>}{page}</main>
  </>;
}

function Lock({ done }: { done: () => void }) {
  const [v, set] = useState(''); const [e, setE] = useState('');
  const submit = async (ev: FormEvent) => { ev.preventDefault(); setToken(v); try { await get('/api/settings'); done(); } catch { setE('That code is not right. Check EARSHOT_ACCESS_TOKEN on the server.'); } };
  return <main className="page narrow"><form className="stack" onSubmit={submit}><h1>Earshot is locked</h1>
    <label className="field">Access code<input type="password" autoFocus value={v} onChange={(x) => set(x.target.value)} /></label>{e && <Problem>{e}</Problem>}
    <button className="btn primary">Unlock</button></form></main>;
}
