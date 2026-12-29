import { useRef, useState } from 'react';
import { blob, post, today, useGet, type Prefs } from '../api';
import { Dialog, Problem, Seg, Switch } from '../ui';

type Info = { completed: number; attempts: number; vocabulary: number; sentences: number };
type Sys = { schema: number; data_dir: string; ffmpeg: boolean; missing: string[]; backups: number; last_backup: string | null };

const KEYS: [string, string][] = [['replay', 'Replay sentence'], ['playpause', 'Play or pause'], ['phrase', 'Play next phrase'], ['slower', 'Slower'], ['faster', 'Faster'],
  ['loop', 'Repeat on or off'], ['clear', 'Clear answer'], ['skip', 'Skip sentence'], ['previous', 'Previous sentence'], ['next', 'Next sentence']];
export const combo = (e: { altKey: boolean; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; code: string; key: string }) => {
  const k = e.code.startsWith('Key') ? e.code.slice(3).toLowerCase() : e.code.startsWith('Digit') ? e.code.slice(5) : ({ Comma: ',', Period: '.', Slash: '/', Space: 'space' } as Record<string, string>)[e.code] ?? e.key.toLowerCase();
  return [e.ctrlKey && 'ctrl', e.metaKey && 'cmd', e.altKey && 'alt', e.shiftKey && 'shift', k].filter(Boolean).join('+');
};
export const showKey = (s: string) => s.split('+').map((x) => x.length === 1 ? x.toUpperCase() : x[0].toUpperCase() + x.slice(1)).join(' + ');

export default function Settings({ prefs: p, save }: { prefs: Prefs; save: (p: Partial<Prefs>) => void }) {
  const [rec, setRec] = useState(''); const [msg, setMsg] = useState('');
  const strict = p.mode === 'strict';
  const set = (id: string, e: React.KeyboardEvent) => {
    if (e.key === 'Tab') return;
    e.preventDefault(); e.stopPropagation();
    if (e.key === 'Escape') { setRec(''); return; }
    if (['Alt', 'Control', 'Meta', 'Shift'].includes(e.key)) return;
    const c = combo(e);
    if (!/^(ctrl|cmd|alt)\+/.test(c) && !/^f\d+$/.test(c)) { setMsg('Include Alt, Ctrl or Cmd so the shortcut never interferes with typing.'); return; }
    const other = Object.entries(p.shortcuts).find(([k, v]) => k !== id && v === c);
    if (other) { setMsg(`${showKey(c)} is already used for “${KEYS.find((k) => k[0] === other[0])?.[1]}”.`); return; }
    save({ shortcuts: { ...p.shortcuts, [id]: c } }); setRec(''); setMsg('');
  };
  const sys = useGet<Sys>('/api/system'); const file = useRef<HTMLInputElement>(null);
  const [pick, setPick] = useState<{ f: File; i: Info }>(); const [bmsg, setBmsg] = useState(''); const [busy, setBusy] = useState(false);
  const choose = async (f?: File) => { if (!f) return; setBmsg(''); setBusy(true); try { setPick({ f, i: await post<Info>('/api/restore?check_only=true', f) }); } catch (e) { setBmsg((e as Error).message); } setBusy(false); if (file.current) file.current.value = ''; };
  const restore = async () => { setBusy(true); try { await post('/api/restore', pick!.f); location.hash = '/'; location.reload(); } catch (e) { setBmsg((e as Error).message); setPick(undefined); setBusy(false); } };
  const backup = async () => {
    try { const u = URL.createObjectURL(await blob('/api/backup')); const a = document.createElement('a'); a.href = u; a.download = `earshot-backup-${today()}.db`; a.click(); setTimeout(() => URL.revokeObjectURL(u), 10000); } catch (e) { setBmsg((e as Error).message); }
  };
  return <div className="narrow"><h1>Settings</h1>
    <section><h2>Checking your answer</h2>
      <div className="row-set"><span><b>Mode</b><small>{strict ? 'Spelling, capitals, punctuation and accents must all match the book.' : 'Every word must be spelled exactly right. Capitals and punctuation are optional.'}</small></span>
        <Seg label="Checking mode" value={p.mode} set={(mode) => save({ mode })} options={[['spelling', 'Spelling'], ['strict', 'Strict']]} /></div>
      {!strict && <><Switch label="Check punctuation" on={p.punctuation} set={(punctuation) => save({ punctuation })} /><Switch label="Check capital letters" on={p.capitalization} set={(capitalization) => save({ capitalization })} />
        <Switch label="Check accents" hint="Require é, ï and similar letters, as in Honoré." on={p.accents} set={(accents) => save({ accents })} /></>}
      <div className="row-set"><span><b>Tries per sentence</b></span><Seg label="Tries" value={p.max_attempts} set={(max_attempts) => save({ max_attempts })} options={[[0, 'Unlimited'], [1, '1'], [2, '2'], [3, '3'], [5, '5']]} /></div></section>
    <section><h2>Playback</h2>
      <Switch label="Play each sentence automatically" on={p.auto_play} set={(auto_play) => save({ auto_play })} />
      <Switch label="Play again after a mistake" on={p.replay_after_mistake} set={(replay_after_mistake) => save({ replay_after_mistake })} />
      <div className="row-set"><span><b>Speed</b></span><Seg label="Speed" value={p.speed} set={(speed) => save({ speed })} options={[[0.5, '0.5×'], [0.75, '0.75×'], [1, '1×'], [1.25, '1.25×'], [1.5, '1.5×']]} /></div></section>
    <section><h2>Pace</h2>
      <Switch label="Go to the next sentence after a correct answer" on={p.auto_advance} set={(auto_advance) => save({ auto_advance })} />
      {p.auto_advance && <label className="row-set"><span><b>Pause before the next sentence</b><small>{p.advance_delay.toFixed(1)} seconds</small></span><input type="range" min={0} max={8} step={0.5} value={p.advance_delay} onChange={(e) => save({ advance_delay: +e.target.value })} /></label>}
      <label className="row-set"><span><b>Daily goal</b><small>Correct sentences per day</small></span><input type="number" min={1} max={500} value={p.daily_target} onChange={(e) => +e.target.value > 0 && save({ daily_target: +e.target.value })} /></label></section>
    <section><h2>Appearance</h2>
      <div className="row-set"><span><b>Theme</b></span><Seg label="Theme" value={p.theme} set={(theme) => save({ theme })} options={[['system', 'System'], ['light', 'Light'], ['dark', 'Dark']]} /></div>
      <div className="row-set"><span><b>Writing size</b></span><Seg label="Writing size" value={p.typing_size} set={(typing_size) => save({ typing_size })} options={[['medium', 'Medium'], ['large', 'Large'], ['xl', 'Extra large']]} /></div></section>
    <section><h2>Keyboard shortcuts</h2><p className="muted">Enter checks your answer, and moves on after a correct one.</p>
      {KEYS.map(([id, t]) => <div className="row-set" key={id}><b>{t}</b><button className={`key ${rec === id ? 'rec' : ''}`} onClick={() => { setRec(id); setMsg(''); }} onBlur={() => setRec('')} onKeyDown={(e) => rec === id && set(id, e)}>{rec === id ? 'Press keys' : showKey(p.shortcuts[id])}</button></div>)}
      {msg && <Problem>{msg}</Problem>}</section>
    <section><h2>Backup</h2><div className="row-set"><span><b>Progress and timings</b><small>One database file with your text, timings, answers and words. Audio and PDF files are not included.</small></span><button className="btn" onClick={backup}>Download backup</button></div>
      <div className="row-set"><span><b>Restore a backup</b><small>The file is checked first. Your current state is copied before anything is replaced.</small></span><button className="btn" disabled={busy} onClick={() => file.current?.click()}>Choose backup</button><input ref={file} hidden type="file" accept=".db" data-testid="input-restore" onChange={(e) => choose(e.target.files?.[0])} /></div>
      {bmsg && <Problem>{bmsg}</Problem>}
      {sys.data && <p className="muted small wrap">Earshot also keeps a copy for each of the last seven days of use. {sys.data.backups} {sys.data.backups === 1 ? 'copy is' : 'copies are'} in {sys.data.data_dir}, in the backups folder.</p>}
      {sys.data && !sys.data.ffmpeg && <Problem>FFmpeg was not found, so no audio can play. See the installation guide.</Problem>}
      {!!sys.data?.missing.length && <Problem>{sys.data.missing.length} source files are not where Earshot expects them: {sys.data.missing.slice(0, 3).join(', ')}{sys.data.missing.length > 3 && ' and more'}. Run “Find my audiobook files” from the installation folder.</Problem>}</section>
    {pick && <Dialog title="Replace the current data?" close={() => setPick(undefined)}><p>The backup is intact. It holds {pick.i.sentences.toLocaleString()} sentences, {pick.i.completed.toLocaleString()} completed, {pick.i.attempts.toLocaleString()} answers and {pick.i.vocabulary.toLocaleString()} difficult words. What you have now will be saved to the backups folder.</p>
      <button className="btn primary" disabled={busy} onClick={restore} data-testid="button-restore">{busy ? 'Restoring' : 'Restore this backup'}</button></Dialog>}
  </div>;
}
