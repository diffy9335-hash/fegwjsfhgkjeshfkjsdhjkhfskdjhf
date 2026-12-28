import league
import core
from fitness import energy_at, label as energy_label
import match_sync
import automation
import os, sqlite3, html, logging, json
import secrets, hmac, hashlib, time, threading
from http.cookies import SimpleCookie
from email.parser import BytesParser
from email.policy import default
from pathlib import Path
from datetime import date, datetime, timezone, timedelta
from urllib.parse import urlsplit, parse_qs, urlencode, quote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT=Path(__file__).resolve().parent
ASSETS={'/style.css': b'@import url("https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700;800&display=swap");\n\n:root{color-scheme:light;--bg:#edf2f8;--paper:#ffffff;--ink:#172a46;--muted:#6d7f97;--line:#dce5f0;--accent:#245ba9;--panel:#ffffff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 \'Montserrat\',Arial,sans-serif}a{color:inherit;text-decoration:none}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}header{background:#eaf1fa;border-bottom:1px solid #c6d6ee}.navwrap{max-width:1260px;margin:auto;padding:0 28px}.navtop{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #b9d1ef;padding:12px 0;font-size:12px}.navtop span{font-weight:bold;letter-spacing:.1em;text-transform:uppercase}.admin-entry{color:var(--accent);text-decoration:underline;text-underline-offset:3px}nav{display:flex;flex-wrap:wrap;gap:0;align-items:center}nav a{font-size:13px;padding:13px 10px 11px;border-bottom:3px solid transparent;white-space:nowrap}nav a:first-child{padding-left:0}nav a.active{font-weight:bold;color:var(--accent);border-bottom-color:var(--accent)}.navmobile{display:none}main{max-width:1260px;margin:0 auto;padding:32px 28px 64px;min-height:75vh}h1,h2,h3,p{margin:0}h1{font-family:\'Montserrat\',Arial,sans-serif;font-size:43px;line-height:1.08;font-weight:800;letter-spacing:-1.2px}h2{font-size:17px;line-height:1.3;letter-spacing:-.3px}h3{font-size:15px}p{margin:8px 0}.heading{margin-bottom:26px;padding-bottom:19px;border-bottom:2px solid var(--ink)}.heading p{color:var(--muted);font-size:14px;margin:9px 0 0}.homegrid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:35px;align-items:start}.homegrid>div{min-width:0}section{margin:0 0 28px}.sectionhead{display:flex;align-items:baseline;justify-content:space-between;gap:12px;border-bottom:2px solid var(--ink);padding:0 0 10px;margin-bottom:0}.sectionhead a{font-size:12px;color:var(--accent);text-decoration:underline;text-underline-offset:3px}.scroll{overflow-x:auto;background:var(--paper);margin:0 0 22px;max-width:100%;border-bottom:1px solid var(--line)}table{width:100%;border-collapse:collapse;font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}th{text-align:left;font-weight:normal;font-size:12px;color:var(--muted);background:#eaf1fa}td,th{padding:10px 12px;border-bottom:1px solid var(--line)}td a{font-weight:600}td a:hover{text-decoration:underline}tbody tr:last-child td{border-bottom:0}.ovr{color:var(--accent);font-weight:bold}.fixturedate{font-size:12px;color:var(--muted);padding:9px 12px 3px;background:var(--paper)}.fixture{display:grid;grid-template-columns:minmax(0,1fr) 62px minmax(0,1fr);align-items:center;gap:8px;padding:12px;border-bottom:1px solid var(--line);background:var(--paper)}.fixture span{min-width:0;font-size:13px}.fixture span:last-child{text-align:right}.fixture strong{text-align:center;font-size:18px;font-variant-numeric:tabular-nums}.fixture strong a{color:var(--accent)}.entity-photo{display:inline-block;width:25px;height:25px;object-fit:contain;vertical-align:middle;margin-right:8px}.entity-photo.large{width:86px;height:86px;object-fit:contain}.clubgrid{display:block;background:var(--paper)}.clubcard{display:flex;align-items:center;gap:12px;padding:12px;border-bottom:1px solid var(--line)}.clubcard .entity-photo.large{width:38px;height:38px;margin:0}.clubcard b{font-size:14px}.clubcard small{display:block;font-size:12px;color:var(--muted)}.clubcard .arrow{display:none}.metrics{display:flex;flex-wrap:wrap;background:var(--paper);border-block:1px solid var(--line);margin:0 0 28px}.metric{flex:1 1 155px;min-width:0;padding:13px 16px;border-right:1px solid var(--line)}.metric small{display:block;font-size:12px;color:var(--muted)}.metric strong{display:block;font-size:23px;font-weight:bold;line-height:1.4;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.empty{padding:20px 12px;background:var(--paper);font-size:13px;color:var(--muted);border-bottom:1px solid var(--line)}.filters{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0 0 18px}.filters input{flex:1 1 190px}.filters select{max-width:100%}input,select,button{font:inherit;border:1px solid #b9c9de;background:var(--paper);color:var(--ink);padding:9px 11px;min-width:0;border-radius:0}button{cursor:pointer}.primary{background:var(--accent);color:#ffffff;border-color:var(--accent)}.primary:hover{background:#153d7c}.rule{max-width:820px;padding:0 0 18px;border-bottom:1px solid var(--line)}.rule p{max-width:75ch}.admin-nav{display:flex;align-items:center;gap:18px;flex-wrap:wrap;margin:20px 0}.admin-nav a{color:var(--accent);text-decoration:underline}.admin-row{display:flex;gap:18px;padding:18px 0;border-bottom:1px solid var(--line)}.admin-row>div{flex:1;min-width:0}.admin-row form{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0}.admin-row input[type=file]{max-width:100%;font-size:12px}.admin-login{max-width:380px;display:grid;gap:12px;margin:24px 0}.admin-success{color:#315d3b}footer{max-width:1260px;margin:auto;border-top:1px solid var(--line);padding:18px 28px;color:var(--muted);font-size:12px}.profilehead{display:flex;align-items:center;gap:20px;margin-bottom:24px;padding-bottom:20px;border-bottom:2px solid var(--ink)}.profilehead .heading{border:0;padding:0;margin:0;min-width:0}.profilehead h1{overflow-wrap:anywhere}.profilehead .entity-photo.large{flex:none;margin:0}.profilefacts{margin-bottom:26px;max-width:820px}.profilefacts th{width:38%}.profilefacts td,.profilefacts th{white-space:normal}.homegrid section .scroll{margin:0}.homegrid section{margin-bottom:30px}\n@media(max-width:850px){.navwrap{padding:0 16px}.navtop{padding:10px 0}nav{display:none}.navmobile{display:block}.navmobile summary{padding:12px 0;cursor:pointer;font-size:14px;color:var(--accent);font-weight:bold}.navmobile nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));padding-bottom:10px}.navmobile nav a{padding:9px 5px;border-bottom:1px solid var(--line)}.navmobile nav a.active{border-bottom-color:var(--accent)}main{padding:24px 16px 40px}h1{font-size:34px}.homegrid{grid-template-columns:1fr;gap:0}.heading{margin-bottom:22px}.metrics .metric{flex-basis:50%;border-bottom:1px solid var(--line)}.metric strong{font-size:19px}.fixture{padding:10px 8px;grid-template-columns:minmax(0,1fr) 48px minmax(0,1fr);gap:5px}.fixture .entity-photo{width:20px;height:20px;margin-right:4px}.fixture span{overflow-wrap:anywhere;font-size:12px}.profilehead{gap:12px}.profilehead .entity-photo.large{width:66px;height:66px}.profilehead h1{font-size:29px}.admin-row{gap:10px}.admin-row .entity-photo.large{width:52px;height:52px}.filters input,.filters select{flex:1 1 135px}.filters button{flex:1 1 100%}footer{padding:16px}.scroll{scrollbar-width:thin}}\n\nh2{font-weight:750}h3{font-weight:700}body{font-weight:400}nav a{font-weight:500}nav a.active{font-weight:700}.metric strong{font-weight:800}th{font-weight:500}\n', '/site.js': b"if (!location.pathname.startsWith('/admin')) {setInterval(() => {if (!document.hidden && !document.querySelector('details[open]') && !document.querySelector('input:focus,select:focus')) location.reload();}, 60000);}"}
ASSETS['/style.css'] += b'\n:root{--bg:#edf2f8;--paper:#ffffff;--ink:#172a46;--line:#dce5f0;--accent:#245ba9}\nheader{background:var(--paper)}.navtop{border-color:var(--line);padding:10px 0}.navtop span{letter-spacing:.04em;text-transform:none}.navwrap>nav{gap:20px}.navwrap>nav a{padding:14px 0 11px;font-weight:600}.section-tabs{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 24px;padding-bottom:12px;border-bottom:1px solid var(--line)}.section-tabs a{padding:8px 15px;border-radius:22px;font-size:13px;font-weight:600;color:var(--muted)}.section-tabs a.selected{background:var(--accent);color:white}.section-tabs a:not(.selected):hover{background:#ebd6d3}.heading{border-bottom:0;padding-bottom:6px;margin-bottom:22px}h1{font-size:36px;letter-spacing:-1px}.scroll{border-bottom:0;border-radius:10px;overflow-x:auto}th{background:#eededb}tbody tr:hover{background:#f5e6e3}.sectionhead{border-bottom:1px solid var(--line)}.fixturedate{background:transparent;padding:12px 0 5px}.fixture{border:1px solid var(--line);border-radius:8px}.fixture strong{background:#ebd6d3;border-radius:5px;padding:4px 2px}.clubgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;background:transparent}.clubcard{background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:15px}.clubcard:hover{border-color:var(--accent)}.clubcard .entity-photo.large{width:44px;height:44px}.metrics{border:0;background:transparent;gap:0;border-bottom:1px solid var(--line)}.metric{padding:12px 16px}.metric:last-child{border-right:0}.metric strong{color:var(--accent)}.profilehead .entity-photo.large{border-radius:16px;background:var(--paper);padding:6px}.empty{border:1px dashed var(--line);border-radius:8px;background:transparent}.filters input,.filters select,.filters button,.admin-login input,.admin-login button{border-radius:7px}.statsgrid,.healthgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}.statsgrid section,.healthgrid section{min-width:0}.statsgrid h2,.healthgrid h2{margin-bottom:10px}.quicklinks{display:flex;gap:14px;margin-bottom:24px}.quicklinks a{color:var(--accent);font-size:13px;text-decoration:underline;text-underline-offset:3px}html{scroll-behavior:smooth}\n@media(max-width:700px){main{padding-top:20px}h1{font-size:28px}.section-tabs{gap:3px;margin-bottom:18px}.section-tabs a{padding:8px 10px;font-size:12px}.statsgrid,.healthgrid{grid-template-columns:1fr;gap:0}.clubgrid{grid-template-columns:1fr}.navwrap>nav{display:flex;flex-wrap:nowrap;overflow-x:auto;gap:16px}.navwrap>nav a{font-size:12px;flex-shrink:0}.navmobile{display:none}.metrics .metric{flex:1 1 45%}.metric:nth-child(even){border-right:0}}\n'
ASSETS['/style.css'] += b'\n:root{--brand:#102d66;--brand-soft:#174489;--bg:#edf2f8;--paper:#ffffff;--ink:#172a46;--muted:#6d7f97;--line:#dce5f0;--accent:#245ba9}header{background:var(--brand);color:#edf5ff;border-bottom-color:#254a83}header a,header .navtop,header .navtop span,header nav a,header .navmobile summary{color:#edf5ff}header nav a.active{color:#fff;border-bottom-color:#eaa4a0}header .navtop{border-color:#254a83}header .navtop a:hover,header nav a:hover{color:#f5b5b0}.energy{display:inline-flex;flex-direction:column;gap:4px;min-width:76px;font-weight:650;font-variant-numeric:tabular-nums;color:#386b4a}.energy.tired{color:#966a1d}.energy.low{color:#a12727}.energy-track{display:block;width:76px;height:5px;border-radius:4px;background:#e6d9d5;overflow:hidden}.energy-track{appearance:none;border:0;accent-color:currentColor}.energy-track::-webkit-progress-bar{background:#e6d9d5;border-radius:4px}.energy-track::-webkit-progress-value{background:currentColor;border-radius:4px}.energy-track::-moz-progress-bar{background:currentColor;border-radius:4px}.primary{background:var(--brand-soft);border-color:var(--brand-soft)}.primary:hover{background:var(--brand)}.section-tabs a.selected{background:var(--brand-soft)}header .navwrap{border-color:#254a83}\n'
DB=Path(core.DB_PATH).resolve()
NAV=[('/', 'Главная'),('/table','Чемпионат'),('/calendar','Матчи'),('/clubs','Клубы'),('/market','Трансфермаркет'),('/stats','Статистика'),('/rules','Регламент')]
SECTION_TABS={
 '/about':[('/about','О лиге'),('/rules','Регламент')],
 '/table':[('/table','Таблица'),('/stats','Статистика'),('/cup','Кубок')],
 '/clubs':[('/clubs','Клубы'),('/players','Все игроки')],
 '/market':[('/market','Игроки'),('/transfers','История переходов')],
}
PARENT={'/trophies':'/about','/rules':'/rules','/honours':'/about','/records':'/about','/stats':'/stats','/cup':'/table','/health':'/table','/club':'/clubs','/player':'/clubs','/players':'/clubs','/transfers':'/market','/match':'/calendar'}

ASSETS['/style.css']+=b"\n.history-intro{border-left:4px solid var(--accent);padding:16px 24px;margin:20px 0 32px;background:var(--paper)}.history-year{font-size:36px;font-weight:800;color:var(--accent)}.league-rule{border-bottom:1px solid var(--line);padding:16px 4px}.league-rule summary{cursor:pointer;font-weight:700}.league-rule p{line-height:1.75}.honours-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px}.honour{border:1px solid var(--line);border-radius:14px;padding:24px;background:var(--paper)}.league-editor label{display:block;margin:20px 0;font-weight:600}.league-editor textarea{display:block;width:100%;padding:12px;margin-top:8px;font:inherit;color:var(--ink);background:var(--paper);border:1px solid var(--line);border-radius:8px;resize:vertical}"
ASSETS['/style.css'] += b'.round-picker{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 24px}.round-picker a{display:grid;place-items:center;min-width:40px;height:40px;border:1px solid var(--line);border-radius:8px;background:var(--paper);font-weight:600}.round-picker a.current{color:white;background:var(--accent);border-color:var(--accent)}.round-picker a:hover{border-color:var(--accent)}.round-head{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:8px;margin-bottom:12px}.round-head a{color:var(--accent);font-size:12px}.round-head a:last-child{text-align:right}.round-head h2{font-size:20px}@media(max-width:600px){.round-picker a{min-width:34px;height:34px}.round-head a{font-size:11px}}'
ASSETS['/style.css']+=b'\n.fixture strong{overflow-wrap:anywhere;line-height:1.15}.match-review{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:12px 0 24px}.match-events td:last-child{white-space:normal;min-width:180px}.match-events{margin-top:12px}\n'
ASSETS['/style.css'] += (ROOT/'tfca.css').read_bytes()
def e(x): return html.escape(str(x if x is not None else '—'),quote=True)
def money(x): return f'{x:,}'.replace(',',' ')+' €' if x is not None else '—'
def link(path,label): return f'<a href="{e(path)}">{e(label)}</a>'
def card(title,value,sub=''): return f'<div class="metric"><small>{e(title)}</small><strong>{e(value)}</strong>{f"<small>{e(sub)}</small>" if sub else ""}</div>'
def table(headers,rows,empty='Нет данных'):
    if not rows:return f'<div class="empty">{e(empty)}</div>'
    return '<div class="scroll"><table><thead><tr>'+''.join(f'<th>{e(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{v}</td>' for v in r)+'</tr>' for r in rows)+'</tbody></table></div>'
def get(c,sql,args=()):return [dict(r) for r in c.execute(sql,args)]
def has(c,t):return bool(c.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',t)).fetchone())
def open_db():
    c=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=5);c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');return c

# Website media is stored separately from Telegram file IDs.
MEDIA_TABLES={'club':('clubs','web_club_media'),'player':('players','web_player_media')}
ADMIN_SECRET=secrets.token_bytes(32)
LOGIN_LOCK=threading.Lock()
LOGIN_ATTEMPTS=[]
MAX_IMAGE=5*1024*1024

def media_db():
    c=sqlite3.connect(DB.as_uri()+'?mode=rw',uri=True,timeout=10)
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init_media():
    c=media_db()
    try:
        with c:
            for kind,(parent,table_name) in MEDIA_TABLES.items():
                typ='INTEGER' if kind=='club' else 'TEXT'
                c.execute(f'CREATE TABLE IF NOT EXISTS {table_name}(id {typ} PRIMARY KEY REFERENCES {parent}(id) ON DELETE CASCADE, mime TEXT NOT NULL, data BLOB NOT NULL)')
            c.execute("CREATE TABLE IF NOT EXISTS web_traffic_browser (id TEXT PRIMARY KEY, last_seen INTEGER NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS web_traffic_daily (day TEXT PRIMARY KEY, views INTEGER NOT NULL DEFAULT 0, visits INTEGER NOT NULL DEFAULT 0)")
            c.execute("CREATE TABLE IF NOT EXISTS web_traffic_daily_browser (day TEXT NOT NULL, browser TEXT NOT NULL, PRIMARY KEY(day,browser))")
            c.execute("CREATE TABLE IF NOT EXISTS web_league_content (key TEXT PRIMARY KEY, body TEXT NOT NULL)")
    finally:c.close()

def media_img(kind,ident,large=False):
    url='/media/'+kind+'?id='+quote(str(ident),safe='')
    return f'<img class="entity-photo {"large" if large else ""}" src="{e(url)}" alt="" loading="lazy">'

def signed(value):
    return hmac.new(ADMIN_SECRET,value.encode(),hashlib.sha256).hexdigest()

def new_session():
    value=str(int(time.time())+28800)+'.'+secrets.token_hex(24)
    return value+'.'+signed(value)

def session(handler):
    if len(os.getenv('TFCA_ADMIN_PASSWORD',''))<16:return ''
    try:
        cookies=SimpleCookie(handler.headers.get('Cookie','')); token=cookies['tfca_admin'].value
        expiry,nonce,signature=token.split('.');value=expiry+'.'+nonce
        if int(expiry)>time.time() and hmac.compare_digest(signature,signed(value)):return token
    except (KeyError,ValueError):pass
    return ''

def image_type(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n') and data[12:16]==b'IHDR':return 'image/png'
    if data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9'):return 'image/jpeg'
    if data[:4]==b'RIFF' and data[8:12]==b'WEBP':return 'image/webp'
    raise ValueError('Допустимы только PNG, JPEG и WebP.')

def traffic_day(now=None):
    return datetime.fromtimestamp(time.time() if now is None else now, timezone(timedelta(hours=3))).date().isoformat()

def record_traffic(handler):
    # Only successful public HTML requests; no IP addresses or user-agent storage.
    ua=handler.headers.get('User-Agent','').lower()
    if not ua or any(x in ua for x in ('bot','crawler','spider','preview','curl/','wget/','python-requests','headless')) or session(handler):return None
    if handler.headers.get('Sec-Purpose','').lower().find('prefetch')>=0:return None
    browser=''
    try:
        browser=SimpleCookie(handler.headers.get('Cookie',''))['tfca_visit'].value
    except (KeyError,ValueError):pass
    fresh=len(browser)!=32 or any(x not in '0123456789abcdef' for x in browser)
    if fresh:browser=secrets.token_hex(16)
    now=int(time.time());day=traffic_day(now)
    c=media_db()
    try:
        with c:
            c.execute('BEGIN IMMEDIATE')
            old=c.execute('SELECT last_seen FROM web_traffic_browser WHERE id=?',(browser,)).fetchone()
            visit=int(old is None or now-old[0]>=1800)
            c.execute('INSERT INTO web_traffic_browser VALUES (?,?) ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen',(browser,now))
            c.execute('INSERT INTO web_traffic_daily VALUES (?,1,?) ON CONFLICT(day) DO UPDATE SET views=views+1,visits=visits+excluded.visits',(day,visit))
            c.execute('INSERT OR IGNORE INTO web_traffic_daily_browser VALUES (?,?)',(day,browser))
    finally:c.close()
    return 'tfca_visit='+browser+'; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Lax' if fresh else None

def traffic_body(c,token):
    day=traffic_day()
    views,visits=c.execute('SELECT COALESCE(SUM(views),0),COALESCE(SUM(visits),0) FROM web_traffic_daily').fetchone()
    unique=c.execute('SELECT COUNT(*) FROM web_traffic_browser').fetchone()[0]
    today=c.execute('SELECT views,visits FROM web_traffic_daily WHERE day=?',(day,)).fetchone() or (0,0)
    daily_unique=c.execute('SELECT COUNT(*) FROM web_traffic_daily_browser WHERE day=?',(day,)).fetchone()[0]
    rows=c.execute('SELECT d.day,d.views,d.visits,(SELECT COUNT(*) FROM web_traffic_daily_browser b WHERE b.day=d.day) FROM web_traffic_daily d ORDER BY d.day DESC LIMIT 30').fetchall()
    return '<h1>Посещаемость</h1><div class="admin-nav"><a href="/admin">Клубы</a><a href="/admin?kind=player">Игроки</a><a href="/admin?kind=league">О лиге</a><a href="/admin?kind=traffic">Посещаемость</a></div><h2>За всё время</h2><div class="metrics">'+card('Просмотры',views)+card('Визиты',visits)+card('Уникальные браузеры',unique)+'</div><h2>Сегодня (МСК)</h2><div class="metrics">'+card('Просмотры',today[0])+card('Визиты',today[1])+card('Уникальные браузеры',daily_unique)+'</div><h2>Последние 30 дней с посещениями</h2>'+table(['Дата','Просмотры','Визиты','Браузеры'],[[e(v) for v in r] for r in rows])+'<p>Учёт с момента установки обновления. Визит начинается после 30 минут бездействия. Браузеры определяются по cookie, а не по личности. Просмотры включают обновления страниц. Админка, API, файлы и известные роботы исключены.</p>'

def admin_body(c,token,q):
    kind=q.get('kind',['club'])[0]
    if kind=='traffic':return traffic_body(c,token)
    if kind=='league':
        csrf=signed('csrf:'+token)
        history=league_content(c,'history',DEFAULT_HISTORY)
        rules=league_content(c,'rules','\n'.join(t+' | '+v for t,v in DEFAULT_RULES))
        return '<h1>О лиге</h1><div class="admin-nav"><a href="/admin">Клубы</a><a href="/admin?kind=player">Игроки</a><a href="/admin?kind=traffic">Посещаемость</a></div>'+ ('<p>Изменения сохранены.</p>' if q.get('saved')==['1'] else '')+f'<form class="league-editor" method="post" action="/admin/content"><input type="hidden" name="csrf" value="{csrf}"><label>История<textarea name="history" maxlength="12000" rows="8">{e(history)}</textarea></label><label>Регламент (каждая строка: заголовок | текст)<textarea name="rules" maxlength="24000" rows="14">{e(rules)}</textarea></label><button class="primary">Сохранить</button></form>'

    if kind not in MEDIA_TABLES:kind='club'
    parent,mt=MEDIA_TABLES[kind]
    search=q.get('q',[''])[0][:100].casefold()
    rows=get(c,f'SELECT id,name FROM {parent} ORDER BY name')
    if kind=='player':
        rows=get(c,'SELECT p.id,p.name,c.name club FROM players p LEFT JOIN clubs c ON c.id=p.club_id ORDER BY p.name')
    csrf=signed('csrf:'+token)
    base='<h1>Админ-панель</h1><div class="admin-nav"><a href="/admin?kind=club">Клубы</a><a href="/admin?kind=player">Игроки</a><a href="/admin?kind=league">О лиге</a><a href="/admin?kind=traffic">Посещаемость</a><form method="post" action="/admin/logout"><input type="hidden" name="csrf" value="'+csrf+'"><button>Выйти</button></form></div>'
    if q.get('saved',[''])[0]=='1':base+='<p class="admin-success">Изменения сохранены.</p>'
    base+=f'<form class="filters" method="get"><input type="hidden" name="kind" value="{kind}"><input name="q" placeholder="Поиск" value="{e(search)}"><button>Найти</button></form>'
    for r in rows:
        if search not in r['name'].casefold():continue
        ident=e(r['id']); label='Логотип' if kind=='club' else 'Фото игрока'
        base+=f'<section class="admin-row">{media_img(kind,r["id"],True)}<div><h2>{e(r["name"])}</h2><p>{e(r.get("club") or "")}</p><form method="post" action="/admin/media" enctype="multipart/form-data"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="kind" value="{kind}"><input type="hidden" name="id" value="{ident}"><label>{label} <input type="file" name="image" accept="image/png,image/jpeg,image/webp" required></label><button class="primary">Сохранить</button></form><form method="post" action="/admin/delete"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="kind" value="{kind}"><input type="hidden" name="id" value="{ident}"><button>Удалить изображение</button></form></div></section>'
    return base

def playerlink(p):return media_img('player',p['id'])+link('/player?id='+quote(str(p['id']),safe=''),p['name'])
def clublink(cid,name):return media_img('club',cid)+link('/club?id='+str(cid),name) if cid is not None else e(name or 'Без клуба')
def status(p):
    s=[]
    if p['injury']:s.append('Травма: '+str(p['injury'])+' матч.')
    if p['suspension']:s.append('Дискв.: '+str(p['suspension'])+' матч.')

    return ', '.join(s) or 'Доступен'
def energy_cell(p):
    value=energy_at(p)
    colour='fresh' if value>=75 else 'tired' if value>=60 else 'low'
    return f'<span class="energy {colour}">{energy_label(value)}<progress class="energy-track" max="100" value="{value:.2f}" aria-label="Энергия"></progress></span>'
def roster(ps):return table(['Игрок','Клуб','Поз.','Рейтинг','Энергия','Стоимость','Контракт','Статус'],[[playerlink(p),clublink(p['club_id'],p['club_name']),e(p['position']),e(p['rating']),energy_cell(p),e(short_money(core.market_value(p))),e(core.contract_label(p)),e(status(p))] for p in ps])
def heading(kicker,title,desc=''):
    return f'<div class="heading"><h1>{e(title)}</h1>'+ (f'<p>{e(desc)}</p>' if desc else '')+'</div>' 
def page(path,title,body):
    active=PARENT.get(path,path)
    selected={'/health':'/stats','/club':'/clubs','/player':'/clubs'}.get(path,path)
    tabs=SECTION_TABS.get(active,[])
    if tabs:
        subnav='<div class="section-tabs" role="navigation" aria-label="Раздел">'+''.join(f'<a href="{url}" class="{"selected" if url==selected else ""}"'+(' aria-current="page"' if url==selected else '')+f'>{e(label)}</a>' for url,label in tabs)+'</div>'
        body=subnav+body
    nav=''.join(f'<a class="{"active" if active==p else ""}" href="{p}"'+(' aria-current="page"' if active==p else '')+f'>{e(n)}</a>' for p,n in NAV)
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} — TFCA</title><link rel="stylesheet" href="/style.css"></head><body><header><div class="navwrap"><div class="navtop"><span>TFCA · Сезон {core.SEASON_NUMBER}</span><a class="admin-entry" href="/admin" aria-label="Администрация">Вход</a></div><nav aria-label="Разделы сайта">{nav}</nav><details class="navmobile"><summary>Разделы сайта</summary><nav aria-label="Мобильная навигация">{nav}</nav></details></div></header><main>{body}</main><footer><span>TFCA</span></footer><script src="/site.js" defer></script></body></html>'''


DEFAULT_RULES = [
('Чемпионат','20 клубов, два круга, 38 туров, 4 тура в неделю. Победа 3 очка, ничья 1, поражение 0. При равенстве — разница голов, забитые голы, личные встречи. Вылета и еврокубков нет.'),
('Кубок','20 клубов: предварительный раунд для 8 клубов (4 победителя), остальные 12 проходят в 1/8; далее 1/4, 1/2, финал. Один матч, дополнительное время и пенальти при ничьей.'),
('Составы и тактики','11 основных, до 9 запасных, до 5 замен. Состав одним сообщением, тактика отдельно — до трёх сообщений. Дедлайн 18:00–11:00 МСК, симуляция 11:30, результаты 16:00.'),
('Рейтинги и цены','Старт 50, минимум 50, максимум 100. Пересчёт один раз после завершения сезона: +1 за гол или ассист, до 100. Базовые цены: 50 — 1 млн €, 60 — 5 млн €, 70 — 15 млн €, 80 — 40 млн €, 90 — 85 млн €, 100 — 150 млн €. Между ступенями линейный рост; +250 тыс. € за каждое Г+А, максимум 150 млн €. Цена сделки договорная.'),
('Усталость','Энергия 0–100%, старт 100%. За 90 минут расход 24 п.п., у вратаря вдвое меньше. За сутки восстановление 15 п.п. Высокая интенсивность повышает расход на 20%, низкая снижает на 10%.'),
('Симуляция','Базовая сила: тактика 50%, рейтинг игроков 30%, энергия 10%, тренер 5%, домашнее поле 3%, погода 2%. Удаления, замены, реализация моментов и случайность дополнительно влияют на результат.'),
('Экономика','Бюджет 20 млн €, победа 300 тыс. €, ничья 100 тыс. €, поражение 0. Билет 10 €. Контракты 1–3 сезона.'),
('Призовые чемпионата','1 — 20 млн €, 2 — 17 млн €, 3 — 15 млн €, 4 — 13 млн €, 5 — 12 млн €, 6 — 11 млн €, 7 — 10 млн €, 8 — 9 млн €, 9 — 8 млн €, 10 — 7 млн €, 11 — 6 млн €, 12 — 5,5 млн €, 13 — 5 млн €, 14 — 4,5 млн €, 15 — 4 млн €, 16 — 3,5 млн €, 17 — 3 млн €, 18 — 2,5 млн €, 19 — 2 млн €, 20 — 1,5 млн €.'),
('Призовые кубка','Победитель 7 млн €, финалист 3,5 млн €, проигравшие полуфиналисты по 1,5 млн €.'),
('Дисциплина','Три ЖК или вторая ЖК — 1 матч, прямая КК — 2 матча. Без заявки одной команды — 0:3; обе команды без заявок — двойное ТП 0:0 и 0 очков обеим.')]
DEFAULT_HISTORY='TFCA · Сезон 1. Дата начала определяется администрацией.'
def league_content(c,key,default):
    if has(c,'web_league_content'):
        row=c.execute('SELECT body FROM web_league_content WHERE key=?',(key,)).fetchone()
        if row and row[0].strip():return row[0]
    return default
def about_page(c,path,clubs):
    if path=='/rules':
        text=league_content(c,'rules','\n'.join(a+' | '+b for a,b in DEFAULT_RULES))
        rules=[(line.split('|',1)[0].strip(),line.split('|',1)[1].strip()) for line in text.splitlines() if '|' in line]
        return 'Регламент',heading('','Регламент','TFCA · Сезон 1')+''.join('<details class="league-rule"><summary>'+e(a)+'</summary><p>'+e(b)+'</p></details>' for a,b in rules)
    return 'О лиге',heading('','TFCA',league_content(c,'history',DEFAULT_HISTORY))+'<div class="metrics">'+card('Клубы',len(clubs))+card('Туров',38)+card('Кругов',2)+'</div>'
def short_money(n):
    return (f'{n/1000000:.2f}'.rstrip('0').rstrip('.').replace('.',',')+' млн €') if n>=1000000 else money(n)
def statbox(label,value,highlight=False):
    return '<div class="sportstat'+(' em' if highlight else '')+'"><small>'+e(label)+'</small><b>'+e(value)+'</b></div>'
def panel(title,body):
    return '<section class="panel"><div class="panelhead"><h2>'+e(title)+'</h2></div>'+body+'</section>'
def details(label,value):
    return '<div class="detailrow"><span>'+e(label)+'</span><b>'+e(value)+'</b></div>'
def fixture_profile(c,cid,done=True,limit=5):
    rows=get(c,"SELECT s.*,m.hg,m.ag,m.published,m.payload,h.name hn,a.name an FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away LEFT JOIN match_queue m ON m.id=s.match_id AND m.published IS NOT NULL WHERE (s.home=? OR s.away=?) AND m.published IS "+('NOT NULL' if done else 'NULL')+" ORDER BY s.day "+('DESC' if done else 'ASC')+",s.id LIMIT ?",(cid,cid,limit))
    return rows
def fixture_line(f,cid):
    home=f['home']==cid;opp=f['away'] if home else f['home'];name=f['an'] if home else f['hn']
    if f['published']:
        a,b=(f['hg'],f['ag']) if home else (f['ag'],f['hg'])
        form='П' if json.loads(f['payload']).get('double_forfeit') else 'В' if a>b else 'Н' if a==b else 'П'
        mark='<span class="formchip '+{'В':'win','Н':'draw','П':'loss'}[form]+'">'+form+'</span>'
        score=link('/match?id='+quote(str(f['match_id']),safe=''),str(a)+' : '+str(b))
    else:score='16:00';mark='<span class="venue">'+('ДОМ' if home else 'ВЫЕЗД')+'</span>'
    return '<div class="profilefixture"><small>Тур '+str(f['round'])+'<br>'+e(f['day'][8:10]+'.'+f['day'][5:7])+'</small><span class="team">'+clublink(opp,name)+'</span><span class="score">'+score+'</span>'+mark+'</div>'
def profile_roster(pp):
    return table(['№','Игрок','Поз.','Рейтинг','Энергия','Г','А','Стоимость'],[[e(p['number'] or '—'),playerlink(p),e(p['position']),e(p['rating']),energy_cell(p),e(p['goals']),e(p['assists']),e(short_money(core.market_value(p)))] for p in pp])
def club_profile(c,cl,pp):
    ordered=league.standings(c);rank=next((i for i,(cid,r) in enumerate(ordered,1) if cid==cl['id']),0);st=next((r for cid,r in ordered if cid==cl['id']),[0]*7)
    recent=fixture_profile(c,cl['id']);upcoming=fixture_profile(c,cl['id'],False,4)
    display=media_img('club',cl['id'],True)
    if not c.execute('SELECT 1 FROM web_club_media WHERE id=?',(cl['id'],)).fetchone():
        initials=''.join(w[0] for w in cl['name'].split()[:3]).upper()
        display='<div class="mark" >'+e(initials)+'</div>'
    hero='<section class="phero"><div class="crestbox">'+display+'</div><div class="pidentity"><small>Чемпионат TFCA · Сезон 1</small><h1>'+e(cl['name'])+'</h1><p class="subline">'+e(str(len(pp))+' игроков · '+str(st[0])+' матчей')+'</p><p class="subline">'+e(cl['coach'] or 'Тренер не назначен')+'</p></div><div class="heroaside"><div><small>Место в лиге</small><b class="hero-rating">'+str(rank)+'<i> / 20</i></b></div><div><small>Стоимость состава</small><b class="hero-value">'+e(short_money(sum(core.market_value(p) for p in pp)))+'</b></div></div></section>'
    facts='<div class="clubfacts">'+statbox('Бюджет клуба',short_money(cl['balance']))+statbox('Вместимость',cl['capacity'])+statbox('Средний рейтинг',round(sum(p['rating'] for p in pp)/len(pp)) if pp else '—')+statbox('Очки',st[6],True)+'</div>'
    results='<div class="sportstats">'+''.join(statbox(x,y) for x,y in zip(('Победы','Ничьи','Поражения','Забито','Пропущено','Разница'),[st[1],st[2],st[3],st[4],st[5],st[4]-st[5]]))+'</div>'
    leaders=''.join('<div class="listr">'+playerlink(p)+'<b>'+str(core.actions(p))+'</b></div>' for p in sorted(pp,key=lambda p:(-core.actions(p),-p['rating']))[:3]) or '<div class="empty">Нет игроков</div>'
    return '<a class="back" href="/clubs">← Все клубы</a>'+hero+facts+'<div class="profilegrid"><div class="stack">'+panel('Состав клуба',profile_roster(pp))+'</div><div class="stack">'+panel('Чемпионат',results)+panel('Последние матчи',''.join(fixture_line(f,cl['id']) for f in recent) or '<div class="empty">Матчей пока нет</div>')+panel('Ближайшие матчи',''.join(fixture_line(f,cl['id']) for f in upcoming) or '<div class="empty">Матчей пока нет</div>')+panel('Лидеры клуба по Г+А',leaders)+'</div></div>'
def player_profile(c,p):
    en=round(energy_at(p),1)
    finished=core.contract_base(c)>core.SEASON_NUMBER
    forecast=p['rating'] if finished else core.projected_rating(p)
    club=p['club_id']
    pid=p['id']
    photo=media_img('player',pid,True) if c.execute('SELECT 1 FROM web_player_media WHERE id=?',(pid,)).fetchone() else '<div class="shirt"><strong>'+e(p['number'] or '—')+'</strong><small>TFCA</small></div>'
    back='<a class="back" href="/club?id='+str(club)+'">← Профиль клуба</a>' if club else '<a class="back" href="/market">← Трансфермаркет</a>'
    hero='<section class="phero"><div class="jerseybox">'+photo+'</div><div class="pidentity"><small>Сезон 1 · '+e(p['position'])+' · № '+e(p['number'] or '—')+'</small><h1>'+e(p['name'])+'</h1><div class="team">'+clublink(club,p['club_name'])+'</div><p class="subline">'+e(core.contract_label(p))+'</p></div><div class="heroaside"><div><small>Рейтинг</small><b class="hero-rating">'+str(p['rating'])+'<i> / 100</i></b></div><div><small>Рыночная стоимость</small><b class="hero-value">'+e(short_money(core.market_value(p)))+'</b></div></div></section>'
    played=[]
    for f in get(c,"SELECT s.*,m.hg,m.ag,m.published,m.payload,h.name hn,a.name an FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away JOIN match_queue m ON m.id=s.match_id WHERE m.published IS NOT NULL ORDER BY s.day DESC,s.id DESC"):
        for i,side in enumerate(json.loads(f['payload']).get('stats',[])):
            if any(st['id']==pid and st['minutes']>0 for st in side):
                played.append((f,f['home'] if i==0 else f['away']))
    stats='<div class="sportstats">'+statbox('Матчи',len(played))+statbox('Минуты',p['minutes'])+statbox('Гол + пас',core.actions(p),True)+statbox('Голы',p['goals'])+statbox('Ассисты',p['assists'])+statbox('Сейвы' if p['position']=='ВР' else 'Отборы',p['saves'] if p['position']=='ВР' else p['tackles'])+'</div>'
    energy='<div class="detailbody"><div class="energytitle"><span>Энергия</span><b>'+str(en)+'%</b></div><progress class="energy-progress" value="'+str(en)+'" max="100"></progress>'+details('Усталость',str(round(100-en,1))+'%')+details('Статус',status(p))+'</div>'
    development='<div class="detailbody"><div class="ratingstep"><div><b>'+str(p['rating'])+'</b><small>Текущий</small></div><span class="arrow">→</span><div class="future"><b>'+str(forecast)+'</b><small>Итог сезона' + ('' if finished else ' · прогноз')+'</small></div></div><progress class="energy-progress" value="'+str(forecast-50)+'" max="50"></progress><p class="note">'+('Рейтинг обновлён по итогам сезона.' if finished else 'Пересчёт один раз в сезон по Г+А.')+'</p></div>'
    hist=get(c,'SELECT * FROM rating_history WHERE player_id=? ORDER BY round DESC',(pid,))
    if hist:development+=table(['Было','Стало','Причина'],[[e(h['old']),e(h['new']),e(h['reason'])] for h in hist])
    data='<div class="detailbody">'+details('Клуб',p['club_name'] or 'Без клуба')+details('Позиция',p['position'])+details('Номер',p['number'] or '—')+details('Контракт',core.contract_label(p))+details('Сейвы',p['saves'])+details('Отборы',p['tackles'])+'</div>'
    return back+hero+'<div class="profilegrid"><div class="stack">'+panel('Статистика сезона',stats)+panel('Последние матчи',''.join(fixture_line(f,cid) for f,cid in played[:5]) or '<div class="empty">Игрок ещё не выходил на поле.</div>')+'</div><div class="stack">'+panel('Физическое состояние',energy)+panel('Развитие рейтинга',development)+panel('Данные игрока',data)+'</div></div>'
def render(c,path,q):
    clubs=get(c,'SELECT id,name,capacity,balance,stadium,coach FROM clubs ORDER BY name')
    ps=get(c,'SELECT p.id,p.club_id,p.name,p.position,p.rating,p.energy,p.energy_day,p.contract_season,p.injury,p.suspension,p.goals,p.assists,p.saves,p.tackles,p.minutes,p.number,c.name club_name FROM players p LEFT JOIN clubs c ON c.id=p.club_id ORDER BY p.name,p.id')
    transfers=get(c,"SELECT o.id,o.amount,p.name,p.id player_id,s.name seller,b.name buyer FROM offers o LEFT JOIN players p ON p.id=o.player_id LEFT JOIN clubs s ON s.id=o.seller LEFT JOIN clubs b ON b.id=o.buyer WHERE o.status='accepted' ORDER BY o.id DESC") if has(c,'offers') else []
    def trans(ts):return table(['Игрок','Из клуба','В клуб','Сумма'],[[link('/player?id='+quote(str(t['player_id']),safe=''),t['name'] or 'Игрок'),e(t['seller']),e(t['buyer']),e(money(t['amount']))] for t in ts],'Завершённых трансферов пока нет.')
    if path=='/':
        fixtures=get(c,"SELECT s.*,h.name hn,a.name an,m.hg,m.ag,m.payload,m.published FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away LEFT JOIN match_queue m ON m.id=s.match_id AND m.published IS NOT NULL ORDER BY s.day,s.id") if has(c,'schedule') and has(c,'match_queue') else []
        recent=[x for x in fixtures if x['published']][-(core.MAX_CLUBS//2):][::-1]
        upcoming=[x for x in fixtures if not x['published']][:core.MAX_CLUBS//2]
        def fixture_rows(items):
            if not items:return '<div class="empty">Матчей пока нет</div>'
            return ''.join(f'<div class="fixturedate">{e(x["day"])}</div><div class="fixture"><span>{clublink(x["home"],x["hn"])}</span><strong>{link("/match?id="+quote(str(x["match_id"]),safe=""),str(x["hg"])+" : "+str(x["ag"])+(" ТП" if json.loads(x["payload"]).get("double_forfeit") else "")) if x["published"] else "—"}</strong><span>{clublink(x["away"],x["an"])}</span></div>' for x in items)
        names={x['id']:x['name'] for x in clubs}
        standings=league.standings(c) if has(c,'match_queue') else []
        mini=table(['#','Клуб','И','О'],[[e(i),clublink(cid,names.get(cid)),e(r[0]),e(r[6])] for i,(cid,r) in enumerate(standings,1)])
        def section(title,url,body):return '<section><div class="sectionhead"><h2>'+e(title)+'</h2>'+link(url,'Все')+'</div>'+body+'</section>'
        return 'Главная',heading('','Главная')+'<div class="homegrid"><div>'+section('Последние результаты','/calendar',fixture_rows(recent))+section('Ближайшие матчи','/calendar',fixture_rows(upcoming))+section('Трансферы','/transfers',trans(transfers[:5]))+'</div><div>'+section('Турнирная таблица','/table',mini)+section('Клубы · '+str(len(clubs))+'/'+str(core.MAX_CLUBS),'/clubs',clubcards(clubs,ps))+'</div></div>'
    if path=='/clubs':return 'Клубы',heading('SEASON 01','Клубы лиги',f'Зарегистрировано {len(clubs)} из {core.MAX_CLUBS} команд')+clubcards(clubs,ps)
    if path=='/club':
        cl=next((x for x in clubs if str(x['id'])==q.get('id',[''])[0]),None)
        if not cl:raise LookupError()
        return cl['name'],club_profile(c,cl,[p for p in ps if p['club_id']==cl['id']])
    if path=='/players' or path=='/market':
        search=q.get('q',[''])[0][:100];pos=q.get('pos',[''])[0];club=q.get('club',[''])[0];sort=q.get('sort',['name'])[0]
        filtered=[p for p in ps if search.casefold() in p['name'].casefold() and (not pos or p['position']==pos) and (not club or str(p['club_id'])==club)]
        if sort=='name':filtered.sort(key=lambda p:p['name'].casefold())
        elif sort=='low':filtered.sort(key=energy_at)
        elif sort=='energy':filtered.sort(key=energy_at,reverse=True)
        elif sort=='rating':filtered.sort(key=lambda p:p['rating'],reverse=True)
        elif sort=='value':filtered.sort(key=core.market_value,reverse=True)
        elif sort=='actions':filtered.sort(key=core.actions,reverse=True)
        def opts(items,current):return ''.join(f'<option value="{e(v)}" {"selected" if str(v)==current else ""}>{e(n)}</option>' for v,n in items)
        form=f'<form class="filters" method="get"><input name="q" placeholder="Поиск футболиста" value="{e(search)}"><select name="pos">{opts([("","Все позиции")]+[(p,p) for p in ["ВР","ЗАЩ","ПЗ","НАП"]],pos)}</select><select name="club">{opts([("","Все клубы")]+[(x["id"],x["name"]) for x in clubs],club)}</select><select name="sort">{opts([("name","По имени"),("rating","По рейтингу"),("value","По стоимости"),("actions","По Г+А"),("energy","Энергия ↓"),("low","Энергия ↑")],sort)}</select><button class="primary">Найти</button></form>'
        if path=='/players':return 'Заявки',heading('БАЗА ИГРОКОВ','Заявки клубов',f'Найдено: {len(filtered)}')+form+roster(filtered)
        prices={r['player_id']:r['price'] for r in get(c,'SELECT player_id,price FROM transfer_list')} if has(c,'transfer_list') else {}
        return 'Трансфермаркет',heading('MARKET','Трансфермаркет')+form+table(['Игрок','Клуб','Поз.','Рейтинг','Энергия','Г+А','Рыночная стоимость','Цена продажи'],[[playerlink(p),clublink(p['club_id'],p['club_name']),e(p['position']),e(p['rating']),energy_cell(p),e(core.actions(p)),e(short_money(core.market_value(p))),e(money(prices[p['id']])) if p['id'] in prices else ('Свободный агент' if p['club_id'] is None else 'Не выставлен')] for p in filtered])
    if path=='/player':
        p=next((x for x in ps if x['id']==q.get('id',[''])[0]),None)
        if not p:raise LookupError()
        return p['name'],player_profile(c,p)
    if path=='/transfers':
        moves=get(c,'SELECT m.*,p.name,s.name src,d.name dst FROM movement m JOIN players p ON p.id=m.player_id LEFT JOIN clubs s ON s.id=m.source LEFT JOIN clubs d ON d.id=m.destination ORDER BY m.id DESC')
        body=heading('','История переходов')
        if transfers:body+='<h2>Покупки и продажи</h2>'+trans(transfers)
        if moves:body+='<h2>Другие переходы</h2>'+table(['Игрок','Из','В','Тип','Дата'],[[e(x['name']),e(x['src']),e(x['dst']),e(x['kind']),e(x['day'])] for x in moves])
        if not transfers and not moves:body+='<div class="empty">Переходов пока нет.</div>'
        return 'Трансферы',body
    if path=='/stats':
        categories=[('goals','Бомбардиры',None),('assists','Ассистенты',None),('saves','Сейвы',{'ВР'}),('tackles','Отборы',{'ЗАЩ','ПЗ'})]
        selected=q.get('metric',[''])[0]
        def ranked(k,positions,full=False):
            return sorted([p for p in ps if (p[k]>0 or (full and p['minutes']>0)) and (not positions or p['position'] in positions)],key=lambda p:(-p[k],p['name'].casefold(),str(p['id'])))
        def ranking_table(pp,n,k):
            return table(['#','Игрок','Клуб',n],[[e(i),playerlink(p),clublink(p['club_id'],p['club_name']),e(p[k])] for i,p in enumerate(pp,1)],'Нет данных')
        if selected in {x[0] for x in categories}:
            k,n,positions=next(x for x in categories if x[0]==selected)
            pp=ranked(k,positions,True)
            tabs='<div class="section-tabs">'+''.join('<a'+(' class="selected"' if kk==k else '')+' href="/stats?metric='+kk+'">'+e(nn)+'</a>' for kk,nn,_ in categories)+'</div>'
            return 'Статистика',heading('',n)+ '<div class="quicklinks"><a href="/stats">← Вся статистика</a></div>'+tabs+ranking_table(pp,n,k)
        blocks=[]
        for k,n,positions in categories:
            pp=ranked(k,positions)
            blocks.append('<section><div class="sectionhead"><h2>'+n+'</h2>'+link('/stats?metric='+k,'Все игроки')+'</div>'+ranking_table(pp[:5],n,k)+'</section>')
        injured=[p for p in ps if p['injury']]
        banned=[p for p in ps if p['suspension']]
        health='<div class="healthgrid"><section id="injuries"><h2>Лазарет</h2>'+table(['Игрок','Клуб','Матчей пропустит'],[[playerlink(p),clublink(p['club_id'],p['club_name']),e(p['injury'])] for p in injured],'Травмированных игроков нет')+'</section><section id="suspensions"><h2>Дисквалификации</h2>'+table(['Игрок','Клуб','Матчей пропустит'],[[playerlink(p),clublink(p['club_id'],p['club_name']),e(p['suspension'])] for p in banned],'Дисквалифицированных игроков нет')+'</section></div>'
        return 'Статистика',heading('','Статистика игроков')+'<div class="quicklinks"><a href="#injuries">Лазарет</a><a href="#suspensions">Дисквалификации</a></div><div class="statsgrid">'+''.join(blocks)+'</div>'+health
    if path=='/health':return render(c,'/stats',q)

    if path=='/calendar' and q.get('view',['league'])[0]=='league':
        rounds=get(c,"SELECT s.*,h.name hn,a.name an,m.hg,m.ag,m.payload,m.published FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away LEFT JOIN match_queue m ON m.id=s.match_id AND m.published IS NOT NULL WHERE s.phase='league' ORDER BY s.round,s.day,s.id")
        available=sorted({x['round'] for x in rounds})
        default_round=next((x['round'] for x in rounds if not x['published']),available[-1] if available else 1)
        try: selected=int(q.get('round',[str(default_round)])[0])
        except (ValueError,TypeError): selected=default_round
        if selected not in available: selected=default_round
        tabs='<div class="section-tabs"><a class="selected" href="/calendar">Чемпионат</a><a href="/cup">Кубок</a><a href="/calendar?view=other">Другие матчи</a></div>'
        body=heading('TFCA','Расписание')+tabs
        if not available:return 'Матчи',body+'<div class="empty">Календарь чемпионата ещё не опубликован.</div>'
        def roundlink(r,label):
            return f'<a href="/calendar?round={r}"'+(' class="current" aria-current="page"' if r==selected else '')+'>'+e(label)+'</a>'
        body+='<div class="round-picker" aria-label="Выбор тура">'+''.join(roundlink(r,str(r)) for r in available)+'</div>'
        idx=available.index(selected)
        body+='<div class="round-head">'+(roundlink(available[idx-1],'← Предыдущий') if idx else '<span></span>')+f'<h2>Тур {selected}</h2>'+(roundlink(available[idx+1],'Следующий →') if idx+1<len(available) else '<span></span>')+'</div>'
        for x in rounds:
            if x['round']!=selected:continue
            result=link('/match?id='+quote(str(x['match_id']),safe=''),str(x['hg'])+' : '+str(x['ag'])+(' ТП' if __import__('json').loads(x['payload']).get('double_forfeit') else '')) if x['published'] else '—'
            body+=f'<div class="fixturedate">{e(x["day"])}</div><div class="fixture"><span>{clublink(x["home"],x["hn"])}</span><strong>{result}</strong><span>{clublink(x["away"],x["an"])}</span></div>'
        return 'Матчи',body
    if path in ('/calendar','/cup'):
        phases="s.phase LIKE 'cup%'" if path=='/cup' else "s.phase NOT LIKE 'cup%' AND s.phase<>'league'"
        rr=get(c,"SELECT s.*,h.name hn,a.name an,m.hg,m.ag,m.payload,m.published FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away LEFT JOIN match_queue m ON m.id=s.match_id AND m.published IS NOT NULL WHERE "+phases+" ORDER BY day,s.id")
        def score(x):
            if not x['published']:return '—'
            d=__import__('json').loads(x['payload']);p=d.get('penalties');return str(x['hg'])+':'+str(x['ag'])+(' · ТП обоим' if d.get('double_forfeit') else ' (пен. '+':'.join(map(str,p))+')' if p else '')
        labels={'league':'Чемпионат','champions':'Champions Group','survival':'Survival Group','cup_pre':'Кубок · предварительный раунд','cup_r16':'Кубок · 1/8','cup_qf':'Кубок · 1/4','cup_sf':'Кубок · 1/2','cup_final':'Кубок · финал'}
        data=[[e(x['day']),e(labels.get(x['phase'],x['phase'])),e(x['round']),e(x['hn']),link('/match?id='+quote(str(x['match_id']),safe=''),score(x)) if x['published'] else '—',e(x['an'])] for x in rr]
        if path=='/cup' and get(c,'SELECT 1 FROM season_config'):
            for phase,day in league.cup_dates(c).items():
                byes=get(c,'SELECT key FROM season_events WHERE key LIKE ?',('cup:bye:'+phase+':%',))
                for bye in byes:
                    cid=int(bye['key'].rsplit(':',1)[1]);cl=next((x for x in clubs if x['id']==cid),None)
                    if cl:data.append([e(day),e(labels[phase]),'—',e(cl['name']),'Проход без матча','—'])
                if not any(x['phase']==phase for x in rr) and not byes and get(c,'SELECT 1 FROM season_events WHERE key=?',('cup:empty:'+phase,)):
                    data.append([e(day),e(labels[phase]),'—','Нет участников','—','—'])
                elif not any(x['phase']==phase for x in rr) and not byes:
                    data.append([e(day),e(labels[phase]),'—','Определится позже','—','Определится позже'])
        if path=='/calendar':
            data += [[e(x['due'][:10]),'До жеребьёвки','—',e(x['home_name']),e(str(x['hg'])+':'+str(x['ag'])),e(x['away_name'])] for x in get(c,'SELECT * FROM match_queue WHERE fixture_id IS NULL AND published IS NOT NULL')]
            po=get(c,'SELECT p.*,cl.name FROM playoff p JOIN clubs cl ON cl.id=p.club_id')
            if po and po[0]['day']:
                x=po[0];data.append([e(x['day']),'Стыковой матч','—',e(x['name']),e(str(x['hg'])+':'+str(x['ag'])+(f" (пен. {x['pen_h']}:{x['pen_a']})" if x['hg']==x['ag'] else '')) if x['published'] else '—',e(x['opponent'])])
        return 'Матчи',heading('TFCA','Кубок' if path=='/cup' else 'Другие матчи','')+('<div class="section-tabs"><a href="/calendar">Чемпионат</a><a href="/cup">Кубок</a><a class="selected" href="/calendar?view=other">Другие матчи</a></div>' if path=='/calendar' else '')+table(['Дата','Этап','Тур','Хозяева','Счёт','Гости'],data)
    if path=='/match':
        rr=get(c,'SELECT * FROM match_queue WHERE id=? AND published IS NOT NULL',(q.get('id',[''])[0],))
        if not rr:raise LookupError()
        m=rr[0];d=__import__('json').loads(m['payload']);p=d.get('penalties');score=f"{m['hg']} : {m['ag']}"+(' · пен. '+':'.join(map(str,p)) if p else '')
        body=heading('FULL TIME',m['home_name']+' — '+m['away_name'],score+(' · Техническое поражение обоим (0 очков)' if d.get('double_forfeit') else ' · Технический результат' if d.get('technical') else ''))+'<div class="metrics">'+card('Посещаемость',d['crowd'])+card('Дата',m['published'][:10])+'</div>'
        if d.get('result_explanation'):
            body+='<h2>Разбор результата</h2><div class="match-review">'+ '<p>'+'</p><p>'.join(e(line) for line in str(d['result_explanation']).splitlines() if line and line!='ПОЧЕМУ ТАКОЙ РЕЗУЛЬТАТ')+'</p></div>'
        if d.get('events'):
            team_names=(m['home_name'],m['away_name'])
            body+='<h2>Хронология матча</h2><div class="match-events">'+table(['Минута','Клуб','Событие'],[[e(str(minute)+'′'),e(team_names[i]),e(event)] for minute,i,event in d['events']])+'</div>'
        if d.get('double_forfeit'):return 'Отчёт матча',body
        names={p['id']:p['name'] for p in ps}
        for team,side in zip((m['home_name'],m['away_name']),d['stats']):
            body+='<h2>'+e(team)+'</h2>'+table(['Игрок','Оценка','Мин','Г','А','Сейвы','Отборы','ЖК','КК','Травма'],[[e(x.get('name',names.get(x['id'],x['id']))),e(f'{x["match_rating"]:.1f}' if x.get('match_rating') is not None else '—')]+[e(x[k]) for k in ('minutes','goals','assists','saves','tackles','yellow','red','injury')] for x in side if x['minutes']])
        return 'Отчёт матча',body
    if path=='/table':
        names={x['id']:x['name'] for x in clubs};outcomes={x['club_id']:x['status'] for x in get(c,'SELECT * FROM season_outcomes')};groups={x['club_id']:x['name'] for x in get(c,'SELECT * FROM groups')};ordered=league.standings(c)
        return 'Чемпионат',heading('SEASON 01','Турнирная таблица')+table(['#','Клуб','И','В','Н','П','ГМ','О','Итог'],[[e(i),clublink(cid,names[cid])]+[e(v) for v in r[:4]]+[e(str(r[4])+':'+str(r[5])),e(r[6]),e(outcomes.get(cid,'—'))] for i,(cid,r) in enumerate(ordered,1)])
    if path in ('/about','/rules','/honours','/records','/trophies'):return about_page(c,path,clubs)
    raise LookupError()

def clubcards(clubs,ps):
    if not clubs:return '<div class="empty">Клубы ещё не зарегистрированы.</div>'
    return '<div class="clubgrid">'+''.join(f'<a class="clubcard" href="/club?id={x["id"]}">{media_img("club",x["id"],True)}<div><b>{e(x["name"])}</b><small>{sum(p["club_id"]==x["id"] for p in ps)} / 25 игроков</small></div></a>' for x in clubs)+'</div>'



class Handler(BaseHTTPRequestHandler):
    def admin_page(self,code,body):
        self.send(code,page('/admin','Администрирование',body).encode(),'text/html; charset=utf-8')
    def redirect_admin(self,url,cookie=None):
        self.send_response(303);self.send_header('Location',url);self.send_header('Cache-Control','no-store')
        if cookie:self.send_header('Set-Cookie',cookie)
        self.send_header('Content-Length','0');self.end_headers()
    def admin_get(self,q):
        if len(os.getenv('TFCA_ADMIN_PASSWORD',''))<16:return self.admin_page(503,'<h1>Вход недоступен</h1>')
        token=session(self)
        if not token:return self.admin_page(200,'<h1>Вход</h1><form class="admin-login" method="post" action="/admin/login"><label>Пароль</label><input type="password" name="password" autocomplete="current-password" required><button class="primary">Войти</button></form>')
        c=open_db()
        try:return self.admin_page(200,admin_body(c,token,q))
        finally:c.close()
    def admin_post(self,path):
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_IMAGE+65536:raise ValueError('Слишком большой запрос.')
            if path!='/admin/login' and not session(self):return self.admin_page(403,'<h1>Войдите в систему</h1>')
            self.connection.settimeout(15)
            raw=self.rfile.read(length);ctype=self.headers.get('Content-Type','')
            if ctype.startswith('multipart/form-data'):
                msg=BytesParser(policy=default).parsebytes(b'Content-Type: '+ctype.encode('ascii')+b'\r\nMIME-Version: 1.0\r\n\r\n'+raw)
                fields={};data=b''
                for part in msg.iter_parts():
                    name=part.get_param('name',header='content-disposition');value=part.get_payload(decode=True) or b''
                    if name=='image':data=value
                    elif name in ('csrf','kind','id'):fields[name]=value.decode('utf-8')
            elif ctype.startswith('application/x-www-form-urlencoded'):
                fields={k:v[0] for k,v in parse_qs(raw.decode('utf-8'),max_num_fields=12,keep_blank_values=True).items()};data=b''
            else:raise ValueError('Неверный формат запроса.')
            if path=='/admin/login':
                password=os.getenv('TFCA_ADMIN_PASSWORD','')
                with LOGIN_LOCK:
                    now=time.monotonic();LOGIN_ATTEMPTS[:]=[t for t in LOGIN_ATTEMPTS if now-t<60]
                    if len(LOGIN_ATTEMPTS)>=8:return self.admin_page(429,'<p>Слишком много попыток. Повторите через минуту.</p>')
                    LOGIN_ATTEMPTS.append(now)
                if len(password)<16 or not hmac.compare_digest(fields.get('password','').encode(),password.encode()):return self.admin_page(403,'<p>Неверный пароль.</p><a href="/admin">Назад</a>')
                return self.redirect_admin('/admin','tfca_admin='+new_session()+'; Path=/; Max-Age=28800; Secure; HttpOnly; SameSite=Strict')
            token=session(self)
            if not token or not hmac.compare_digest(fields.get('csrf','').encode(),signed('csrf:'+token).encode()):return self.admin_page(403,'<p>Запрос отклонён.</p>')
            if path=='/admin/logout':return self.redirect_admin('/admin','tfca_admin=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict')
            if path=='/admin/content':
                history=fields.get('history','').strip();rules=fields.get('rules','').strip()
                if not history or not rules or len(history)>12000 or len(rules)>24000:raise ValueError('Проверьте длину текста.')
                if any('|' not in line or not all(v.strip() for v in line.split('|',1)) for line in rules.splitlines() if line.strip()):raise ValueError('Каждое правило: заголовок | текст.')
                c=media_db()
                try:
                    with c:c.executemany('INSERT INTO web_league_content(key,body) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET body=excluded.body',[('history',history),('rules',rules)])
                finally:c.close()
                return self.redirect_admin('/admin?kind=league&saved=1')
            kind=fields.get('kind','');ident=fields.get('id','')
            if kind not in MEDIA_TABLES:raise ValueError('Неизвестный тип.')
            parent,mt=MEDIA_TABLES[kind]
            c=media_db()
            try:
                with c:
                    if not c.execute(f'SELECT 1 FROM {parent} WHERE id=?',(ident,)).fetchone():raise ValueError('Объект не найден.')
                    if path=='/admin/delete':c.execute(f'DELETE FROM {mt} WHERE id=?',(ident,))
                    elif path=='/admin/media':
                        if not data or len(data)>MAX_IMAGE:raise ValueError('Выберите изображение до 5 МБ.')
                        mime=image_type(data)
                        c.execute(f'INSERT INTO {mt}(id,mime,data) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET mime=excluded.mime,data=excluded.data',(ident,mime,data))
                    else:return self.admin_page(404,'<h1>Не найдено</h1>')
            finally:c.close()
            return self.redirect_admin('/admin?kind='+kind+'&saved=1')
        except (ValueError,UnicodeError,TimeoutError) as err:return self.admin_page(400,'<p>'+e(err)+'</p><a href="/admin">Назад</a>')
        except sqlite3.Error:
            logging.exception('Admin database error');return self.admin_page(503,'<p>Не удалось сохранить данные.</p>')
    def media_get(self,path,q):
        kind=path.rsplit('/',1)[-1]
        if kind not in MEDIA_TABLES:return self.send(404,b'', 'text/plain')
        parent,mt=MEDIA_TABLES[kind];c=open_db()
        try:
            r=c.execute(f'SELECT m.mime,m.data FROM {mt} m JOIN {parent} p ON p.id=m.id WHERE m.id=?',(q.get('id',[''])[0],)).fetchone() if has(c,mt) else None
        finally:c.close()
        if r:return self.send(200,r['data'],r['mime'])
        return self.send(200,b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="4" fill="#194989"/><circle cx="32" cy="23" r="10" fill="#b9d1ef"/><path d="M14 54v-5a18 18 0 0 1 36 0v5" fill="#b9d1ef"/></svg>','image/svg+xml')

    def do_POST(self):
        if self.path.startswith("/admin/"):return self.admin_post(self.path)
        if self.path not in ("/api/tfca/resolve","/api/tfca/result","/api/tfca/calendar") and self.path not in {"/api/tfca/"+r for r in automation.ROUTES}:
            return self.send(404,b"Not found","text/plain")
        return match_sync.handle(self,DB,self.path)
    def do_GET(self):
        u=urlsplit(self.path); path=u.path
        if path=="/api/tfca/cards":
            c=None
            try:
                c=open_db()
                players=get(c,"SELECT p.id,p.name,p.position,p.rating,p.goals,p.assists,p.energy,p.energy_day,c.id AS club_id,c.name AS club_name FROM players p JOIN clubs c ON c.id=p.club_id ORDER BY p.id")
                for p in players:p['energy']=energy_at(p);p['market_value']=core.market_value(p);p.pop('energy_day',None)
                return self.send(200,json.dumps(players,ensure_ascii=False).encode(),"application/json; charset=utf-8")
            except sqlite3.Error:
                return self.send(503,b'[]',"application/json")
            finally:
                if c is not None:c.close()
        if path=="/admin":return self.admin_get(parse_qs(u.query))
        if path.startswith("/media/"):return self.media_get(path,parse_qs(u.query))
        if path in ('/style.css','/site.js'):
            data=ASSETS[path];return self.send(200,data,'text/css; charset=utf-8' if path.endswith('css') else 'application/javascript; charset=utf-8')
        if path=='/favicon.ico':return self.send(204,b'','image/x-icon')
        c=None
        try:
            c=open_db();c.execute('BEGIN');title,body=render(c,path,parse_qs(u.query));code=200
        except LookupError:title,body,code='Не найдено',heading('404','Страница не найдена'),404
        except sqlite3.Error:
            logging.exception('Database unavailable');title,body,code='База недоступна',heading('TFCA','Данные временно недоступны'),503
        finally:
            if c is not None:c.close()
        cookie=None
        if code==200:
            try:cookie=record_traffic(self)
            except (sqlite3.Error,ValueError):logging.exception('Traffic counter error')
        self.send(code,page(path,title,body).encode(),'text/html; charset=utf-8',cookie)
    def send(self,code,data,kind,cookie=None):
        self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");self.send_header('Set-Cookie',cookie) if cookie else None;self.end_headers();self.wfile.write(data)
if __name__=='__main__':
    from setup_db import init as init_owner
    init_owner();match_sync.start(DB);init_media();logging.basicConfig(level=logging.INFO);port=int(os.getenv('PORT','8080'));print(f'TFCA Web :{port} | {DB}',flush=True);ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
