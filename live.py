"""Publish a forward-only static view. The workflow persists accepted decisions before deployment."""
from datetime import date, datetime, timedelta
from pathlib import Path
import json
from html import escape
from wire import POOL, MARKETS, THEMES, UTC, SG, batch, quote, clock, market, cutoff, collect_news
from signals import screen, impact, visible
from news_rules import eligible, preferred
from event_match import priority
from tracking import watchlist, archive, clusters, reactions, align_timelines
from timelines import cards, update
from continuity import align_history, extend, history_cards
from industry import calculate, context
from paper import MODES, new_account, settle, schedule

POLICY='position/stage/flat/40/blend.both.25/risk/month'
VERSION='a3d809f2'
STATE=Path('paper-state.json')
EVENTS=Path('events.json')
SITE=Path('site')
NEWS=SITE/'news.json'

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

def advance(state,raw,news,now,registry=None):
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
        # If the universe expands between closes, warm new names without replaying
        # the close, rewriting held positions or placing orders against stale prices.
        if not days:
            previous={x['s']:x for x in info['today']['stocks']}
            added=[s for s,p in POOL.items() if p['m']==m and s not in previous]
            if added:
                histories={k:v[:-1] for k,v in info['histories'].items()}
                active=screen(m,ds,px,news,datetime.fromisoformat(info['asof']),histories)
                for k in added:
                    info['histories'][k]=histories.get(k,[])
                daily=watchlist(m,active,px,ds)
                daily['stocks']=[previous.get(x['s'],x) for x in daily['stocks']]
                missing=[s for s in POOL if market(s)==m and ds[-1] not in px.get(s,{})]
                info.update(today=daily,quotes=len(previous)+len(added)-len(missing),
                            eligible=len(active),missing=missing)
    state['tracking']=archive(px,dates,now)
    state['reactions']=reactions(px,dates,news)
    if registry is not None:
        align_timelines(registry,px,dates,now)
        align_history(registry,px,dates)
    return state

def news_cards(rows):
    """One card per event. Retain supporting links and reserve space for specialist research."""
    result=[]
    for r in rows:
        best=preferred(r)
        item={k:r[k] for k in ('topics','hits','tone','kind','why','scope','seen','published')}
        item.update({k:best[k] for k in ('source','url','title','tier','weight','origin')})
        item['published']=min(v['published'] for v in [r]+r.get('copies',[]))
        item['roles']=r.get('roles',{})
        item['impactLevel']=int(r.get('score',0))
        item['keyFact']=bool(r.get('hard') or r.get('direct'))
        item['commentary']=bool(r.get('comment'))
        item['historical']=not eligible(r)
        item['also']=[{k:v[k] for k in ('title','source','url','published')} for v in [r]+r.get('copies',[]) if v is not best]
        result.append(item)
    ranked=sorted(result,key=priority,reverse=True)
    return ranked[:800]+[r for r in ranked[800:] if r['tier'].startswith('机构')]

def view(state,rows,health,at,registry=None):
    markets={m:{k:v for k,v in info.items() if k not in ('references','histories','risks')} for m,info in state['markets'].items()}
    recent=[x for x in visible(rows,at) if x['age']<7]
    # Display-only intraday evidence. Frozen decisions remain on the local daily clock.
    for info in markets.values():
        daily=info['today']
        info['today']=dict(daily,stocks=[dict(x,newsNet=impact(x['s'],recent)[0]) for x in daily['stocks']])
    events=clusters(rows)
    for event in events:
        event['reaction']=state.get('reactions',{}).get(event['s']+event['seen'])
    stories=cards(registry,at)+history_cards(registry,at) if registry else []
    stories.sort(key=lambda x:(x['latest'],x['id']),reverse=True)
    return dict(baskets=state['tracking']['baskets'],stories=stories,events=events,version=VERSION,start=state['start'],asof=at.isoformat(),markets=markets,health=health,
        topics={k:v[0] for k,v in THEMES.items()},stocks=POOL,
        news=news_cards(rows))


def brief(data):
    """Keep the initial portfolio usable without a second request."""
    markets={}
    for m,info in data['markets'].items():
        accounts={}
        for k,b in info['books'].items():
            accounts[k]=dict(b,log=b['log'][-12:],logCount=len(b['log']))
            for unused in ('weights','used','exits'):
                accounts[k].pop(unused,None)
        markets[m]=dict(info,books=accounts)
    subset=[n for direction in (1,-1,0) for n in [r for r in data['news'] if r['tone']==direction][:6]]
    links={o.get('url') for info in markets.values() for b in info['books'].values() for o in b['pending']}
    subset.extend(n for n in data['news'] if (n['url'] in links or any(a['url'] in links for a in n.get('also',[]))) and n not in subset)
    return dict(version=data['version'],asof=data['asof'],start=data['start'],lite=True,markets=markets,
                topics=data['topics'],stocks=data['stocks'],health=data['health'],news=subset,newsCount=len(data['news']))

def quick_lines(data,k):
    for m,info in data['markets'].items():
        book=info['books'][k]
        stamp=datetime.fromisoformat(info['asof']).astimezone(SG).strftime('%m-%d %H:%M')
        yield f"{MARKETS[m][0]} · {info['date']} 收盘 · 复核 {stamp} · 净值 {book['nav']:.4f} · 持仓 {len(book['positions'])} 项"
        def name(s):
            return data['topics'][s[1:]]+'篮子' if s.startswith('@') else data['stocks'][s]['name']+' '+s[2:].split('.')[0]
        for s,p in book['positions'].items():
            yield f"持有 {name(s)} · 本地权重 {p['weight']:+.2%} · 浮动收益 {p['return']:+.2%}"
        for o in book['pending']:
            yield f"待执行 {o['op']} {name(o['s'])} · 本地仓位 {o['fromWeight']:.2%} → {o['toWeight']:.2%}"
        if not book['pending']:
            yield '暂无待执行调仓'

def publish_views(data,out):
    fast=brief(data)
    text=encode(fast)
    # Inert JSON in HTML cannot be allowed to terminate its own script tag.
    bootstrap=text.replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    stamp=datetime.fromisoformat(data['asof']).astimezone(SG).strftime('%Y-%m-%d %H:%M')
    preview='<h1>今日组合 · 多空</h1><small>云端 '+stamp+' · 新加坡时间</small>'
    preview+=''.join('<p>'+escape(line)+'</p>' for line in quick_lines(fast,'joint'))
    page=(SITE/'index.html').read_text(encoding='utf-8')
    page=page.replace('<!--fallback-->',preview).replace('<!--snapshot-->',bootstrap)
    (out/'index.html').write_text(page,encoding='utf-8')
    (out/'brief.json').write_text(text,encoding='utf-8')
    # The review endpoint omits the full headline history. Long-term storage is separate.
    review=dict(fast,review=True,stories=data['stories'],events=data['events'])
    (out/'review.json').write_text(encode(review),encoding='utf-8')
    recent=[s for s in data['stories'] if not s.get('history')][:20]
    recent.extend(s for s in data['stories'] if s.get('history'))
    (out/'live.json').write_text(encode(dict(data,stories=recent)),encoding='utf-8')
    # The plain GitHub view is readable even when the Pages host is inaccessible.
    lines=['# 事件驱动雷达 · 手机简版','',
           '模拟账户，按新加坡时间显示复核时间。待执行计划不计入持仓。','',
           '[完整看板](https://violayifan.github.io/event-driven-radar/) · [最近更新时间和任务](https://github.com/violayifan/event-driven-radar/actions/workflows/radar.yml)']
    for k,label in [('joint','多空组合'),('long','只多'),('short','只空')]:
        lines+=['','## '+label,'']
        lines.extend('- '+escape(line) for line in quick_lines(fast,k))
    for sign,label in [(1,'利多线索'),(-1,'利空线索')]:
        lines+=['','## '+label,'']
        for r in [n for n in fast['news'] if n['tone']==sign][:4]:
            when=datetime.fromisoformat(r['published']).astimezone(SG).strftime('%m-%d %H:%M')
            title=escape(' '.join(r['title'].split()))
            for mark in ('\\','[',']','*','_','\x60','@','|'):
                title=title.replace(mark,'&#'+str(ord(mark))+';')
            lines.append('- '+when+' · '+data['topics'][r['topics'][0]]+' · '+r.get('tier','报道')+' · '+title)
    Path('mobile.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

def publish():
    at=datetime.now(UTC).replace(microsecond=0)
    state=load(STATE,dict(policy=POLICY,start=at.isoformat(),markets={}))
    if state['policy']!=POLICY:
        raise ValueError('Unrecognized strategy, do not reset accounts')
    rows,health=collect_news(at,load(NEWS,[]))
    registry=load(EVENTS,None)
    # Retire the old list on the first run; never treat its text as observed news.
    if isinstance(registry,list) or registry is None:
        registry={'schema':1,'stories':[]}
    if registry.get('schema')!=1 or not isinstance(registry.get('stories'),list):
        raise ValueError('Invalid automatic timeline store')
    initial=not registry.get('initialized') or ('history' in registry and not registry['history'].get('aligned'))
    update(registry,rows,at)
    extend(registry,rows,at)
    # Avoid refetching all securities between closes and on most closed-market runs.
    due=[v[1] for m,v in MARKETS.items() if cutoff(m,at)>state['markets'].get(m,{}).get('date','')]
    probe=batch(lambda s:quote(s,at),due)
    if len(probe)!=len(due) or any(not v[1] for v in probe.values()):
        raise ValueError('Could not verify expected benchmark')
    listed={x['s'] for info in state['markets'].values() for x in info.get('today',{}).get('stocks',[])}
    if initial or set(POOL)-listed or any(max(v[1])>state['markets'].get(market(s),{}).get('date','') for s,v in probe.items()):
        keys=[v[1] for v in MARKETS.values()]+list(POOL)
        raw={**probe,**batch(lambda s:quote(s,at),[s for s in keys if s not in probe])}
        now=datetime.now(UTC).replace(microsecond=0)
        advance(state,raw,rows,now,registry)
        at=now
    if set(state['markets'])!=set(MARKETS):
        raise ValueError('Incomplete snapshot')
    out=Path('public')
    out.mkdir(exist_ok=True)
    publish_views(view(state,rows,health,at,registry),out)
    EVENTS.write_text(encode(registry),encoding='utf-8')
    print('automatic timelines',len(registry['stories']))
    archive=encode(rows)
    payload=encode(state)
    STATE.write_text(payload,encoding='utf-8')
    NEWS.write_text(archive,encoding='utf-8')
    print('paper',VERSION,health,'news',len(rows),'sessions',{m:v['date'] for m,v in state['markets'].items()})

if __name__=='__main__':
    publish()
