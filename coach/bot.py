import os, asyncio, logging, re, secrets
from engine import simulate, result_explanation
from analysis_api import evaluate
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
import sync_client
async def api(route,u,**kw):return await asyncio.to_thread(sync_client.call,route,dict(uid=u.effective_user.id,**kw))
def menu(rows):return K([[B(t,callback_data=d)] for t,d in rows])
def short_day(day):return '.'.join(day.split('-')[1:][::-1])
def stage(r):return {'cup_pre':'Предварительный раунд кубка','cup_r16':'1/8 финала кубка','cup_qf':'1/4 финала кубка','cup_sf':'1/2 финала кубка','cup_final':'Финал кубка'}.get(r['phase'],f"Тур {r['round']}")
async def start(u,c):
 c.user_data.clear();r=await api('coach_list',u);rows=[]
 for f in r['fixtures']:
  rows.append((f"{f['home']} — {f['away']}",f"f:{f['id']}:{f['club_id']}"))
 if r['clubs']:rows.append(('Энергия состава','energy'))
 if r.get('test_admin'):
  rows.append(('Клубы и ID','adminclubs'))
  rows.append(('Тестовый матч','test'))
 if any(x['owner'] for x in r['clubs']) and not r.get('test_admin'):rows.append(('Управление тренерами','manage'))
 text=('Ближайшие матчи' if r['fixtures'] else 'Нет ближайших матчей.' if r['clubs'] else 'Вы пока не назначены тренером.')
 # Keep the coach menu minimal.
 if u.callback_query:await u.callback_query.edit_message_text(text,reply_markup=menu(rows))
 else:await u.message.reply_text(text,reply_markup=menu(rows))
async def assign(u,c):
 if len(c.args)!=2:raise ValueError('Формат: /coach ID_клуба Telegram_ID (0 — снять тренера)')
 await api('coach_assign',u,club_id=int(c.args[0]),coach=int(c.args[1]));c.user_data.clear();await u.message.reply_text('Назначение сохранено.',reply_markup=menu([('В меню','menu')]))
async def manageable(u):
 r=await api('coach_list',u)
 return [x for x in r['clubs'] if x['owner'] or r.get('test_admin')]

async def admin_clubs(u,c):
 clubs=sorted(await manageable(u),key=lambda x:x['id'])
 if not clubs:raise ValueError('У вас нет клубов для управления.')
 c.user_data.clear()
 markup=menu([(f"#{x['id']} · {x['name']}",f"ac:{x['id']}") for x in clubs]+[('Назад','menu')])
 text='УПРАВЛЕНИЕ ТРЕНЕРАМИ\n\nВыберите клуб.'
 if u.callback_query:return await u.callback_query.edit_message_text(text,reply_markup=markup)
 await u.message.reply_text(text,reply_markup=markup)

async def admin_pick(u,c,d):
 cid=int(d.split(':')[1])
 selected=next((x for x in await manageable(u) if x['id']==cid),None)
 if not selected:raise ValueError('Нет доступа к клубу.')
 c.user_data.clear();c.user_data['assign_club']=selected
 await u.callback_query.edit_message_text(f"{selected['name']} · ID {cid}\n\nОтправьте Telegram ID тренера.\n0 — снять тренера.",reply_markup=menu([('Назад','adminclubs')]))

async def admin_assign_text(u,c):
 selected=c.user_data['assign_club'];raw=u.message.text.strip()
 if not re.fullmatch(r'\d{1,19}',raw) or int(raw)>2**63-1:raise ValueError('Введите числовой Telegram ID или 0.')
 coach=int(raw)
 if selected not in await manageable(u):raise ValueError('Доступ к клубу изменился. Откройте /clubs.')
 await api('coach_assign',u,club_id=selected['id'],coach=coach)
 c.user_data.clear()
 await u.message.reply_text(f"{selected['name']} · ID {selected['id']}\n"+('Тренер снят.' if coach==0 else f'Тренер назначен: {coach}'),reply_markup=menu([('Управление тренерами','adminclubs'),('В меню','menu')]))
async def click(u,c):
 q=u.callback_query;await q.answer();d=q.data
 if d=='menu':return await start(u,c)
 if d=='adminclubs':return await admin_clubs(u,c)
 if d.startswith('ac:'):return await admin_pick(u,c,d)
 if d=='redo_lineup':
  c.user_data.update(step='lineup',parts=[],body=None,tactics_token=None)
  r=c.user_data.get('test_roster') if c.user_data.get('test') else c.user_data.get('fixture')
  if not r:raise ValueError('Откройте матч заново.')
  await q.edit_message_text('Отправьте исправленный состав.',reply_markup=menu([('Отмена','menu')]))
  return await q.message.reply_text(template(r.get('club_name',r.get('name')), 'Тест' if c.user_data.get('test') else stage(r)))
 if d=='redo_tactics':
  if c.user_data.get('step')!='tactics':raise ValueError('Сначала отправьте состав.')
  c.user_data.update(parts=[],tactics_token=None)
  return await q.edit_message_text('Отправьте тактику заново (1–3 сообщения).',reply_markup=menu([('Изменить состав','redo_lineup'),('Отмена','menu')]))
 if d=='test' or d.startswith('tc:') or d.startswith('tsave:'):return await test_click(u,c,d)
 if d=='energy':
  r=await api('coach_list',u)
  return await q.edit_message_text('Выберите клуб',reply_markup=menu([(x['name'],f"energy:{x['id']}") for x in r['clubs']]+[('Назад','menu')]))
 if d.startswith('energy:'):
  r=await api('coach_energy',u,club_id=int(d.split(':')[1]))
  lines=[f"{p['name']} · {p['pos']} · рейтинг {p['rating']} · {p['energy']:.1f}%"+(' · сильная усталость' if p['energy']<60 else '')+(' · травма' if p['injury'] else '')+(' · дискв.' if p['suspension'] else '') for p in r['players']]
  return await q.edit_message_text(r['name']+' · Энергия\n\n'+('\n'.join(lines) or 'Нет игроков'),reply_markup=menu([('Назад','energy')]))
 if d=='manage':return await admin_clubs(u,c)
 if d.startswith('f:'):
  _,fid,cid=d.split(':');r=await api('coach_roster',u,fixture_id=int(fid),club_id=int(cid));c.user_data.clear();c.user_data['fixture']=r
  status='Принята' if r['submitted'] else 'Не отправлена'
  window={'early':f"Приём с {short_day(r['opens'][:10])}, 18:00 МСК",'closed':'Приём закрыт','open':'Приём до 11:00 МСК'}[r['window']]
  text=f"{r['home']} — {r['away']}\n{stage(r)} · {short_day(r['day'])}\n\nЗаявка: {status}\n{window}"
  await q.edit_message_text(text,reply_markup=menu(([('Изменить заявку' if r['submitted'] else 'Подать заявку','begin')] if not r['closed'] else [])+[('Назад','menu')]))
 elif d=='begin':
  r=c.user_data.get('fixture');
  if not r:raise ValueError('Откройте матч заново: /start')
  r=await api('coach_roster',u,fixture_id=r['id'],club_id=r['club_id']);c.user_data['fixture']=r
  if r['closed']:raise ValueError('Приём с 18:00 предыдущего дня до 11:00 МСК')
  clubs=await api('coach_list',u)
  r['club_name']=next(x['name'] for x in clubs['clubs'] if x['id']==r['club_id'])
  c.user_data.update(step='lineup',parts=[],body=None)
  await q.edit_message_text('Шаг 1/2 · Отправьте состав одним сообщением. Тактика — следующим шагом.',reply_markup=menu([('Отмена','menu')]))
  await q.message.reply_text(template(r['club_name'],stage(r)))
  await q.message.reply_text(CONDITIONS+'\nТренер: '+str(r.get('coach_name') or 'не задан')+' · '+str(r.get('coach_rating',60)))
 elif d.startswith('save:'):
  r=c.user_data.get('fixture');body=c.user_data.get('body');parts=c.user_data.get('parts',[])
  if c.user_data.get('step')!='tactics' or d.split(':',1)[1]!=c.user_data.get('tactics_token'):raise ValueError('Кнопка устарела. Используйте последнюю.')
  if not r or not body or not parts:raise ValueError('Сначала отправьте состав и тактику')
  await api('coach_submit',u,fixture_id=r['id'],club_id=r['club_id'],fingerprint=r['fingerprint'],body=dict(body,parts=parts));c.user_data.clear();await q.edit_message_text('Заявка принята.\nИзменения до 11:00 МСК.',reply_markup=menu([('В меню','menu')]))
CONDITIONS = ('1. Пишите ИФ точно как в заявке на сезон.\n'
 '2. Только зарегистрированные и доступные игроки вашего клуба.\n'
 '3. Не указывайте рейтинги и усталость: данные загружаются с сайта.\n'
 '4. Сохраняйте язык написания ИФ.\n'
 '5. 11 основных, до 9 запасных. Запасных пишите по одному на строку или через запятую.\n'
 '6. Замены: «60 — Игрок основы → Запасной» (по одной на строку). Если нет — «Нет».\n'
 '7. Схему и позиции можно изменить. Поддерживаются ЛЦП, ПЦП, ЦФ, ЛЦЗ, ПЦЗ, ЦАП, ЦОП и другие. Можно писать LCM, RCM, CF, ST.\n'
 '8. Состав — одним сообщением, затем тактика — от 1 до 3 сообщений.\n'
 '9. Тренер и его рейтинг берутся из базы. Стандарты можно оставить пустыми.')
def template(club,tour):
 tour=tour.removeprefix('Тур ')
 return f"Клуб: {club}\n\nТур: {tour}\n\nСхема: 4-3-3\n\nСтартовый состав:\n\nВР —\nПЗ —\nЦЗ —\nЦЗ —\nЛЗ —\nЦОП —\nЦП —\nЦАП —\nПВ —\nНАП —\nЛВ —\n\nЗапасные:\n\nКапитан:\n\nПенальтист:\n\nБлижний штрафной:\n\nДальний штрафной:\n\nПравый угловой:\n\nЛевый угловой:\n\nЗамены:"

# Position labels are tactical roles. The site stores broad player positions.
POSITION_CODES = (
 'ВР','ВРТ','ГК','ЛВР','GK',
 'ПЗ','ЛЗ','ЦЗ','ЛЦЗ','ПЦЗ','ЗАЩ','ЛЗЩ','ПЗЩ','ЛФЗ','ПФЗ','ЛАТ','ПАТ','RB','LB','CB','RWB','LWB','SW','СВ',
 'ЦОП','ЛЦОП','ПЦОП','ПОП','ЛОП','ОП','ЦП','ЛЦП','ПЦП','ЦАП','ЛЦАП','ПЦАП','АП','ПП','ЛП','ПФА','ЛФА','ПЗЩП','ЛЗЩП','ПФ','ЛФ',
 'CDM','DM','LDM','RDM','CM','LCM','RCM','CAM','AM','LAM','RAM','LM','RM','MF',
 'ПВ','ЛВ','НАП','ЦФ','ЦФД','ЛФД','ПФД','ЦН','ФРВ','НП','ОФ','ВН','LW','RW','ST','CF','SS','LF','RF','FW','FWD','LS','RS'
)
def parse_template(text,players,club,tour):
 fields={}; section=None
 required={'клуб','тур','схема','стартовый состав','запасные','капитан','пенальтист','замены'}
 standards={'ближний штрафной':'free_kick_near','дальний штрафной':'free_kick_far','правый угловой':'corner_right','левый угловой':'corner_left'}
 headers=required|set(standards)|{'тренер','тактика'}
 for raw in text.splitlines():
  line=raw.strip().removeprefix('>').strip().replace('**','')
  if not line:continue
  h,sep,value=line.partition(':'); key=h.strip().casefold()
  if sep and key in headers:
   if key in fields:raise ValueError('Повтор раздела: '+h)
   section=key;fields[key]=[value.strip()] if value.strip() else []
  elif section:fields[section].append(line)
  else:raise ValueError('Начните с поля «Клуб».')
 missing=required-fields.keys()
 if missing:raise ValueError('Нет разделов: '+', '.join(sorted(missing)))
 def single(key):
  if len(fields[key])!=1:raise ValueError('Заполните поле «'+key+'».')
  return fields[key][0]
 if single('клуб')!=club:raise ValueError('Клуб должен совпадать с выбранным: '+club)
 accepted={tour}
 if tour.startswith('Тур '):accepted.add(tour[4:])
 if single('тур') not in accepted:raise ValueError('Укажите актуальный тур: '+tour)
 scheme=single('схема').replace('–','-').replace('—','-')
 m=re.fullmatch(r'([1-5](?:\s*-\s*[1-5]){1,4})(?:\s+(атака|защита|оборона|баланс|атакующая|защитная))?',scheme,re.I)
 if not m or sum(map(int,m[1].replace(' ','').split('-')))!=10:raise ValueError('Схема должна содержать 10 полевых игроков, например 4-3-3.')
 def find(name):
  matches=[p for p in players if p['name']==name.strip()]
  if len(matches)!=1:raise ValueError('Игрок не найден или недоступен: '+name+'. Укажите точное ИФ без рейтинга и энергии.')
  return matches[0]
 starters=[]; positions=[]
 for line in fields['стартовый состав']:
  m=re.fullmatch(r'('+'|'.join(POSITION_CODES)+r')\s*[-—–:]\s*(.+)',line,re.I)
  if not m:raise ValueError('Укажите позицию и ИФ: '+line)
  pos=m[1].upper(); player=find(m[2]); positions.append(pos);starters.append(player)
  if (pos in ('ВР','ВРТ','ГК','ЛВР','GK')) != (player['pos']=='GK'):raise ValueError('Позиция вратаря не совпадает: '+player['name'])
 if not fields['запасные']:raise ValueError('Укажите запасных или напишите «Нет».')
 bench=[]
 for line in fields['запасные']:
  if line.casefold() in ('нет','—','-'):continue
  for name in line.split(','):
   name=name.strip()
   if name:bench.append(find(name))
 if len(starters)!=11 or len(bench)>9 or len({p['id'] for p in starters+bench})!=len(starters+bench):raise ValueError('Нужно 11 основных, до 9 запасных, без повторов.')
 if sum(p['pos']=='GK' for p in starters)!=1:raise ValueError('В основе ровно один вратарь.')
 captain=find(single('капитан'));penalty=find(single('пенальтист'))
 if any(p['id'] not in {x['id'] for x in starters} for p in (captain,penalty)):raise ValueError('Капитан и пенальтист должны быть в стартовом составе.')
 if fields.get('тактика'):raise ValueError('Тактику нужно отправить отдельно после состава.')
 roles={}
 for label,key in standards.items():
  values=fields.get(label,[])
  if not values or values==['—'] or values==['-'] or values[0].casefold()=='нет':continue
  p=find(single(label))
  if p['id'] not in {x['id'] for x in starters+bench}:raise ValueError('Исполнитель стандарта должен быть в заявке: '+p['name'])
  roles[key]=p['id']
 subs='\n'.join(fields['замены']).strip()
 if not subs:subs='Нет'
 planned=[]
 if subs.casefold() not in ('нет','—','-'):
  for line in subs.splitlines():
   m=re.fullmatch(r'(\d{1,3})\s*[′]?\s*[-—–:]\s*(.+?)\s*(?:→|->)\s*(.+)',line)
   if not m:raise ValueError('Формат замены: 60 — Игрок основы → Запасной')
   old,new=find(m[2]),find(m[3]);minute=int(m[1])
   if not 1<=minute<=120 or old not in starters or new not in bench or (old['pos']=='GK')!=(new['pos']=='GK'):raise ValueError('Проверьте минуту и игроков замены.')
   planned.append(dict(minute=minute,out=old['id'],incoming=new['id']))
  if len(planned)>5 or len({x['out'] for x in planned})!=len(planned) or len({x['incoming'] for x in planned})!=len(planned):raise ValueError('До пяти замен, без повторов.')
 return dict(planned=planned,start=[p['id'] for p in starters],bench=[p['id'] for p in bench],scheme=scheme,positions=positions,captain=captain['id'],penalty_taker=penalty['id'],set_pieces=roles,substitutions=subs)

async def collect(u,c,players,club_name,tour):
 step=c.user_data.get('step')
 if step=='lineup':
  body=parse_template(u.message.text,players,club_name,tour)
  c.user_data.update(body=body,parts=[],step='tactics',tactics_token=None)
  return await u.message.reply_text('Шаг 2/2 · Состав принят. Отправьте тактику (от 1 до 3 сообщений).',reply_markup=menu([('Изменить состав','redo_lineup'),('Отмена','menu')]))
 if step!='tactics':raise ValueError('Сначала выберите матч.')
 parts=c.user_data['parts']
 if len(parts)>=3:raise ValueError('Лимит: 3 сообщения. Сохраните заявку или нажмите «Переписать тактику».')
 part=u.message.text.strip()
 if not part or len(part.encode('utf-16-le'))//2>4096:raise ValueError('Сообщение должно содержать от 1 до 4096 символов Telegram.')
 parts.append(part)
 token=secrets.token_hex(5);c.user_data['tactics_token']=token
 action='tsave' if c.user_data.get('test') else 'save'
 await u.message.reply_text(f'Тактика: {len(parts)}/3. '+('Лимит достигнут. Подтвердите заявку.' if len(parts)==3 else 'Можете отправить ещё или подтвердить.'),reply_markup=menu([('Сохранить заявку',action+':'+token),('Переписать тактику','redo_tactics'),('Изменить состав','redo_lineup'),('Отмена','menu')]))
async def message(u,c):
 if c.user_data.get('assign_club'):return await admin_assign_text(u,c)
 if c.user_data.get('test'):return await test_message(u,c)
 r=c.user_data.get('fixture')
 if not r or c.user_data.get('step') not in ('lineup','tactics'):return await u.message.reply_text('Выберите матч и нажмите «Подать заявку»: /start')
 fresh=await api('coach_roster',u,fixture_id=r['id'],club_id=r['club_id'])
 if fresh['closed'] or fresh['fingerprint']!=r['fingerprint']:raise ValueError('Приём закрыт или матч изменился. Откройте матч заново.')
 await collect(u,c,fresh['players'],r['club_name'],stage(fresh))
async def test_click(u,c,d):
 q=u.callback_query
 if d=='test':
  r=await api('coach_test_clubs',u);c.user_data.clear();c.user_data['test']=True;c.user_data['test_teams']=[]
  return await q.edit_message_text('Тестовый матч · выберите хозяев',reply_markup=menu([(f"#{x['id']} · {x['name']}",f"tc:{x['id']}") for x in r['clubs']]+[('Назад','menu')]))
 if not c.user_data.get('test'):raise ValueError('Откройте тестовый режим заново')
 teams=c.user_data['test_teams']
 if d.startswith('tc:'):
  cid=int(d.split(':')[1]);r=await api('coach_test_roster',u,club_id=cid)
  if any(t['id']==cid for t in teams):raise ValueError('Выберите другой клуб')
  c.user_data.update(test_roster=r,step='lineup',parts=[],body=None)
  await q.edit_message_text('Шаг 1/2 · Отправьте тестовый состав.',reply_markup=menu([('Отмена','menu')]))
  await q.message.reply_text(template(r['name'],'Тест'))
  return await q.message.reply_text(CONDITIONS+'\nТренер: '+str(r.get('coach_name') or 'не задан')+' · '+str(r.get('coach_rating',60)))
 r=c.user_data.get('test_roster');body=c.user_data.get('body');parts=c.user_data.get('parts',[])
 if not r or not body or not parts or c.user_data.get('step')!='tactics' or d.split(':',1)[1]!=c.user_data.get('tactics_token'):raise ValueError('Кнопка устарела или заявка не заполнена.')
 candidate=dict(id=r['id'],body=dict(body,parts=parts))
 await api('coach_test_validate',u,club_id=candidate['id'],body=candidate['body'])
 if not teams:
  clubs=await api('coach_test_clubs',u);teams.append(candidate);c.user_data.update(step=None,body=None,parts=[])
  return await q.edit_message_text('Состав принят. Выберите гостей.',reply_markup=menu([(f"#{x['id']} · {x['name']}",f"tc:{x['id']}") for x in clubs['clubs'] if x['id']!=candidate['id']]+[('Отмена','menu')]))
 data=[await api('coach_test_validate',u,club_id=t['id'],body=t['body']) for t in teams+[candidate]]
 report=await asyncio.to_thread(test_report,data);c.user_data.clear();await q.edit_message_text(report[:3900],reply_markup=menu([('В меню','menu')]))
 for i in range(3900,len(report),3900):await q.message.reply_text(report[i:i+3900])
async def test_message(u,c):
 r=c.user_data.get('test_roster')
 if not r or c.user_data.get('step') not in ('lineup','tactics'):raise ValueError('Выберите клуб')
 fresh=await api('coach_test_roster',u,club_id=r['id'])
 await collect(u,c,fresh['players'],fresh['name'],'Тест')
def test_report(data):
 teams=[d['team'] for d in data];names=[d['name'] for d in data];weather='Ясно'
 ev=evaluate(*[dict(lineup=t['start']+t['bench'],tactic=t['tactic']) for t in teams],weather)
 r=simulate(teams,[ev['a'],ev['b']],[t.get('coach_rating',60) for t in teams],[50,50],secrets.randbits(64))
 text=f"ТЕСТ · не публикуется\n{names[0]} {r['goals'][0]}:{r['goals'][1]} {names[1]}\n\n"+'\n'.join(f'{m}′ {names[i]}: {s}' for m,i,s in r['events'])
 if r['abandoned'] is not None:text+='\nМатч прерван.'
 text+='\n\n'+result_explanation(r,names)
 for i,t in enumerate(teams):
  text+='\n\n'+names[i]+'\n'+'\n'.join(f"{p['name']}: {r['stats'][i][j]['minutes']} мин · {r['stats'][i][j]['match_rating']} · энергия {r['stats'][i][j]['energy_end']:.1f}%" for j,p in enumerate(t['start']+t['bench'],1))
 return text
def safe(fn):
 async def wrapped(u,c):
  try:await fn(u,c)
  except (ValueError,KeyError,TypeError) as e:await u.effective_message.reply_text(str(e))
  except Exception:logging.exception('Coach operation');await u.effective_message.reply_text('Ошибка операции. Попробуйте снова.')
 return wrapped
async def reminders(app):
 while True:
  try:
   data=await asyncio.to_thread(sync_client.call,'coach_reminders',{})
   for item in data['items']:
    try:
     await app.bot.send_message(item['uid'],item['body'])
     await asyncio.to_thread(sync_client.call,'coach_reminder_ack',dict(id=item['id'],uid=item['uid']))
    except Exception:logging.warning('Reminder delivery failed for %s',item['uid'])
  except Exception:logging.exception('Reminder polling failed')
  await asyncio.sleep(60)
async def launch(app):app.bot_data['reminders']=asyncio.create_task(reminders(app))
async def stop(app):
 task=app.bot_data.get('reminders')
 if task:task.cancel();await asyncio.gather(task,return_exceptions=True)
if __name__=='__main__':
 logging.basicConfig(level=logging.INFO);logging.getLogger('httpx').setLevel(logging.WARNING)
 app=Application.builder().token(os.environ['COACH_BOT_TOKEN']).post_init(launch).post_stop(stop).build();app.add_handler(CommandHandler('start',safe(start),filters=filters.ChatType.PRIVATE));app.add_handler(CommandHandler('coach',safe(assign),filters=filters.ChatType.PRIVATE));app.add_handler(CommandHandler('clubs',safe(admin_clubs),filters=filters.ChatType.PRIVATE));app.add_handler(CallbackQueryHandler(safe(click)));app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,safe(message)));app.run_polling()
