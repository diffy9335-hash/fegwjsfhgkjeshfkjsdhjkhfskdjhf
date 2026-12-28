import automation
import league
import core
from fitness import energy_at, energy_after, intensity
from contextlib import contextmanager
import os, json, sqlite3, hmac, time, threading, logging
from datetime import datetime, timedelta, timezone
MSK=timezone(timedelta(hours=3))
POS={'GK':'ВР','DF':'ЗАЩ','MF':'ПЗ','FW':'НАП'}
KEYS=('minutes','goals','assists','saves','tackles','yellow','red')
@contextmanager
def connect(path):
 c=sqlite3.connect(path,timeout=15);c.row_factory=sqlite3.Row
 try:
  with c:yield c
 finally:c.close()

def init(path):
 with connect(path) as c:
  c.execute('BEGIN IMMEDIATE')
  c.execute('CREATE TABLE IF NOT EXISTS match_queue (id TEXT PRIMARY KEY, home INTEGER NOT NULL, away INTEGER NOT NULL, home_name TEXT NOT NULL, away_name TEXT NOT NULL, hg INTEGER NOT NULL, ag INTEGER NOT NULL, payload TEXT NOT NULL, due TEXT NOT NULL, published TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS match_cards (player_id TEXT PRIMARY KEY, yellow INTEGER NOT NULL DEFAULT 0)')
  league.init(c)
  automation.init(c)

def next_due(now=None):
 now=now or datetime.now(MSK);now=now.astimezone(MSK);d=now.replace(hour=16,minute=0,second=0,microsecond=0)
 if now>=d:d+=timedelta(days=1)
 return d.isoformat()

def resolve(c,data):
 names=data['clubs'];teams=data['teams']; result=[]; ids=[]
 if len(names)!=2 or len(teams)!=2:raise ValueError('Нужны два клуба')
 for name,team in zip(names,teams):
  club=c.execute('SELECT * FROM clubs WHERE name_key=?',(name.strip().casefold(),)).fetchone()
  if not club:raise ValueError('Клуб не зарегистрирован: '+name)
  ids.append(club['id']); roster=list(c.execute('SELECT * FROM players WHERE club_id=?',(club['id'],)));used=set();mapped=[]
  if len(team['start'])!=11 or len(team['bench'])>9:raise ValueError('Нужно 11 основных и до 9 запасных')
  for p in team['start']+team['bench']:
   name,sep,pid=p['name'].partition(' #'); candidates=[x for x in roster if (x['id']==pid.strip() if sep else x['name'].casefold()==name.strip().casefold()) and x['position']==POS.get(p['pos'])]
   if len(candidates)!=1:raise ValueError('Игрок не найден или неоднозначен: '+p['name']+' (укажите Имя #ID)')
   x=candidates[0]
   if x['id'] in used or x['injury'] or x['suspension'] or x['contract_season']<core.contract_base(c):raise ValueError('Игрок повторяется или недоступен: '+name)
   used.add(x['id']);mapped.append(dict(id=x['id'],name=x['name'],rating=x['rating'],energy=energy_at(x),pos=p['pos']))
  result.append(dict(start=mapped[:11],bench=mapped[11:]))
 if ids[0]==ids[1]:raise ValueError('Клубы совпадают')
 return ids,result

def receive(path,route,data):
 with connect(path) as c:
  c.execute('BEGIN IMMEDIATE')
  endpoint=route.rsplit('/',1)[-1]
  if endpoint in automation.ROUTES and endpoint!='auto_result':return automation.handle(c,endpoint,data)
  auto=endpoint=='auto_result'
  if route=='/api/tfca/calendar':
   rr=c.execute('SELECT s.id,s.phase,s.round,s.day,h.name home,a.name away,h.capacity FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away WHERE s.match_id IS NULL ORDER BY s.day,s.id').fetchall()
   return {'fixtures':[dict(r) for r in rr]}
  if not c.execute('SELECT 1 FROM season_config').fetchone():raise ValueError('Сезон TFCA ещё не запущен. Официальные матчи недоступны.')
  if route=='/api/tfca/resolve':
   ids,teams=resolve(c,data)
   h,a=ids
   f=league.fixture(c,h,a)
   if f:
    for team in teams:
     for p in team['start']+team['bench']:
      row=c.execute('SELECT * FROM players WHERE id=?',(p['id'],)).fetchone();p['energy']=energy_at(row,f['day']);loan=c.execute('SELECT end FROM loans WHERE player_id=?',(p['id'],)).fetchone()
      if loan and loan[0]<f['day']:raise ValueError('Аренда завершится до матча: '+p['name'])
   if not f and c.execute('SELECT 1 FROM match_queue WHERE (home=? AND away=?) OR (home=? AND away=?)',(h,a,a,h)).fetchone():raise ValueError('Эта пара уже сыграла в первом круге')
   if c.execute('SELECT 1 FROM match_queue WHERE published IS NULL AND (home IN (?,?) OR away IN (?,?))',(h,a,h,a)).fetchone():raise ValueError('Один из клубов ожидает публикации предыдущего матча')
   return {'ids':ids,'teams':teams,'fixture_id':f['id'] if f else None,'phase':f['phase'] if f else 'league','capacity':c.execute('SELECT capacity FROM clubs WHERE id=?',(h,)).fetchone()[0]}
  mid=str(data['id']);existing=c.execute('SELECT * FROM match_queue WHERE id=?',(mid,)).fetchone()
  if existing:
   if json.loads(existing['payload'])!=json.loads(json.dumps(data,ensure_ascii=False)):raise ValueError('ID уже занят другим результатом')
   return {'due':existing['due'],'published':bool(existing['published'])}
  ids=data['ids'];h,a=ids
  technical=False
  if auto:
   af=automation.fixture(c,data['fixture_id']); j=automation.job(c,af)
   if automation.now()<automation.simulation_time(af):raise ValueError('Слишком рано')
   if af['day']!=automation.now().date().isoformat():raise ValueError('Дата матча изменилась или наступил следующий день')
   if j['snapshot']!=data.get('snapshot') or j['ids']!=ids:raise ValueError('Данные матча изменились')
   missing=[i for i,t in enumerate(j['teams']) if t is None]
   technical=bool(data.get('technical'))
   if technical:
    expected=[0,0] if len(missing)==2 else [0,3] if missing==[0] else [3,0] if missing==[1] else None
    if expected is None or bool(data.get('double_forfeit'))!=(len(missing)==2) or data['goals']!=expected or data['stats']!=[[],[]] or data['crowd']!=0:raise ValueError('Неверное техническое поражение')
   elif missing:raise ValueError('Нет двух допустимых составов')
   else:
    for i,t in enumerate(j['teams']):
     if {p['id'] for p in t['start']+t['bench']}!={p['id'] for p in data['stats'][i]}:raise ValueError('Состав результата изменился')
  if data.get('double_forfeit') and (not auto or not technical):raise ValueError('Двойное ТП допускается только при проверенном отсутствии обеих заявок')
  if h==a:raise ValueError('Клубы совпадают')
  f=league.fixture(c,h,a)
  if f and data.get('fixture_id')!=f['id']:raise ValueError('ID матча календаря не совпадает')
  if not f and c.execute('SELECT 1 FROM match_queue WHERE (home=? AND away=?) OR (home=? AND away=?)',(h,a,a,h)).fetchone():raise ValueError('Эта пара уже зарегистрирована в первом круге')
  if c.execute('SELECT 1 FROM match_queue WHERE published IS NULL AND (home IN (?,?) OR away IN (?,?))',(h,a,h,a)).fetchone():raise ValueError('Один из клубов ожидает публикации предыдущего матча')
  clubs=[c.execute('SELECT * FROM clubs WHERE id=?',(i,)).fetchone() for i in ids]
  if not all(clubs):raise ValueError('Клуб не найден')
  g=data['goals'];crowd=data['crowd']; stats=data['stats']
  if len(g)!=2 or any(type(v)!=int or not 0<=v<=100 for v in g) or type(crowd)!=int or not 0<=crowd<=clubs[0]['capacity']:raise ValueError('Неверный счёт или посещаемость')
  if len(stats)!=2:raise ValueError('Неверная статистика')
  for i,side in enumerate(stats):
   if not technical and not 11<=len(side)<=20:raise ValueError('Неверное количество игроков')
   seen=set()
   for s in side:
    pid=s['id'];p=c.execute('SELECT club_id,injury,suspension,contract_season FROM players WHERE id=?',(pid,)).fetchone()
    if not p or p[0]!=ids[i] or pid in seen or p['injury'] or p['suspension'] or p['contract_season']<core.contract_base(c):raise ValueError('Игрок недоступен или неверный ID')
    loan=c.execute('SELECT end FROM loans WHERE player_id=?',(pid,)).fetchone()
    if f and loan and loan[0]<f['day']:raise ValueError('Аренда завершится до матча')
    seen.add(pid)
    if any(type(s[k])!=int or not 0<=s[k]<=120 for k in KEYS):raise ValueError('Неверная статистика')
    if 'match_rating' in s:
     score=s['match_rating']
     if s['minutes']==0:
      if score is not None:raise ValueError('Неигравший футболист не получает оценку')
     elif type(score) not in (int,float) or not 1<=score<=10:raise ValueError('Неверная оценка матча')
   if not technical and sum(s['goals'] for s in side)!=g[i]:raise ValueError('Голы не совпадают со счётом')
  if f and f['phase'].startswith('cup') and g[0]==g[1] and not data.get('double_forfeit'):
   p=data.get('penalties')
   if not isinstance(p,list) or len(p)!=2 or any(type(x)!=int or x<0 for x in p) or p[0]==p[1]:raise ValueError('Нужен результат пенальти')
  due=next_due()
  if f:due=f['day']+'T16:00:00+03:00'
  c.execute('INSERT INTO match_queue(id,home,away,home_name,away_name,hg,ag,payload,due,fixture_id) VALUES(?,?,?,?,?,?,?,?,?,?)',(mid,h,a,clubs[0]['name'],clubs[1]['name'],*g,json.dumps(data,ensure_ascii=False),due,f['id'] if f else None))
  if f:c.execute('UPDATE schedule SET match_id=? WHERE id=?',(mid,f['id']))
  if auto:
   report=f"TFCA · #{f['id']}\n{clubs[0]['name']} {g[0]}:{g[1]} {clubs[1]['name']}\nПубликация: {due}\n"+str(data.get('admin_report',''))
   automation.enqueue_report(c,mid,report)
  return {'due':due,'published':False}

def publish(path,now=None):
 now=(now or datetime.now(MSK)).astimezone(MSK).isoformat()
 with connect(path) as c:
  c.execute('BEGIN IMMEDIATE')
  for m in c.execute('SELECT * FROM match_queue WHERE published IS NULL AND due<=? ORDER BY due,id',(now,)).fetchall():
   d=json.loads(m['payload']);g=d['goals']
   fixture_day=c.execute('SELECT day FROM schedule WHERE id=?',(m['fixture_id'],)).fetchone()
   day=fixture_day[0] if fixture_day else m['due'][:10]
   for i,cid in enumerate((m['home'],m['away'])):
    if not d.get('technical'):c.execute('UPDATE players SET injury=max(0,injury-1), suspension=max(0,suspension-1) WHERE club_id=?',(cid,))
    reward=0 if d.get('double_forfeit') else 300000 if g[i]>g[1-i] else 100000 if g[i]==g[1-i] else 0
    for amount,reason in ((reward,'Результат матча '+m['id']), (d['crowd']*10 if i==0 else 0,'Билеты матча '+m['id'])):
     if amount:
      c.execute('UPDATE clubs SET balance=balance+? WHERE id=?',(amount,cid));c.execute('INSERT INTO ledger(club_id,amount,reason) VALUES(?,?,?)',(cid,amount,reason))
    for s in d['stats'][i]:
     pid=s['id'];row=c.execute('SELECT * FROM players WHERE id=?',(pid,)).fetchone()
     if row and s['minutes']>0:
      review=(d.get('tactical_review') or {}).get(('a','b')[i],{})
      new=energy_after(energy_at(row,day),s['minutes'],row['position'],intensity(review.get('clean','')))
      c.execute('UPDATE players SET energy=?,energy_day=? WHERE id=?',(new,day,pid))
     c.execute('UPDATE players SET goals=goals+?,assists=assists+?,saves=saves+?,tackles=tackles+?,minutes=minutes+?,injury=max(injury,?),suspension=max(suspension,?) WHERE id=?',(s['goals'],s['assists'],s['saves'],s['tackles'],s['minutes'],{'лёгкая':1,'средняя':2,'тяжёлая':4,'не может продолжать':2}.get(s['injury'],1 if s['injury'] else 0),(1 if s['yellow']>=2 else 2) if s['red'] else 0,pid))
     c.execute('INSERT INTO match_cards(player_id,yellow) VALUES(?,?) ON CONFLICT(player_id) DO UPDATE SET yellow=yellow+excluded.yellow',(pid,0 if s['red'] and s['yellow']==2 else s['yellow']))
     if c.execute('SELECT yellow FROM match_cards WHERE player_id=?',(pid,)).fetchone()[0]>=3:
      c.execute('UPDATE match_cards SET yellow=yellow-3 WHERE player_id=?',(pid,));c.execute('UPDATE players SET suspension=max(suspension,1) WHERE id=?',(pid,))
   c.execute('UPDATE match_queue SET published=? WHERE id=?',(now,m['id']))
   for i,cid in enumerate((m['home'],m['away'])):
    injury=[s['name'] if 'name' in s else s['id'] for s in d['stats'][i] if s['injury']]
    reds=[s['name'] if 'name' in s else s['id'] for s in d['stats'][i] if s['red']]
    if injury or reds:league.notice(c,cid,'После матча: травмы — '+(', '.join(injury) or 'нет')+'; красные карточки — '+(', '.join(reds) or 'нет'),f"health:{m['id']}:{cid}")
   for cid in (m['home'],m['away']):league.notice(c,cid,f"Результат: {m['home_name']} {m['hg']}:{m['ag']} {m['away_name']}"+(" · двойное ТП (0 очков)" if d.get("double_forfeit") else ""),f"result:{m['id']}:{cid}")
  league.advance(c)
  league.publish_playoff(c,now)
  if c.execute("SELECT 1 FROM sqlite_master WHERE name='transfer_list'").fetchone():league.maintenance(c)

def start(path):
 init(path)
 def worker():
  while True:
   try:publish(path)
   except Exception:logging.exception('TFCA publication failed')
   time.sleep(5)
 threading.Thread(target=worker,daemon=True).start()

def handle(handler,path,route):
 def send(code,data):handler.send(code,json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8')
 secret=os.getenv('TFCA_COACH_KEY','') if route.rsplit('/',1)[-1].startswith('coach_') else os.getenv('TFCA_SYNC_KEY','');provided=handler.headers.get('Authorization','')
 if not secret or not hmac.compare_digest(provided,'Bearer '+secret):return send(403,{'error':'Forbidden'})
 try:
  n=int(handler.headers.get('Content-Length','0'))
  if not 0<n<=200000:return send(400,{'error':'Invalid size'})
  return send(200,receive(path,route,json.loads(handler.rfile.read(n))))
 except (ValueError,KeyError,TypeError,IndexError) as exc:return send(400,{'error':str(exc)})
 except Exception:logging.exception('TFCA API error');return send(500,{'error':'Database error'})
