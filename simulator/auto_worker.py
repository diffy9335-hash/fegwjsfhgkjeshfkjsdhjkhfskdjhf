import asyncio, json, hashlib, random, logging, io
import sync_client
from engine import simulate, result_explanation
from analysis_api import evaluate

def build(j):
 teams=j['teams'];missing=[i for i,t in enumerate(teams) if t is None]
 seed=int(j['snapshot'][:16],16);weather=random.Random(seed).choice(['Ясно','Облачно','Небольшой дождь','Ветрено'])
 if len(missing)==2:
  report='Двойное техническое поражение: обе команды без допустимых заявок. Счёт 0:0, обеим по 0 очков.'
  d=dict(ids=j['ids'],goals=[0,0],stats=[[],[]],crowd=0,technical=True,double_forfeit=True,events=[],result_explanation=report)
 elif missing:
  d=dict(ids=j['ids'],goals=[0,3] if missing==[0] else [3,0],stats=[[],[]],crowd=0,technical=True);report='Техническое поражение: '+j['clubs'][missing[0]]
 else:
  ev=evaluate(*[dict(lineup=t['start']+t['bench'],tactic=t['tactic']) for t in teams],weather)
  r=simulate(teams,[ev['a'],ev['b']],[t.get('coach_rating',60) for t in teams],[50,50],seed,knockout=j['phase'].startswith('cup'),neutral=j['phase']=='cup_final')
  if r['abandoned'] is not None:raise ValueError('Матч прерван: менее 7 игроков — требуется решение администрации')
  fill=max(.15,min(1,.40+random.Random(seed ^ 0xA77E).uniform(-.05,.05)));crowd=min(j['capacity'],round(j['capacity']*fill))
  d=sync_client.payload(j['ids'],teams,r,crowd);d['penalties']=r.get('penalties');d['weather']=weather;d['events']=r['events'];d['tactical_review']=ev;d['result_explanation']=result_explanation(r,j['clubs'])
  report=f'Погода: {weather}\nПосещаемость: {crowd}\n'+'\n'.join(f'{m}′ {j["clubs"][i]}: {s}' for m,i,s in r['events'])
  report+='\n\n'+d['result_explanation']
  for i,side in enumerate(d['stats']):
   report+='\n\n'+j['clubs'][i]+'\n'+'\n'.join(f"{s['name']}: {s['minutes']} мин · энергия {s['energy_start']:.1f}% → {s['energy_end']:.1f}% · оценка {s['match_rating']} · Г {s['goals']} А {s['assists']} С {s['saves']} О {s['tackles']} ЖК {s['yellow']} КК {s['red']}"+(f" · травма {s['injury']}" if s['injury'] else '') for s in side)
 d.update(id='auto-'+j['fingerprint'],fixture_id=j['fixture_id'],snapshot=j['snapshot'],admin_report=report);return d,report
async def worker(app,admins):
 while True:
  try:
   data=await asyncio.to_thread(sync_client.call,'auto_jobs',{})
   for j in data['jobs']:
    try:
     d,report=await asyncio.to_thread(build,j);a=await asyncio.to_thread(sync_client.call,'auto_result',d)
    except ValueError as exc:
     logging.warning('Auto fixture %s: %s',j['fixture_id'],exc)
     if not ('Обе команды' in str(exc) or 'Матч прерван' in str(exc)):continue
     await asyncio.to_thread(sync_client.call,'auto_alert',dict(fingerprint=j['fingerprint'],reason=f"TFCA · #{j['fixture_id']} · {j['clubs'][0]} — {j['clubs'][1]}\n{exc}"))
   reports=await asyncio.to_thread(sync_client.call,'auto_reports',{})
   for item in reports['items']:
    try:
     key=dict(id=item['id'],uid=item['uid'])
     reserved=await asyncio.to_thread(sync_client.call,'auto_claim_report',key)
     item=reserved.get('item')
     if not item:continue
     msg=item['body']
     # One Telegram item per report; conservative UTF-16 length limit.
     if len(msg.encode('utf-16-le'))//2<=4096:
      await app.bot.send_message(item['uid'],msg)
     else:
      doc=io.BytesIO(msg.encode('utf-8'));doc.name='match_report.txt'
      await app.bot.send_document(item['uid'],doc,caption='\n'.join(msg.splitlines()[:3])[:900])
     await asyncio.to_thread(sync_client.call,'auto_ack',key)
    except Exception:logging.exception('Admin report delivery uncertain; reserved reports are not automatically resent')
  except Exception:logging.exception('Automation polling failed')
  await asyncio.sleep(30)
