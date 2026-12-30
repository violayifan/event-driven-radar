"""Read-only observations for today's watchlist, rolling leadership and event timelines."""
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
import json

from signals import mean
from news_rules import eligible, origin, preferred, support, stock_tone
from wire import MARKETS, THEMES, POOL, SG, clock, market

def movement(row,day,base):
    return row[day][1]/row[base][1]-1

def watchlist(m,active,px,ds):
    bench=px[MARKETS[m][1]]
    last=ds[-1]
    table=[]
    for s,p in POOL.items():
        if p['m']!=m:
            continue
        r=px.get(s,{})
        x=active.get(s)
        stats=dict(s=s,price=r[last][1] if last in r else None)
        if all(d in r for d in ds[-21:]):
            stats.update(r1=movement(r,last,ds[-2]),r5=movement(r,last,ds[-6]),
                relative=movement(r,last,ds[-6])-movement(bench,last,ds[-6]),
                gap=r[last][1]/mean(r[d][1] for d in ds[-20:])-1,turn=r[last][4]/mean(r[d][4] for d in ds[-21:-1]))
        if x:
            stats.update(quality=round(x.Q,1),strength=round(x.S,1),heat=round(x.T,1),short=round(x.short,1),
                         risk=x.warn,leader=x.lead,long=bool(x.long),context=x.context)
        table.append(stats)
    breadth=mean(x.m20 for x in active.values())
    above=bench[last][1]>=mean(bench[d][1] for d in ds[-20:])
    regime='偏强' if above and breadth>=.55 else '偏弱' if not above and breadth<.45 else '分化'
    return dict(stocks=table,bench=MARKETS[m][2],breadth=breadth,regime=regime,
                change=movement(bench,last,ds[-6]))

def members(m,t):
    return [s for s,v in POOL.items() if v['topic']==t and v['m']==m]

def baskets(px,dates,now):
    start=(now.astimezone(SG).date()-timedelta(days=61)).isoformat()
    result=[]
    for m,ds in dates.items():
        b=px[MARKETS[m][1]]
        for t in THEMES:
            names=members(m,t)
            series=[]
            for i,d in enumerate(ds):
                if i<5 or d<start:
                    continue
                base=ds[i-5]
                origin=series[0][0] if series else d
                ready=[s for s in names if origin in px.get(s,{}) and all(k in px[s] for k in ds[i-5:i+1])]
                if not ready:
                    continue
                perf=[movement(px[s],d,base) for s in ready]
                ref=movement(b,d,base)
                series.append([d,mean(perf),mean(perf)-ref,sum(r>ref for r in perf),
                               mean(movement(px[s],d,origin) for s in ready),movement(b,d,origin),len(ready),
                               max(zip(perf,ready))[1],max(perf)])
            result.append(dict(m=m,topic=t,members=names,history=series))
    return result

def window(px,topic,target,anchor):
    m=target if target in MARKETS else market(target)
    names=members(m,topic) if target in MARKETS else [target]
    b=px[MARKETS[m][1]]
    ds=sorted(b)
    i=next((j for j,d in enumerate(ds) if d>=anchor),None)
    out=dict(m=m,target=target)
    if i is None:
        return dict(out,note='等待收盘')
    rows=[px.get(s,{}) for s in names]
    if i<1 or not rows or any(any(d not in r for d in ds[i-1:i+11]) for r in rows):
        return dict(out,note='缺少完整报价')
    for j in range(max(6,i-5),min(i+11,len(ds))):
        if not all(all(d in r for d in ds[j-5:j+1]) for r in rows):
            continue
        change=[movement(r,ds[j],ds[j-1]) for r in rows]
        extra=mean(change)-movement(b,ds[j],ds[j-1])
        ratio=median(r[ds[j]][4]/mean(r[d][4] for d in ds[j-5:j]) for r in rows)
        if extra>=.03 and mean(x>0 for x in change)>=.5 and ratio>=1.2:
            out.update(onset=ds[j],lag=j-i)
            break
    d=ds[i]
    prev=ds[i-1]
    out.update(day=d,first=mean(movement(r,d,prev) for r in rows),
               excess=mean(movement(r,d,prev) for r in rows)-movement(b,d,prev),
               latest=mean(movement(r,ds[-1],prev) for r in rows) if all(ds[-1] in r for r in rows) else None)
    return out

def archive(px,dates,now):
    stories=json.loads(Path('events.json').read_text(encoding='utf-8'))
    for story in stories:
        for step in story['steps']:
            step['windows']=[window(px,story['topic'],target,step.get('anchor',step['date']))
                             for target in step.get('targets',[])]
        story['topics']=sorted({story['topic']}|{POOL[t]['topic'] for step in story['steps'] for t in step.get('targets',[]) if t in POOL})
    # A split or a quote revision must never alter the paper ledger via these display-only summaries.
    return dict(stories=stories,baskets=baskets(px,dates,now))

def clusters(rows):
    groups={}
    result=[]
    for x in sorted(rows,key=lambda r:r['seen']):
        if not x['tone'] or not eligible(x):
            continue
        seen=datetime.fromisoformat(x['seen'])
        cut=seen-timedelta(hours=72)
        if datetime.fromisoformat(x['published'])<cut:
            continue
        for s in x['hits']:
            if stock_tone(x,s)!=x['tone']:
                continue
            g=groups.setdefault((s,x['tone']),dict(last=None,rows=[]))
            if g['last'] and seen<g['last']+timedelta(days=5):
                continue
            g['rows']=[a for a in g['rows'] if datetime.fromisoformat(a['published'])>=cut]
            current=preferred(x,seen)
            other=next((a for a in g['rows'] if origin(preferred(a,seen))!=origin(current)
                        and support([preferred(a,seen),current])>=1.5),None)
            g['rows'].append(x)
            if other:
                g['last']=seen
                g['rows']=[]
                result.append(dict(s=s,seen=x['seen'],tone=x['tone'],links=[
                    {k:a[k] for k in ('url','title','source','published')} for a in (other,x)]))
    return list(reversed(result))

def reactions(px,dates,rows):
    windows={}
    for a in clusters(rows):
        s=a['s']
        m=market(s)
        start=next((d for d in dates[m] if clock(m,d,True)>datetime.fromisoformat(a['seen'])),None)
        if start:
            windows[s+a['seen']]=window(px,POOL[s]['topic'],s,start)
    return windows
