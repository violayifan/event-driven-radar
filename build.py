"""Build a static snapshot on Actions, preserving publication-time decisions."""
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from feeds import collect, cutoff, merge_news, UTC, SG
from universe import market, MARKETS, TOPICS, STOCKS
from research import (simulate, pct, first_session, HOLD, statistics, market_view, evaluate,
                      select, clusters, heatmap, universe, event_window)

SITE=Path('site')


def read(name,default):
    p=SITE/name
    return json.loads(p.read_text()) if p.exists() else default


def clean(x):
    if isinstance(x,float):
        return round(x,4)
    if isinstance(x,list):
        return [clean(v) for v in x]
    if isinstance(x,dict):
        return {k:clean(v) for k,v in x.items()}
    return x


def follow(item,seen,px):
    s=item['s']
    row=px.get(s,{})
    b=px[MARKETS[market(s)][1]]
    ds=list(b)
    d=first_session(s,seen,b)
    if not d:
        return dict(state='待开盘')
    i=ds.index(d)
    if i==0 or d not in row or ds[i-1] not in row:
        return dict(state='缺价')
    gap=pct(row[d][0],row[ds[i-1]][1])
    if abs(gap)>3 or (market(s)=='cn' and row[d][2]==row[d][3]):
        return dict(state='跳过',start=d,gap=gap)
    if len(ds)-i<HOLD:
        return dict(state='跟踪中',start=d,entry=row[d][0])
    tr=simulate([row],ds[i:i+HOLD],market(s))
    return dict(state='到期',**tr) if tr else dict(state='缺价')


def ledger(history,now,chosen,px,stocks):
    history=[r for r in history if (now-datetime.fromisoformat(r['seen'])).days<62]
    local=now.astimezone(SG)
    key=local.date().isoformat()+(' PM' if local.hour>=12 else ' AM')
    clock=local.strftime('%H:%M')
    in_window='06:30'<=clock<'12:00' or clock>='17:30'
    if in_window and not any(r['key']==key for r in history):
        picks=[{k:x[k] for k in ['s','name','weight','price','score','confidence']} for x in chosen]
        top=[dict(s=x['s'],score=x['score'],action=x['action']) for x in sorted(stocks,key=lambda z:-z['score'])[:6]]
        history.insert(0,dict(key=key,seen=now.isoformat(),picks=picks,top=top))
    for r in history:
        for item in r['picks']:
            if item.get('result',{}).get('state') not in ('到期','跳过'):
                item['result']=follow(item,datetime.fromisoformat(r['seen']),px)
        if all(i['result']['state'] in ('到期','跳过') for i in r['picks']):
            r['net']=sum(i['weight']*i['result'].get('net',0)/100 for i in r['picks'])
    return history


def verify(px,feeds,now,old):
    for m,(_,b,*_) in MARKETS.items():
        if len(px.get(b,{}))<80:
            raise ValueError('Missing benchmark '+m)
        d=max(px[b])
        if d<old.get('markets',{}).get(m,{}).get('date','') or (date.fromisoformat(cutoff(m,now))-date.fromisoformat(d)).days>4:
            raise ValueError('Stale benchmark '+m)
        ss=[s for s in STOCKS if market(s)==m]
        if sum(d in px.get(s,{}) for s in ss)<.8*len(ss):
            raise ValueError('Insufficient price coverage '+m)
    if len(feeds)<8 or not any(feeds.values()):
        raise ValueError('No news coverage')


def build(now):
    raw,facts,feeds=collect(now)
    old=read('data.json',{})
    px={s:r for s,(_,r) in raw.items()}
    verify(px,feeds,now,old)
    cached=[]
    for x in old.get('stocks',[]):
        s,f=x['s'],x['facts']
        if f and (s not in facts or facts[s]['date']<f['date']):
            facts[s]=f
            cached.append(s)
    day=now.astimezone(SG).date()
    start=(day-timedelta(days=61)).isoformat()
    news=merge_news(read('news.json',[]),[x for g in feeds.values() for x in g],now)
    groups=clusters(news)
    stories=json.loads(Path('events.json').read_text())
    samples={'hot':[],'normal':[]}
    for story in stories:
        for step in story['steps']:
            step['windows']=[]
            if step['date']<start:
                continue
            for target in step.get('targets',[]):
                w=event_window(px,story['topic'],step,target)
                step['windows'].append(w)
                if w.get('trade') and step['tone']>=0:
                    samples['hot' if w['d0']>=7 else 'normal'].append(w['trade'])
    for g in groups:
        s=g['symbol']
        d=first_session(s,datetime.fromisoformat(g['seen']),px[MARKETS[market(s)][1]])
        if d:
            g['window']=event_window(px,STOCKS[s][2],{'anchor':d},s)
    markets={m:market_view(px,m) for m in MARKETS}
    for m,v in markets.items():
        v['provider']=raw[MARKETS[m][1]][0]
    stocks=[evaluate(s,px,facts,news,stories,groups,markets[market(s)],now) for s in STOCKS]
    for x in stocks:
        x['provider']=raw[x['s']][0] if x['s'] in raw else '缺失'
        if x['action']=='候选' and not all(feeds.get((x['topic'],r)) for r in ('CN','US')):
            x.update(action='观察',why=['主题新闻覆盖不足'],confidence='有限')
    picks=select(stocks)
    history=ledger(read('history.json',[]),now,picks,px,stocks)
    baskets=[dict(topic=t,m=m,members=universe(m,t),history=heatmap(px,m,t,start)) for m in MARKETS for t in TOPICS]
    data=dict(asof=now.isoformat(),start=start,markets=markets,stocks=stocks,topics={k:[v[0],v[4]] for k,v in TOPICS.items()},
              stories=stories,signals=groups,baskets=baskets,study={k:statistics(a) for k,a in samples.items()},
              cached=cached,feeds=len(feeds),news=len(news),facts=len(facts))
    SITE.mkdir(exist_ok=True)
    for name,value in [('data',data),('history',history),('news',news)]:
        (SITE/(name+'.json')).write_text(json.dumps(clean(value),ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    print('quotes',len(px),'fundamentals',len(facts),'feeds',len(feeds),'news',len(news),'candidates',[x['s'] for x in picks])


if __name__=='__main__':
    build(datetime.now(UTC).replace(microsecond=0))
