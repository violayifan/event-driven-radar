"""Daily inputs, locked response score, regional long entries and independent short signals."""
from datetime import datetime, timedelta
from statistics import fmean, stdev
from math import sqrt, log
from types import SimpleNamespace
import re

from wire import POOL, LINK, SG, clock, market
from news_rules import preferred, quality, origin, support, eligible, stock_tone

def clip(x,a=0,b=1):
    return min(b,max(a,x))

def mean(seq):
    a=list(seq)
    return fmean(a) if a else 0.

def rank(v,peers,n=2):
    return (sum(t<v for t in peers)+(1+peers.count(v))/2)/len(peers) if len(peers)>=n else .5

def visible(rows,at):
    result=[]
    for r in rows:
        stamp=max(datetime.fromisoformat(r[k]) for k in ('seen','published'))
        age=(at-stamp).total_seconds()/86400
        if 0<=age<=40 and eligible(r):
            best=preferred(r,at)
            result.append(dict(r,weight=quality(best),origin=best.get('origin',best['source']),
                               age=age,day=stamp.astimezone(SG).date().isoformat()))
    return result

def impact(s,rows):
    """Seven-day balance for this listing. A negative outlook is not an executable short."""
    votes={}
    for r in rows:
        if r['age']>=7 or not r['tone'] or r['comment']:
            continue
        sign=stock_tone(r,s)
        if s not in r['hits'] or not sign:
            continue
        key=origin(r),r['day'],r['kind'],sign
        strength=quality(r)*(1-r['age']/7)*(1 if r['direct'] and sign==r['tone'] else .5)
        votes[key]=max(strength,votes.get(key,0))
    positive=sum(v for k,v in votes.items() if k[-1]>0)
    negative=sum(v for k,v in votes.items() if k[-1]<0)
    return round(positive-negative,2),negative

def evidence(s,rows):
    p=POOL[s]
    def layer(r):
        if s in r['hits']:
            return 3 if r['direct'] else 2
        if p['topic'] not in r['topics']:
            return 0
        if p['role'] in LINK and re.search(LINK[p['role']],r['title'],re.I):
            return 2
        return int(p['role'] in ('model','security','compute','quantum','foundry','cloud','robot','exchange','equipment') and
                   any(POOL[a]['role']==p['role'] for a in r['hits']))
    candidates=[dict(r,layer=layer(r)) for r in rows if r['tone']>0 and stock_tone(r,s)>0 and p['topic'] in r['topics'] and not r['comment']]
    votes={}
    for r in sorted(candidates,key=lambda r:(-quality(r),r['age'])):
        votes.setdefault((r['day'],r['layer'],r['kind'],tuple(r['hits'])),r)
    good=[r for r in votes.values() if r['layer'] and r['age']<=10]
    yes=[r for r in good if r['layer']>1]
    if not yes and len({tuple(r['hits']) for r in good})>=2 and support(good)>=1.5:
        yes=good
    days=lambda a:len({r['day'] for r in a})
    sources=lambda a:len({origin(r) for r in a})
    heat=level=temp=fresh=0
    anchor=None
    _,negative=impact(s,rows)
    if yes:
        anchor=max(yes,key=lambda r:(12*r['layer']+5*r['hard'])*quality(r)-3*r['age'])
        level=anchor['layer']
        fresh=sum(r['age']<=3 for r in yes)
        previous=sum(r['layer']>0 and r['age']>10 for r in votes.values())
        raw=([0,11,25,40][level]+10*anchor['hard']+max(0,18-2.5*anchor['age'])+
             min(14,7*(days(yes)-1))+min(10,5*(sources(yes)-1))+6*(len(yes)>max(1,previous/3))+min(6,2*fresh))
        temp=heat=clip(raw*quality(anchor)-min(20,10*negative),0,100)
    else:
        near=[r for r in candidates if r['age']<=7]
        if days(near)>=2 and support(near)>=1.5 and min(r['age'] for r in near)<=3:
            anchor=max(near,key=lambda r:quality(r)-r['age']/10)
            raw=24+min(16,4*sources(near))+min(15,3*days(near))+6*any(r['hard'] for r in near)+5*(anchor['age']<=1)
            temp=clip(raw*support(near)/sources(near)-min(20,10*negative),0,100)
    bad=[r for r in rows if r['tone']<0 and r['direct'] and s in r['hits'] and r['age']<=7]
    warn=[r for r in bad if r['age']<=5]
    if not any(quality(r)>=.8 for r in warn) and support(warn)<1.5:
        warn=[]
    hard=any(r['score']!=18 for r in warn)
    return SimpleNamespace(T=temp,H=heat,level=level,age=anchor['age'] if anchor else 10,anchor=anchor,
                           context=bool(temp and not level),fresh=fresh>0,hard=hard,mild=bool(warn) and not hard,
                           bad=[r for r in bad if r['score']],warn=bool(warn))

def readings(bars):
    c=[b[1] for b in bars]
    r=[b/a-1 for a,b in zip(c,c[1:])]
    o,p,h,l,v=bars[-1]
    short=sqrt(mean(y*y for y in r[-20:]))
    vol=clip(sqrt((short**2+(stdev(r[-60:]) if len(r)>=45 else short)**2)/2),.012,.12)
    atr=clip(mean(max(b[2]-b[3],abs(b[2]-prev),abs(b[3]-prev)) for b,prev in zip(bars[-14:],c[-15:-1]))/p,.018,.18)
    daily=[p/c[-k-1]-1 if len(c)>k else 0. for k in (1,2,3,5,10,20,60)]
    a,b,d,e,f,g,i=daily
    ma5,ma10,ma20=[mean(c[-k:]) for k in (5,10,20)]
    m5,m10,m20=p>ma5,p>ma10,p>ma20
    rise=ma20/mean(c[-25:-5])-1 if len(c)>=25 else 0.
    vr=v/mean(x[4] for x in bars[-21:-1])
    loc=(p-l)/(h-l) if h>l else .5
    up=sum(x[4] for x,y in zip(bars[-10:],r[-10:]) if y>0)/sum(x[4] for x in bars[-10:])
    high5,high10,high20=[p>max(c[-k-1:-1]) for k in (5,10,20)]
    low=p<min(c[-6:-1])
    wash=min(c[j]/max(c[max(0,j-19):j+1])-1 for j in range(len(c)-11,len(c)-1))
    dd=min(c[j]/max(c[-21:j+1])-1 for j in range(len(c)-21,len(c)))
    strength=(.45*d/sqrt(3)+.35*e/sqrt(5)+.2*g/sqrt(20))/vol
    speed=.55*strength+.45*clip(g/vol/sqrt(20),-3,3)
    pulse=(.5*e/sqrt(5)+.3*g/sqrt(20)+.2*d/sqrt(3))/vol
    gain=m5 and d>0 and e>0
    step=a>.5*vol and m5 and loc>=.6
    expansion=high5 and d>.75*vol
    liquid=a>0 and vr>=1 and loc>=.60
    support=ma5>ma10 and m20 and g>0 and up>=.50
    steady=rise>0 and gain and up>=.52 and sum(c[j]>mean(c[j-9:j+1]) for j in range(len(c)-10,len(c)))>=7
    shape=min(80,8*m5+5*m10+5*m20+6*(d>0)+5*(e>0)+5*(g>0)+4*(rise>0)+5*expansion+
              5*high10+4*liquid+5*(up>=.55)+4*step+4*(loc>=.55)+15*clip(strength/2))
    return SimpleNamespace(price=p,vol=vol,atr=atr,r=r[-40:],r1=a,r2=b,r3=d,r5=e,r10=f,r20=g,r60=i,
        ma10=ma10,ma20=ma20,m5=m5,m10=m10,m20=m20,rise=rise,vr=vr,L=loc,U=up,high5=high5,high10=high10,
        high20=high20,low=low,wash=wash,dd=dd,draw=p/max(c[-21:-1])-1,speed=speed,pulse=pulse,
        gain=gain,step=step,expand=expansion,liquid=liquid,support=support,steady=steady,shape=shape,
        supply=a<-.70*vol and loc<.38 and vr>=1.18,panic=a<-vol and loc<.40 and vr>=1.35,
        body=(p/o-1)/vol,intra=(p/o-1)/vol>.4 and loc>=.65,broken=not m10 and e<0,fail=not m5 and d<0,
        reclaim=(m5 and c[-2]<=mean(c[-6:-1])) or (m20 and c[-2]<=mean(c[-21:-1])),
        repair=wash<=-.08 and (wash<=-.10 or wash<=-3*vol),
        shock=clip(-min(r[-20:])/vol,.5,5),rising=sum(y>0 for y in r[-5:]),
        weak3=all(c[j]<min(mean(c[j-9:j+1]),mean(c[max(0,j-19):j+1])) and c[j]<c[j-3] for j in range(len(c)-3,len(c))))

# Frozen before 2024-12-26. Standardization is folded into these 33 slopes and intercept.
BETA=(.03340198606,.08077414557,.00431235020,.00323348585,.08595855345,-.13759028486,
      .23925061141,.22178447044,.05370247821,-.15380709024,-.08206347336,-.95131263358,
      .18362422338,-.14604566446,.46861860444,.15046335970,.99268179642,-.19342086947,
      .01097946517,.42132791449,.14018270943,-.01935958399,-.02670455546,.79926992271,
      .20248152408,-.00886000378,.05370247821,-.07422537040,.21674467317,-.01033975565,
      1.34101643073,.55948514185,.09968876392)

def prior(x,breadth,industry):
    v=x.vol
    mom=[clip(getattr(x,'r'+str(k))/v/sqrt(k),-3,3) for k in (1,3,5,10,20,60)]
    bounce=clip(-x.wash/v,0,8)
    gap=clip((x.price/x.ma20-1)/v,-4,4)
    turn=log(clip(x.vr,.15,5))
    values=mom+[clip(mom[0]-x.body,-3,3),clip(x.draw/v,-6,2),bounce,clip(x.rise/v,-3,3),gap,log(v),
        x.L,turn,x.U,x.rising,x.pressure,x.share,x.T,x.level==3,x.context,x.age,x.fresh,x.repeat,
        mom[0]*turn,mom[1]-mom[4],bounce*x.m5,x.support,mom[2]*x.share,max(gap,0)*log(v),breadth,industry,breadth*mom[0]]
    return clip(-7.042808717337029+sum(a*b for a,b in zip(BETA,values)),-2,2)

def momentum(x,history):
    raw=clip(.88*x.shape+.21*x.H+6*(x.level==3)+6*x.steady+4*x.support-12*x.supply-22*x.warn,0,100)
    ema=.5*raw+.5*history[-1][0] if history else raw
    x.S=round(.68*raw+.32*ema,5)
    prev=sorted(h[1] for h in history[-40:])
    j=.9*(len(prev)-1)
    x.high=len(prev)>=15 and x.S>=prev[int(j)]+(j-int(j))*(prev[int(j)+1]-prev[int(j)])
    history.append([ema,x.S,x.high,x.supply,x.r1<0 and x.vr>=1.2 and x.L<.45])
    del history[:-40]
    x.repeat=sum(h[2] for h in history[-3:])>=2
    x.pressure=sum(h[3] for h in history[-5:])
    x.down=sum(h[4] for h in history[-3:])

def short_signal(x):
    x.short=0
    if not x.bad:
        return
    r=max(x.bad,key=lambda n:n['score']*quality(n)-1.5*n['age'])
    pubs=len({origin(a) for a in x.bad})
    if (r['score']<33 or quality(r)<.8) and support(x.bad)<1.5:
        return
    if x.level==3 and x.H>=45 and x.age<min(a['age'] for a in x.bad):
        return
    if x.r1<=-max(.1,2.5*x.vol) or x.r5<=-max(.2,4*x.vol):
        return
    news=min(50,quality(r)*(r['score']+max(0,5-r['age']))+min(6,3*(pubs-1))+min(4,len(x.bad)-1))
    red=x.r1<0
    price=(8*(not x.m5)+8*(not x.m10)+6*(not x.m20)+5*(x.r3<0)+4*(x.r5<0)+5*x.low+
           4*red+4*(x.L<=.45)+3*(red and x.vr>=1.15)+3*(x.P<=.50))
    if price>=24 and news+price>=65 and not x.m5 and min(x.r3,x.r5)<0 and (red or x.low):
        x.short=round(min(100,news+price),4)
        x.risk=r

def long_signal(m,x):
    if x.hard or x.panic or x.T<45 or not x.anchor:
        return 0
    v=x.vol
    up=x.m5 and x.r1>0
    if m=='hk':
        if x.mild or x.T<46 or x.C<38 or x.Q<34:
            return 0
        if up and x.r1<.9*v and x.vr<.95 and x.r5<=2*v and x.r20<=4*v:
            return 1
        return .45 if x.level>=2 and x.T>=60 and x.lead and x.high5 and x.vr>=1.10 and x.L>=.55 and x.r1>0 and x.Q>=66 and x.Z>=0 else 0
    if m=='us' and not x.warn and x.T>=58 and x.C>=80 and x.Z>=0 and up and x.gain and x.m20 and x.lead and x.high and x.repeat and x.U>=.55 and x.vr>=1 and x.L>=.55:
        extra=.45
    else:
        extra=0
    if x.C<64 or x.Q<54 or (not x.level and not (x.focus and (x.U>=.52 or x.repeat or x.liquid))):
        return extra
    if x.mild and not (x.liquid and x.m5 and x.vr>=1.25 and x.Z>=0 and x.L>=.65):
        return extra
    repair=x.repair and up and x.r2>v and x.L>=.55
    confirm=x.gain and up and x.m10 and x.U>=.6 and x.vr>=.95 and x.L>=.55
    repeat=x.H>=48 and x.S>=72 and x.Z>=0 and x.repeat and (repair or confirm)
    burst=x.m5 and x.intra and x.r1>v and x.vr>=1.25 and (x.repair or x.dd<-.12 or x.reclaim or x.expand or (x.repeat and x.r3>v))
    launch=burst and x.T>=48 and x.C>=72 and x.Z>=-.5 and (x.level or (x.focus and (x.repeat or x.liquid)))
    ok=not x.warn and (repeat or launch)
    if m=='us':
        ok=(ok or (burst and (x.age<=3 or x.T>=60) and x.Z>=-.5)) and x.r60<=.12
        if (x.r5>2*v or x.r20>4*v) and x.Z<.25:
            ok=False
    return 1 if ok else extra

def screen(m,ds,px,news,at,histories):
    active={}
    latest=visible(news,at)
    daily={}
    for s,p in POOL.items():
        if p['m']!=m or p['watch'] or s not in px:
            continue
        hist=histories.setdefault(s,[])
        for i in (range(max(20,len(ds)-48),len(ds)) if not hist else [len(ds)-1]):
            candles=[px[s].get(d) for d in ds[max(0,i-60):i+1]]
            if not all(candles[-21:]):
                continue
            x=readings([b for b in candles if b])
            if i!=len(ds)-1 and i not in daily:
                daily[i]=visible(news,clock(m,ds[i]))
            rows=latest if i==len(ds)-1 else daily[i]
            x.__dict__.update(vars(evidence(s,rows)))
            momentum(x,hist)
            if i==len(ds)-1:
                active[s]=x
    for s,x in active.items():
        peers=[a for k,a in active.items() if POOL[k]['topic']==POOL[s]['topic']]
        x.P=rank(x.pulse,[y.pulse for y in peers])
        x.share=rank(x.speed,[y.speed for y in peers],3)
        x.focus=x.share>=.66 or x.high
        x.C=clip(x.S+(.14*x.T-4 if x.context else 0)+5*x.focus+5*x.intra+3*x.repeat-5*x.down,0,100)
        x.Z=prior(x,mean(y.m20 for y in active.values()),mean(y.m5 for y in peers))
        x.lead=(x.P>=.67 and x.m10 and x.r5>0) or (x.high20 and x.gain and x.m20)
        x.Q=clip(.47*x.S+.16*x.T+8*[.35,.55,.75,1][x.level]+9*x.P+6*x.U+5*x.repeat+6*x.Z+
                 4*x.lead+4*(x.L>=.55)-7*x.mild-8*x.supply,0,100)
        x.long=long_signal(m,x)
        short_signal(x)
    return active
