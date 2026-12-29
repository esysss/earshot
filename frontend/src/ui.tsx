import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Loader2, Pause, Play, X } from 'lucide-react';
import { blob } from './api';

export const go = (p: string) => { location.hash = p; };

export function Bar({ value, label }: { value: number; label: string }) {
  return <div className="bar" role="progressbar" aria-label={label} aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${Math.min(100, value * 100)}%` }} /></div>;
}
export const Loading = () => <div className="skeletons" aria-label="Loading"><i /><i /><i /></div>;
export const Problem = ({ children, retry }: { children: ReactNode; retry?: () => void }) => (
  <div className="notice bad" role="alert"><span>{children}</span>{retry && <button className="btn small" onClick={retry}>Try again</button>}</div>);
export function Empty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <div className="empty"><h2>{title}</h2><p>{children}</p>{action}</div>;
}
export function Switch({ on, set, label, hint }: { on: boolean; set: (v: boolean) => void; label: string; hint?: string }) {
  return <label className="row-set"><span><b>{label}</b>{hint && <small>{hint}</small>}</span>
    <input type="checkbox" role="switch" checked={on} onChange={(e) => set(e.target.checked)} /></label>;
}
export function Seg<T extends string | number>({ value, set, options, label }: { value: T; set: (v: T) => void; options: [T, string][]; label: string }) {
  return <div className="seg" role="group" aria-label={label}>{options.map(([v, t]) => <button key={v} aria-pressed={v === value} onClick={() => set(v)}>{t}</button>)}</div>;
}
export function Dialog({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const r = useRef<HTMLDialogElement>(null);
  useEffect(() => { r.current?.showModal(); }, []);
  return <dialog ref={r} onClose={close} onClick={(e) => e.target === r.current && r.current?.close()} aria-label={title}>
    <header><h2>{title}</h2><button className="icon" onClick={() => r.current?.close()} aria-label="Close"><X /></button></header>{children}</dialog>;
}

let current: HTMLAudioElement | null = null;
/** Small play button for a clip; only one plays at a time. */
export function PlayClip({ src, label, big }: { src: string; label: string; big?: boolean }) {
  const [st, set] = useState<'idle' | 'load' | 'play' | 'error'>('idle');
  const a = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => { a.current?.pause(); }, [src]);
  const toggle = async () => {
    if (st === 'play') { a.current?.pause(); return; }
    set('load');
    try {
      const url = URL.createObjectURL(await blob(src));
      current?.pause();
      const el = current = a.current = new Audio(url);
      el.onpause = el.onended = () => { set('idle'); URL.revokeObjectURL(url); };
      await el.play(); set('play');
    } catch { set('error'); }
  };
  return <button className={big ? 'play' : 'icon'} onClick={toggle} aria-label={st === 'error' ? `${label}: not available` : label} title={st === 'error' ? 'This audio is not available' : label}>
    {st === 'load' ? <Loader2 className="spin" /> : st === 'play' ? <Pause /> : <Play className={st === 'error' ? 'dim' : ''} />}</button>;
}
