"""Local equal-weight proxies. Today's membership is fixed at yesterday's close."""
from datetime import timedelta
from math import sqrt
from statistics import stdev
from wire import POOL, THEMES, clock, market
from signals import clip, mean, visible
from news_rules import quality, support

def sign(x):
    return int(x>0)-int(x<0)

def calculate(m,ds,px):
    out={}
    for t in THEMES:
        symbols=[s for s,v in POOL.items() if v['m']==m and v['topic']==t and not v['watch']]
        if len(symbols)<2:
            continue
        values=[100.]
        rates=[]
        eligible=[]
        breadth=[]
        ticks={}
        for j in range(1,len(ds)):
            d=ds[j]
            prior=ds[j-21:j] if j>=21 else []
            names=[s for s in symbols if prior and all(day in px.get(s,{}) for day in prior)]
            have=[s for s in names if d in px[s]]
            eligible.append(len(names)>=2)
            breadth.append(mean(px[s][d][1]>mean(px[s][a][1] for a in ds[j-19:j+1]) for s in have))
            def move(i):
                return mean(px[s][d][i]/px[s][ds[j-1]][1]-1 if d in px[s] else 0. for s in names) if names else 0.
            opening=values[-1]*(1+move(0))
            rates.append(move(1))
            prev=values[-1]
            values.append(prev*(1+rates[-1]))
            if j<len(ds)-15:
                continue
            c=values[-1]
            r={k:c/values[-k-1]-1 for k in (5,21,63,126,252) if len(values)>k}
            def direction(h):
                return sign(sum(sign(r[k]) for k in h if k in r))
            ticks[d]=dict(o=opening,c=c,prev=prev,rate=rates[-63:],valid=eligible[-1] and sum(eligible[-21:])>=18 and 63 in r,
                coverage=len(have)/max(1,len(names)),vol=clip(stdev(rates[-63:]),.008,.1),above=mean(breadth[-5:]),
                fast=sign(sum(sign(a) for a in [r[21],r[63],mean(values[-5:])-mean(values[-21:])])),
                mid=direction([21,63,126]),trend=direction([21,63,252]),r=r,ma63=mean(values[-63:]),ma21=mean(values[-21:]))
        out[t]=ticks
    return out

def context(world,m,d,at,news,books):
    valid={t:a[d] for t,a in world[m].items() if d in a and a[d]['valid']}
    rows=visible(news,at)
    stats={}
    for t,q in valid.items():
        other=[]
        for k,data in world.items():
            if k==m or t not in data:
                continue
            day=max((a for a in data[t] if timedelta(0)<=at-clock(k,a)<timedelta(days=5)),default=None)
            if day and data[t][day]['valid']:
                y=data[t][day]
                other.append((y['trend']+y['mid'])/2)
        batch=[a for a in rows if a['age']<=30 and t in a['topics'] and not a.get('roles') and not a['comment']]
        firm=support(a for a in batch if a['tone']>0)>=1.5
        failed=firm and q['r'][21]<0 and q['above']<.4 and q['c']<q['ma63']
        outlook=[a for a in batch if a['age']<=7 and a['kind'] in ('价格承压','需求承压')]
        adverse=(any(a['score']>=33 and quality(a)>=.8 for a in batch)
                 or any(quality(a)>=1.2 for a in outlook) or support(outlook)>=1.5
                 or any(t in record for record in books.get('risks',[])[-21:]))
        stats[t]=dict(out=mean(other),firm=firm,bad=failed or adverse,
                      caution=any(quality(a)>=1.2 for a in outlook) or support(outlook)>=1.5)
    def share(test):
        return mean(test(z,stats[t]) for t,z in valid.items())
    bear=(share(lambda q,a:q['r'][63]<0)>.6 and share(lambda q,a:q['above']<.4 and q['r'][21]<0)>.4 and
          share(lambda q,a:q['c']>q['ma21'] and q['r'][5]>0)<.5)
    miss=share(lambda q,a:a['bad'])>=.4 and mean(valid[t]['r'][21]>0 for t,a in stats.items() if a['firm'])<.45
    macro=.25 if share(lambda q,a:a['out']<0)>.5 and (bear or miss) else 1.
    total=sum(1/q['vol'] for q in valid.values())
    targets={}
    for t,q in valid.items():
        if stats[t]['firm'] and q['fast']>0 and q['mid']>0:
            stage=1 if stats[t]['out']>0 and q['above']>.55 and not stats[t]['caution'] else .3
            targets['@'+t]=.4*stage/q['vol']/total
    return macro,targets

def budgets(reference,groups,weights,macro):
    curve=[1.]+[v for _,v in reference['curve']]
    ret=[b/a-1 for a,b in zip(curve,curve[1:])][-63:]
    quiet=sqrt(252*mean(v*v for v in ret[-21:]))
    tail=.35 if len(ret)>=10 and quiet>.24 and curve[-1]<mean(curve[1:][-21:]) else 1.
    if len(ret)<20:
        return macro*tail,1.
    combine=[r+sum(w*groups[s]['rate'][i-len(ret)] for s,w in weights.items() if s in groups)
             for i,r in enumerate(ret)]
    sigma=sqrt(126*(mean(y*y for y in combine)+mean(y*y for y in combine[-21:])))
    scale=clip(.25/max(.04,sigma),.30,1.)
    return macro*tail*scale,scale
