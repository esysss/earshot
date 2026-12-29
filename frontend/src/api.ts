import { useCallback, useEffect, useRef, useState } from 'react';

const raw = (window as any).__API_BASE__ as string;
// Hosted previews rewrite the placeholder; everywhere else the API is on the same origin.
export const BASE = raw.startsWith('__PORT') ? '' : raw;
let token = '';
export const setToken = (t: string) => { token = t; };

export class ApiError extends Error { constructor(public status: number, m: string) { super(m); } }

async function call(method: string, path: string, body?: unknown, rawBody?: Blob): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(BASE + path, {
      method, body: rawBody ?? (body === undefined ? undefined : JSON.stringify(body)),
      headers: { ...(token ? { 'X-Earshot-Token': token } : {}), ...(rawBody ? { 'Content-Type': 'application/octet-stream' } : body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    });
  } catch { throw new ApiError(0, 'Earshot is not reachable. Check that it is running, then try again.'); }
  if (!r.ok) {
    const j = await r.json().catch(() => null);
    if (r.status === 401) window.dispatchEvent(new Event('need-token'));
    throw new ApiError(r.status, typeof j?.detail === 'string' ? j.detail : 'Something went wrong. Please try again.');
  }
  return r;
}
export const get = <T,>(p: string) => call('GET', p).then((r) => r.json() as Promise<T>);
export const send = <T = any,>(m: string, p: string, b?: unknown) => call(m, p, b).then((r) => r.json() as Promise<T>);
export const post = <T = any,>(p: string, f: Blob) => call('POST', p, undefined, f).then((r) => r.json() as Promise<T>);
export const blob = (p: string) => call('GET', p).then((r) => r.blob());

export async function uploadFile(book: number, f: File, onProgress: (x: number) => void) {
  const size = 6 * 1024 * 1024;
  let off = 0, tries = 0;
  for (;;) {
    try {
      const r = await call('POST', `/api/books/${book}/upload?filename=${encodeURIComponent(f.name)}&offset=${off}&total=${f.size}`, undefined, f.slice(off, off + size));
      const j = await r.json();
      off = j.received; tries = 0; onProgress(off / f.size);
      if (j.done) return j as { kind: string; duplicate_of?: string };
    } catch (e) {
      if ((e as ApiError).status >= 400 || ++tries > 4) throw e;
      await new Promise((r) => setTimeout(r, 1000 * tries));
    }
  }
}

export function useGet<T>(path: string | null, poll?: (d: T) => number | false) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState('');
  const pollRef = useRef(poll); pollRef.current = poll;
  const load = useCallback(async () => {
    if (!path) return undefined;
    try { const d = await get<T>(path); setData(d); setError(''); return d; } catch (e) { setError((e as Error).message); return undefined; }
  }, [path]);
  useEffect(() => {
    let live = true, t: ReturnType<typeof setTimeout>;
    setData(undefined);
    const tick = async () => {
      const d = await load();
      const ms = live && d && pollRef.current?.(d);
      if (ms) t = setTimeout(tick, ms);
    };
    tick();
    return () => { live = false; clearTimeout(t); };
  }, [load]);
  return { data, error, reload: load, setData };
}

export const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
export const pct = (x: number | null | undefined, d = 0) => (x == null ? '–' : `${(x * 100).toFixed(d)}%`);
export const clock = (s: number, tenths = false) => {
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = s % 60;
  const ss = tenths ? x.toFixed(1).padStart(4, '0') : String(Math.floor(x)).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
};
export const span = (ms: number) => { const m = Math.round(ms / 60000); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

export type Prefs = {
  mode: 'spelling' | 'strict'; punctuation: boolean; capitalization: boolean; accents: boolean; speed: number; volume: number;
  auto_advance: boolean; advance_delay: number; auto_play: boolean; max_attempts: number; replay_after_mistake: boolean; loop: boolean;
  theme: 'system' | 'light' | 'dark'; daily_target: number; typing_size: string; shortcuts: Record<string, string>;
};
export type Job = { status: string; stage: string; progress: number; message: string; error: string | null } | null;
export type Book = { id: number; title: string; author: string; status: string; total: number; completed: number; job: Job };
export type Chapter = { id: number; title: string; total: number; completed: number; mistakes: number; accuracy: number | null; words: number; resume_id: number | null };
export type Item = { type: string; typed: string; expected: string; punct?: { typed: [string, string]; expected: [string, string] } };
export type Result = { correct: boolean; accuracy: number; items: Item[]; errors: { type: string; typed: string; expected: string; message: string }[]; notes: string[]; text: string; page: number; out_of_tries: boolean; narration_only: boolean;
  narration: { printed: string; heard: string; kind: string; sure: boolean }[]; spoken: { status: string; text: string; decided_by: string; diffs: { kind: 'omitted' | 'added' | 'changed'; at: number; to: number; printed: string; heard: string; sure: boolean }[] } | null };
