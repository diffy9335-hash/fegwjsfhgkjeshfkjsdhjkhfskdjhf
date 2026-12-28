"""Season 1 scheduling and lifecycle. All dates in Moscow time."""
import random, json
from collections import Counter
from itertools import combinations
import core
from datetime import datetime,date,timedelta,timezone
MSK=timezone(timedelta(hours=3))
DAYS={0,1,3,4}
SEASON_START=None
SEASON_DATES=[]
CUP_DATES={}
def today():return datetime.now(MSK).date()
def init(c):
 c.execute('CREATE TABLE IF NOT EXISTS season_config (id INTEGER PRIMARY KEY CHECK(id=1),start TEXT,seed INTEGER)')
 c.execute('CREATE TABLE IF NOT EXISTS schedule (id INTEGER PRIMARY KEY,phase TEXT NOT NULL,round INTEGER NOT NULL,home INTEGER NOT NULL,away INTEGER NOT NULL,day TEXT NOT NULL,match_id TEXT UNIQUE,UNIQUE(phase,round,home,away))')
 c.execute('CREATE TABLE IF NOT EXISTS groups (club_id INTEGER PRIMARY KEY,name TEXT NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS rating_history (player_id TEXT,round INTEGER,old INTEGER,new INTEGER,reason TEXT,PRIMARY KEY(player_id,round))')
 c.execute('CREATE TABLE IF NOT EXISTS season_events (key TEXT PRIMARY KEY)')
 c.execute('CREATE TABLE IF NOT EXISTS playoff (id INTEGER PRIMARY KEY CHECK(id=1),club_id INTEGER NOT NULL,opponent TEXT,day TEXT,hg INTEGER,ag INTEGER,pen_h INTEGER,pen_a INTEGER,due TEXT,published TEXT)')
 c.execute('CREATE TABLE IF NOT EXISTS season_outcomes (club_id INTEGER PRIMARY KEY,place INTEGER,status TEXT NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS notices (id INTEGER PRIMARY KEY,club_id INTEGER,body TEXT,unique_key TEXT UNIQUE,delivered INTEGER DEFAULT 0)')
 cols={r[1] for r in c.execute('PRAGMA table_info(notices)')}
 if 'attempts' not in cols:c.execute('ALTER TABLE notices ADD COLUMN attempts INTEGER DEFAULT 0')
 if 'next_try' not in cols:c.execute("ALTER TABLE notices ADD COLUMN next_try TEXT DEFAULT ''")
 c.execute('CREATE TABLE IF NOT EXISTS loans (player_id TEXT PRIMARY KEY,lender INTEGER,borrower INTEGER,end TEXT,fee INTEGER)')
 c.execute('CREATE TABLE IF NOT EXISTS loan_offers (id INTEGER PRIMARY KEY,player_id TEXT,lender INTEGER,borrower INTEGER,end TEXT,fee INTEGER,status TEXT DEFAULT \'pending\')')
 c.execute('CREATE TABLE IF NOT EXISTS movement (id INTEGER PRIMARY KEY,player_id TEXT,source INTEGER,destination INTEGER,amount INTEGER,kind TEXT,day TEXT)')
 if 'fixture_id' not in {r[1] for r in c.execute('PRAGMA table_info(match_queue)')}:c.execute('ALTER TABLE match_queue ADD COLUMN fixture_id INTEGER')
 c.execute('CREATE UNIQUE INDEX IF NOT EXISTS match_fixture_unique ON match_queue(fixture_id) WHERE fixture_id IS NOT NULL')
def dates(start,n,days=DAYS):
 result=[]
 while len(result)<n:
  if start.weekday() in days:result.append(start.isoformat())
  start+=timedelta(days=1)
 return result
def circle(ids):
 ids=list(ids);n=len(ids);index={x:i for i,x in enumerate(ids)}
 for r in range(n-1):
  yield [(a,b) if 0<(index[b]-index[a])%n<=n//2 else (b,a) for a,b in zip(ids[:n//2],reversed(ids[n//2:]))]
  ids=[ids[0],ids[-1],*ids[1:-1]]
def draw(c,ids,phase,first,ds):
 for r,(pairs,day) in enumerate(zip(circle(ids),ds),first):
  c.executemany('INSERT INTO schedule(phase,round,home,away,day) VALUES(?,?,?,?,?)',[(phase,r,a,b,day) for a,b in pairs])
def validate_calendar(ids, rows):
 ids=set(ids); rows=list(rows)
 if len(ids)!=20 or len(rows)!=380:raise ValueError('Календарь: требуется 20 клубов и 380 матчей')
 expected={frozenset(p) for p in combinations(ids,2)}
 directed=Counter(); halves=[Counter(),Counter()]
 for r in range(1,39):
  matches=[(h,a) for rr,h,a in rows if rr==r]
  if len(matches)!=10 or Counter(x for p in matches for x in p)!=Counter(ids):raise ValueError(f'Некорректный тур {r}')
  for h,a in matches:
   directed[h,a]+=1;halves[(r-1)//19][frozenset((h,a))]+=1
 if any(set(half)!=expected or any(v!=1 for v in half.values()) for half in halves):raise ValueError('Повтор или пропуск пары в круге')
 if any(directed[h,a]!=1 or directed[a,h]!=1 for h,a in combinations(ids,2)):raise ValueError('Нарушен баланс дома/в гостях')

def calendar_rows(ids):
 pairs=list(circle(ids))
 rows=[(i+1,h,a) for i,pp in enumerate(pairs+[[ (a,h) for h,a in p] for p in pairs]) for h,a in pp]
 validate_calendar(ids,rows)
 return rows

def insert_calendar(c,ids,ds):
 rows=calendar_rows(ids)
 c.executemany("INSERT INTO schedule(phase,round,home,away,day) VALUES('league',?,?,?,?)",[(r,h,a,ds[r-1]) for r,h,a in rows])
 validate_calendar(ids,c.execute("SELECT round,home,away FROM schedule WHERE phase='league'"))

def start(c,start_day):
 start_day=date.fromisoformat(start_day)
 if start_day<=today():raise ValueError('Выберите будущую дату начала')
 if c.execute('SELECT 1 FROM season_config').fetchone():raise ValueError('Сезон уже запущен')
 if c.execute('SELECT 1 FROM schedule').fetchone():raise ValueError('В базе уже есть календарь. Требуется проверка администратора.')
 ids=[r[0] for r in c.execute('SELECT id FROM clubs ORDER BY id')]
 if len(ids)!=20:raise ValueError('Для старта нужны 20 клубов')
 seed=random.SystemRandom().randrange(2**62);rng=random.Random(seed);rng.shuffle(ids)
 ds=dates(start_day,38)
 c.execute('INSERT INTO season_config VALUES(1,?,?)',(ds[0],seed))
 insert_calendar(c,ids,ds)
 rng.shuffle(ids);cup_draw(c,'cup_pre',ids[:8],cup_dates(c)['cup_pre'])

def repair_calendar(c):
 ids=[r[0] for r in c.execute('SELECT id FROM clubs ORDER BY id')]
 config=c.execute('SELECT start,seed FROM season_config').fetchone()
 if not config or len(ids)!=20:raise ValueError('Нужны созданный сезон и 20 клубов')
 try:validate_calendar(ids,c.execute("SELECT round,home,away FROM schedule WHERE phase='league'"))
 except ValueError:pass
 else:return 'Календарь корректен: каждая пара играет дважды, по одному матчу в каждом круге.'
 if c.execute('SELECT 1 FROM match_queue LIMIT 1').fetchone() or c.execute("SELECT 1 FROM schedule WHERE phase='league' AND match_id IS NOT NULL").fetchone():raise ValueError('Уже есть результаты или матчи в обработке. Автоматическая замена запрещена.')
 ds=dates(date.fromisoformat(config[0]),38)
 if date.fromisoformat(ds[0])<=today():raise ValueError('Дата первого тура уже наступила. Нужна ручная корректировка календаря.')
 if c.execute("SELECT 1 FROM schedule WHERE phase<>'league' AND day IN ("+','.join('?' for _ in ds)+")",ds).fetchone():raise ValueError('Новый календарь пересекается с кубком или другими матчами.')
 random.Random(config[1]).shuffle(ids)
 calendar_rows(ids)
 c.execute("DELETE FROM schedule WHERE phase='league'")
 insert_calendar(c,ids,ds)
 return 'Календарь чемпионата исправлен. Старые заявки на изменённые матчи недействительны; подайте их заново.'

def cup_dates(c):
 row=c.execute('SELECT start FROM season_config').fetchone()
 if not row:return {}
 d=date.fromisoformat(row[0]);d+=timedelta(days=(5-d.weekday())%7)
 return {p:(d+timedelta(weeks=i)).isoformat() for i,p in enumerate(('cup_pre','cup_r16','cup_qf','cup_sf','cup_final'))}
def notice(c,cid,body,key):c.execute('INSERT OR IGNORE INTO notices(club_id,body,unique_key) VALUES(?,?,?)',(cid,body,key))
def mark(c,key):return c.execute('INSERT OR IGNORE INTO season_events VALUES(?)',(key,)).rowcount
def standings(c,phase=None):
 ids=[r[0] for r in c.execute('SELECT id FROM clubs')];rows={i:[0]*7 for i in ids};matches=c.execute("SELECT m.* FROM match_queue m LEFT JOIN schedule s ON s.id=m.fixture_id WHERE m.published IS NOT NULL AND (s.phase IN ('league','champions','survival') OR s.id IS NULL)").fetchall()
 for m in matches:
  double=bool(json.loads(m['payload']).get('double_forfeit'))
  for i,g,h in ((m['home'],m['hg'],m['ag']),(m['away'],m['ag'],m['hg'])):
   if i not in rows:continue
   r=rows[i];r[0]+=1
   if double:r[3]+=1;continue
   r[1]+=g>h;r[2]+=g==h;r[3]+=g<h;r[4]+=g;r[5]+=h;r[6]+=3 if g>h else int(g==h)
 def key(i):
  r=rows[i];return (-r[6],-(r[4]-r[5]),-r[4])
 # Head-to-head points among teams tied on all three primary criteria.
 def tie(i):
  n=0
  for m in matches:
   if json.loads(m['payload']).get('double_forfeit'):continue
   if i==m['home'] and m['away'] in rows and key(i)==key(m['away']):n+=3 if m['hg']>m['ag'] else int(m['hg']==m['ag'])
   if i==m['away'] and m['home'] in rows and key(i)==key(m['home']):n+=3 if m['ag']>m['hg'] else int(m['ag']==m['hg'])
  return -n
 groups={r[0]:r[1] for r in c.execute('SELECT * FROM groups')};ids.sort(key=lambda i:(0 if groups.get(i)!='survival' else 1,*key(i),tie(i),i));return [(i,rows[i]) for i in ids]
def fixture(c,h,a):
 if not c.execute('SELECT 1 FROM season_config').fetchone():return None
 r=c.execute('SELECT * FROM schedule WHERE home=? AND away=? AND match_id IS NULL ORDER BY day,id LIMIT 1',(h,a)).fetchone()
 if not r:raise ValueError('Нет открытого матча с такими хозяевами и гостями')
 if r['phase'] in ('league','champions','survival') and r['round']>1:
  prev=r['round']-1
  ready=complete(c,'league',prev)
  if not ready:raise ValueError('Предыдущий тур должен быть полностью опубликован')
 # A club must play its earlier scheduled matches first.
 if c.execute('SELECT 1 FROM schedule WHERE day<? AND match_id IS NULL AND (home IN (?,?) OR away IN (?,?))',(r['day'],h,a,h,a)).fetchone():raise ValueError('Сначала сыграйте предыдущий матч календаря')
 return r
def reschedule(c,fixture_id,day):
 day=date.fromisoformat(day)
 if day<today():raise ValueError('Дата не может быть в прошлом')
 f=c.execute('SELECT * FROM schedule WHERE id=?',(fixture_id,)).fetchone()
 if not f or f['match_id']:raise ValueError('Матч не найден или уже отправлен на публикацию')
 ds=day.isoformat()
 if c.execute('SELECT 1 FROM schedule WHERE id<>? AND day=? AND (home IN (?,?) OR away IN (?,?))',(fixture_id,ds,f['home'],f['away'],f['home'],f['away'])).fetchone():raise ValueError('На этот день уже есть матч одного из клубов')
 if f['phase'] in ('league','champions','survival'):
  # Keep the order of league rounds even after moving a single fixture.
  for x in c.execute("SELECT day,round FROM schedule WHERE phase IN ('league','champions','survival') AND id<>?",(fixture_id,)):
   if (x['round']<f['round'] and x['day']>=ds) or (x['round']>f['round'] and x['day']<=ds):raise ValueError('Новая дата нарушает порядок туров')
 c.execute('UPDATE schedule SET day=? WHERE id=?',(ds,fixture_id))
 for cid in (f['home'],f['away']):notice(c,cid,f'Матч #{fixture_id} перенесён на {ds}.',f'reschedule:{fixture_id}:{cid}:{ds}')
def complete(c,phase,r=None):
 sql='SELECT COUNT(*),SUM(CASE WHEN m.published IS NOT NULL THEN 1 ELSE 0 END) FROM schedule s LEFT JOIN match_queue m ON m.id=s.match_id WHERE s.phase=?';args=[phase]
 if r is not None:sql+=' AND s.round=?';args.append(r)
 a,b=c.execute(sql,args).fetchone()
 if not a and phase.startswith('cup') and r is None:return bool(c.execute('SELECT 1 FROM season_events WHERE key=?',('cup:empty:'+phase,)).fetchone())
 return a>0 and a==b
def cup_draw(c,phase,ids,day):
 ids=list(ids)
 if len(ids)%2:
  bye=ids.pop()
  mark(c,f'cup:bye:{phase}:{bye}')
  notice(c,bye,'Кубок: автоматический проход без матча (нечётное число участников).',f'cup:bye:{phase}:{bye}')
 if not ids:mark(c,'cup:empty:'+phase)
 c.executemany('INSERT INTO schedule(phase,round,home,away,day) VALUES(?,1,?,?,?)',[(phase,ids[i],ids[i+1],day) for i in range(0,len(ids),2)])
def winner(m):
 if json.loads(m['payload']).get('double_forfeit'):return None
 if m['hg']!=m['ag']:return m['home'] if m['hg']>m['ag'] else m['away']
 p=json.loads(m['payload'])['penalties'];return m['home'] if p[0]>p[1] else m['away']
def award(c,cid,amount,reason):
 c.execute('UPDATE clubs SET balance=balance+? WHERE id=?',(amount,cid));c.execute('INSERT INTO ledger(club_id,amount,reason) VALUES(?,?,?)',(cid,amount,reason));notice(c,cid,f'{reason}: +€{amount:,}',reason+str(cid))
def period_scores(c, first, last):
    stats={}
    for m in c.execute("SELECT m.payload FROM schedule s JOIN match_queue m ON m.id=s.match_id WHERE s.phase='league' AND s.round BETWEEN ? AND ? AND m.published IS NOT NULL",(first,last)):
        for side in json.loads(m[0])['stats']:
            for st in side:
                score=st.get('match_rating')
                if st['minutes']>0 and type(score) in (int,float) and 1<=score<=10:
                    a=stats.setdefault(st['id'],[0,0,0.0])
                    a[0]+=st['minutes'];a[1]+=1;a[2]+=score
    return {pid:(mins,n,total/n) for pid,(mins,n,total) in stats.items()}

def advance(c):
 if not c.execute('SELECT 1 FROM season_config').fetchone():return
 phases=('cup_pre','cup_r16','cup_qf','cup_sf','cup_final');ds=cup_dates(c)
 for i,phase in enumerate(phases):
  if not complete(c,phase):break
  mm=c.execute('SELECT m.* FROM schedule s JOIN match_queue m ON m.id=s.match_id WHERE s.phase=? ORDER BY s.id',(phase,)).fetchall()
  match_winners=[winner(m) for m in mm]
  winners=[w for w in match_winners if w is not None]
  winners += [int(row[0].rsplit(':',1)[1]) for row in c.execute('SELECT key FROM season_events WHERE key LIKE ?',('cup:bye:'+phase+':%',))]
  if i==0:
   participants={x for m in mm for x in (m['home'],m['away'])}
   winners += [r[0] for r in c.execute('SELECT id FROM clubs ORDER BY id') if r[0] not in participants]
  if i==3 and mark(c,'cup:sf:prizes'):
   for m,w in zip(mm,match_winners):
    if w is not None:award(c,m['away'] if w==m['home'] else m['home'],1500000,'Полуфинал кубка')
  if i==4:
   if mark(c,'cup:final:prizes'):
    if winners:
     award(c,winners[0],7000000,'Победитель кубка')
     if mm and match_winners[0] is not None:
      m=mm[0];w=match_winners[0];award(c,m['away'] if w==m['home'] else m['home'],3500000,'Финалист кубка')
  elif mark(c,'draw:'+phases[i+1]):
   random.Random(c.execute('SELECT seed FROM season_config').fetchone()[0]+i+1).shuffle(winners)
   d=date.fromisoformat(ds[phases[i+1]])
   # Late rounds move to a future Saturday, not a date already missed.
   while d<=today() or c.execute('SELECT 1 FROM schedule WHERE day=?',(d.isoformat(),)).fetchone():d+=timedelta(weeks=1)
   cup_draw(c,phases[i+1],winners,d.isoformat())
 if all(complete(c,'league',r) for r in range(1,39)) and mark(c,'league:prizes'):
  prizes=[20,17,15,13,12,11,10,9,8,7,6,5.5,5,4.5,4,3.5,3,2.5,2,1.5]
  for place,(cid,_) in enumerate(standings(c),1):
   c.execute('INSERT OR REPLACE INTO season_outcomes VALUES(?,?,?)',(cid,place,'Чемпион' if place==1 else 'Участник'))
   award(c,cid,int(prizes[place-1]*1000000),f'Чемпионат: место {place}')
 if all(complete(c,'league',r) for r in range(1,39)) and complete(c,'cup_final'):
  if mark(c,f'season:{core.SEASON_NUMBER}:finished'):
   for p in c.execute('SELECT * FROM players').fetchall():
    old=int(p['rating']);new=core.projected_rating(p)
    c.execute('UPDATE players SET rating=? WHERE id=?',(new,p['id']))
    c.execute('INSERT INTO rating_history(player_id,round,old,new,reason) VALUES(?,?,?,?,?)',(p['id'],38,old,new,f'Сезон {core.SEASON_NUMBER}: {core.actions(p)} Г+А'))

def pending(c,cid):return bool(c.execute('SELECT 1 FROM match_queue WHERE published IS NULL AND (home=? OR away=?)',(cid,cid)).fetchone())
def free(c,pid,cid):
 c.execute('UPDATE players SET club_id=NULL,number=NULL,contract_season=0 WHERE id=?',(pid,));c.execute('DELETE FROM transfer_list WHERE player_id=?',(pid,));c.execute("UPDATE offers SET status='cancelled' WHERE player_id=? AND status='pending'",(pid,));c.execute("UPDATE loan_offers SET status='cancelled' WHERE player_id=? AND status='pending'",(pid,));c.execute('INSERT INTO movement(player_id,source,kind,day) VALUES(?,?,?,?)',(pid,cid,'Свободный агент',today().isoformat()))
def schedule_playoff(c,opponent,day):
 if not opponent.strip() or len(opponent)>80 or date.fromisoformat(day)<today():raise ValueError('Некорректный соперник или дата')
 p=c.execute('SELECT * FROM playoff').fetchone()
 if not p or p['due']:raise ValueError('Стыковой матч ещё не определён или результат уже сохранён')
 c.execute('UPDATE playoff SET opponent=?,day=? WHERE id=1',(opponent.strip(),day));notice(c,p['club_id'],f'Стыковой матч: {opponent}, {day}, 16:00 МСК',f'playoff:{day}:{opponent}')
def playoff_result(c,hg,ag,ph,pa,due):
 p=c.execute('SELECT * FROM playoff').fetchone()
 if not p or not p['day'] or not p['opponent'] or p['due']:raise ValueError('Стыковой матч не назначен или уже обработан')
 if any(not 0<=x<=100 for x in (hg,ag,ph,pa)) or (hg==ag and ph==pa) or (hg!=ag and (ph or pa)):raise ValueError('Проверьте счёт и пенальти: при победе в игре укажите 0 0 для пенальти')
 c.execute('UPDATE playoff SET hg=?,ag=?,pen_h=?,pen_a=?,due=? WHERE id=1',(hg,ag,ph,pa,max(due,p['day']+'T16:00:00+03:00')))
def publish_playoff(c,now):
 p=c.execute('SELECT * FROM playoff WHERE due<=? AND published IS NULL',(now,)).fetchone()
 if not p:return
 win=p['hg']>p['ag'] or (p['hg']==p['ag'] and p['pen_h']>p['pen_a'])
 c.execute('UPDATE playoff SET published=? WHERE id=1',(now,));c.execute('UPDATE season_outcomes SET status=? WHERE club_id=?',('Сохраняет место' if win else 'Вылет',p['club_id']));notice(c,p['club_id'],'Стыковой матч: '+('место сохранено' if win else 'вылет'),'playoff-result')
def maintenance(c):
 day=today().isoformat()
 finished=core.contract_base(c)>core.SEASON_NUMBER
 for l in c.execute('SELECT * FROM loans WHERE end<? OR ?',(day,int(finished))).fetchall():
  if pending(c,l['lender']) or pending(c,l['borrower']):continue
  c.execute('UPDATE players SET club_id=?,number=NULL WHERE id=?',(l['lender'],l['player_id']));c.execute('DELETE FROM loans WHERE player_id=?',(l['player_id'],));notice(c,l['lender'],'Игрок вернулся из аренды: '+l['player_id'],'loanreturn:'+l['player_id']+l['end']);c.execute('INSERT INTO movement(player_id,source,destination,kind,day) VALUES(?,?,?,?,?)',(l['player_id'],l['borrower'],l['lender'],'Возврат из аренды',day))
 for p in c.execute('SELECT * FROM players WHERE club_id IS NOT NULL AND contract_season<?',(core.contract_base(c),)).fetchall():
  if not pending(c,p['club_id']) and not active_loan(c,p['id']):free(c,p['id'],p['club_id'])
 for s in c.execute('SELECT s.*,h.name hn,a.name an FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away WHERE s.day=? AND s.match_id IS NULL',(day,)):
  for cid in (s['home'],s['away']):notice(c,cid,f"Сегодня матч: {s['hn']} — {s['an']}. Публикация в 16:00 МСК.",f"match:{s['id']}:{cid}")

def capacity(c,cid):
 return c.execute('SELECT COUNT(*) FROM players WHERE club_id=?',(cid,)).fetchone()[0]+c.execute('SELECT COUNT(*) FROM loans WHERE lender=?',(cid,)).fetchone()[0]
def active_loan(c,pid):return bool(c.execute('SELECT 1 FROM loans WHERE player_id=?',(pid,)).fetchone())
def open_window(c):
 r=c.execute("SELECT value FROM settings WHERE key='window'").fetchone();return r and r[0]=='open'
def sign(c,uid,pid,end):
 cl=core.selected(c,uid);p=c.execute('SELECT * FROM players WHERE id=?',(pid,)).fetchone()
 if not cl or not p or p['club_id'] is not None or not open_window(c) or capacity(c,cl['id'])>=25 or pending(c,cl['id']):raise ValueError('Подписание недоступно: окно, лимит или ожидающий публикации матч')
 end=core.contract_through(c,end)
 c.execute('UPDATE players SET club_id=?,contract_season=?,number=NULL WHERE id=?',(cl['id'],end,pid));c.execute('INSERT INTO movement(player_id,destination,amount,kind,day) VALUES(?,?,0,?,?)',(pid,cl['id'],'Подписание свободного агента',today().isoformat()))
def valid_loan_end(c,p,end):
 # A loan remains a separate date-based operation within the current season.
 if p['contract_season']<core.contract_base(c) or core.contract_base(c)>core.SEASON_NUMBER:return False
 last=c.execute('SELECT max(day) FROM schedule').fetchone()[0]
 return today()<date.fromisoformat(end) and (last is None or end<=last)
def offer_loan(c,uid,pid,fee,end):
 b=core.selected(c,uid);p=c.execute('SELECT * FROM players WHERE id=?',(pid,)).fetchone()
 if not b or not p or not p['club_id'] or p['club_id']==b['id'] or active_loan(c,pid) or not open_window(c) or not 0<=fee<=b['balance'] or not valid_loan_end(c,p,end):raise ValueError('Некорректное предложение аренды')
 if c.execute("SELECT 1 FROM loan_offers WHERE player_id=? AND borrower=? AND status='pending'",(pid,b['id'])).fetchone():raise ValueError('Предложение уже существует')
 oid=c.execute('INSERT INTO loan_offers(player_id,lender,borrower,end,fee) VALUES(?,?,?,?,?)',(pid,p['club_id'],b['id'],end,fee)).lastrowid;notice(c,p['club_id'],f"Предложение аренды {p['name']} · €{fee:,}",f'loanoffer:{oid}');return oid
def decide_loan(c,uid,oid,accept):
 cl=core.selected(c,uid)
 if not cl:raise ValueError('Выберите клуб')
 o=c.execute("SELECT o.* FROM loan_offers o JOIN clubs cl ON cl.id=o.lender WHERE o.id=? AND cl.owner_id=? AND cl.id=? AND status='pending'",(oid,uid,cl['id'])).fetchone()
 if not o:raise ValueError('Предложение недоступно')
 if accept:
  p=c.execute('SELECT * FROM players WHERE id=?',(o['player_id'],)).fetchone();b=c.execute('SELECT * FROM clubs WHERE id=?',(o['borrower'],)).fetchone()
  if not p or p['club_id']!=o['lender'] or active_loan(c,p['id']) or not open_window(c) or b['balance']<o['fee'] or capacity(c,b['id'])>=25 or c.execute('SELECT COUNT(*) FROM players WHERE club_id=?',(o['lender'],)).fetchone()[0]<=11 or pending(c,o['lender']) or pending(c,b['id']) or not valid_loan_end(c,p,o['end']):raise ValueError('Аренда недоступна: проверьте окно, состав, бюджет и сроки')
  for cid,n in ((o['lender'],o['fee']),(o['borrower'],-o['fee'])):
   if n:c.execute('UPDATE clubs SET balance=balance+? WHERE id=?',(n,cid));c.execute('INSERT INTO ledger(club_id,amount,reason) VALUES(?,?,?)',(cid,n,'Аренда '+p['id']))
  c.execute('INSERT INTO loans VALUES(?,?,?,?,?)',(p['id'],o['lender'],o['borrower'],o['end'],o['fee']));c.execute('UPDATE players SET club_id=?,number=NULL WHERE id=?',(o['borrower'],p['id']));c.execute('DELETE FROM transfer_list WHERE player_id=?',(p['id'],));c.execute("UPDATE offers SET status='cancelled' WHERE player_id=? AND status='pending'",(p['id'],));c.execute("UPDATE loan_offers SET status='cancelled' WHERE player_id=? AND status='pending'",(p['id'],));c.execute('INSERT INTO movement(player_id,source,destination,amount,kind,day) VALUES(?,?,?,?,?,?)',(p['id'],o['lender'],o['borrower'],o['fee'],'Аренда',today().isoformat()))
 c.execute('UPDATE loan_offers SET status=? WHERE id=?',('accepted' if accept else 'rejected',oid));notice(c,o['borrower'],'Аренда '+('подтверждена' if accept else 'отклонена'),f'loandecide:{oid}')
