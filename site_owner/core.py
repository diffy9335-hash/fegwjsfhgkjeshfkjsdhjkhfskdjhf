"""Shared TFCA data layer. All money is virtual EUR, stored as integers."""
import os, sqlite3, uuid, re
from datetime import date
from fitness import energy_at, label as energy_label
from contextlib import contextmanager
DB_PATH=os.environ.get('TFCA_DB_PATH',os.path.join(os.path.dirname(os.path.abspath(__file__)),'tfca_core.sqlite3'))
SEASON_NUMBER=1
MAX_CLUBS=20
BASE_RATING=50
START_BUDGET=20_000_000
@contextmanager
def db():
    c=sqlite3.connect(DB_PATH,timeout=15)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        with c: yield c
    finally: c.close()
def migrate_owners():
    c=sqlite3.connect(DB_PATH,timeout=30)
    try:
        c.execute('PRAGMA foreign_keys=OFF')
        c.execute('BEGIN IMMEDIATE')
        sql=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='clubs'").fetchone()[0]
        new=re.sub(r'(owner_id\s+INTEGER)\s+UNIQUE',r'\1',sql,flags=re.I)
        if new!=sql:
            extras=[r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE tbl_name='clubs' AND type IN ('index','trigger') AND sql IS NOT NULL")]
            cols=','.join('"'+r[1].replace('"','""')+'"' for r in c.execute('PRAGMA table_info(clubs)'))
            c.execute(re.sub(r'^CREATE TABLE (?:IF NOT EXISTS )?["`\[]?clubs["`\]]?', 'CREATE TABLE clubs_new',new, count=1,flags=re.I))
            c.execute(f'INSERT INTO clubs_new({cols}) SELECT {cols} FROM clubs')
            c.execute('DROP TABLE clubs');c.execute('ALTER TABLE clubs_new RENAME TO clubs')
            for x in extras:c.execute(x)
            if c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Ошибка связей базы при миграции')
        c.execute('CREATE INDEX IF NOT EXISTS clubs_owner_idx ON clubs(owner_id)')
        c.execute('CREATE TABLE IF NOT EXISTS active_clubs(uid INTEGER PRIMARY KEY,club_id INTEGER NOT NULL)')
        c.commit()
    finally:c.close()
def init():
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        # Never silently adopt a legacy league database.
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'clubs' in tables and 'tfca_identity' not in tables: raise RuntimeError('Старая база: используйте отдельный TFCA_DB_PATH')
        c.execute('CREATE TABLE IF NOT EXISTS tfca_identity (id INTEGER PRIMARY KEY CHECK(id=1))')
        c.execute('INSERT OR IGNORE INTO tfca_identity VALUES(1)')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS clubs(id INTEGER PRIMARY KEY,name TEXT NOT NULL,name_key TEXT UNIQUE NOT NULL,owner_id INTEGER NOT NULL,capacity INTEGER NOT NULL CHECK(capacity>0),balance INTEGER NOT NULL CHECK(balance>=0));
        CREATE TABLE IF NOT EXISTS players(id TEXT PRIMARY KEY,club_id INTEGER REFERENCES clubs(id),name TEXT NOT NULL,position TEXT NOT NULL,rating INTEGER NOT NULL CHECK(rating BETWEEN 50 AND 100),contract_end TEXT NOT NULL,photo_file_id TEXT,injury INTEGER DEFAULT 0 CHECK(injury>=0),suspension INTEGER DEFAULT 0 CHECK(suspension>=0),goals INTEGER DEFAULT 0,assists INTEGER DEFAULT 0,saves INTEGER DEFAULT 0,tackles INTEGER DEFAULT 0,minutes INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY,club_id INTEGER NOT NULL REFERENCES clubs(id),amount INTEGER NOT NULL,reason TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor INTEGER NOT NULL,action TEXT NOT NULL,detail TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
    migrate_owners()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        cols={r[1] for r in c.execute('PRAGMA table_info(players)')}
        if 'contract_season' not in cols:
            c.execute('ALTER TABLE players ADD COLUMN contract_season INTEGER NOT NULL DEFAULT 1')
            c.execute('UPDATE players SET contract_season=0 WHERE club_id IS NULL')
        if 'energy' not in cols:
            c.execute('ALTER TABLE players ADD COLUMN energy REAL NOT NULL DEFAULT 100 CHECK(energy BETWEEN 0 AND 100)')
        if 'energy_day' not in cols:
            c.execute('ALTER TABLE players ADD COLUMN energy_day TEXT')
def contract_base(c):
    finished=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='season_events'").fetchone() and c.execute('SELECT 1 FROM season_events WHERE key=?',(f'season:{SEASON_NUMBER}:finished',)).fetchone()
    return SEASON_NUMBER + int(bool(finished))
def valid_term(value):
    if str(value).strip() not in ('1','2','3'):raise ValueError('Срок контракта: 1, 2 или 3 сезона.')
    return int(value)
def contract_through(c, term):
    return contract_base(c)+valid_term(term)-1
def contract_label(p):
    p=dict(p)
    return f"До конца {p['contract_season']}-го сезона" if p.get('club_id') is not None and p.get('contract_season',0)>0 else 'Без контракта'
def audit(c,actor,action,detail): c.execute('INSERT INTO audit(actor,action,detail) VALUES(?,?,?)',(actor,action,detail))
def create_club(actor,name,owner,capacity):
    name=name.strip(); owner=int(owner); capacity=int(capacity)
    if not 1<=len(name)<=80 or owner<=0 or not 1<=capacity<=200000: raise ValueError('Некорректное название, ID или вместимость (1–200000).')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='season_config'").fetchone() and c.execute('SELECT 1 FROM season_config').fetchone(): raise ValueError('Сезон уже начался.')
        if c.execute('SELECT COUNT(*) FROM clubs').fetchone()[0]>=MAX_CLUBS: raise ValueError(f'Все {MAX_CLUBS} мест заняты.')
        try: cid=c.execute('INSERT INTO clubs(name,name_key,owner_id,capacity,balance) VALUES(?,?,?,?,?)',(name,name.casefold(),owner,capacity,START_BUDGET)).lastrowid
        except sqlite3.IntegrityError: raise ValueError('Название клуба уже используется.')
        c.execute('INSERT INTO ledger(club_id,amount,reason) VALUES(?,?,?)',(cid,START_BUDGET,'Стартовый бюджет'))
        audit(c,actor,'club.create',str(cid)); return cid
def clubs():
    with db() as c:return [dict(r) for r in c.execute('SELECT * FROM clubs ORDER BY id')]
def owned_clubs(uid):
    with db() as c:return [dict(r) for r in c.execute('SELECT * FROM clubs WHERE owner_id=? ORDER BY id',(uid,))]
def selected(c,uid):
    r=c.execute('SELECT cl.* FROM clubs cl JOIN active_clubs a ON a.club_id=cl.id WHERE a.uid=? AND cl.owner_id=?',(uid,uid)).fetchone()
    if r:return r
    rr=c.execute('SELECT * FROM clubs WHERE owner_id=? ORDER BY id LIMIT 2',(uid,)).fetchall()
    return rr[0] if len(rr)==1 else None
def own_club(uid):
    with db() as c:
        r=selected(c,uid);return dict(r) if r else None
def select_club(uid,cid):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM clubs WHERE id=? AND owner_id=?',(cid,uid)).fetchone():raise ValueError('Нет доступа к клубу.')
        c.execute('INSERT INTO active_clubs VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET club_id=excluded.club_id',(uid,cid))
def change_owner(actor,cid,uid):
    if int(uid)<=0:raise ValueError('ID должен быть положительным.')
    with db() as c:
        try: n=c.execute('UPDATE clubs SET owner_id=? WHERE id=?',(uid,cid)).rowcount
        except sqlite3.IntegrityError:raise ValueError('Этот владелец уже закреплён за клубом.')
        if not n:raise ValueError('Клуб не найден.')
        audit(c,actor,'club.owner',f'{cid}: {uid}')
def valid_end(s):
    try: d=date.fromisoformat(s)
    except ValueError:raise ValueError('Дата в формате ГГГГ-ММ-ДД.')
    if d<date.today():raise ValueError('Дата не может быть в прошлом.')
    return d.isoformat()
def register(uid,name,position,end,photo=None):
    name=name.strip();term=valid_term(end)
    if not 1<=len(name)<=100 or position not in ('ВР','ЗАЩ','ПЗ','НАП'):raise ValueError('Некорректное имя или позиция.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        club=selected(c,uid)
        if not club:raise ValueError('Нет доступа к клубу.')
        cid=club['id']
        if c.execute('SELECT COUNT(*) FROM players WHERE club_id=?',(cid,)).fetchone()[0]>=25:raise ValueError('Лимит: 25 игроков.')
        pid=uuid.uuid4().hex[:12]
        c.execute('INSERT INTO players(id,club_id,name,position,rating,contract_end,contract_season,photo_file_id) VALUES(?,?,?,?,?,?,?,?)',(pid,cid,name,position,BASE_RATING,'',contract_through(c,term),photo))
        audit(c,uid,'player.register',pid);return pid
def roster(cid):
    with db() as c:return [dict(r) for r in c.execute('SELECT * FROM players WHERE club_id=? ORDER BY position,name,id',(cid,))]
def renew(uid,pid,end):
    term=valid_term(end)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        end=contract_through(c,term)
        cl=selected(c,uid)
        if not cl:raise ValueError('Выберите клуб.')
        r=c.execute('SELECT p.contract_season FROM players p JOIN clubs c ON c.id=p.club_id WHERE p.id=? AND c.owner_id=? AND c.id=?',(pid,uid,cl['id'])).fetchone()
        if not r:raise ValueError('Игрок не найден в вашем клубе.')
        if end<=r[0]:raise ValueError('Новый срок должен заканчиваться позже действующего. Максимум три сезона с текущего сезона.')
        c.execute('UPDATE players SET contract_season=? WHERE id=?',(end,pid));audit(c,uid,'contract.renew',f'{pid}: {end}')
def set_contract(actor,pid,term):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM loans WHERE player_id=?',(pid,)).fetchone():raise ValueError('Сначала завершите аренду.')
        end=contract_through(c,term)
        if not c.execute('UPDATE players SET contract_season=? WHERE id=? AND club_id IS NOT NULL',(end,pid)).rowcount:raise ValueError('Игрок не найден в клубе.')
        audit(c,actor,'contract.correct',f'{pid}: сезон {end}')
def set_health(actor,pid,injury,suspension):
    injury=int(injury);suspension=int(suspension)
    if not 0<=injury<=100 or not 0<=suspension<=100:raise ValueError('Допустимо 0–100 матчей.')
    with db() as c:
        if not c.execute('UPDATE players SET injury=?,suspension=? WHERE id=?',(injury,suspension,pid)).rowcount:raise ValueError('Игрок не найден.')
        audit(c,actor,'availability.set',f'{pid}: {injury}/{suspension}')
def finance(cid):
    with db() as c:return [dict(r) for r in c.execute('SELECT * FROM ledger WHERE club_id=? ORDER BY id DESC LIMIT 20',(cid,))]
def adjust(actor,cid,amount,reason):
    amount=int(amount);reason=reason.strip()
    if not amount or not reason:raise ValueError('Укажите сумму и основание.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT balance FROM clubs WHERE id=?',(cid,)).fetchone()
        if not r or r[0]+amount<0:raise ValueError('Клуб не найден или недостаточно средств.')
        c.execute('UPDATE clubs SET balance=balance+? WHERE id=?',(amount,cid));c.execute('INSERT INTO ledger(club_id,amount,reason) VALUES(?,?,?)',(cid,amount,reason));audit(c,actor,'finance.adjust',f'{cid}: {amount} {reason}')

PRICE_SCALE=(1_000_000,5_000_000,15_000_000,40_000_000,85_000_000,150_000_000)
def actions(p):return int(p['goals'])+int(p['assists'])
def projected_rating(p):return min(100,max(50,int(p['rating'])+actions(p)))
def market_value(p):
    r=min(100,max(50,int(p['rating'])))
    i=min(4,(r-50)//10)
    base=PRICE_SCALE[i]+(PRICE_SCALE[i+1]-PRICE_SCALE[i])*(r-50-i*10)//10
    return min(150_000_000,base+max(0,actions(p))*250_000)
