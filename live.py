"""Publish a forward-only static view. The workflow persists accepted decisions before deployment."""
from datetime import date, datetime, timedelta
from pathlib import Path
import json
import shutil
from wire import POOL, MARKETS, THEMES, UTC, SG, batch, quote, clock, market, cutoff, collect_news
from signals import screen
from tracking import watchlist, archive, clusters, reactions
from industry import calculate, context
from paper import MODES, new_account, settle, schedule

POLICY='position/stage/flat/40/blend.both.25/risk/month'
VERSION='a3d809f2'
STATE=Path('paper-state.json')
NEWS=Path('site/news.json')

def load(path,default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def encode(x):
    return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n'

def validate(raw,state,now):
    for m,(_,s,*_) in MARKETS.items():
        history=raw.get(s,(None,{}))[1]
        if len(history)<80:
            raise ValueError('Benchmark missing '+m)
        d=max(history)
        prev=state.get('markets',{}).get(m,{}).get('date','')
        if d<prev or d>cutoff(m,now) or (date.fromisoformat(cutoff(m,now))-date.fromisoformat(d)).days>4:
            raise ValueError('Stale or unfinished benchmark '+m)
        names=[k for k in POOL if market(k)==m]
        if sum(d in raw.get(k,(None,{}))[1] for k in names)<.8*len(names):
            raise ValueError('Insufficient quote coverage '+m)
        if prev and prev not in history:
            raise ValueError('Gap in ledger history '+m)

def advance(state,raw,news,now):
    validate(raw,state,now)
    px={s:v[1] for s,v in raw.items()}
    dates={m:sorted(px[v[1]]) for m,v in MARKETS.items()}
    world={m:calculate(m,ds,px) for m,ds in dates.items()}
    for m,ds in dates.items():
        info=state['markets'].setdefault(m,dict(date='',books={k:new_account() for k in MODES},
            references={k:new_account() for k in MODES},risks=[],histories={}))
        prior=info['date']
        days=[d for d in ds if d>prior] if prior else ds[-1:]
        if len(days)>14:
            raise ValueError('Reconcile missing sessions before publication')
        for d in days:
            j=ds.index(d)
            at=now if d==ds[-1] else clock(m,d)
            groups={'@'+t:a[d] for t,a in world[m].items()}
            local={s:r[d] for s,r in px.items() if s in POOL and market(s)==m and d in r}
            yesterday={s:r[ds[j-1]][1] for s,r in px.items() if s in POOL and market(s)==m and ds[j-1] in r}
            for book in [*info['references'].values(),*info['books'].values()]:
                settle(book,m,d,local,yesterday,groups)
            active=screen(m,ds[:j+1],px,news,at,info['histories'])
            info['today']=watchlist(m,active,px,ds[:j+1])
            info['risks']=(info['risks']+[sorted({POOL[s]['topic'] for s,x in active.items() if x.short})])[-21:]
            # Never synthesize a recommendation for a session missed during an outage.
            if d==ds[-1]:
                macro,goals=context(world,m,d,at,news,info)
                month=ds[j-1][:7]!=d[:7]
                for k in MODES:
                    schedule(info['books'][k],info['references'][k],k,m,now,active,groups,month,macro,goals)
            info.update(date=d,asof=now.isoformat(),quotes=len(local),eligible=len(active),
                        missing=sorted(s for s in POOL if market(s)==m and s not in local))
    state['tracking']=archive(px,dates,now)
    state['reactions']=reactions(px,dates,news)
    return state

def view(state,rows,health,at):
    markets={m:{k:v for k,v in info.items() if k not in ('references','histories','risks')} for m,info in state['markets'].items()}
    events=clusters(rows)
    for event in events:
        event['reaction']=state.get('reactions',{}).get(event['s']+event['seen'])
    return dict(**state['tracking'],events=events,version=VERSION,start=state['start'],asof=at.isoformat(),markets=markets,health=health,
        topics={k:v[0] for k,v in THEMES.items()},stocks=POOL,
        news=[{k:r[k] for k in ('title','url','source','seen','published','topics','hits','tone','kind')} for r in rows[:800]])

def publish():
    at=datetime.now(UTC).replace(microsecond=0)
    state=load(STATE,dict(policy=POLICY,start=at.isoformat(),markets={}))
    if state['policy']!=POLICY:
        raise ValueError('Unrecognized strategy, do not reset accounts')
    rows,health=collect_news(at,load(NEWS,[]))
    # Avoid refetching all securities between closes and on most closed-market runs.
    due=[v[1] for m,v in MARKETS.items() if cutoff(m,at)>state['markets'].get(m,{}).get('date','')]
    probe=batch(lambda s:quote(s,at),due)
    if len(probe)!=len(due) or any(not v[1] for v in probe.values()):
        raise ValueError('Could not verify expected benchmark')
    if any(max(v[1])>state['markets'].get(market(s),{}).get('date','') for s,v in probe.items()):
        keys=[v[1] for v in MARKETS.values()]+list(POOL)
        raw={**probe,**batch(lambda s:quote(s,at),[s for s in keys if s not in probe])}
        now=datetime.now(UTC).replace(microsecond=0)
        advance(state,raw,rows,now)
        at=now
    if set(state['markets'])!=set(MARKETS):
        raise ValueError('Incomplete snapshot')
    out=Path('public')
    out.mkdir(exist_ok=True)
    snapshot=encode(view(state,rows,health,at))
    archive=encode(rows)
    payload=encode(state)
    STATE.write_text(payload,encoding='utf-8')
    NEWS.write_text(archive,encoding='utf-8')
    (out/'live.json').write_text(snapshot,encoding='utf-8')
    shutil.copyfile('site/index.html',out/'index.html')
    print('paper',VERSION,health,'news',len(rows),'sessions',{m:v['date'] for m,v in state['markets'].items()})

if __name__=='__main__':
    publish()
