import os,json,urllib.request,urllib.error,uuid

def call(route,data):
 url=os.environ.get('TFCA_SYNC_URL','').rstrip('/');key=os.environ.get('TFCA_COACH_KEY' if route.startswith('coach_') else 'TFCA_SYNC_KEY','')
 if not (url.startswith('https://') or url.startswith('http://127.0.0.1:')) or not key:raise ValueError('Укажите HTTPS TFCA_SYNC_URL и TFCA_SYNC_KEY')
 req=urllib.request.Request(url+'/api/tfca/'+route,data=json.dumps(data,ensure_ascii=False).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
 try:
  with urllib.request.urlopen(req,timeout=15) as r:return json.load(r)
 except urllib.error.HTTPError as e:
  try:msg=json.load(e).get('error','HTTP '+str(e.code))
  except Exception:msg='HTTP '+str(e.code)
  raise ValueError(msg) from None
 except OSError:raise ValueError('Сайт недоступен. Повторите отправку позже.') from None

def payload(ids,teams,r,crowd):
 stats=[]
 for i,t in enumerate(teams):
  stats.append([dict(s,id=p['id']) for j,p in enumerate(t['start']+t['bench'],1) for s in [r['stats'][i][j]]])
 return dict(id=uuid.uuid4().hex,ids=ids,goals=r['goals'],crowd=crowd,stats=stats)
