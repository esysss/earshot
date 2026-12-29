"""Independent timing check: cut random sentences exactly as the app plays them, transcribe the cut, compare with the PDF."""
import sys,random,sqlite3,json,subprocess,collections;sys.path.insert(0,'.')
import numpy as np
from app import clips
from app.pipeline import asr
from app.textnorm import norm_words
from rapidfuzz.distance import Levenshtein
c=sqlite3.connect(sys.argv[1]);c.row_factory=sqlite3.Row;N=int(sys.argv[2]);random.seed(int(sys.argv[3]))
R=c.execute("""select s.id,s.text,ch.title,f.path,g.path p2,f.duration d,sa.start a,sa.end b,f.id=g.id same,sa.confidence cf from sentences s join chapters ch on ch.id=s.chapter_id and ch.included=1 join sentence_audio sa on sa.sentence_id=s.id
 join audio_files f on f.id=sa.audio_file_id join audio_files g on g.id=sa.end_file_id where s.kind='body' and sa.status='aligned' and s.word_count>=4""").fetchall()
by=collections.defaultdict(list)
for r in R: by[r['title']].append(r)
S=[x for v in by.values() for x in random.sample(v,min(len(v),N//len(by)))]
rec=asr.recognizer();bad=[];wer=[];first=last=0
for r in S:
  seg=[(r['path'],r['a'],r['b'])] if r['same'] else [(r['path'],r['a'],r['d']),(r['p2'],0,r['b'])]
  p=clips.clip(seg);pcm=np.frombuffer(subprocess.run(['ffmpeg','-v','error','-i',str(p),'-ar','16000','-ac','1','-f','s16le','-'],capture_output=True).stdout,np.int16)/32768
  pcm=np.concatenate([np.zeros(8000),pcm,np.zeros(8000)]).astype(np.float32)
  s=rec.create_stream();s.accept_waveform(16000,pcm);rec.decode_stream(s);h=norm_words(s.result.text);t=norm_words(r['text'])
  e=Levenshtein.distance(h,t)/len(t);wer.append(e);sim=lambda x,y:Levenshtein.normalized_similarity(x,y)>=.5
  f=bool(h) and (sim(h[0],t[0]));l=bool(h) and sim(h[-1],t[-1]);first+=f;last+=l
  if not f or not l or len(h)>len(t)+1: bad.append((r['id'],round(r['cf'],2),r['title'][:7],' '.join(t[:6]),'|',' '.join(h[:6]),'##',' '.join(t[-5:]),'|',' '.join(h[-5:]),len(t),len(h)))
print(len(S),'clips; mean word difference',round(np.mean(wer),4),'first word ok',first,'last word ok',last)
for b in bad: print(b)
