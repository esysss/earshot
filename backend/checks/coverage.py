import sys,sqlite3,subprocess,json;sys.path.insert(0,'.')
import numpy as np
from app.pipeline import asr
c=sqlite3.connect(sys.argv[1] if len(sys.argv)>1 else '../data/earshot.db');c.row_factory=sqlite3.Row
q=lambda s,*a:c.execute(s,a).fetchall()
print([tuple(r) for r in q("select sa.status,count(*) from sentences s join chapters ch on ch.id=s.chapter_id and ch.included=1 join sentence_audio sa on sa.sentence_id=s.id where s.kind='body' group by 1")])
F={r['id']:r for r in q('select * from audio_files order by seq')}
print('hours',sum(f['duration'] for f in F.values())/3600,len(F))
for ch in q("select * from chapters where included=1 order by position"):
  r=q("select sa.audio_file_id f,sa.start,sa.end_file_id g,sa.end from sentence_audio sa join sentences s on s.id=sa.sentence_id where s.chapter_id=? and s.kind='body' and sa.status in('aligned','review') order by s.id",ch['id'])
  t=lambda x:f"{int(x//60)}:{int(x%60):02}"
  print(ch['title'][:28],f"file {F[r[0]['f']]['seq']} {t(r[0]['start'])} -> file {F[r[-1]['g']]['seq']} {t(r[-1]['end'])}")
rec=asr.recognizer()
for s in q("select s.id,s.text,s.page,sa.status from sentences s join chapters ch on ch.id=s.chapter_id and ch.included=1 left join sentence_audio sa on sa.sentence_id=s.id where s.kind='body' and (sa.status is null or sa.status='unmatched') order by s.id"):
  p=q("select sa.*,s.text from sentence_audio sa join sentences s on s.id=sa.sentence_id where s.id<? and sa.status='aligned' order by s.id desc limit 1",s['id'])[0]
  n=q("select sa.*,s.text from sentence_audio sa join sentences s on s.id=sa.sentence_id where s.id>? and sa.status='aligned' order by s.id limit 1",s['id'])
  n=n[0] if n else None
  print('\n#',s['id'],'p',s['page'],s['text'][:110])
  if not n or p['end_file_id']!=n['audio_file_id']: print('  crosses files',p['end_file_id'],p['end'],n and (n['audio_file_id'],n['start']));continue
  a,b=max(0,p['end']-3),n['start']+3
  if b-a>60: print('  gap',b-a);b=a+60
  pcm=np.frombuffer(subprocess.run(['ffmpeg','-v','error','-ss',str(a),'-t',str(b-a),'-i',F[p['end_file_id']]['path'],'-ar','16000','-ac','1','-f','s16le','-'],capture_output=True).stdout,np.int16)/32768
  st=rec.create_stream();st.accept_waveform(16000,pcm.astype(np.float32));rec.decode_stream(st)
  print(f"  between neighbours {n['start']-p['end']:.1f}s | heard:",st.result.text[:330])
