import os, json, logging, sqlite3
from datetime import date
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K, ReplyKeyboardRemove, Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
import core
import league
import match_sync
import asyncio
ADMINS={int(x) for x in os.getenv('ADMIN_IDS','').split(',') if x.strip()}
TOKEN=os.getenv('CLUB_BOT_TOKEN','')

def money(n): return f'{n:,}'.replace(',',' ')+' €'
def rows(*pairs): return K([[B(t,callback_data=v) for t,v in row] for row in pairs])
def query(sql,args=()):
    with core.db() as c:return [dict(r) for r in c.execute(sql,args)]
def flow(uid,state=None):
    with core.db() as c:
        if state is None:c.execute('DELETE FROM bot_flows WHERE uid=?',(uid,))
        else:c.execute('INSERT INTO bot_flows VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET payload=excluded.payload',(uid,json.dumps(state,ensure_ascii=False)))
def getflow(uid):
    r=query('SELECT payload FROM bot_flows WHERE uid=?',(uid,));return json.loads(r[0]['payload']) if r else None
from setup_db import init

def delete_club(uid, target):
    if uid not in ADMINS:raise ValueError('Нет доступа.')
    cid,owner,name_key=json.loads(target)
    with core.db() as c:
        c.execute('BEGIN IMMEDIATE')
        x=c.execute('SELECT * FROM clubs WHERE id=? AND owner_id=? AND name_key=?',(cid,owner,name_key)).fetchone()
        if not x:raise ValueError('Клуб изменён или уже удалён. Откройте список заново.')
        for table,condition in [('schedule','home=? OR away=?'),('match_queue','home=? OR away=?'),('groups','club_id=?'),('playoff','club_id=?'),('season_outcomes','club_id=?'),('loans','lender=? OR borrower=?'),('movement','source=? OR destination=?'),('offers',"(seller=? OR buyer=?) AND status='accepted'"),('loan_offers',"(lender=? OR borrower=?) AND status='accepted'")]:
            if c.execute(f'SELECT 1 FROM {table} WHERE {condition} LIMIT 1',(cid,)*condition.count('?')).fetchone():raise ValueError('Удаление запрещено: у клуба есть календарь, история матчей или завершённые сделки/аренды.')
        if c.execute('SELECT 1 FROM season_config LIMIT 1').fetchone():raise ValueError('После начала сезона удаление клубов недоступно.')
        for table in ('movement','rating_history','match_cards','loans'):
            if c.execute(f'SELECT 1 FROM {table} WHERE player_id IN (SELECT id FROM players WHERE club_id=?) LIMIT 1',(cid,)).fetchone():raise ValueError('У игроков клуба есть игровая или трансферная история.')
        for table in ('offers','loan_offers'):
            if c.execute(f"SELECT 1 FROM {table} WHERE status='accepted' AND player_id IN (SELECT id FROM players WHERE club_id=?) LIMIT 1",(cid,)).fetchone():raise ValueError('У игроков есть завершённые сделки.')
        c.execute('DELETE FROM transfer_list WHERE player_id IN (SELECT id FROM players WHERE club_id=?)',(cid,))
        c.execute('DELETE FROM offers WHERE seller=? OR buyer=? OR player_id IN (SELECT id FROM players WHERE club_id=?)',(cid,cid,cid))
        c.execute('DELETE FROM loan_offers WHERE lender=? OR borrower=? OR player_id IN (SELECT id FROM players WHERE club_id=?)',(cid,cid,cid))
        c.execute('DELETE FROM notices WHERE club_id=?',(cid,))
        c.execute('DELETE FROM players WHERE club_id=?',(cid,))
        c.execute('DELETE FROM ledger WHERE club_id=?',(cid,))
        c.execute('DELETE FROM bot_flows WHERE uid=?',(owner,))
        c.execute('DELETE FROM clubs WHERE id=?',(cid,))
        core.audit(c,uid,'club.delete',f"#{cid}: {x['name']}")
        return x['name']

def delete_player_in(c,uid,pid,admin=False,cid=None):
    if admin and uid not in ADMINS:raise ValueError('Нет доступа.')
    p=c.execute('SELECT p.*,cl.owner_id FROM players p LEFT JOIN clubs cl ON cl.id=p.club_id WHERE p.id=?',(pid,)).fetchone()
    if not p or (not admin and (p['club_id']!=cid or p['owner_id']!=uid)):raise ValueError('Игрок недоступен.')
    if league.active_loan(c,pid):raise ValueError('Сначала завершите аренду.')
    # Pending matches must be published before removal, including a player's former club.
    if c.execute('SELECT 1 FROM match_queue WHERE published IS NULL LIMIT 1').fetchone():raise ValueError('Сначала дождитесь публикации ожидающих матчей.')
    if not admin and c.execute('SELECT COUNT(*) FROM players WHERE club_id=?',(cid,)).fetchone()[0]<=11:raise ValueError('Минимум 11 игроков.')
    for table in ('transfer_list','offers','loan_offers','rating_history','movement','match_cards','web_player_media'):
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            column='id' if table=='web_player_media' else 'player_id'
            c.execute(f'DELETE FROM {table} WHERE {column}=?',(pid,))
    c.execute('DELETE FROM players WHERE id=?',(pid,))
    return p['name']

def delete_player(uid,pid,admin=False):
    with core.db() as c:
        c.execute('BEGIN IMMEDIATE')
        name=delete_player_in(c,uid,pid,admin)
        core.audit(c,uid,'player.delete',f'{pid}: {name}')
        return name

def club(uid):return core.own_club(uid)
def contract_base():
    with core.db() as c:return core.contract_base(c)
def player(uid,pid,admin=False):
    r=query('SELECT p.*,c.name AS club_name,c.owner_id FROM players p LEFT JOIN clubs c ON c.id=p.club_id WHERE p.id=?',(pid,))
    if not r or (not admin and (not club(uid) or r[0]['club_id']!=club(uid)['id'] or r[0]['owner_id']!=uid)):raise ValueError('Игрок недоступен.')
    return r[0]
def window(c):
    r=c.execute("SELECT value FROM settings WHERE key='window'").fetchone();return bool(r and r[0]=='open')
def transfer(uid,pid,price):
    with core.db() as c:
        c.execute('BEGIN IMMEDIATE');cl=core.selected(c,uid)
        if not cl:raise ValueError('Выберите клуб.')
        p=c.execute('SELECT p.club_id,p.contract_season FROM players p JOIN clubs cl ON cl.id=p.club_id WHERE p.id=? AND cl.owner_id=? AND cl.id=?',(pid,uid,cl['id'])).fetchone()
        if not p or league.active_loan(c,pid) or league.pending(c,p[0]) or p[1]<core.contract_base(c) or not window(c):raise ValueError('Игрок недоступен или окно закрыто.')
        if not 0<price<=1_000_000_000:raise ValueError('Цена от 1 до 1 млрд.')
        c.execute('INSERT INTO transfer_list VALUES(?,?) ON CONFLICT(player_id) DO UPDATE SET price=excluded.price',(pid,price));core.audit(c,uid,'transfer.list',pid)
def offer(uid,pid,amount):
    with core.db() as c:
        c.execute('BEGIN IMMEDIATE');b=core.selected(c,uid);p=c.execute('SELECT p.club_id,p.contract_season,t.price FROM players p JOIN transfer_list t ON t.player_id=p.id WHERE p.id=?',(pid,)).fetchone()
        if not b or not p or p[0]==b['id'] or p[1]<core.contract_base(c) or not window(c) or not 0<amount<=b['balance']:raise ValueError('Предложение недоступно: проверьте окно, игрока и бюджет.')
        if c.execute("SELECT 1 FROM offers WHERE player_id=? AND buyer=? AND status='pending'",(pid,b['id'])).fetchone():raise ValueError('Предложение уже отправлено.')
        oid=c.execute('INSERT INTO offers(player_id,seller,buyer,amount) VALUES(?,?,?,?)',(pid,p[0],b['id'],amount)).lastrowid;league.notice(c,p[0],f'Новое трансферное предложение #{oid}',f'offer:{oid}');core.audit(c,uid,'transfer.offer',str(oid));return oid

def decide(uid,oid,accept):
    with core.db() as c:
        c.execute('BEGIN IMMEDIATE');cl=core.selected(c,uid)
        if not cl:raise ValueError('Выберите клуб.')
        o=c.execute("SELECT o.* FROM offers o JOIN clubs cl ON cl.id=o.seller WHERE o.id=? AND cl.owner_id=? AND cl.id=? AND o.status='pending'",(oid,uid,cl['id'])).fetchone()
        if not o:raise ValueError('Предложение уже обработано или недоступно.')
        if accept:
            p=c.execute('SELECT club_id,contract_season FROM players WHERE id=?',(o['player_id'],)).fetchone();b=c.execute('SELECT balance FROM clubs WHERE id=?',(o['buyer'],)).fetchone()
            if league.active_loan(c,o['player_id']) or league.pending(c,o['seller']) or league.pending(c,o['buyer']) or league.capacity(c,o['buyer'])>=25 or not window(c) or not p or p[0]!=o['seller'] or p[1]<core.contract_base(c) or not b or b[0]<o['amount'] or c.execute('SELECT COUNT(*) FROM players WHERE club_id=?',(o['buyer'],)).fetchone()[0]>=25 or c.execute('SELECT COUNT(*) FROM players WHERE club_id=?',(o['seller'],)).fetchone()[0]<=11:raise ValueError('Сделка невозможна: окно, бюджет, контракт или лимит состава.')
            for cid,n in [(o['buyer'],-o['amount']),(o['seller'],o['amount'])]:
                c.execute('UPDATE clubs SET balance=balance+? WHERE id=?',(n,cid));c.execute('INSERT INTO ledger(club_id,amount,reason) VALUES(?,?,?)',(cid,n,'Трансфер '+o['player_id']))
            c.execute('UPDATE players SET club_id=?,number=NULL WHERE id=?',(o['buyer'],o['player_id']));c.execute('DELETE FROM transfer_list WHERE player_id=?',(o['player_id'],));c.execute("UPDATE offers SET status='cancelled' WHERE player_id=? AND status='pending'",(o['player_id'],))
        c.execute('UPDATE offers SET status=? WHERE id=?',('accepted' if accept else 'rejected',oid));core.audit(c,uid,'transfer.decision',str(oid));league.notice(c,o['buyer'],f'Предложение #{oid}: '+('принято' if accept else 'отклонено'),f'decision:{oid}')

async def show(u,text,k=None):
    cl=club(u.effective_user.id)
    if k and cl:
        k=K([[B(b.text,callback_data=(f"c{cl['id']}|{b.callback_data}" if b.callback_data and b.callback_data not in ('home','switch','cancel') and not b.callback_data.startswith('pick:') else b.callback_data)) for b in row] for row in k.inline_keyboard])
    if u.callback_query:
        try:return await u.callback_query.edit_message_text(text,reply_markup=k)
        except Exception as e:
            if 'Message is not modified' in str(e):return
    await u.effective_message.reply_text(text,reply_markup=k)
def back(target='home'):return rows([('‹ Назад',target)])
async def home(u,ctx):
    if u.effective_chat.type!='private':return
    uid=u.effective_user.id;flow(uid);cl=club(uid)
    if not u.callback_query:await u.effective_message.reply_text('TFCA • Club Manager',reply_markup=ReplyKeyboardRemove())
    if not cl and core.owned_clubs(uid):return await choose(u,ctx)
    if not cl and uid not in ADMINS:return await show(u,f'Доступ закрыт. Передайте администрации ваш ID: {uid}')
    buttons=[];text='TFCA | CLUB MANAGER'
    if cl:
        ps=core.roster(cl['id']);avg=core.energy_label(sum(core.energy_at(p) for p in ps)/len(ps)) if ps else '—'
        text+=f"\n\n{cl['name']}\nБаланс: {money(cl['balance'])}\nСостав: {len(ps)}/25 · энергия: {avg}\nСтадион: {cl['capacity']} мест"
        buttons += [[('Состав','roster'),('Финансы','finance')],[('Контракты','contracts'),('Трансферы','market')],[('Лазарет','health'),('Стадион и клуб','club')],[('Статистика','stats'),('Календарь','calendar')],[('Уведомления','notices')]]
    if len(core.owned_clubs(uid))>1:buttons.append([('Сменить клуб','switch')])
    if uid in ADMINS:buttons.append([('Администрация','admin')])
    await show(u,text,rows(*buttons))
async def choose(u,ctx):
    uid=u.effective_user.id;flow(uid)
    buttons=[[(x['name'],f"pick:{x['id']}")] for x in core.owned_clubs(uid)]
    if uid in ADMINS:buttons.append([('Администрация','admin')])
    await show(u,'Выберите клуб',rows(*buttons))
FLOWS={
 'repaircalendar':('admin',[]),
 'reschedule':('admin',['ID матча календаря','Новая дата матча (ГГГГ-ММ-ДД)']), 'playoff':('admin',['Название нового клуба','Дата стыкового матча (ГГГГ-ММ-ДД)']), 'playoff_result':('admin',['Голы клуба TFCA','Голы нового клуба','Пенальти клуба TFCA (0 если нет)','Пенальти нового клуба (0 если нет)']), 'season':('admin',['Дата начала (ГГГГ-ММ-ДД)']), 'sign':('owner',['Срок контракта (1–3 сезона)']), 'loan':('owner',['Плата за аренду (0 или больше)','Дата конца аренды (ГГГГ-ММ-ДД)']), 'deleteclub':('admin',[]), 'create':('admin',['Название клуба','Telegram ID владельца','Вместимость стадиона']),
 'register':('owner',['Имя и фамилия','Позиция: ВР / ЗАЩ / ПЗ / НАП','Срок контракта (1–3 сезона)','Фото или «Пропустить»']),
 'renew':('owner',['Новый срок с текущего сезона (1–3 сезона)']), 'contractset':('admin',['Срок контракта (1–3 сезона)']), 'healthset':('admin',['Матчей травмы','Матчей дисквалификации']),
 'coachrating':('admin',['Рейтинг тренера (50–100)']), 'owner':('admin',['Новый Telegram ID']), 'budget':('admin',['Сумма со знаком','Причина']), 'stadium':('owner',['Название стадиона']), 'coach':('owner',['Имя тренера']), 'logo':('owner',['Отправьте логотип или «Пропустить»']), 'edit':('owner',['Новое имя','Позиция: ВР / ЗАЩ / ПЗ / НАП','Номер 1–99']), 'list':('owner',['Цена в евро']), 'offer':('owner',['Сумма предложения в евро']), 'release':('owner',[]), 'adminrelease':('admin',[]), 'broadcast':('admin',['Текст рассылки'])}
import uuid
async def begin(u,kind,target=''):
    uid=u.effective_user.id;role,ps=FLOWS[kind]
    if (role=='admin' and uid not in ADMINS) or (role=='owner' and not club(uid)):raise ValueError('Нет доступа.')
    if kind=='deleteclub':
        r=query('SELECT * FROM clubs WHERE id=?',(int(target),))
        if not r:raise ValueError('Клуб не найден.')
        target=json.dumps([r[0]['id'],r[0]['owner_id'],r[0]['name_key']],ensure_ascii=False)
    s={'v':4,'club_id':club(uid)['id'] if role=='owner' else None,'kind':kind,'target':target,'values':[],'nonce':uuid.uuid4().hex[:12]};flow(uid,s)
    await prompt(u,s)
async def prompt(u,s):
    ps=FLOWS[s['kind']][1];i=len(s['values']);kb=back('cancel')
    if s['kind']=='deleteclub':
        cid,owner,name_key=json.loads(s['target']);r=query('SELECT * FROM clubs WHERE id=? AND owner_id=? AND name_key=?',(cid,owner,name_key))
        if not r:raise ValueError('Клуб не найден.')
        return await show(u,f"Удалить клуб «{r[0]['name']}»?\nБудут безвозвратно удалены его игроки, баланс и незавершённые заявки. Место в лиге освободится.",rows([('Удалить навсегда','ok:'+s['nonce']),('Отмена',f'ac:{cid}')]))
    if s['kind'] in ('release','adminrelease'):
        p=player(u.effective_user.id,s['target'],s['kind']=='adminrelease')
        return await show(u,f"Удалить игрока «{p['name']}» навсегда?\nПрофиль, фотография и текущая статистика будут удалены. Игрок не станет свободным агентом.",rows([('Удалить навсегда','ok:'+s['nonce']),('Отмена','cancel')]))
    if s['kind']=='repaircalendar':
        return await show(u,'Проверить и исправить календарь? Если он некорректен, матчи чемпионата будут пересозданы до начала сезона. Старые заявки на изменённые матчи потребуется подать заново.',rows([('Проверить и исправить','ok:'+s['nonce']),('Отмена','cancel')]))
    if i==len(ps):
        txt='Подтвердите операцию: '+s['kind']+'\n'+'\n'.join(f'{p}: {str(v)[:120] if v is not None else "Без фото"}' for p,v in zip(ps,s['values']))
        return await show(u,txt,rows([('Подтвердить','ok:'+s['nonce']),('Отмена','cancel')]))
    if '1–3 сезона' in ps[i]:kb=rows([('1 сезон','val:1'),('2 сезона','val:2'),('3 сезона','val:3')],[('Отмена','cancel')])
    elif 'Позиция:' in ps[i]:kb=rows([('ВР','val:ВР'),('ЗАЩ','val:ЗАЩ'),('ПЗ','val:ПЗ'),('НАП','val:НАП')],[('Отмена','cancel')])
    elif 'Фото' in ps[i] or 'логотип' in ps[i]:kb=rows([('Пропустить','val:Пропустить'),('Отмена','cancel')])
    await show(u,f'{i+1}/{len(ps)} · {ps[i]}',kb)
async def input_value(u,s,value,photo=None):
    ps=FLOWS[s['kind']][1];i=len(s['values'])
    if i>=len(ps):raise ValueError('Нажмите подтверждение.')
    p=ps[i];v=value.strip() if value else ''
    if 'Фото' in p or 'логотип' in p:
        if not photo and v.casefold()!='пропустить':raise ValueError('Отправьте фото или пропустите.')
        v=photo
    elif not v or len(v)>3000:raise ValueError('Введите корректное значение.')
    elif 'Позиция:' in p:
        v=v.upper()
        if v not in ('ВР','ЗАЩ','ПЗ','НАП'):raise ValueError('Выберите позицию.')
    elif '1–3 сезона' in p:v=core.valid_term(v)
    elif 'ГГГГ' in p:v=core.valid_end(v)
    elif p=='Рейтинг тренера (50–100)':
        v=int(v)
        if not 50<=v<=100:raise ValueError('Рейтинг от 50 до 100.')
    elif p in ('Telegram ID владельца','Новый Telegram ID','Вместимость стадиона','Матчей травмы','Матчей дисквалификации','Номер 1–99','Цена в евро','Сумма предложения в евро','Сумма со знаком'):
        v=int(v);bounds={'Вместимость стадиона':(1,200000),'Матчей травмы':(0,100),'Матчей дисквалификации':(0,100),'Номер 1–99':(1,99),'Сумма со знаком':(-10**12,10**12)};lo,hi=bounds.get(p,(1,2**63-1))
        if not lo<=v<=hi:raise ValueError(f'Допустимо {lo}–{hi}.')
    s['values'].append(v);flow(u.effective_user.id,s);await prompt(u,s)
async def save_photo(ctx,kind,ident,file_id):
    if not file_id:return
    import website
    f=await ctx.bot.get_file(file_id)
    if f.file_size and f.file_size>website.MAX_IMAGE:raise ValueError('Фото до 5 МБ.')
    data=bytes(await f.download_as_bytearray())
    mime=website.image_type(data)
    if len(data)>website.MAX_IMAGE:raise ValueError('Фото до 5 МБ.')
    website.init_media()
    table=website.MEDIA_TABLES[kind][1]
    with core.db() as c:
        c.execute(f'INSERT INTO {table}(id,mime,data) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET mime=excluded.mime,data=excluded.data',(ident,mime,data))
async def execute(u,ctx,s):
    uid=u.effective_user.id;k=s['kind'];a=s['values'];t=s['target'];role,ps=FLOWS[k];cl=club(uid)
    if role=='owner' and (not cl or cl['id']!=s.get('club_id')):raise ValueError('Клуб изменён. Начните операцию заново.')
    if role=='owner' and k in ('renew','edit','list','release'):player(uid,t)
    if len(a)!=len(ps) or (role=='admin' and uid not in ADMINS) or (role=='owner' and not cl):raise ValueError('Нет доступа или форма не завершена.')
    # Claim once before action; a failed action can be retried through a new form.
    with core.db() as c:
        if not c.execute('INSERT OR IGNORE INTO completed_ops VALUES(?)',(s['nonce'],)).rowcount:raise ValueError('Операция уже обработана.')
    flow(uid)
    if k=='deleteclub':
        name=delete_club(uid,t)
        return await show(u,f'✓ Клуб «{name}» удалён.',back('all'))
    if k=='adminrelease':
        name=delete_player(uid,t,True)
        return await show(u,f'✓ Игрок «{name}» удалён.',back('adminplayers'))
    if k=='create':
        cid=core.create_club(uid,*a);out=f'Клуб создан: {a[0]} · #{cid}\nБюджет: {money(core.START_BUDGET)}'
        try:await ctx.bot.send_message(a[1],f'Вы назначены владельцем {a[0]}. /start')
        except Exception:out+='\nВладелец должен сам открыть бота и нажать /start.'
    elif k=='register':
        with core.db() as c:
            if league.capacity(c,cl['id'])>=25:raise ValueError('Лимит состава с учётом возвратов из аренды')
        pid=core.register(uid,*a);out='Игрок зарегистрирован: '+pid
        if a[-1]:
            try:await save_photo(ctx,'player',pid,a[-1])
            except Exception:out+='\nФото не загружено на сайт. Добавьте его через веб-админку.'
    elif k=='renew':
        with core.db() as c:
            if league.active_loan(c,t):raise ValueError('Контракт арендованного игрока нельзя продлить')
        core.renew(uid,t,*a);out='Контракт продлён.'
    elif k in ('repaircalendar','season','sign','loan','playoff','playoff_result','reschedule'):
        with core.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if k=='repaircalendar':out=league.repair_calendar(c);core.audit(c,uid,k,out)
            elif k=='season':league.start(c,a[0]);out='Календарь создан.'
            elif k=='reschedule':league.reschedule(c,int(a[0]),a[1]);out='Дата матча изменена.'
            elif k=='playoff':league.schedule_playoff(c,*a);out='Стыковой матч назначен.'
            elif k=='playoff_result':league.playoff_result(c,*map(int,a),match_sync.next_due());out='Результат сохранён до 16:00 МСК.'
            elif k=='sign':league.sign(c,uid,t,a[0]);out='Свободный агент подписан.'
            else:out='Предложение аренды #'+str(league.offer_loan(c,uid,t,int(a[0]),a[1]))
    elif k=='contractset':core.set_contract(uid,t,*a);out='Срок контракта обновлён.'
    elif k=='healthset':core.set_health(uid,t,*a);out='Доступность обновлена.'
    elif k=='coachrating':
        if not 50<=int(a[0])<=100:raise ValueError('Рейтинг от 50 до 100.')
        with core.db() as c:
            if not c.execute('UPDATE clubs SET coach_rating=? WHERE id=?',(int(a[0]),int(t))).rowcount:raise ValueError('Клуб не найден.')
            core.audit(c,uid,k,f'{t}: {a[0]}')
        out='Рейтинг тренера сохранён.'
    elif k=='owner':core.change_owner(uid,int(t),a[0]);out='Владелец изменён.'
    elif k=='budget':core.adjust(uid,int(t),*a);out='Финансы обновлены.'
    elif k=='list':transfer(uid,t,a[0]);out='Игрок выставлен.'
    elif k=='offer':oid=offer(uid,t,a[0]);out=f'Предложение #{oid} отправлено.'
    elif k=='broadcast':
        ok=0
        for x in core.clubs():
            try:await ctx.bot.send_message(x['owner_id'],a[0]);ok+=1
            except Exception:pass
        out=f'Доставлено: {ok}/{len(core.clubs())}'
    else:
        with core.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if k in ('stadium','coach','logo'):c.execute(f'UPDATE clubs SET {k}=? WHERE id=? AND owner_id=?',(a[0],cl['id'],uid))
            elif k=='edit':
                if c.execute('SELECT 1 FROM players WHERE club_id=? AND number=? AND id<>?',(cl['id'],a[2],t)).fetchone():raise ValueError('Номер занят.')
                if not c.execute('UPDATE players SET name=?,position=?,number=? WHERE id=? AND club_id=? AND EXISTS(SELECT 1 FROM clubs WHERE id=? AND owner_id=?)',(*a,t,cl['id'],cl['id'],uid)).rowcount:raise ValueError('Игрок недоступен.')
            elif k=='release':
                delete_player_in(c,uid,t,False,cl['id'])
            core.audit(c,uid,k,t)
        out='Игрок удалён.' if k=='release' else 'Изменения сохранены.'
        if k=='logo' and a[0]:
            try:await save_photo(ctx,'club',cl['id'],a[0])
            except Exception:out+='\nЛоготип не загружен на сайт. Добавьте его через веб-админку.'
    await show(u,'✓ '+out,back())
async def callback(u,ctx):
    q=u.callback_query;await q.answer()
    if u.effective_chat.type!='private':return
    uid=u.effective_user.id;cl=club(uid);ad=uid in ADMINS;d=q.data
    try:
        if d.startswith('c') and '|' in d:
            scope,d=d.split('|',1)
            if not cl or scope!=f"c{cl['id']}":raise ValueError('Меню другого клуба устарело. Откройте /start.')
        elif cl and len(core.owned_clubs(uid))>1 and d not in ('home','switch','cancel') and not d.startswith('pick:'):
            raise ValueError('Меню устарело. Откройте /start.')
        if d=='switch':return await choose(u,ctx)
        if d.startswith('pick:'):
            core.select_club(uid,int(d[5:]));return await home(u,ctx)
        if not cl and not ad:return await home(u,ctx)
        if d in ('home','cancel'):return await home(u,ctx)
        if d.startswith('val:'):
            s=getflow(uid)
            if s:return await input_value(u,s,d[4:])
            return
        if d.startswith('ok:'):
            s=getflow(uid)
            if not s or s['nonce']!=d[3:]:raise ValueError('Форма устарела.')
            return await execute(u,ctx,s)
        if d.startswith('f:'):
            _,k,*t=d.split(':');return await begin(u,k,t[0] if t else '')
        flow(uid)
        if d=='admin' and ad:
            with core.db() as c:w=window(c)
            return await show(u,f'АДМИНИСТРАЦИЯ\nСезон {core.SEASON_NUMBER}\nКлубы: {len(core.clubs())}/{core.MAX_CLUBS}\nТрансферное окно: '+('открыто' if w else 'закрыто'),rows([('Создать клуб','f:create'),('Все клубы','all')],[('Переключить окно','window'),('Журнал','audit')],[('Назначить старт сезона','f:season'),('Перенести матч','f:reschedule')],[('Календарь лиги','admincalendar'),('Все игроки','adminplayers')],[('Проверить календарь','f:repaircalendar')],[('Рассылка','f:broadcast'),('Резервная копия','backup')],[('‹ Назад','home')]))
        if d=='admincalendar' and ad:
            rr=query('SELECT s.id,s.day,h.name hn,a.name an FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away WHERE s.match_id IS NULL ORDER BY s.day,s.id LIMIT 30');return await show(u,'КАЛЕНДАРЬ ЛИГИ\n'+('\n'.join(f"#{x['id']} {x['day']} · {x['hn']} — {x['an']}" for x in rr) or 'Нет открытых матчей'),back('admin'))
        if d=='window' and ad:
            with core.db() as c:
                c.execute('BEGIN IMMEDIATE');v='closed' if window(c) else 'open';c.execute("INSERT INTO settings VALUES('window',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(v,));core.audit(c,uid,'window',v)
            return await show(u,'Окно: '+v,back('admin'))
        if d=='audit' and ad:return await show(u,'ЖУРНАЛ\n'+'\n'.join(f"{x['created_at']} · {x['actor']} · {x['action']} · {x['detail'][:80]}" for x in query('SELECT * FROM audit ORDER BY id DESC LIMIT 20')),back('admin'))
        if d=='backup' and ad:
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                path=os.path.join(tmp,'tfca_backup.sqlite3')
                with core.db() as src:
                    dst=sqlite3.connect(path)
                    try:src.backup(dst)
                    finally:dst.close()
                with open(path,'rb') as f:await ctx.bot.send_document(uid,f,filename='tfca_backup.sqlite3')
            return
        if d=='all' and ad:return await show(u,'КЛУБЫ',rows(*[[(f"#{x['id']} · {x['name']}",f"ac:{x['id']}")] for x in core.clubs()],[('‹ Назад','admin')]))
        if d.startswith('ac:') and ad:
            cid=int(d[3:]);r=query('SELECT * FROM clubs WHERE id=?',(cid,))
            if not r:raise ValueError('Клуб не найден.')
            x=r[0];return await show(u,f"{x['name']} · ID {cid}\nВладелец: {x['owner_id']}\nБаланс: {money(x['balance'])}\nТренер: {x['coach'] or 'Не назначен'} · {x['coach_rating']}",rows([('Рейтинг тренера',f'f:coachrating:{cid}')],[('Сменить владельца',f'f:owner:{cid}'),('Бюджет',f'f:budget:{cid}')],[('Удалить клуб',f'f:deleteclub:{cid}')],*[[(f"{p['name']} · {core.energy_label(core.energy_at(p))}",f"ap:{p['id']}")] for p in core.roster(cid)],[('‹ Назад','all')]))
        if ad and (d=='adminplayers' or d.startswith('apl:')):
            off=max(0,int(d[4:])) if d.startswith('apl:') else 0
            rr=query('SELECT p.id,p.name,c.name club_name FROM players p LEFT JOIN clubs c ON c.id=p.club_id ORDER BY p.name,p.id LIMIT 16 OFFSET ?',(off,))
            bs=[[(f"{p['name'][:30]} · {(p['club_name'] or 'Без клуба')[:20]}",f"ap:{p['id']}")] for p in rr[:15]]
            if off:bs.append([('‹ Предыдущие',f'apl:{off-15}')])
            if len(rr)>15:bs.append([('Следующие ›',f'apl:{off+15}')])
            return await show(u,'ВСЕ ИГРОКИ',rows(*bs,[('‹ Назад','admin')]))
        if d.startswith('ap:') and ad:
            p=player(uid,d[3:],True);return await show(u,profile(p),rows([('Срок контракта',f"f:contractset:{p['id']}"),('Доступность',f"f:healthset:{p['id']}")],[('Удалить игрока',f"f:adminrelease:{p['id']}")],[('‹ Назад','adminplayers')]))
        if not cl:raise ValueError('Нет клуба.')
        cid=cl['id'];ps=core.roster(cid)
        if d in ('roster','contracts'):
            bs=[]
            for p in ps:bs.append([(f"{p['name'][:35]} · "+(core.contract_label(p) if d=='contracts' else f"{p['position']} · {p['rating']} · {core.energy_label(core.energy_at(p))}"),f"p:{p['id']}")])
            if d=='roster':bs.insert(0,[('＋ Регистрация игрока','f:register')])
            return await show(u,('КОНТРАКТЫ' if d=='contracts' else 'ЗАЯВКА')+f' · {len(ps)}/25',rows(*bs,[('‹ Назад','home')]))
        if d.startswith('p:'):
            p=player(uid,d[2:]);pid=p['id'];return await show(u,profile(p),rows([('Продлить контракт',f'f:renew:{pid}')],[('Редактировать',f'f:edit:{pid}'),('На трансфер',f'f:list:{pid}')],[('Снять с трансфера',f'unlist:{pid}')],[('Удалить игрока',f'f:release:{pid}')],[('‹ Назад','roster')]))
        if d.startswith('unlist:'):
            pid=d[7:];player(uid,pid)
            with core.db() as c:c.execute('DELETE FROM transfer_list WHERE player_id=?',(pid,));c.execute("UPDATE offers SET status='cancelled' WHERE player_id=? AND status='pending'",(pid,))
            return await show(u,'Игрок снят с трансфера.',back('roster'))
        if d=='finance':return await show(u,'ФИНАНСЫ\nБаланс: '+money(cl['balance'])+'\n\n'+'\n'.join(f"{money(x['amount'])} · {x['reason'][:80]}" for x in core.finance(cid)),back())
        if d=='health':return await show(u,'ЛАЗАРЕТ И ДИСКВАЛИФИКАЦИИ\n'+('\n'.join(f"{p['name']}: травма {p['injury']}, дискв. {p['suspension']}" for p in ps if p['injury'] or p['suspension']) or 'Нет недоступных по травме или дисквалификации.'),back())
        if d=='club':return await show(u,f"{cl['name']}\nСтадион: {cl['stadium'] or 'Не задан'}\nВместимость: {cl['capacity']}\nТренер: {cl['coach'] or 'Не назначен'} · {cl['coach_rating']}",rows([('Название стадиона','f:stadium'),('Тренер','f:coach')],[('Логотип','f:logo')],[('‹ Назад','home')]))
        if d=='stats':return await show(u,'СТАТИСТИКА СОСТАВА\n'+'\n'.join(f"{p['name'][:40]}: {p['goals']} гол. · {p['assists']} асс. · {p['saves']} сейв. · {p['tackles']} отб." for p in ps),back())
        if d=='notices':
            rr=query('SELECT body FROM notices WHERE club_id=? ORDER BY id DESC LIMIT 20',(cid,));return await show(u,'УВЕДОМЛЕНИЯ\n'+('\n\n'.join(x['body'] for x in rr) or 'Нет'),back())
        if d=='calendar':
            rr=query('SELECT s.*,h.name hn,a.name an,m.hg,m.ag,m.published FROM schedule s JOIN clubs h ON h.id=s.home JOIN clubs a ON a.id=s.away LEFT JOIN match_queue m ON m.id=s.match_id AND m.published IS NOT NULL WHERE s.home=? OR s.away=? ORDER BY s.day,s.id',(cid,cid))
            return await show(u,'КАЛЕНДАРЬ\n'+('\n'.join(f"{x['day']} · {x['hn']} — {x['an']} · "+(f"{x['hg']}:{x['ag']}" if x['published'] else '16:00 МСК') for x in rr) or 'Сезон ещё не начат.'),back())
        if d=='freeagents' or d.startswith('fa:'):
            off=int(d[3:]) if d.startswith('fa:') else 0;rr=query('SELECT * FROM players WHERE club_id IS NULL ORDER BY name,id LIMIT 16 OFFSET ?',(off,));bs=[[(f"{p['name'][:35]} · {core.energy_label(core.energy_at(p))}",f"f:sign:{p['id']}")] for p in rr[:15]]
            if off:bs.append([('‹',f'fa:{off-15}')])
            if len(rr)>15:bs.append([('›',f'fa:{off+15}')])
            return await show(u,'СВОБОДНЫЕ АГЕНТЫ',rows(*bs,[('‹ Назад','market')]))
        if d=='loanmarket' or d.startswith('lm:'):
            off=int(d[3:]) if d.startswith('lm:') else 0;rr=query('SELECT * FROM players WHERE club_id<>? AND id NOT IN (SELECT player_id FROM loans) ORDER BY name,id LIMIT 16 OFFSET ?',(cid,off));bs=[[(f"{p['name'][:35]} · {core.energy_label(core.energy_at(p))}",f"f:loan:{p['id']}")] for p in rr[:15]]
            if off:bs.append([('‹',f'lm:{off-15}')])
            if len(rr)>15:bs.append([('›',f'lm:{off+15}')])
            return await show(u,'ПРЕДЛОЖИТЬ АРЕНДУ',rows(*bs,[('‹ Назад','market')]))
        if d=='loanoffers':
            rr=query("SELECT o.*,p.name FROM loan_offers o JOIN players p ON p.id=o.player_id WHERE (lender=? OR borrower=?) AND status='pending' LIMIT 25",(cid,cid));bs=[[(f"#{o['id']} {o['name'][:30]}",f"lo:{o['id']}")] for o in rr];return await show(u,'АРЕНДЫ · предложения',rows(*bs,[('‹ Назад','market')]))
        if d.startswith('lo:'):
            rr=query('SELECT * FROM loan_offers WHERE id=? AND (lender=? OR borrower=?)',(int(d[3:]),cid,cid))
            if not rr:raise ValueError('Нет доступа')
            o=rr[0];bs=[[('Принять',f"ly:{o['id']}"),('Отклонить',f"ln:{o['id']}")]] if o['lender']==cid and o['status']=='pending' else []
            return await show(u,f"Аренда #{o['id']} · {money(o['fee'])} до {o['end']} · {o['status']}",rows(*bs,[('‹ Назад','loanoffers')]))
        if d.startswith(('ly:','ln:')):
            with core.db() as c:c.execute('BEGIN IMMEDIATE');league.decide_loan(c,uid,int(d[3:]),d.startswith('ly:'))
            return await show(u,'Предложение обработано.',back('loanoffers'))
        if d=='myloans':
            rr=query('SELECT l.*,p.name FROM loans l JOIN players p ON p.id=l.player_id WHERE lender=? OR borrower=?',(cid,cid));return await show(u,'ТЕКУЩИЕ АРЕНДЫ\n'+('\n'.join(f"{x['name']} · до {x['end']}" for x in rr) or 'Нет'),back('market'))
        if d=='market':
            with core.db() as c:w=window(c)
            return await show(u,'ТРАНСФЕРМАРКЕТ\nОкно '+('открыто' if w else 'закрыто'),rows([('Рынок','listings'),('Предложения','offers')],[('Свободные агенты','freeagents'),('Предложить аренду','loanmarket')],[('Предложения аренды','loanoffers'),('Мои аренды','myloans')],[('История сделок','history')],[('‹ Назад','home')]))
        if d=='listings' or d.startswith('ls:'):
            off=int(d[3:]) if d.startswith('ls:') else 0
            rr=query('SELECT p.*,t.price FROM transfer_list t JOIN players p ON p.id=t.player_id WHERE p.club_id<>? AND p.contract_season>=? ORDER BY p.name LIMIT 16 OFFSET ?',(cid,contract_base(),off));bs=[[(f"{p['name'][:30]} · {money(p['price'])}",f"f:offer:{p['id']}")] for p in rr[:15]]
            nav=[]
            if off:nav.append(('‹',f'ls:{off-15}'))
            if len(rr)>15:nav.append(('›',f'ls:{off+15}'))
            if nav:bs.append(nav)
            return await show(u,'РЫНОК · выберите игрока для предложения',rows(*bs,[('‹ Назад','market')]))
        if d=='offers':
            rr=query("SELECT o.*,p.name FROM offers o JOIN players p ON p.id=o.player_id WHERE (seller=? OR buyer=?) AND status='pending' ORDER BY o.id DESC LIMIT 25",(cid,cid));bs=[[(f"#{o['id']} {o['name'][:25]} · {money(o['amount'])}",f"o:{o['id']}")] for o in rr];return await show(u,'АКТИВНЫЕ ПРЕДЛОЖЕНИЯ',rows(*bs,[('‹ Назад','market')]))
        if d.startswith('o:'):
            rr=query('SELECT o.*,p.name FROM offers o JOIN players p ON p.id=o.player_id WHERE o.id=? AND (seller=? OR buyer=?)',(int(d[2:]),cid,cid))
            if not rr:raise ValueError('Нет доступа.')
            o=rr[0];bs=[]
            if o['seller']==cid and o['status']=='pending':bs.append([('Принять',f"yes:{o['id']}"),('Отклонить',f"no:{o['id']}")])
            return await show(u,f"{o['name']} · {money(o['amount'])}\nСтатус: {o['status']}",rows(*bs,[('‹ Назад','offers')]))
        if d.startswith(('yes:','no:')):
            decide(uid,int(d.split(':')[1]),d.startswith('yes:'));return await show(u,'Предложение обработано.',back('offers'))
        if d=='history':return await show(u,'ИСТОРИЯ СДЕЛОК\n'+'\n'.join(f"#{o['id']} {o['name'][:40]} · {money(o['amount'])} · {o['status']}" for o in query("SELECT o.*,p.name FROM offers o JOIN players p ON p.id=o.player_id WHERE (seller=? OR buyer=?) AND status<>'pending' ORDER BY o.id DESC LIMIT 20",(cid,cid))),back('market'))
        await home(u,ctx)
    except (ValueError,TypeError,sqlite3.IntegrityError) as e:await u.effective_message.reply_text('Ошибка: '+str(e),reply_markup=back())
    except Exception:logging.exception('callback');await u.effective_message.reply_text('Ошибка операции. Проверьте логи.',reply_markup=back())
def profile(p):return f"{p['name']} · {p['position']}\nНомер: {p.get('number') or '—'}\nРейтинг: {p['rating']}\nРыночная стоимость: {money(core.market_value(p))}\nЭнергия: {core.energy_label(core.energy_at(p))}\nКонтракт: {core.contract_label(p)}\nГолы: {p['goals']} · ассисты: {p['assists']}\nСейвы: {p['saves']} · отборы: {p['tackles']}\nМинуты: {p['minutes']}\nТравма: {p['injury']} · дискв.: {p['suspension']}\nID: {p['id']}"
async def message(u,ctx):
    if u.effective_chat.type!='private':return
    uid=u.effective_user.id;s=getflow(uid)
    if not s:return await home(u,ctx)
    role=FLOWS[s['kind']][0]
    if (role=='admin' and uid not in ADMINS) or (role=='owner' and (not club(uid) or club(uid)['id']!=s.get('club_id'))):return await home(u,ctx)
    m=u.effective_message
    try:await input_value(u,s,m.text,m.photo[-1].file_id if m.photo else None)
    except (ValueError,TypeError) as e:await m.reply_text('Ошибка: '+str(e)+'\nПовторите ввод.',reply_markup=back('cancel'))
async def id_cmd(u,ctx):
    if u.effective_chat.type=='private':await u.effective_message.reply_text(str(u.effective_user.id))
async def notify_loop(app):
    while True:
        try:
            for n in query('SELECT n.*,c.owner_id,c.name club_name FROM notices n JOIN clubs c ON c.id=n.club_id WHERE delivered=0 AND next_try<=CURRENT_TIMESTAMP ORDER BY n.id LIMIT 40'):
                try:await app.bot.send_message(n['owner_id'],n['club_name']+'\n'+n['body'])
                except Exception:
                    with core.db() as c:c.execute("UPDATE notices SET attempts=attempts+1,next_try=datetime('now','+1 hour') WHERE id=?",(n['id'],))
                    continue
                with core.db() as c:c.execute('UPDATE notices SET delivered=1 WHERE id=?',(n['id'],))
        except Exception:logging.exception('notifications')
        await asyncio.sleep(30)
async def post_init(app):app.bot_data['notify_task']=asyncio.create_task(notify_loop(app))
async def post_shutdown(app):
    task=app.bot_data.get('notify_task')
    if task:task.cancel()
def main():
    if not TOKEN or not ADMINS:raise SystemExit('Укажите CLUB_BOT_TOKEN и ADMIN_IDS в переменных окружения.')
    logging.getLogger('httpx').setLevel(logging.WARNING);logging.getLogger('httpcore').setLevel(logging.WARNING)
    init();app=Application.builder().token(TOKEN).post_init(post_init).post_shutdown(post_shutdown).build();app.add_handler(CommandHandler('start',home));app.add_handler(CommandHandler('cancel',home));app.add_handler(CommandHandler('id',id_cmd));app.add_handler(CallbackQueryHandler(callback));app.add_handler(MessageHandler((filters.TEXT & ~filters.COMMAND)|filters.PHOTO,message));app.run_polling(allowed_updates=Update.ALL_TYPES)
if __name__=='__main__':logging.basicConfig(level=logging.INFO);main()
