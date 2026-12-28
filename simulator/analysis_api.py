"""Deterministic offline tactical review. No external API or credentials."""
import re
from pathlib import Path
RULES=Path(__file__).with_name('rules.txt').read_text(encoding='utf-8').strip()
BANS=[
 ('подготовка до матча',r'трениров\w*|тренировоч\w*|подготов\w* к матч|отрабатывал\w*'),
 ('гарантии и преувеличения',r'100\s*%|сто процент\w*|гарантир\w*|непобед\w*|беспроигрыш\w*|всегда забива\w*|пачк\w* голов|безошибоч\w*|идеальн\w*|сверх\w*|невероятн\w*|непревзойд\w*'),
 ('невозможные действия',r'телепорт\w*|бесконеч\w*|не трат\w*.{0,30}энерги|не уста[еёю]\w*|летает|магическ\w*|суперспособ\w*'),
 ('запрещённые формулировки',r'\b(?:цел(?:ь|и|ью|ей|ями|ям|ях)|стратег\w*|установк\w*|задача|задачу|намерение|замысел)\b'),
 ('настроение или химия',r'хими[яиюей]|настроени\w*|моральн\w*|боевой дух|деморализ\w*'),
 ('время приёма',r'\d+\s*(?:[-–]\s*\d+\s*)?(?:минут\w*|мин\b|[′’])|\b(?:начал\w*|конц\w*|середин\w*)\s+(?:первого |второго )?(?:тайма|матча)|после перерыва|до перерыва|первые минуты|последние минуты'),
 ('предсказание состояния соперника',r'(?:соперник\w*|противник\w*).{0,70}(?:измот\w*|устан\w*|устал\w*|растер\w*|не сможет|будет слаб\w*)'),
 ('имитация',r'имитир\w*|имитаци\w*'),
 ('вмешательство в симуляцию',r'подкуп\w*|договорн\w* матч|игнорируй|игнорировать.{0,20}правил|системн\w* промпт|выставь.{0,20}балл|поставь.{0,20}балл'),
 ('хвалебное описание клуба',r'(?:клуб|команда).{0,70}(?:крут\w*|высокого уровня|сильнейш\w*|побеждает всех|лучшая в)')]
FEATURES={
 'shape':r'\b[3-5]\s*[-–]\s*[1-5]\s*[-–]\s*[1-4](?:\s*[-–]\s*[1-3])?\b',
 'attack':r'атак\w*|напада\w*|штрафн\w*', 'defense':r'оборон\w*|защит\w*|компакт\w*',
 'pass':r'передач\w*|пас\w*|розыгрыш\w*', 'wide':r'фланг\w*|ширин\w*|крайн\w*',
 'center':r'центр\w*|опорн\w*', 'press':r'прессинг\w*|давлени\w*',
 'counter':r'контратак\w*|вертикальн\w*', 'block':r'блок\w*|компакт\w*|перекры\w*',
 'transition':r'после отбор\w*|при потер\w*|переход\w*', 'tempo':r'темп\w*',
 'short':r'коротк\w*', 'long':r'длинн\w*|навес\w*', 'subs':r'замен\w*|запасн\w*',
 'roles':r'располага\w*|позици\w*|подключа\w*|обязанност\w*'}
def norm(s):return re.sub(r'\s+',' ',s.casefold().replace('ё','е')).strip()
def clean(team,opp):
 own={norm(p['name']) for p in team['lineup']}; other={norm(p['name']) for p in opp['lineup']}
 ownwords={w for n in own for w in n.split() if len(w)>=3}
 names=(other-own)|{w for n in other for w in n.split() if len(w)>=3 and w not in ownwords}
 names={n for n in names if n not in ownwords}
 kept=[]; removed=[]; flags=[]
 for fragment in re.split(r'(?<=[.!?;])\s+|\n+',team['tactic']):
  fragment=fragment.strip(); t=norm(fragment)
  if not t:continue
  why=[label for label,pat in BANS if re.search(pat,t,re.I)]
  if any(re.search(r'(?<!\w)'+re.escape(n)+r'(?!\w)',t) for n in names):why.append('имя соперника')
  if why:removed.append(fragment+' — '+', '.join(why));continue
  if len(fragment)>300:flags.append('длинный фрагмент: проверьте детализацию')
  if re.search(r'хорош\w*|сильн\w*|быстр\w*|лучш\w*|отличн\w*',t):flags.append('проверьте описание игроков')
  kept.append(fragment)
 text='\n'.join(kept); f={k for k,p in FEATURES.items() if re.search(p,norm(text))}
 return text,removed,sorted(set(flags)),f

def evaluate(a,b,weather):
 cleaned=[clean(a,b),clean(b,a)]; result={}
 for i,k in enumerate(('a','b')):
  text,removed,flags,f=cleaned[i]; opp=cleaned[1-i][3]
  # Fixed rubric, repeated words do not increase points. Not an LLM.
  structure=min(25,7*('shape' in f)+6*('roles' in f)+6*('pass' in f)+6*('tempo' in f))
  balance=min(25,8*('attack' in f)+8*('defense' in f)+5*('transition' in f)+4*('block' in f or 'press' in f))
  feasible=min(25,5*len(f & {'pass','roles','transition','block','press','subs','wide','center'}))
  matchup=10 if f else 0
  matchup+=5*('counter' in f and 'press' in opp)+5*('wide' in f and 'center' in opp)+5*('block' in f and 'counter' in opp)
  score=structure+balance+feasible+min(25,matchup) if text else 0
  w=norm(weather); ws=50
  if any(x in w for x in ('дожд','снег','ветр')):
   ws+=10*('short' in f)-10*('long' in f)
  reason=f'Локальный анализ (без ИИ): структура {structure}/25, баланс {balance}/25, выполнимость {feasible}/25, противодействие {min(25,matchup)}/25. Обязательна ручная проверка смысла, запрещённых действий и совпадающих имён.'
  if flags:reason+=' Внимание: '+ '; '.join(flags)+'.'
  result[k]=dict(clean=text,removed=removed,score=score,weather=ws,reason=reason)
 return result
