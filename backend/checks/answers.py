import sys,sqlite3,random,time,collections;sys.path.insert(0,'.')
from app.learning.validate import check,Rules
c=sqlite3.connect(sys.argv[1]);S=c.execute("select s.id,s.text,s.small_caps from sentences s join chapters ch on ch.id=s.chapter_id where s.kind='body' and ch.position between 4 and 17").fetchall()
print(len(S));random.seed(1);bad=collections.Counter();count=collections.Counter();ex=collections.defaultdict(list);T=[]
plain=lambda t:t.replace('’',"'").replace('‘',"'").replace('“','"').replace('”','"')
import re
for i,t,sc in S:
  a=time.time()
  tests={'strict_exact':(t,'strict',1),'strict_keyboard':(plain(t),'strict',1),'spell_lower_nopunct':(re.sub(r'[“”",;:.!?()\[\]…]','',plain(t).replace('…',' ')).lower(),'spelling',1)}
  w=t.split();k=[j for j,x in enumerate(w) if len(re.sub(r'\W','',x))>4 and x.isascii() and x.isalpha()]
  if k:
    j=random.choice(k);x=w[j];p=random.randrange(1,len(x)-1)
    tests['typo_dropped_letter']=(' '.join(w[:j]+[x[:p]+x[p+1:]]+w[j+1:]),'spelling',0)
    if x[p]!=x[p+1]: tests['typo_swapped']=(' '.join(w[:j]+[x[:p]+x[p+1]+x[p]+x[p+2:]]+w[j+1:]),'spelling',0)
  if len(w)>3: tests['missing_word']=(' '.join(w[:1]+w[2:]),'spelling',0)
  if len(w)>3:
    j=random.randrange(1,len(w)); tests['extra_word']=(' '.join(w[:j]+['banana']+w[j:]),'spelling',0)
    
    if re.search(r'\w',w[j-1]): tests['repeated_word']=(' '.join(w[:j]+[w[j-1]]+w[j:]),'spelling',0)
    n0=lambda x:re.sub(r'\W','',x).lower()
    q=[j for j in range(len(w)-1) if n0(w[j])!=n0(w[j+1]) and n0(w[j]) and n0(w[j+1])]
    if q: j=random.choice(q); tests['swapped_words']=(' '.join(w[:j]+[w[j+1],w[j]]+w[j+2:]),'spelling',0)
  for n,(ty,m,want) in tests.items():
    count[n]+=1
    r=check(t,ty,Rules(m),sc)
    if r['correct']!=bool(want): bad[n]+=1; ex[n].append((t[:140],ty[:140],r['errors'][:2]))
  T.append(time.time()-a)
print('tried',dict(count));print('wrong',dict(bad),'max ms',round(max(T)*1000))
for n,v in ex.items():
  for y in v[:8]: print(n,y)
