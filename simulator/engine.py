import random, math, re
from collections import Counter
from fitness import bounded, cost, energy_after, intensity
POS={'ВРТ','ГК','GK','DF','MF','FW','ВР','ЗАЩ','ПЗ','НАП'}
MAP={'ВРТ':'GK','ГК':'GK','ВР':'GK','ЗАЩ':'DF','ПЗ':'MF','НАП':'FW'}
def parse(raw):
    groups={'start':[],'bench':[]}; section=None; tactic=[]
    for line in raw.splitlines():
        line=line.strip()
        if not line: continue
        label=line.rstrip(':').casefold()
        if label in ('состав','основа','старт'): section='start'; continue
        if label in ('запасные','запас'): section='bench'; continue
        if label=='тактика': section='tactic'; continue
        if section=='tactic': tactic.append(line); continue
        if section not in groups: raise ValueError('Начните с заголовка Состав:')
        parts=[x.strip() for x in line.split('|')]
        if len(parts) not in (2,3): raise ValueError('Строка игрока: Имя | позиция')
        n,p=parts[:2]; p=p.upper()
        if not n or p not in POS: raise ValueError('Проверьте имя и позицию')
        groups[section].append(dict(name=n,pos=MAP.get(p,p),rating=50,energy=100.0))
    allp=groups['start']+groups['bench']
    if len(groups['start'])!=11 or sum(p['pos']=='GK' for p in groups['start'])!=1 or len(groups['bench'])>9 or not tactic: raise ValueError('Нужно 11 игроков, один ВР, до 9 запасных и текст тактики')
    return dict(**groups,tactic='\n'.join(tactic))
def match_ratings(result, teams):
    # Match grades are separate from physical condition.
    for i, team in enumerate(teams):
        for p in team['start'] + team['bench']:
            st = result['stats'][i][p['pid']]
            mins = st['minutes']
            st['energy_start']=round(p['energy'],4)
            st['energy_end']=energy_after(p['energy'],mins,p['pos'],p['intensity'])
            if not mins:
                st['match_rating'] = None
                continue
            pos = p['pos']
            share = min(1, mins / 90)
            defensive = {'GK': 0, 'DF': .14, 'MF': .10, 'FW': .06}.get(pos, .10)
            score = 6.5 + .95*st['goals'] + .65*st['assists'] + .20*st['saves'] + defensive*st['tackles']
            score += (.25 if result['goals'][i] > result['goals'][1-i] else -.20 if result['goals'][i] < result['goals'][1-i] else 0)*share
            if pos in ('GK','DF'):
                score -= (.23 if pos=='GK' else .12)*st.get('conceded',0)
                if mins>=60 and not st.get('conceded',0): score += .45
            score -= .25*st['yellow'] + 1.15*st['red']
            st['match_rating'] = round(max(1, min(10, score)), 1)
    return result

def simulate(teams, evaluation, coach, form, seed, knockout=False, neutral=False):
    # Each roster entry is a distinct player, including identical full names.
    normalized=[]
    for side,t in enumerate(teams):
        factor=intensity(evaluation[side].get('clean',t.get('tactic','')))
        counts=Counter(p['name'].casefold() for p in t['start']+t['bench'])
        roster=[]
        for idx,p in enumerate(t['start']+t['bench'],1):
            label=p['name'] if counts[p['name'].casefold()]==1 else f"{p['name']} [№{idx}, {p['pos']}]"
            roster.append(dict(p, pid=idx, label=label,energy=bounded(p.get('energy',100)),rating=max(50,min(100,int(p.get('rating',50)))),intensity=factor))
        n=len(t['start']); normalized.append(dict(t,start=roster[:n],bench=roster[n:]))
    teams=normalized
    rng=random.Random(seed); active=[list(t['start']) for t in teams]; bench=[list(t['bench']) for t in teams]; events=[]; goals=[0,0]; changes=[0,0]; stats=[{},{}]; totals=[dict(shots=0,target=0,expected=0.0),dict(shots=0,target=0,expected=0.0)]; injuries=[0,0]
    for i,t in enumerate(teams):
        for p in t['start']+t['bench']:
            stats[i][p['pid']]=dict(name=p['label'],minutes=0,goals=0,assists=0,saves=0,tackles=0,yellow=0,red=0,injury='',conceded=0)
    def remaining(i,p):return energy_after(p['energy'],stats[i][p['pid']]['minutes'],p['pos'],p['intensity'])
    def event(m,i,s): events.append((m,i,s))
    def pick(i,weights):
        return rng.choices(active[i],weights=[max(.01,weights.get(p['pos'],0))*(.35+.65*remaining(i,p)/100)*(.5+p['rating']/100) for p in active[i]])[0]
    def taker(i,key,default):
        pid=teams[i].get('penalty_taker') if key=='penalty' else teams[i].get('set_pieces',{}).get(key)
        return next((p for p in active[i] if pid is not None and p.get('id')==pid),default)
    def keeper(i): return next((p for p in active[i] if p['pos']=='GK'), max(active[i],key=lambda p:remaining(i,p)))
    def sub(i,p,m,reason):
        if changes[i]>=5 or not bench[i]: return False
        same=[x for x in bench[i] if x['pos']==p['pos']]; options=same or ([x for x in bench[i] if x['pos']!='GK'] if p['pos']!='GK' else [])
        if not options:return False
        new=max(options,key=lambda x:remaining(i,x)); active[i].remove(p); active[i].append(new); bench[i].remove(new); changes[i]+=1; event(m,i,f'🔄 {p["label"]} → {new["label"]} ({reason})'); return True
    factor_names=('Тактика','Рейтинг игроков','Энергия','Тренер','Погода','Своё поле','Численный состав')
    accumulated=[[0.0]*7 for _ in range(2)];samples=0
    def components(i):
        e=evaluation[i]; a=active[i]; r=sum(remaining(i,p) for p in a)/len(a)
        return (.50*e['score'],.30*sum(p['rating'] for p in a)/len(a),.10*r,.05*coach[i],.02*e['weather'],.03*(50 if neutral else 100 if i==0 else 0),-(11-len(a))*7)
    def power(i):
        return sum(components(i))
    for m in range(1,121 if knockout else 91):
        if m==91 and goals[0]!=goals[1]:break
        for i in range(2):
            if len(active[i])<7: return match_ratings(dict(goals=goals,events=events,stats=stats,totals=totals,changes=changes,abandoned=i), teams)
            for p in active[i]:
                stats[i][p['pid']]['minutes']+=1
            for change in teams[i].get('planned',[]):
                if change['minute']!=m or changes[i]>=5:continue
                old=next((x for x in active[i] if x.get('id')==change['out']),None)
                new=next((x for x in bench[i] if x.get('id')==change['incoming']),None)
                if old and new:
                    active[i].remove(old);active[i].append(new);bench[i].remove(new);changes[i]+=1
                    event(m,i,f'🔄 {old["label"]} → {new["label"]} (плановая замена)')
            if not teams[i].get('planned') and m in (55,65,75,82) and rng.random()<.7 and bench[i]:
                candidates=[p for p in active[i] if p['pos']!='GK']; p=min(candidates,key=lambda x:remaining(i,x)); sub(i,p,m,'усталость / решение тренера')
            if rng.random()<.0035*(1+max(0,60-min(remaining(i,p) for p in active[i]))/60):
                p=rng.choice(active[i]); n=p['label']; severe=rng.random()<.45; stats[i][p['pid']]['injury']=('тяжёлая' if rng.random()<.2 else 'средняя') if severe else 'лёгкая'; event(m,i,f'🚑 {n}: '+('не может продолжать' if severe else 'продолжает игру'))
                if severe and not sub(i,p,m,'травма'): active[i].remove(p)
            if len(active[i])<7:return match_ratings(dict(goals=goals,events=events,stats=stats,totals=totals,changes=changes,abandoned=i), teams)
            if rng.random()<.021:
                p=pick(i,{'DF':2,'MF':1.5,'FW':.7,'GK':.05}); n=p['label']; st=stats[i][p['pid']]
                if rng.random()<.045: st['red']=1; event(m,i,f'🟥 {n}'); active[i].remove(p)
                else:
                    st['yellow']+=1; event(m,i,f'🟨 {n}')
                    if st['yellow']==2:st['red']=1;event(m,i,f'🟥 {n} (вторая жёлтая)');active[i].remove(p)
            if len(active[i])<7:return match_ratings(dict(goals=goals,events=events,stats=stats,totals=totals,changes=changes,abandoned=i), teams)
            if rng.random()<.24:
                pool=[p for p in active[i] if p['pos'] in ('DF','MF')]
                if pool:
                    p=rng.choices(pool,weights=[.35+.65*remaining(i,x)/100 for x in pool])[0]
                    if rng.random()<.55+.45*remaining(i,p)/100:stats[i][p['pid']]['tackles']+=1
        for side in range(2):
            for k,value in enumerate(components(side)):accumulated[side][k]+=value
        samples+=1
        for i in range(2):
            j=1-i; diff=power(i)-power(j); chance=max(.035,min(.32,.13*math.exp(diff/55)))
            if rng.random()>=chance:continue
            p=pick(i,{'GK':.001,'DF':.22,'MF':1.1,'FW':2.8})
            assist_taker=None; label=''
            standard=rng.random()
            if standard<.025:
                p=taker(i,'penalty',p);label='пенальти'
            elif standard<.065:
                p=taker(i,'free_kick_near',p);label='ближний штрафной'
            elif standard<.105:
                assist_taker=taker(i,'free_kick_far',pick(i,{'MF':2,'DF':1,'FW':1}));label='дальний штрафной'
            elif standard<.18:
                key='corner_right' if standard<.1425 else 'corner_left'
                assist_taker=taker(i,key,pick(i,{'MF':2,'DF':.5,'FW':1}));label='правый угловой' if key=='corner_right' else 'левый угловой'
            if assist_taker:
                options=[x for x in active[i] if x!=assist_taker and x['pos']!='GK']
                if options:p=rng.choice(options)
            if label:event(m,i,f'{label.capitalize()}: {(assist_taker or p)["label"]}')
            n=p['label']; totals[i]['shots']+=1
            g=keeper(j); gr=remaining(j,g) if g['pos']=='GK' else 35
            accuracy=.85 if label=='пенальти' else max(.22,min(.65,.39+(remaining(i,p)-80)*.003+(p['rating']-50)*.002+diff*.001))
            prob=.78 if label=='пенальти' else max(.08,min(.65,.26+(remaining(i,p)-gr)*.004+(p['rating']-g['rating'])*.002+diff*.002))
            totals[i]['expected']+=accuracy*prob
            context=label.capitalize() if label else 'Атака с игры'
            lead=(f'{context}, подача {assist_taker["label"]}; ' if assist_taker else f'{context}: ')
            if rng.random()>accuracy:
                event(m,i,f'Мимо ворот — {lead}{n} не попал в створ.')
                continue
            totals[i]['target']+=1
            if rng.random()<prob:
                
                for defender in active[j]: stats[j][defender['pid']]['conceded']+=1
                goals[i]+=1; stats[i][p['pid']]['goals']+=1; options=[x for x in active[i] if x!=p and x['pos']!='GK']; assist=''
                if options and label not in ('пенальти','ближний штрафной') and (assist_taker or rng.random()<.76):
                    a=assist_taker if assist_taker in options else rng.choice(options); stats[i][a['pid']]['assists']+=1; assist=f' (ассист: {a["label"]})'
                method=(f'после подачи ({label})' if assist_taker else ('с пенальти' if label=='пенальти' else 'прямым ударом со штрафного' if label=='ближний штрафной' else 'с игры'))
                event(m,i,f'⚽ ГОЛ! {n} забивает {method}{assist}. Счёт {goals[0]}:{goals[1]}.')
            else:
                stats[j][g['pid']]['saves']+=1
                event(m,i,f'Сейв — {lead}{n} бьёт в створ, {g["label"]} отражает удар.')
    penalties=None
    if knockout and goals[0]==goals[1]:
        penalties=[0,0]
        for k in range(30):
            for i in range(2):
                preferred=taker(i,'penalty',None);order=([preferred]+[p for p in active[i] if p!=preferred]) if preferred else active[i];shooter=order[k%len(order)]; prob=max(.45,min(.9,.73+(remaining(i,shooter)-remaining(1-i,keeper(1-i)))*.004)); scored=rng.random()<prob;penalties[i]+=int(scored)
                event(120,i,f'Серия пенальти, удар {k+1}: {shooter["label"]} — '+('гол' if scored else 'не реализован')+f' ({penalties[0]}:{penalties[1]})')
            if k<4 and abs(penalties[0]-penalties[1])>4-k:break
            if k>=4 and penalties[0]!=penalties[1]:break
        if penalties[0]==penalties[1]:
            side=rng.randrange(2);penalties[side]+=1;event(120,side,'Лимит серии: решающий дополнительный исход по случайному выбору симулятора.')
    factors=[{name:round(accumulated[i][k]/max(1,samples),2) for k,name in enumerate(factor_names)} for i in range(2)]
    return match_ratings(dict(goals=goals,events=events,stats=stats,totals=totals,changes=changes,abandoned=None,penalties=penalties,factors=factors,tactics=[dict(score=e.get('score'),reason=e.get('reason','')) for e in evaluation]), teams)

def result_explanation(r,names):
    if r.get('abandoned') is not None:return 'Матч прерван: у одной из команд осталось менее семи игроков.'
    g=r['goals'];p=r.get('penalties');t=r['totals'];f=r['factors']
    winner=0 if g[0]>g[1] else 1 if g[1]>g[0] else (0 if p and p[0]>p[1] else 1 if p else None)
    lines=['ПОЧЕМУ ТАКОЙ РЕЗУЛЬТАТ']
    lines.append('Ничья: команды забили одинаковое число голов.' if winner is None else f'{names[winner]} — победа '+('по пенальти.' if p else f'{g[winner]}:{g[1-winner]} по голам.'))
    for i in range(2):
        red=sum(st['red'] for st in r['stats'][i].values())
        saves=sum(st['saves'] for st in r['stats'][i].values())
        lines.append(f'{names[i]}: удары {t[i]["shots"]}, в створ {t[i]["target"]}, голы {g[i]}, сейвы {saves}, удаления {red}, ожидаемые голы модели {t[i]["expected"]:.2f}.')
    for i,review in enumerate(r.get('tactics',[])):
        if review.get('score') is not None:
            reason=review.get('reason','').split('Обязательна ручная проверка')[0].strip()
            lines.append(f'{names[i]}: оценка тактики {review["score"]}/100.'+(' '+reason if reason else ''))
    diffs=sorted(((k, f[0][k]-f[1][k]) for k in f[0]),key=lambda x:abs(x[1]),reverse=True)
    lines.append(f'Средняя сила по модели: {names[0]} {sum(f[0].values()):.1f} — {sum(f[1].values()):.1f} {names[1]}.')
    for key,delta in diffs:
        if abs(delta)>=.05:lines.append(f'{key}: преимущество {names[0 if delta>0 else 1]} (+{abs(delta):.2f} балла силы).')
    if winner is not None and not p:
        if t[winner]['expected']<t[1-winner]['expected']:lines.append('Победитель реализовал моменты лучше ожидаемого соотношения: количество и качество атак не гарантируют счёт.')
        elif g[winner] and t[winner]['shots']:lines.append(f'Реализация ударов победителя: {100*g[winner]/t[winner]["shots"]:.0f}%.')
    lines.append('Это вклад факторов в силу и фактические показатели матча, а не проценты вероятности победы. Исход каждого удара случайный.')
    return '\n'.join(lines)

