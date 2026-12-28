"""Private automation endpoints. All state belongs to the league database."""
import json, hashlib, os
import core
from fitness import energy_at
from datetime import datetime, timedelta, timezone
MSK=timezone(timedelta(hours=3))
POS={'ВР':'GK','ЗАЩ':'DF','ПЗ':'MF','НАП':'FW'}
ROUTES={'coach_list','coach_roster','coach_submit','coach_status','coach_assign','auto_jobs','auto_result','auto_alert','auto_reports','auto_ack','coach_reminders','coach_reminder_ack'}
ROUTES.update({'auto_claim_report','coach_test_clubs','coach_test_roster','coach_test_validate','coach_energy'})
def now(): return datetime.now(MSK)
def init(c):
 cols={r[1] for r in c.execute('PRAGMA table_info(clubs)')}
 if 'coach_rating' not in cols:c.execute('ALTER TABLE clubs ADD COLUMN coach_rating INTEGER NOT NULL DEFAULT 60 CHECK(coach_rating BETWEEN 50 AND 100)')
 c.execute('CREATE TABLE IF NOT EXISTS auto_coaches(club_id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, owner INTEGER NOT NULL, identity TEXT NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS auto_submissions(fingerprint TEXT,club_id INTEGER,uid INTEGER,body TEXT,updated TEXT,PRIMARY KEY(fingerprint,club_id))')
 c.execute('CREATE TABLE IF NOT EXISTS auto_alerts(fingerprint TEXT PRIMARY KEY, reason TEXT NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS auto_reports(id TEXT,uid INTEGER,body TEXT,delivered INTEGER DEFAULT 0,PRIMARY KEY(id,uid))')
 c.execute('CREATE TABLE IF NOT EXISTS auto_reminders(id TEXT,uid INTEGER,body TEXT,delivered INTEGER DEFAULT 0,PRIMARY KEY(id,uid))')
 # Revision counters survive rescheduling back to the original date and reused IDs.
 for table,cols in [('schedule',('phase','round','home','away','day')),('clubs',('name','owner_id'))]:
  rev='auto_rev_'+table
  c.execute(f'CREATE TABLE IF NOT EXISTS {rev}(id INTEGER PRIMARY KEY, rev INTEGER NOT NULL)')
  changed=' OR '.join(f'OLD.{x} IS NOT NEW.{x}' for x in cols)
  for action,ref,clause in [('INSERT','NEW',''),('DELETE','OLD',''),('UPDATE','NEW',' OF '+','.join(cols))]:
   # SQLite syntax uses UPDATE OF before ON; WHEN after ON table.
   cond=f' WHEN {changed}' if action=='UPDATE' else ''
   c.execute(f'CREATE TRIGGER IF NOT EXISTS auto_version_{table}_{action.lower()} AFTER {action}{clause} ON {table}{cond} BEGIN INSERT INTO {rev}(id,rev) VALUES({ref}.id,1) ON CONFLICT(id) DO UPDATE SET rev=rev+1; END')
def admins(): return {int(x) for x in os.getenv('ADMIN_IDS','').split(',') if x.strip()}
def revision(c,table,cid):
 r=c.execute('SELECT rev FROM auto_rev_'+table+' WHERE id=?',(cid,)).fetchone();return r[0] if r else 0
def identity(c,cl): return json.dumps([cl['id'],cl['name'],cl['owner_id'],revision(c,'clubs',cl['id'])],ensure_ascii=False)
def enqueue_report(c,mid,body):
 init(c)
 for uid in admins():c.execute('INSERT OR IGNORE INTO auto_reports(id,uid,body) VALUES(?,?,?)',(mid,uid,body))
def club(c,cid):
 r=c.execute('SELECT * FROM clubs WHERE id=?',(cid,)).fetchone()
 if not r: raise ValueError('Клуб больше не существует')
 return r
def permitted(c,cid,uid):
 cl=club(c,cid); a=c.execute('SELECT * FROM auto_coaches WHERE club_id=?',(cid,)).fetchone()
 return uid==cl['owner_id'] or (a and a['uid']==uid and a['identity']==identity(c,cl))
def fingerprint(c,f):
 s=c.execute('SELECT * FROM season_config').fetchone()
 if not s: raise ValueError('Сезон ещё не начался')
 return hashlib.sha256(json.dumps([s['seed'],s['start'],f['id'],f['phase'],f['round'],f['day'],revision(c,'schedule',f['id']),identity(c,club(c,f['home'])),identity(c,club(c,f['away']))],ensure_ascii=False).encode()).hexdigest()
def cutoff(f): return datetime.fromisoformat(f['day']+'T11:00:00+03:00')
def opens(f): return cutoff(f)-timedelta(hours=17)
def simulation_time(f): return cutoff(f)+timedelta(minutes=30)
def eligible(c,cid,day):
 return [dict(id=p['id'],name=p['name'],pos=POS[p['position']],rating=p['rating'],energy=energy_at(p,day)) for p in c.execute('SELECT p.* FROM players p LEFT JOIN loans l ON l.player_id=p.id WHERE p.club_id=? AND p.injury=0 AND p.suspension=0 AND p.contract_season>=? AND (l.end IS NULL OR l.end>=?) ORDER BY p.position,p.name,p.id',(cid,core.contract_base(c),day)) if p['position'] in POS]
def coach_info(c,cid):
 cl=club(c,cid)
 return dict(coach_name=cl['coach'] if 'coach' in cl.keys() else None,coach_rating=int(cl['coach_rating']))
def validate(c,f,cid,body):
 roster={p['id']:p for p in eligible(c,cid,max(f['day'],now().date().isoformat()))}
 start=body['start']; bench=body['bench']; allids=start+bench
 if len(start)!=11 or len(bench)>9 or len(set(allids))!=len(allids) or not all(i in roster for i in allids): raise ValueError('Нужно 11 доступных уникальных игроков и до 9 запасных')
 if sum(roster[i]['pos']=='GK' for i in start)!=1: raise ValueError('В основе нужен ровно один вратарь')
 parts=body['parts']
 if not isinstance(parts,list) or not 1<=len(parts)<=3 or any(not isinstance(p,str) or not p.strip() or len(p.encode('utf-16-le'))//2>4096 for p in parts): raise ValueError('Тактика: от одного до трёх сообщений')
 roles=body.get('set_pieces',{})
 if not isinstance(roles,dict) or any(k not in ('free_kick_near','free_kick_far','corner_right','corner_left') or v not in allids for k,v in roles.items()):raise ValueError('Исполнитель стандарта должен быть в заявке')
 for key in ('captain','penalty_taker'):
  if key in body and body[key] not in start:raise ValueError('Капитан и пенальтист должны быть в основе')
 tactic='\n'.join(parts)
 scheme=body.get('scheme','')
 if scheme and not tactic.startswith('Схема:'):tactic='Схема: '+str(scheme)+'\n'+tactic
 subs=body.get('substitutions','Нет')
 if subs.casefold() not in ('нет','—','-','') and not any(p.startswith('Замены:') for p in parts):tactic+='\nЗамены: '+subs
 planned=body.get('planned',[])
 if not isinstance(planned,list) or len(planned)>5:raise ValueError('До пяти плановых замен')
 for change in planned:
  if not isinstance(change,dict) or type(change.get('minute'))!=int or not 1<=change['minute']<=120 or change.get('out') not in start or change.get('incoming') not in bench or (roster[change['out']]['pos']=='GK')!=(roster[change['incoming']]['pos']=='GK'):raise ValueError('Недопустимая замена')
 if len({x['out'] for x in planned})!=len(planned) or len({x['incoming'] for x in planned})!=len(planned):raise ValueError('Повтор замены')
 return dict(planned=planned,start=[roster[i] for i in start],bench=[roster[i] for i in bench],tactic=tactic,set_pieces=roles,penalty_taker=body.get('penalty_taker'),captain=body.get('captain'),**coach_info(c,cid))
def fixture(c,fid):
 f=c.execute('SELECT * FROM schedule WHERE id=? AND match_id IS NULL',(fid,)).fetchone()
 if not f: raise ValueError('Матч закрыт или больше не существует')
 return f
def info(c,f,cid):
 fp=fingerprint(c,f);r=c.execute('SELECT * FROM auto_submissions WHERE fingerprint=? AND club_id=?',(fp,cid)).fetchone()
 valid=False
 if r and permitted(c,cid,r['uid']):
  try: validate(c,f,cid,json.loads(r['body']));valid=True
  except ValueError: pass
 return dict(id=f['id'],club_id=cid,home=club(c,f['home'])['name'],away=club(c,f['away'])['name'],day=f['day'],round=f['round'],phase=f['phase'],fingerprint=fp,closed=not opens(f)<=now()<cutoff(f),window=('early' if now()<opens(f) else 'closed' if now()>=cutoff(f) else 'open'),opens=opens(f).isoformat(),cutoff=cutoff(f).isoformat(),submitted=valid)
def job(c,f):
 import league
 if league.fixture(c,f['home'],f['away'])['id']!=f['id']:raise ValueError('Порядок матчей изменился')
 if c.execute('SELECT 1 FROM match_queue WHERE published IS NULL AND (home IN (?,?) OR away IN (?,?))',(f['home'],f['away'],f['home'],f['away'])).fetchone():raise ValueError('Ожидается публикация предыдущего матча')
 fp=fingerprint(c,f);teams=[];ids=[f['home'],f['away']]
 for cid in ids:
  r=c.execute('SELECT * FROM auto_submissions WHERE fingerprint=? AND club_id=?',(fp,cid)).fetchone()
  team=None
  if r and permitted(c,cid,r['uid']):
   try:team=validate(c,f,cid,json.loads(r['body']))
   except ValueError:pass
  teams.append(team)
 data=dict(fingerprint=fp,fixture_id=f['id'],ids=ids,clubs=[club(c,i)['name'] for i in ids],teams=teams,capacity=club(c,ids[0])['capacity'],phase=f['phase'],day=f['day'])
 data['snapshot']=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 return data
def handle(c,route,d):
 init(c);uid=int(d.get('uid',0));cid=int(d.get('club_id',0))
 if route.startswith('coach_test_'):
  if uid not in admins():raise ValueError('Нет доступа к тестовому режиму')
  day=now().date().isoformat()
  if route=='coach_test_clubs':return {'clubs':[dict(id=r['id'],name=r['name']) for r in c.execute('SELECT id,name FROM clubs ORDER BY name')]}
  cl=club(c,cid)
  if route=='coach_test_roster':return {'id':cid,'name':cl['name'],'players':eligible(c,cid,day),**coach_info(c,cid)}
  return {'name':cl['name'],'team':validate(c,{'day':day},cid,d['body'])}
 if route=='coach_assign':
  cl=club(c,cid)
  if uid!=cl['owner_id'] and uid not in admins():raise ValueError('Только владелец или администратор')
  coach=int(d['coach'])
  if coach<=0:c.execute('DELETE FROM auto_coaches WHERE club_id=?',(cid,))
  else:c.execute('INSERT OR REPLACE INTO auto_coaches VALUES(?,?,?,?)',(cid,coach,cl['owner_id'],identity(c,cl)))
  # Remove submissions by former delegated trainers, even if they are reappointed later.
  c.execute('DELETE FROM auto_submissions WHERE club_id=? AND uid<>? AND uid<>?',(cid,cl['owner_id'],coach))
  return {'ok':True}
 if route=='coach_reminders':
  n=now();day=(n.date()+timedelta(days=int(n.hour>=18))).isoformat();items=[]
  if n.hour>=18 or n.hour<11:
   for f in c.execute('SELECT * FROM schedule WHERE match_id IS NULL AND day=?',(day,)):
    if not opens(f)<=n<cutoff(f):continue
    try:fp=fingerprint(c,f)
    except ValueError:continue
    for cid in (f['home'],f['away']):
     if info(c,f,cid)['submitted']:continue
     cl=club(c,cid);a=c.execute('SELECT uid FROM auto_coaches WHERE club_id=?',(cid,)).fetchone();target=a['uid'] if a and permitted(c,cid,a['uid']) else cl['owner_id']
     stage=23 if n.hour>=23 or n.hour<11 else 18
     key=f'{fp}:{cid}:{stage}'
     text=f"TFCA · {cl['name']}: заявка на матч {club(c,f['home'])['name']} — {club(c,f['away'])['name']} ещё не принята. Приём до 11:00 МСК. /start"
     c.execute('INSERT OR IGNORE INTO auto_reminders(id,uid,body) VALUES(?,?,?)',(key,target,text))
     r=c.execute('SELECT id,uid,body FROM auto_reminders WHERE id=? AND uid=? AND delivered=0',(key,target)).fetchone()
     if r:items.append(dict(r))
  return {'items':items}
 if route=='coach_reminder_ack':
  c.execute('UPDATE auto_reminders SET delivered=1 WHERE id=? AND uid=?',(d['id'],uid));return {'ok':True}
 if route=='auto_reports':return {'items':[dict(r) for r in c.execute('SELECT id,uid,body FROM auto_reports WHERE delivered=0 LIMIT 40')]}
 if route=='auto_claim_report':
  # receive() holds BEGIN IMMEDIATE; only one worker can reserve this report.
  row=c.execute('SELECT id,uid,body FROM auto_reports WHERE id=? AND uid=? AND delivered=0',(d['id'],uid)).fetchone()
  if not row:return {'item':None}
  c.execute('UPDATE auto_reports SET delivered=2 WHERE id=? AND uid=? AND delivered=0',(d['id'],uid))
  return {'item':dict(row)}
 if route=='auto_ack':
  c.execute('UPDATE auto_reports SET delivered=1 WHERE id=? AND uid=?',(d['id'],uid));return {'ok':True}
 if route=='coach_energy':
  cl=club(c,cid)
  if not (permitted(c,cid,uid) or uid in admins()):raise ValueError('Нет доступа к составу')
  players=[dict(name=p['name'],pos=p['position'],rating=p['rating'],energy=energy_at(p),injury=p['injury'],suspension=p['suspension']) for p in c.execute('SELECT * FROM players WHERE club_id=? ORDER BY position,name,id',(cid,))]
  return dict(name=cl['name'],players=players)
 if route=='coach_list':
  clubs=[dict(id=r['id'],name=r['name'],owner=r['owner_id']==uid) for r in c.execute('SELECT * FROM clubs') if permitted(c,r['id'],uid) or uid in admins()]
  fixtures=[]
  for cl in clubs:
   if not permitted(c,cl['id'],uid):continue
   for f in c.execute('SELECT * FROM schedule WHERE match_id IS NULL AND (home=? OR away=?) ORDER BY day,id',(cl['id'],cl['id'])):
    if f['day']>=now().date().isoformat():fixtures.append(info(c,f,cl['id']));break
  return dict(clubs=clubs,fixtures=fixtures,test_admin=uid in admins())
 if route.startswith('coach_'):
  f=fixture(c,int(d['fixture_id']))
  if cid not in (f['home'],f['away']) or not permitted(c,cid,uid):raise ValueError('Нет доступа к этому матчу')
  inf=info(c,f,cid)
  if route=='coach_roster':return dict(**inf,players=eligible(c,cid,f['day']),**coach_info(c,cid))
  if route=='coach_status':return inf
  if inf['closed']:raise ValueError('Приём заявок: с 18:00 предыдущего дня до 11:00 МСК')
  if d['fingerprint']!=inf['fingerprint']:raise ValueError('Матч изменился. Откройте актуальное расписание заново')
  body=d['body'];validate(c,f,cid,body)
  c.execute('INSERT OR REPLACE INTO auto_submissions VALUES(?,?,?,?,?)',(inf['fingerprint'],cid,uid,json.dumps(body,ensure_ascii=False),now().isoformat()))
  return {'ok':True}
 if route=='auto_jobs':
  jobs=[]
  for f in c.execute('SELECT * FROM schedule WHERE match_id IS NULL AND day<=? ORDER BY day,id',(now().date().isoformat(),)):
   if now()<simulation_time(f):continue
   if f['day']<now().date().isoformat():
    try:
     fp=fingerprint(c,f);enqueue_report(c,'late-'+fp,f"TFCA · матч #{f['id']} за {f['day']} не проведён. Автоматическая симуляция по изменившимся данным следующего дня отключена. Перенесите матч или решите вручную.")
    except ValueError:pass
    continue
   try:jobs.append(job(c,f))
   except ValueError as exc:
    try:enqueue_report(c,'blocked-'+fingerprint(c,f),f"TFCA · матч #{f['id']} пока заблокирован: {exc}")
    except ValueError:pass
    continue
  return {'jobs':jobs}
 if route=='auto_alert':
  new=bool(c.execute('INSERT OR IGNORE INTO auto_alerts VALUES(?,?)',(d['fingerprint'],str(d['reason'])[:1000])).rowcount)
  if new:enqueue_report(c,'alert-'+d['fingerprint'],str(d['reason'])[:3500])
  return {'new':new}
 raise ValueError('Неизвестный маршрут')
