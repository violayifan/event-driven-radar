"""Cash-secured, independent local paper accounts. One pass per completed session."""
from datetime import datetime
from math import sqrt
from wire import market, POOL, clock
from signals import mean, clip
from industry import budgets

FEE=.002
MODES=('joint','long','short')

def new_account():
    return dict(cash=1.,nav=1.,free=1.,margin=0.,gross=0.,net=0.,fees=0.,positions={},pending=[],log=[],curve=[],exits={},used={},weights={})

def value(p):
    return p['qty']*p['mark']

def mark(book):
    stocks=short=pnl=reserve=maintenance=0.
    for p in book['positions'].values():
        v=value(p)
        if p['side']<0:
            short+=v
            pnl+=p['basis']-v
            reserve+=max(p['basis'],2*v-p['basis'])
            maintenance+=.5*v+max(0,v-p['basis'])
        else:
            stocks+=v
    nav=book['cash']+stocks+pnl
    if nav<=0:
        raise ValueError('Non-positive equity')
    book.update(nav=nav,gross=(stocks+short)/nav,net=(stocks-short)/nav,margin=reserve,
                free=max(0,book['cash']-reserve),alert=book['cash']+1e-10<maintenance)
    for p in book['positions'].values():
        p['weight']=p['side']*value(p)/nav
        p['return']=p['side']*(value(p)/p['basis']-1)

def reason(o):
    return o['op'] in ('买入','加仓','开空')

def order(s,op,why,now,amount=0.,part=1.,x=None):
    instruction=dict(s=s,op=op,why=why,amount=amount,part=part,seen=now.isoformat())
    if x:
        short=op=='开空'
        a=x.risk if short else x.anchor
        instruction.update(atr=x.atr,score=round(x.short if short else x.Q,2),
                           url=a['url'] if a else '',headline=a['title'] if a else '')
    return instruction

def execute(book,o,d,price,status='成交'):
    positions=book['positions']
    s=o['s']
    p=positions.get(s)
    nav=book['nav']
    before=p['qty']*p['side'] if p else 0
    pnl=None
    fee=0.
    if status=='成交':
        if reason(o):
            amount=o['amount']
            fee=amount*FEE
            if not p:
                p=positions[s]=dict(side=-1 if o['op']=='开空' else 1,qty=0.,basis=0.,mark=price,start=d,
                    entry=price,first=amount,atr=o.get('atr',0.),peak=price,low=price,adds=0,age=0,cut=False,
                    streak=0,signal=o['seen'],observe=None,repeat=o['why']=='修复重入',headline=o.get('headline',''),url=o.get('url',''))
                if p['side']==-1:
                    book['used'].setdefault(s,[]).append(o['url'])
            else:
                p['adds']+=1
            p['qty']+=amount/price
            p['basis']+=amount
            book['cash']-=fee+(amount if p['side']>0 else 0)
        else:
            fraction=clip(o['part'])
            basis=p['basis']*fraction
            mv=p['qty']*fraction*price
            fee=FEE*(mv if p['side']<0 else basis)
            pnl=p['side']*(mv-basis)-fee-basis*FEE
            book['cash']+=(basis-mv if p['side']<0 else mv)-fee
            if fraction>=1-1e-10:
                if p['side']>0 and not s.startswith('@'):
                    book['exits'][s]=dict(age=0,price=price,allow=not p['repeat'] and o['why'] not in ('成本保护','公司风险','保证金保护'))
                del positions[s]
            else:
                p['qty']*=1-fraction
                p['basis']*=1-fraction
                p['cut']=True
        book['fees']+=fee
    after=positions[s]['qty']*positions[s]['side'] if s in positions else 0
    book['log'].append(dict(o,date=d,price=price,status=status,before=before,after=after,
                            fromWeight=before*(price or (p and p['mark']) or 0)/nav,
                            toWeight=after*(price or (p and p['mark']) or 0)/nav,fee=fee,pnl=pnl))

def rescale(p,f):
    if abs(f-1.)<1.e-10:
        return
    p['qty']/=f
    for k in ('entry','mark','peak','low'):
        p[k]*=f
    if p['observe']:
        p['observe']['base']*=f
        p['observe']['low']*=f

def settle(book,m,d,candles,prior,groups):
    positions=book['positions']
    for e in book['exits'].values():
        e['age']+=1
    for s,p in positions.items():
        if s.startswith('@') and s in groups:
            rescale(p,groups[s]['prev']/p['mark'])
        elif s in prior:
            rescale(p,prior[s]/p['mark'])
    pending=book['pending']
    book['pending']=[]
    for o in pending:
        s=o['s']
        group=s.startswith('@')
        px=groups[s]['o'] if group and s in groups else candles[s][0] if s in candles else None
        status='成交'
        if clock(m,d,True)<=datetime.fromisoformat(o['seen']):
            status='信号晚于开盘'
        elif px is None or (group and (not groups[s]['coverage'] or (reason(o) and groups[s]['coverage']<.80))):
            status='停牌或缺价'
        elif m=='cn' and not group and s in prior and o['op'] not in ('开空','平空'):
            band=.20 if s.startswith(('sh688','sz30')) else .10
            gap=px/prior[s]-1
            buy=o['op'] in ('买入','加仓','平空')
            if (gap if buy else -gap)>=band-.0051/prior[s]:
                status='涨停受限' if buy else '跌停受限'
        if status!='成交' and not reason(o):
            book['pending'].append(o)
        execute(book,o,d,px,status)
    # One-risk-unit short brackets. Gap losses and ambiguous intraday touches are adverse first.
    for s,p in list(positions.items()):
        if s.startswith('@'):
            if s in groups:
                p['mark']*=groups[s]['c']/groups[s]['prev']
            continue
        if s not in candles:
            continue
        op,c,h,l,_=candles[s]
        p['mark']=c
        p['peak']=max(c,p['peak'])
        p['low']=min(c,p['low'])
        p['age']+=1
        if p['side']<0 and not any(q['s']==s for q in book['pending']):
            distance=clip(2.1*p['atr'],.055,.12)
            loss=p['entry']*(1+distance)
            profit=p['entry']*(1-distance)
            if h>=loss or l<=profit:
                stop=h>=loss and op>profit
                fill=max(op,loss) if stop else profit
                item=order(s,'平空','空头保护' if stop else '空头止盈',datetime.fromisoformat(p['signal']))
                execute(book,item,d,fill)
    mark(book)
    book['curve'].append([d,book['nav']])

def review(m,p,x,weak):
    gain=p['return']
    a=p['atr']
    if x.hard or (x.mild and x.broken and x.fail):
        return 1.,'公司风险'
    if gain<-clip(2.1*a,.055,.12) and not x.m10:
        return 1.,'成本保护'
    best=p['peak']/p['entry']-1
    if best>.25 and x.price/p['peak']-1<-max(.10,3*a) and x.broken:
        return 1.,'移动保护'
    pause=x.r1<0 and x.m10 and x.vr<1 and ((x.rise>0 and not x.warn) or (x.r10>0 and not x.supply))
    collapse=(x.panic and x.broken and x.low) or (x.pressure>=2 and x.broken and x.fail)
    broken=not x.m20 and x.low and x.r3<0
    fade=x.fail and (x.broken or x.pressure>=2 or (x.r1<0 and x.vr>=1.2 and x.L<.45))
    if m=='us':
        failed=weak>.50 and (fade or (gain<0 and x.broken)) and not pause
    else:
        failed=best<.08 and gain<-max(.025,.9*a) and x.fail and (x.pressure>=2 or x.supply or x.low) and not pause
    hit=collapse or broken or failed
    obs=p['observe']
    if obs:
        obs['days']+=1
        obs['weak']=obs['weak']+1 if hit or x.broken else 0
        anchor,unit,low=obs['base'],obs['unit'],obs['low']
        recover=x.m5 and x.r1>0 and (x.L>=.55 or x.step) and (x.price>anchor or x.price/low-1>unit)
        if recover or (x.m10 and x.r3>0 and x.price>=anchor):
            p['observe']=None
            return 0,'修复'
        if x.price/anchor-1<-{'cn':1,'hk':.5,'us':1.5}[m]*unit or (collapse and x.supply and x.price<low):
            return 1.,'回调超限'
        if x.price<=anchor and ((m=='cn' and obs['weak']>=3 and x.r3<0) or (m=='hk' and obs['weak']>=2)
            or (obs['days']>=5 and not x.m10 and x.r3<0 and x.r1<0)):
            return 1.,'弱势延续'
        if m=='us' and x.price<low and (x.supply or x.weak3):
            return 1.,'创新低'
        obs['low']=min(low,x.price)
        return 0,'回调观察'
    if hit:
        intact=x.rise>0 or x.r20>0
        relative=x.share>=.6
        support=sum([x.vr<1.05 and not x.supply,relative,intact,x.T>=45,weak>.50])
        stay=(best>.08 and gain>0 and (intact or relative)) if m!='hk' else (
            (collapse and (x.r1<-1.5*x.vol or weak>.50)) or (failed and support>=2))
        buffer=m!='cn' and gain<=0 and weak>.5 and (relative or x.rise>0) and not x.supply
        if (stay or buffer) and not x.warn:
            p['observe']=dict(base=x.price,low=x.price,unit=clip(x.vol,.018,.07),weak=1,days=0)
            return (.5 if (buffer or m=='hk') and not p['cut'] else 0),'回调观察'
        return 1.,'趋势失效'
    if m!='us' and not p['cut'] and x.share<=.40 and x.broken and x.fail and not pause:
        return .5,'相对走弱'
    return 0,''

def cover(p,x):
    turn=x.m5 and x.r3>0 and x.r1>0 and x.L>=.55
    trend=x.m10 and x.m20 and x.r5>0
    p['streak']=p['streak']+1 if turn or trend else 0
    if x.m5 and x.r1>=x.vol and x.vr>=1.3 and x.L>=.65:
        return '反弹放量'
    if x.level==3 and x.H>=45 and x.anchor['seen']>p['signal'] and (turn or trend):
        return '利好反转'
    if p['low']/p['entry']<.90 and x.price/p['low']-1>max(.045,1.65*p['atr']) and turn:
        return '空头回撤'
    if p['streak']>=2 and not (x.r1>0 and x.vr<1 and not x.m10):
        return '趋势反转'
    return ''

def addition(m,x,p):
    gain=p['return']
    if (p['cut'] or p['observe'] or p['adds']>=2 or gain<=0 or x.warn or x.supply or x.pressure>=2 or
        not (x.m5 and x.r1>0 and max(x.r3,x.r5)>0)):
        return 0
    if m=='cn' and gain<max(.025,x.vol):
        return 0
    if m=='hk':
        if not (x.lead and x.m10 and x.r3>0 and x.L>=.5 and (x.expand or (x.gain and x.U>=.55)) and (x.high10 or x.U>=.55)):
            return 0
        first=gain>=max(.02,.6*x.vol)
        second=gain>=max(.07,1.7*x.vol) and x.high10
    else:
        if not (x.lead or (x.share>=.65 and x.m10) or (x.repeat and x.high10)):
            return 0
        first=(x.long and gain>=.015) or (x.high10 and x.U>.50 and gain>=max(.025,.7*x.vol))
        second=gain>=max(.06,1.4*x.vol) and x.high20 and x.U>=.55
    if not p['adds']:
        return .50 if first else 0
    return .35 if p['age']>=3 and second else 0

def correlation(u,v):
    n=min(len(u),len(v),40)
    if n<20:
        return .5
    a,b=u[-n:],v[-n:]
    ma,mb=mean(a),mean(b)
    norm=sqrt(sum((x-ma)**2 for x in a)*sum((y-mb)**2 for y in b))
    return max(0,sum((x-ma)*(y-mb) for x,y in zip(a,b))/norm) if norm else .5

def reentry(x,e):
    return (e.get('allow') and 1<=e['age']<=15 and x.price>e['price'] and x.T>=45 and not x.warn and not x.panic
            and not x.supply and x.Z>=-.5 and x.Q>=58 and x.m5 and x.m10 and x.m20 and x.r1>0 and x.r3>x.vol
            and x.L>=.55 and (x.P>=.60 or x.high) and (x.expand or (x.gain and x.U>=.55)) and x.U>=.50 and (x.lead or x.repeat))

def fit_cash(orders,available):
    need=sum(o['amount'] for o in orders if reason(o))*(1+FEE)
    factor=min(1.,max(0.,available)/need) if need else 1.
    for o in orders:
        if reason(o):
            o['amount']*=factor
    return max(0.,available-factor*need)

def intents(book,mode,m,active,at):
    pos=book['positions']
    nav=book['nav']
    buys={}
    orders=[]
    delayed={o['s'] for o in book['pending']}
    weak=mean(y.broken for y in active.values())
    breadth=mean(y.m10 for y in active.values())
    peak=max([z[1] for z in book['curve'][-16:]]+([1.] if len(book['curve'])<16 else []))
    for s,x in sorted(active.items()):
        if s in delayed:
            continue
        p=pos.get(s)
        if p and p['side']<0:
            why=cover(p,x)
            if not why and mode=='joint' and x.long:
                why='多头确认'
            if why:
                orders.append(order(s,'平空',why,at))
            continue
        if p:
            part,why=review(m,p,x,weak)
            if part:
                orders.append(order(s,'卖出' if part==1 else '减仓',why,at,part=part))
                continue
            if why:
                continue
            dose=addition(m,x,p)
            if not dose:
                continue
        else:
            recent=book['exits'].get(s,{})
            resume=m=='cn' and reentry(x,recent)
            dose=x.long or (.5 if resume else 0)
            if recent.get('age',3)<3 and not (resume or (x.high10 and x.gain and x.r1>0)):
                dose=0
            short=x.short and x.risk['url'] not in book['used'].get(s,[])
            if mode=='joint' and dose and short:
                continue
            if mode!='long' and short:
                amount=nav*.008/clip(2.1*x.atr,.055,.12)*clip(.8+(x.short-65)/80,.60,1.15)
                orders.append(order(s,'开空','公司利空与价格转弱',at,amount,x=x))
                continue
            if mode=='short' or not dose:
                continue
        unit=.055 if m=='cn' else .22
        budget=nav*unit*clip(1+(x.Q-76)/55,.52,1.32)*clip(.034/x.vol,.5,1.35)*clip(2/x.shock,.6,1.15)*clip(1+.20*x.Z,.65,1.25)
        amount=dose*(min(budget,p['first']) if p else budget)
        why='盈利确认' if p else '修复重入' if not x.long else '持续龙头' if dose==.45 else '缩量企稳' if m=='hk' else '事件与量价确认'
        buys[s]=order(s,'加仓' if p else '买入',why,at,amount,x=x)
    shorts={o['s']:o['amount'] for o in orders if o['op']=='开空'}
    for o in orders:
        if o['op']=='开空':
            s=o['s']
            other=sum(value(q) for k,q in pos.items() if q['side']<0 and POOL[k]['topic']==POOL[s]['topic'])
            other+=sum(v for k,v in shorts.items() if s!=k and POOL[k]['topic']==POOL[s]['topic'])
            o['amount']/=sqrt(1+3*other/nav)
    raw={s:o['amount'] for s,o in buys.items()}
    for s,o in buys.items():
        x=active[s]
        risk=0
        for k in set(raw)|set(pos):
            if k==s or POOL[k]['topic']!=POOL[s]['topic']:
                continue
            v=value(pos[k]) if k in pos and pos[k]['side']>0 else 0.
            corr=correlation(x.r,active[k].r) if k in active else .5
            risk+=(v+raw.get(k,0))*(.25+.75*corr)/nav
        scale=1/sqrt(1+(2 if x.lead else 4)*(.5 if s in pos else 1)*risk)
        if m=='us':
            scale*=clip(1.2-.7*breadth+.15*x.lead,.40,1.30)
        else:
            scale*=clip(1.25-weak,.45,1.15)*clip(1.10-9*(1-nav/peak),.32,1)
        if m!='cn':
            w=((value(pos[s]) if s in pos else 0)+o['amount']*scale)/nav
            scale/=sqrt(1+(w*clip(x.vol/.035,.9,1.7)/(.24 if m=='hk' else .32))**2)
        o['amount']*=scale
        orders.append(o)
    if book.get('alert'):
        orders=[order(s,'平空' if p['side']<0 else '卖出','保证金保护',at) for s,p in pos.items() if s not in delayed]
    fit_cash(orders,book['free'])
    return [o for o in orders if not reason(o) or o['amount']>1e-9]

def schedule(book,ref,mode,m,at,active,groups,month,macro,goals):
    plan=intents(ref,mode,m,active,at)
    ref['pending'].extend(plan)
    ref['log']=[]
    if mode!='short' and month:
        book['weights']=goals
    long_scale,scale=budgets(ref,groups,book['weights'],macro)
    core=[]
    pos=book['positions']
    delayed={o['s'] for o in book['pending']}
    for o in plan:
        s=o['s']
        if s in delayed or (s not in pos and o['op'] in ('加仓','平空','卖出','减仓')) or (s in pos and o['op'] in ('买入','开空')):
            continue
        budget=o['amount']*book['nav']/ref['nav']*(1. if o['op']=='开空' else long_scale)
        core.append(dict(o,amount=budget))
    if book.get('alert'):
        core=[order(s,'平空' if p['side']<0 else '卖出','保证金保护',at) for s,p in pos.items() if s not in delayed]
    available=fit_cash(core,book['free'])
    basket=[]
    if month and mode!='short' and not book.get('alert'):
        for s in sorted(set(goals)|{s for s in pos if s.startswith('@')}):
            if s in delayed:
                continue
            target=book['nav']*goals.get(s,0)*scale
            current=value(pos[s]) if s in pos else 0.
            change=target-current
            if abs(change)<=max(1e-10,.2*max(target,current)):
                continue
            if change>0:
                basket.append(order(s,'加仓' if current else '买入','行业联动月度调整',at,change))
            else:
                basket.append(order(s,'减仓' if target else '卖出','行业联动月度调整',at,part=-change/current))
    fit_cash(basket,available)
    for o in core+basket:
        if reason(o) and o['amount']<1.e-9:
            continue
        s=o['s']
        old=pos[s]['weight'] if s in pos else 0.
        weight=old+(-1 if o['op']=='开空' else 1)*o['amount']/book['nav'] if reason(o) else old*(1-o['part'])
        book['pending'].append(dict(o,fromWeight=old,toWeight=weight))
    for s,p in pos.items():
        if s in ref['positions']:
            p['observe']=dict(ref['positions'][s]['observe']) if ref['positions'][s]['observe'] else None
