import sync_client
import functools,os,json,sqlite3,secrets,asyncio,logging,random,re
from telegram import ReplyKeyboardMarkup
from telegram.ext import Application,CommandHandler,MessageHandler,filters
from engine import parse,simulate,result_explanation
from analysis_api import evaluate,RULES
ADMINS={int(x.strip()) for x in os.environ['ADMIN_IDS'].split(',') if x.strip()}; TOKEN=os.environ['SIM_BOT_TOKEN']; assert ADMINS
DB=sqlite3.connect(os.environ.get('TFCA_SIM_DB_PATH',os.path.join(os.path.dirname(os.path.abspath(__file__)),'tfca_private.sqlite3'))); DB.row_factory=sqlite3.Row
DB.execute('CREATE TABLE IF NOT EXISTS fixtures(id INTEGER PRIMARY KEY, kickoff TEXT, home TEXT, away TEXT, weather TEXT, coach TEXT, form TEXT, a TEXT, b TEXT, analysis TEXT, report TEXT)');DB.commit()
if 'capacity' not in {r[1] for r in DB.execute('PRAGMA table_info(fixtures)')}:
 DB.execute('ALTER TABLE fixtures ADD COLUMN capacity INTEGER');DB.commit()
if 'sync_payload' not in {r[1] for r in DB.execute('PRAGMA table_info(fixtures)')}:
 DB.execute('ALTER TABLE fixtures ADD COLUMN sync_payload TEXT');DB.commit()
lock=asyncio.Lock()
def save(sql,*args):
 c=DB.execute(sql,args);DB.commit();return c
def get(mid):
 m=DB.execute('SELECT * FROM fixtures WHERE id=?',(mid,)).fetchone()
 if not m:raise ValueError('Матч не найден')
 return m
def private(u):return u.effective_chat.type=='private' and u.effective_user.id in ADMINS
async def send(c,uid,s):
 for i in range(0,len(s),3500):await c.bot.send_message(uid,s[i:i+3500])
async def reply(u,c,s):await send(c,u.effective_user.id,s)
def protected(fn):
 @functools.wraps(fn)
 async def wrapper(u,c):
  if not private(u):return
  try:
   async with lock:await fn(u,c)
  except Exception as e:
   logging.warning('Operation failed: %s',type(e).__name__); await reply(u,c,str(e) if isinstance(e,ValueError) else 'Ошибка операции. Проверьте ввод, настройки API и журнал сервера.')
 return wrapper
MENU=[['Создать матч','Расписание'],['Календарь лиги'],['Загрузить состав и тактику','Проверить тактики'],['Симулировать матч','Отчёт матча'],['Правила','Отмена'],['Сохранить заявку']]
KEYBOARD=ReplyKeyboardMarkup(MENU,resize_keyboard=True)
async def menu(u,c,message='TFCA · Сезон 1 • Закрытый симулятор'):
 await c.bot.send_message(u.effective_user.id,message,reply_markup=KEYBOARD)
def reset(c):
 c.user_data.pop('wizard',None);c.user_data.pop('pending',None);c.user_data.pop('parts',None)
@protected
async def start(u,c):
 reset(c);await menu(u,c)
FIELDS=[('Название клуба хозяев','name'),('Название клуба гостей','name'),('Рейтинг тренера хозяев (50–100)','coach'),('Рейтинг тренера гостей (50–100)','coach'),('Вместимость стадиона (число мест)','capacity')]
WEATHER=['Ясно','Облачно','Небольшой дождь','Сильный дождь','Ветрено','Снег']
def validate(value,kind):
 value=value.strip()
 if kind=='coach':
  try:x=float(value.replace(',','.'))
  except ValueError:raise ValueError('Введите число от 50 до 100')
  if not 50<=x<=100:raise ValueError('Рейтинг от 50 до 100')
  return x
 if kind=='capacity':
  try:x=int(value.replace(' ','').replace('\u00a0',''))
  except ValueError:raise ValueError('Введите целое число мест')
  if not 1<=x<=1000000:raise ValueError('Вместимость от 1 до 1 000 000')
  return x
 if not value or len(value)>120:raise ValueError('Введите от 1 до 120 символов')
 return value
def create_fixture(values):
 h,a,ch,ca,capacity=values
 if h.casefold()==a.casefold():raise ValueError('Клубы должны быть разными')
 w=random.SystemRandom().choices(WEATHER,weights=[35,30,17,7,9,2])[0]
 return save('INSERT INTO fixtures(kickoff,home,away,weather,coach,form,capacity) VALUES(?,?,?,?,?,?,?)','',h,a,w,json.dumps([ch,ca]),json.dumps([50,50]),capacity).lastrowid
async def begin_match(u,c):
 reset(c);c.user_data['wizard']={'type':'match','values':[]};await reply(u,c,'1/5 • '+FIELDS[0][0])
@protected
async def match(u,c):
 if not c.args:await begin_match(u,c);return
 parts=' '.join(c.args).split('|')
 if len(parts)!=5:raise ValueError('Используйте /match для пошагового ввода.')
 mid=create_fixture([validate(v,k) for v,(_,k) in zip(parts,FIELDS)]);await menu(u,c,f'Матч #{mid} добавлен. Погода: {get(mid)["weather"]}')
@protected
async def calendar(u,c):
 data=await asyncio.to_thread(sync_client.call,'calendar',{})
 await reply(u,c,'КАЛЕНДАРЬ ЛИГИ\n'+('\n'.join(f"#{x['id']} · {x['day']} · {x['home']} — {x['away']}" for x in data['fixtures'][:30]) or 'Нет открытых матчей')+'\nСоздать матч из календаря: /fixture ID рейтинг_хозяев рейтинг_гостей')
@protected
async def fixture(u,c):
 if len(c.args)!=3:raise ValueError('Используйте /fixture ID 60 60')
 data=await asyncio.to_thread(sync_client.call,'calendar',{});f=next((x for x in data['fixtures'] if x['id']==int(c.args[0])),None)
 if not f:raise ValueError('Матч календаря не найден или уже отправлен')
 if DB.execute('SELECT 1 FROM fixtures WHERE home=? AND away=? AND report IS NULL',(f['home'],f['away'])).fetchone():raise ValueError('В симуляторе уже есть незавершённый матч этой пары')
 mid=create_fixture([f['home'],f['away'],validate(c.args[1],'coach'),validate(c.args[2],'coach'),f['capacity']]);await menu(u,c,f'Матч #{mid} добавлен из календаря. Погода: {get(mid)["weather"]}')
@protected
async def matches(u,c):await reply(u,c,'\n'.join(f'#{m["id"]} | {m["home"]} — {m["away"]} | '+('завершён' if m['report'] else 'готов' if m['analysis'] else f'заявки {int(bool(m["a"]))+int(bool(m["b"]))}/2') for m in DB.execute('SELECT * FROM fixtures ORDER BY id')) or 'Нет матчей')
@protected
async def submit(u,c):
 if len(c.args)!=2:raise ValueError('Используйте /submit ID home или away либо кнопку меню')
 mid=int(c.args[0]);side={'home':'a','away':'b'}.get(c.args[1]);m=get(mid)
 if not side or m['report']:raise ValueError('Матч закрыт или неверная сторона')
 c.user_data['pending']=(mid,side);c.user_data['parts']=[];await reply(u,c,'Отправьте состав отдельным сообщением, затем до 3 сообщений тактики (с заголовком Тактика: в первой части). Можно также отправить состав вместе с первой частью тактики или один TXT. После последней части напишите /done.\nСостав:\nИмя | ВР\n... (11 игроков)\nЗапасные:\nИмя | ПЗ\nТактика:\nСвободный текст')
@protected
async def receive(u,c):
 text=(u.message.text or '').strip()
 if text=='Сохранить заявку':await done.__wrapped__(u,c);return
 if text=='Отмена':reset(c);await menu(u,c,'Ввод отменён');return
 if text=='Создать матч':await begin_match(u,c);return
 if text=='Календарь лиги':
  reset(c);await calendar.__wrapped__(u,c);return
 if text in ('Расписание','Правила'):
  reset(c);await (matches if text=='Расписание' else rules).__wrapped__(u,c);return
 actions={'Загрузить состав и тактику':'submit','Проверить тактики':'check','Симулировать матч':'sim','Отчёт матча':'report'}
 if text in actions:
  reset(c);c.user_data['wizard']={'type':actions[text]};await matches.__wrapped__(u,c);await reply(u,c,'Введите номер матча (например 1).');return
 wizard=c.user_data.get('wizard')
 if wizard:
  if not text:raise ValueError('Введите ответ текстом')
  kind=wizard['type']
  if kind=='match':
   vals=wizard['values'];i=len(vals)
   if i==len(FIELDS):
    if text.casefold()!='да':raise ValueError('Напишите Да для сохранения или нажмите Отмена')
    mid=create_fixture(vals);reset(c);await menu(u,c,f'Матч #{mid} добавлен. Погода: {get(mid)["weather"]}');return
   v=validate(text,FIELDS[i][1])
   if i==1 and v.casefold()==vals[0].casefold():raise ValueError('Клубы должны быть разными')
   vals.append(v)
   if len(vals)<len(FIELDS):await reply(u,c,f'{len(vals)+1}/5 • '+FIELDS[len(vals)][0])
   else:await reply(u,c,f'{vals[0]} — {vals[1]}\nТренеры: {vals[2]} / {vals[3]}\nМест: {vals[4]}\nПогода автоматически. Напишите Да для сохранения или Отмена.')
   return
  if kind=='confirm_sim':
   if text.casefold()!='да':raise ValueError('Напишите Да или нажмите Отмена')
   c.args=[str(wizard['id'])];await sim.__wrapped__(u,c);reset(c);return
  if kind=='side':
   m=get(wizard['id']);v=text.casefold();side={'хозяева':'home','гости':'away','home':'home','away':'away'}.get(v)
   if not side:raise ValueError('Введите Хозяева или Гости')
   c.args=[str(m['id']),side];await submit.__wrapped__(u,c);c.user_data.pop('wizard',None);return
  try:mid=int(text.lstrip('#'))
  except ValueError:raise ValueError('Введите номер матча')
  m=get(mid)
  if kind=='submit':
   wizard.update(type='side',id=mid);await reply(u,c,f'Хозяева: {m["home"]}; гости: {m["away"]}. Введите Хозяева или Гости.');return
  if kind=='sim':
   wizard.update(type='confirm_sim',id=mid);await reply(u,c,'Для проведения матча напишите Да. Повторная симуляция невозможна.');return
  c.args=[str(mid)];await globals()[kind].__wrapped__(u,c);reset(c);return
 if 'pending' not in c.user_data:return
 mid,side=c.user_data['pending'];m=get(mid)
 if m['report']:raise ValueError('Матч закрыт')
 raw=u.message.text
 parts=c.user_data.setdefault('parts',[])
 if u.message.document:
  if parts:raise ValueError('TXT отправляется отдельно. Нажмите Отмена и начните заново.')
  doc=u.message.document
  if not (doc.file_name or '').lower().endswith('.txt') or doc.file_size>60000:raise ValueError('TXT до 60 КБ')
  raw=(await (await doc.get_file()).download_as_bytearray()).decode('utf-8-sig')
  if len(re.split(r'^\s*тактика\s*:\s*$',raw,maxsplit=1,flags=re.I|re.M)[-1].encode('utf-16-le'))//2>12288:raise ValueError('TXT не должен превышать объём трёх сообщений Telegram (12 288 символов UTF-16)')
  data=parse(raw);await store_submission(u,c,mid,side,data);return
 if not raw:raise ValueError('Отправьте текст')
 header=lambda x: bool(re.search(r'^\s*тактика\s*:\s*$',x,re.I|re.M))
 roster_only=bool(parts and not header(parts[0]) and re.match(r'^\s*(состав|основа|старт)\s*:',parts[0],re.I))
 limit=4 if roster_only else 3
 if len(parts)>=limit:raise ValueError('Лимит 3 сообщения тактики. /done для сохранения или Отмена для повторного ввода.')
 parts.append(raw)
 roster_only=not header(parts[0]) and bool(re.match(r'^\s*(состав|основа|старт)\s*:',parts[0],re.I))
 count=len(parts)-int(roster_only)
 await reply(u,c,f'Получено сообщений тактики: {count}/3. Когда закончите, нажмите «Сохранить заявку» или отправьте /done.')
async def store_submission(u,c,mid,side,data):
 if get(mid)['report']:raise ValueError('Матч закрыт')
 save(f'UPDATE fixtures SET {side}=?,analysis=NULL WHERE id=?',json.dumps(data,ensure_ascii=False),mid);reset(c);await reply(u,c,'Заявка сохранена. После двух заявок: /check '+str(mid))
@protected
async def done(u,c):
 if not c.user_data.get('pending') or not c.user_data.get('parts'):raise ValueError('Нет полученных частей заявки')
 mid,side=c.user_data['pending'];data=parse('\n'.join(c.user_data['parts']));await store_submission(u,c,mid,side,data)
def attendance(teams,capacity,seed):
 avg=sum(p.get('energy',100) for t in teams for p in t['start'])/22
 fill=max(.15,min(1,.40+random.Random(seed ^ 0xA77E).uniform(-.05,.05)))
 count=min(capacity,round(capacity*fill));return avg,count,count*10
@protected
async def check(u,c):
 mid=int(c.args[0]);m=get(mid)
 if m['report'] or not m['a'] or not m['b']:raise ValueError('Нужны две заявки незавершённого матча')
 teams=[json.loads(m[k]) for k in ('a','b')]; payload=[{'lineup':[{'name':p['name'],'pos':p['pos']} for p in t['start']+t['bench']],'tactic':t['tactic']} for t in teams]
 ev=await asyncio.to_thread(evaluate,*payload,m['weather']);out=[]
 for k in ('a','b'):
  e=ev[k];e['score']=max(0,min(100,float(e['score'])));e['weather']=max(0,min(100,float(e['weather'])));out.append(f'{m["home" if k=="a" else "away"]}\nТактика: {e["score"]}/100; погода: {e["weather"]}/100\n{e["reason"]}\nУдалено: '+('; '.join(e['removed']) or 'нет')+'\nОчищено: '+e['clean'])
 save('UPDATE fixtures SET analysis=? WHERE id=?',json.dumps(ev,ensure_ascii=False),mid);await reply(u,c,'Проверьте анализ, при необходимости повторно загрузите исправленный текст. /sim '+str(mid)+' для подтверждения.\n\n'+'\n\n'.join(out))
@protected
async def sim(u,c):
 mid=int(c.args[0]);m=get(mid)
 if m['report'] or not m['analysis']:raise ValueError('Матч завершён или не проверен: /check ID')
 teams=[json.loads(m[k]) for k in ('a','b')];resolved=await asyncio.to_thread(sync_client.call,'resolve',{'clubs':[m['home'],m['away']],'teams':teams});
 for i,t in enumerate(teams):
  for group in ('start','bench'):t[group]=resolved['teams'][i][group]
 ev=json.loads(m['analysis']);seed=secrets.randbits(64);r=simulate(teams,[ev['a'],ev['b']],json.loads(m['coach']),json.loads(m['form']),seed,knockout=resolved.get("phase","").startswith("cup"),neutral=resolved.get("phase")=="cup_final");names=[m['home'],m['away']];g=r['goals'];lines=[f'TFCA • #{mid}',f'{names[0]} {g[0]}:{g[1]} {names[1]}',f'Погода: {m["weather"]}']
 if r.get('penalties'):lines.append('Пенальти: '+':'.join(map(str,r['penalties'])))
 capacity=resolved['capacity'];avg,crowd,revenue=attendance(teams,capacity,seed);lines.extend([f'Средняя энергия составов: {avg:.1f}%',f'Посещаемость: {crowd:,} / {capacity:,} ({100*crowd/capacity:.1f}%)',f'Билет: €10 | Доход хозяев: €{revenue:,}'])
 if r['abandoned'] is not None:lines.append('Матч остановлен: менее 7 игроков. Решение о результате принимает администрация.')
 lines += [f'{minute}′ {names[i]}: {s}' for minute,i,s in r['events']]; lines += ['',result_explanation(r,names)]; best=[]
 for i in range(2):
  t=r['totals'][i]; lines += [f'\n{names[i]} | удары {t["shots"]}, в створ {t["target"]}, замены {r["changes"][i]}']
  for pid,s in r['stats'][i].items():
   n=s['name']
   lines.append(f'{n}: {s["minutes"]} мин | Г {s["goals"]} А {s["assists"]} С {s["saves"]} О {s["tackles"]} ЖК {s["yellow"]} КК {s["red"]}'+(f' | травма: {s["injury"]}' if s['injury'] else ''))
   if s['match_rating'] is not None:
    lines[-1]+=f' | Энергия {s["energy_start"]:.1f}% → {s["energy_end"]:.1f}% | Оценка {s["match_rating"]:.1f}'
    best.append((s['match_rating'],s['minutes'],n,names[i]))
   else:lines[-1]+=' | Без оценки' 
 if best:
  score,_,n,cl=max(best);lines.append(f'Игрок матча: {n} ({cl}) — {score:.1f}')
 lines.extend([f'\nЗакрытый аудит. Seed: {seed}',f'Тактики: {ev["a"]["score"]} / {ev["b"]["score"]}',f'Погода: {ev["a"]["weather"]} / {ev["b"]["weather"]}',f'Тренеры: {m["coach"]}; '+('нейтральное поле, без бонуса' if resolved.get('phase')=='cup_final' else 'домашнее преимущество: вес 3%'), 'Удалено: '+json.dumps([ev[k]['removed'] for k in ('a','b')],ensure_ascii=False)])
 report='\n'.join(lines);payload=sync_client.payload(resolved['ids'],teams,r,crowd) if r['abandoned'] is None else None
 if payload:payload.update(fixture_id=resolved.get('fixture_id'),penalties=r.get('penalties'),tactical_review=ev,events=r['events'],result_explanation=result_explanation(r,names))
 save('UPDATE fixtures SET report=?,sync_payload=? WHERE id=?',report,json.dumps(payload,ensure_ascii=False) if payload else None,mid)
 if payload:
  try:
   answer=await asyncio.to_thread(sync_client.call,'result',payload);await reply(u,c,'Результат сохранён. Публикация: '+answer['due'])
  except Exception as exc:await reply(u,c,'Матч сохранён, но не отправлен на сайт. /publish '+str(mid)+' — '+str(exc))
 else:await reply(u,c,'Прерванный матч не отправлен. Требуется решение администрации.')
 failed=[]
 for uid in ADMINS:
  try:await send(c,uid,report)
  except Exception:failed.append(uid)
 if failed:await reply(u,c,'Не всем администраторам доставлен отчёт. Они могут открыть /report '+str(mid)+' после запуска бота.')
@protected
async def publish(u,c):
 if len(c.args)!=1:raise ValueError('Используйте /publish ID')
 m=get(int(c.args[0]))
 if not m['sync_payload']:raise ValueError('Нет сохранённого результата для отправки')
 answer=await asyncio.to_thread(sync_client.call,'result',json.loads(m['sync_payload']));await reply(u,c,'Уже опубликован' if answer['published'] else 'Публикация: '+answer['due'])
@protected
async def report(u,c):await reply(u,c,get(int(c.args[0]))['report'] or 'Матч ещё не проведён')
@protected
async def rules(u,c):await reply(u,c,RULES)
@protected
async def cancel(u,c):reset(c);await menu(u,c,'Ввод отменён')
async def auto_start(app):
 if os.getenv('TFCA_AUTO','1')=='1':
  import auto_worker
  app.bot_data['auto_task']=asyncio.create_task(auto_worker.worker(app,ADMINS))
async def auto_stop(app):
 task=app.bot_data.get('auto_task')
 if task:
  task.cancel()
  await asyncio.gather(task,return_exceptions=True)
if __name__=='__main__':
 logging.getLogger('httpx').setLevel(logging.WARNING);logging.getLogger('httpcore').setLevel(logging.WARNING)
 app=Application.builder().token(TOKEN).post_init(auto_start).post_stop(auto_stop).build()
 for n in ('start','match','matches','submit','check','sim','report','rules','cancel','done','publish','calendar','fixture'):app.add_handler(CommandHandler(n,globals()[n],filters=filters.ChatType.PRIVATE))
 app.add_handler(MessageHandler((filters.TEXT|filters.Document.FileExtension('txt')) & ~filters.COMMAND & filters.ChatType.PRIVATE,receive));app.run_polling()
