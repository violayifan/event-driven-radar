"""Event windows, matched stock histories and decision gates. All returns in percent."""
from datetime import datetime, date, time, timedelta
from statistics import mean, median
from math import sqrt
from zoneinfo import ZoneInfo
from feeds import SG
from universe import STOCKS, MARKETS, WATCH_ONLY, market, yahoo

HOLD=5
COST=0.40


def pct(v,p):
    return 100*(v/p-1)


def drawdown(path):
    high,worst=path[0],0
    for v in path:
        high=max(high,v)
        worst=min(worst,pct(v,high))
    return worst


def percentile(a,p):
    v=sorted(a)
    i=(len(v)-1)*p
    j=int(i)
    return v[j]+(i-j)*(v[min(j+1,len(v)-1)]-v[j])


def universe(m,t):
    return [s for s in STOCKS if market(s)==m and STOCKS[s][2]==t]


def aligned(row,ds):
    return all(d in row for d in ds)


def curve(rows,ds,start):
    return [mean(pct(r[d][1],r[start][1]) for r in rows) for d in ds]


def state(row,ds):
    closes=[row[d][1] for d in ds[-21:]]
    c=closes[-1]
    ma=mean(closes[-20:])
    vols=[row[d][4] for d in ds[-21:-1]]
    return dict(price=c,d1=pct(c,closes[-2]),d5=pct(c,closes[-6]),d20=pct(c,closes[0]),
                ma=ma,gap=pct(c,ma),high=max(closes[-20:]),room=pct(max(closes[-20:]),c),
                mdd=drawdown(closes),vol=sqrt(mean(pct(b,a)**2 for a,b in zip(closes,closes[1:]))),
                volume=row[ds[-1]][4]/mean(vols) if all(vols) else None)


def market_view(px,m):
    label,bench,name,_,_=MARKETS[m]
    b=px[bench]
    ds=list(b)
    data=state(b,ds)
    rows=[px[s] for s in STOCKS if market(s)==m and s in px and aligned(px[s],ds[-20:])]
    breadth=100*mean(r[ds[-1]][1]>mean(r[d][1] for d in ds[-20:]) for r in rows) if rows else 0
    regime='偏弱' if data['gap']<0 and breadth<45 else '偏强' if data['gap']>=0 and breadth>=55 else '分化'
    return dict(**data,label=label,bench=name,date=ds[-1],regime=regime,breadth=breadth,n=len(rows))


def heatmap(px,m,t,start):
    b=px[MARKETS[m][1]]
    ds=list(b)
    rows=[px.get(s,{}) for s in universe(m,t)]
    line=[]
    for i,d in enumerate(ds):
        if i<5 or d<start or not rows or not all(aligned(r,ds[i-5:i+1]) for r in rows):
            continue
        base=ds[i-5]
        origin=line[0][0] if line else d
        ret=[pct(r[d][1],r[base][1]) for r in rows]
        ref=pct(b[d][1],b[base][1])
        line.append([d,mean(ret),mean(ret)-ref,sum(v>ref for v in ret),curve(rows,[d],origin)[0],pct(b[d][1],b[origin][1])])
    return line


def first_session(s,instant,b):
    zone=ZoneInfo(MARKETS[market(s)][3])
    return next((d for d in b if datetime.combine(date.fromisoformat(d),time(9,30),zone)>instant),None)


def simulate(rows,ds,m):
    if len(ds)!=HOLD or not all(aligned(r,ds) for r in rows):
        return None
    if m=='cn' and any(r[d][2]==r[d][3] for r in rows for d in (ds[0],ds[-1])):
        return None
    entry=[r[ds[0]][0] for r in rows]
    path=[mean(pct(r[d][1],p) for r,p in zip(rows,entry)) for d in ds]
    return dict(start=ds[0],end=ds[-1],entry=entry,net=path[-1]-COST,adverse=min([0]+path)-COST,mdd=drawdown([100]+[100+x for x in path]))


def statistics(trades):
    n=len(trades)
    if not n:
        return dict(n=0)
    ret=[x['net'] for x in trades]
    wins=sum(v>0 for v in ret)
    p,z=wins/n,1.96
    center=(p+z*z/(2*n))/(1+z*z/n)
    half=z*sqrt((p*(1-p)+z*z/(4*n))/n)/(1+z*z/n)
    return dict(n=n,wins=wins,hit=100*p,median=median(ret),low=percentile(ret,.25),high=percentile(ret,.75),
                stress=percentile([x['adverse'] for x in trades],.1),interval=[100*(center-half),100*(center+half)])


def analogues(row,b,m):
    ds=list(b)
    trades=[]
    next_i=20
    for i in range(20,len(ds)-HOLD):
        if i<next_i or not aligned(row,ds[i-20:i+1]):
            continue
        d=ds[i]
        if pct(row[d][1],row[ds[i-5]][1])<=pct(b[d][1],b[ds[i-5]][1]) or row[d][1]<mean(row[t][1] for t in ds[i-19:i+1]):
            continue
        tr=simulate([row],ds[i+1:i+1+HOLD],m)
        if tr:
            trades.append(tr)
            next_i=i+HOLD
    return statistics(trades)


def event_window(px,topic,step,target):
    m=target if target in MARKETS else market(target)
    ss=universe(m,topic) if target in MARKETS else [target]
    b=px[MARKETS[m][1]]
    days=list(b)
    i=next((j for j,d in enumerate(days) if d>=step['anchor']),None)
    result=dict(m=m,members=ss,target=target)
    if i is None:
        return dict(**result,note='等待首个收盘')
    if i<1 or any(s not in px or not aligned(px[s],days[i-1:i+11]) for s in ss):
        return dict(**result,note='窗口缺交易日')
    rows=[px[s] for s in ss]
    first,prev=days[i],days[i-1]
    ds=days[i-1:i+11]
    per=curve(rows,ds,prev)
    ref=curve([b],ds,prev)
    onset=None
    for j in range(max(6,i-5),min(i+11,len(days))):
        d=days[j]
        if any(not aligned(r,days[j-5:j+1]) for r in rows):
            continue
        ret=[pct(r[d][1],r[days[j-1]][1]) for r in rows]
        ex=mean(ret)-pct(b[d][1],b[days[j-1]][1])
        ratio=median(r[d][4]/mean(r[k][4] for k in days[j-5:j]) for r in rows)
        if ex>=3 and mean(v>0 for v in ret)>=.5 and ratio>=1.2:
            onset=dict(date=d,lag=j-i,excess=ex,volume=ratio)
            break
    pre=curve(rows,[prev],days[i-6])[0] if i>=6 and all(aligned(r,days[i-6:i]) for r in rows) else None
    tr=simulate(rows,days[i+1:i+1+HOLD],m)
    if tr:
        tr['excess']=tr['net']-pct(b[tr['end']][1],b[tr['start']][0])
    return dict(**result,date=first,prior=pre,d0=per[1],excess=per[1]-ref[1],onset=onset,path=per,benchmark=ref,days=ds,
                macro=pct(b[first][1],b[days[i-5]][1]) if i>=5 else None,
                toDate=curve(rows,[days[-1]],prev)[0] if all(days[-1] in r for r in rows) else None,
                trade=tr,outcome='已到期' if tr else '未满五日' if len(days)<=i+HOLD else '缺价或一字板',mdd=drawdown([100+x for x in per]))


def clusters(news):
    out=[]
    for s in STOCKS:
        for sign in (-1,1):
            group,last=[],None
            for n in sorted((x for x in news if s in x['hits'] and x['tone']==sign),key=lambda x:x['seen']):
                now=datetime.fromisoformat(n['seen'])
                if last and now<last+timedelta(days=5):
                    continue
                group=[x for x in group if datetime.fromisoformat(x['published'])>=now-timedelta(hours=72)]
                other=next((x for x in group if x['source']!=n['source']),None)
                group.append(n)
                if other:
                    out.append(dict(symbol=s,seen=n['seen'],tone=sign,links=[other,n]))
                    group,last=[],now
    return sorted(out,key=lambda c:c['seen'],reverse=True)


def evaluate(s,px,facts,news,stories,groups,macro,now):
    name,role,t,_=STOCKS[s]
    m=market(s)
    b=px[MARKETS[m][1]]
    days=list(b)
    row=px.get(s)
    f=facts.get(s)
    item=dict(s=s,name=name,role=role,topic=t,m=m,ticker=yahoo(s),facts=f,watch=s in WATCH_ONLY)
    if not row or not aligned(row,days[-21:]):
        return dict(**item,action='数据不足',why=['近 21 个基准交易日不完整'],score=0)
    u=state(row,days)
    rel=u['d5']-macro['d5']
    sim=analogues(row,b,m)
    day=now.astimezone(SG).date()
    recent=[n for n in news if s in n['hits'] and datetime.fromisoformat(n['published'])>=now-timedelta(hours=72)]
    manual=[x for story in stories if story['topic']==t for x in story['steps'] if
            (s in x.get('targets',[]) or m in x.get('targets',[])) and 0<=(day-date.fromisoformat(x['date'])).days<=7]
    direct=[x for x in manual if x['tone']>0 and s in x['targets']]
    group=[x for x in groups if x['symbol']==s and x['tone']>0 and datetime.fromisoformat(x['seen'])>=now-timedelta(hours=72)]
    against=any(x['tone']<0 for x in manual+recent)
    fresh=f and (day-date.fromisoformat(f['date'])).days<=240 and (now-datetime.fromisoformat(f['seen'])).days<=7
    parts=dict(event=30 if direct else 22 if group else 10 if manual or recent else 0,
               financial=(20 if f['margin']>=10 else 12 if f['margin']>0 else 0) if fresh else 0,
               strength=10*(rel>0)+10*(u['gap']>0),flow=10 if .7<=u['volume']<=2 and u['d1']>0 else 0,
               macro={'偏强':10,'分化':5,'偏弱':0}[macro['regime']],sample=10 if sim['n']>=5 and sim['median']>0 else 0)
    score=sum(parts.values())
    hot=u['gap']>=10 or u['d5']>=12 or u['d1']>=7 or u['volume']>=3
    risk=u['mdd']<=-15 or u['vol']>=5 or (sim['n']>=5 and sim['stress']<=-10)
    veto=[]
    if against: veto.append('存在负面线索，需核实')
    if s in WATCH_ONLY: veto.append('间接映射，仅观察')
    if hot: veto.append('短线过热，等量价降温')
    if risk: veto.append('回撤或波动偏高')
    if u['gap']<=0 or rel<=0: veto.append('未站上均线或未跑赢基准')
    if macro['regime']=='偏弱': veto.append('大盘与广度偏弱')
    if not fresh or f['margin']<=0: veto.append('经营亏损或财务数据不足')
    if not direct and not group: veto.append('缺少近期公司催化确认')
    if not parts['sample']: veto.append('强势样本不足或中位收益非正')
    if score<70: veto.append('证据分不足 70')
    action='回避' if against else '仅观察' if s in WATCH_ONLY else '等回调' if hot else '高波动' if risk else '观察' if veto else '候选'
    clue=next((x for x in recent+manual if x['tone']<0),None) if against else (direct[-1] if direct else group[0]['links'][0] if group else manual[-1] if manual else recent[0] if recent else None)
    return dict(**item,**u,score=score,parts=parts,action=action,rel=rel,sim=sim,why=veto or ['通过筛选，开盘跳空超过 3% 则跳过'],
                recent=len(recent),positive=sum(x['tone']>0 for x in recent),negative=sum(x['tone']<0 for x in recent),
                clue={k:clue[k] for k in ('text','url','title') if k in clue} if clue else None,
                risk='高' if risk or hot or against else '中' if u['vol']>=2 else '低',
                confidence='较强' if not veto and direct else '中等' if not against and (direct or group) and score>=55 else '有限')


def select(stocks):
    chosen=[]
    for item in sorted(stocks,key=lambda s:-s['score']):
        if item['action']!='候选':
            continue
        if len(chosen)<3 and all(c['topic']!=item['topic'] for c in chosen):
            chosen.append(item)
            item['weight']=5
        else:
            item['action']='备选'
    return chosen
