"""Deterministic publication and execution cases, no external requests."""
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
import json

from live import POLICY, advance, validate, view
from wire import UTC, POOL, MARKETS, WATCH_ONLY, classify, merge, clock, market
from signals import visible, short_signal, screen
from paper import new_account, order, settle, schedule, fit_cash, FEE, review

NOW=datetime(2026,12,28,22,tzinfo=UTC)
DAY='2026-12-29'
S='usNVDA.OQ'

def story(title):
    return classify(dict(title=title,source='Market',url='https://news.google.com/example',topic='chips',
                         seen=NOW.isoformat(),published=(NOW-timedelta(hours=2)).isoformat()))

def action(op,amount=0.,s=S,part=1.):
    o=order(s,op,'模拟',NOW,amount,part)
    o.update(atr=.04,url='https://news.google.com/example')
    return o

def fill(b,o,bar,price=100.,s=S,day=DAY):
    b['pending'].append(o)
    settle(b,market(s),day,{s:bar} if bar else {},{s:price},{})

class Paper(TestCase):
    def test_universe(self):
        self.assertEqual([sum(x['m']==m for x in POOL.values()) for m in ('cn','hk','us')],[41,22,50])
        self.assertEqual({s for s in POOL if POOL[s]['watch']},set(WATCH_ONLY))
        self.assertNotEqual(POOL[S]['topic'],POOL['usMU.OQ']['topic'])

    def test_visibility_and_first_seen(self):
        a=story('NVIDIA cuts guidance')
        b=dict(a,title='NVIDIA cuts guidance!',seen=(NOW+timedelta(hours=1)).isoformat())
        self.assertEqual(merge([a],[b],NOW+timedelta(hours=2)),[a])
        self.assertEqual(visible([a],NOW-timedelta(seconds=1)),[])
        self.assertEqual(visible([a],NOW)[0]['age'],0)
        self.assertEqual(a['score'],36)
        self.assertEqual(story('NVIDIA launches a GPU')['tone'],1)
        self.assertEqual(story('NVIDIA denies delays')['tone'],0)
        self.assertEqual(story('CXMT Removed From US Blacklist, Micron Falls 6% Intraday')['score'],0)
        self.assertEqual(story('Microsoft reports on NVIDIA outage')['score'],0)
        self.assertEqual(set(story('中芯国际中标')['hits']),{'hk00981','sh688981'})

    def test_pnl_and_changes(self):
        b=new_account()
        fill(b,action('买入',.2),(100,105,106,98,10))
        self.assertAlmostEqual(b['nav'],1.0096)
        fill(b,action('加仓',.11),(110,110,111,109,10),105,day='2026-12-30')
        self.assertAlmostEqual(b['positions'][S]['qty'],.003)
        fill(b,action('减仓',part=.5),(120,118,121,117,10),110,day='2026-12-31')
        self.assertAlmostEqual(b['positions'][S]['qty'],.0015)
        fill(b,action('卖出'),(100,100,100,100,10),118,day='2027-01-04')
        self.assertAlmostEqual(b['nav'],1.02-.31*.004)
        self.assertAlmostEqual(sum(o['pnl'] or 0 for o in b['log']),b['nav']-1)
        self.assertEqual([o['op'] for o in b['log']],['买入','加仓','减仓','卖出'])

    def test_short_oco(self):
        for high,low,stop in [(102,89,91.6),(110,90,108.4)]:
            b=new_account()
            fill(b,action('开空',.2),(100,98,high,low,100))
            self.assertFalse(b['positions'])
            self.assertAlmostEqual(b['log'][-1]['price'],stop)
            self.assertAlmostEqual(b['nav'],1+.2*(1-stop/100)-.2*FEE*(1+stop/100))

    def test_margin_and_no_spending_future_sales(self):
        b=new_account()
        fill(b,action('开空',.4),(100,103,106,98,100))
        self.assertAlmostEqual(b['margin'],.424)
        orders=[action('平空'),action('买入',.75),action('开空',.75)]
        fit_cash(orders,b['free'])
        self.assertAlmostEqual(sum(x['amount'] for x in orders)*(1+FEE),b['free'])
        self.assertAlmostEqual(orders[1]['amount'],orders[2]['amount'])

    def test_late_signal_and_restricted_trade(self):
        b=new_account()
        late=dict(action('买入',.2),seen=clock('us',DAY,True).isoformat())
        fill(b,late,(100,101,102,99,1))
        self.assertFalse(b['positions'])
        self.assertEqual(b['log'][0]['status'],'信号晚于开盘')
        s='sh600011'
        fill(b,action('买入',.1,s),(110,110,110,110,5),s=s)
        self.assertEqual(b['log'][-1]['status'],'涨停受限')
        self.assertFalse(b['positions'])
        fill(b,action('买入',.1,s),(100,99,101,99,2),s=s,day='2026-12-30')
        fill(b,action('卖出',s=s),None,99,s,'2026-12-31')
        self.assertEqual(len(b['pending']),1)
        settle(b,'cn','2027-01-04',{s:(100,99,100,98,10)},{s:99},{})
        self.assertFalse(b['positions'])
        self.assertFalse(b['pending'])

    def test_adjustment(self):
        b=new_account()
        fill(b,action('买入',.2),(100,100,102,98,10))
        settle(b,'us','2026-12-30',{S:(50,50,51,49,10)},{S:50},{})
        self.assertAlmostEqual(b['nav'],1-.2*FEE)
        self.assertAlmostEqual(b['positions'][S]['qty'],.004)

    def test_monthly_overlay_no_industry_short(self):
        for mode in ('short','joint','long'):
            b,r=new_account(),new_account()
            schedule(b,r,mode,'us',NOW,{}, {},False,1.,{'@chips':.2})
            self.assertFalse(b['pending'])
            schedule(b,r,mode,'us',NOW,{}, {},True,1.,{'@chips':.2})
            self.assertEqual(len(b['pending']),int(mode!='short'))
            if mode!='short':
                settle(b,'us',DAY,{}, {},{'@chips':dict(c=110,prev=100,o=100,coverage=1.)})
                self.assertAlmostEqual(b['nav'],1+.02-.2*FEE)

    def test_short_confirmation(self):
        x=SimpleNamespace(bad=[dict(story('NVIDIA cuts guidance'),age=0)],level=0,H=0,r1=-.03,r3=-.04,r5=-.06,
            vol=.025,m5=False,m10=False,m20=False,L=.2,vr=1.5,low=True,P=.3)
        short_signal(x)
        self.assertGreaterEqual(x.short,65)
        x.r1=-.14
        short_signal(x)
        self.assertEqual(x.short,0)

    def test_repair_does_not_sell_on_first_pullback(self):
        b=new_account()
        fill(b,action('买入',.2),(100,110,115,99,10))
        p=b['positions'][S]
        x=SimpleNamespace(hard=False,mild=False,warn=False,broken=True,fail=True,m10=False,r1=-.025,r3=-.03,
             rise=.02,r10=0.,vr=.8,supply=False,pressure=0,low=True,m20=False,panic=False,down=0,L=.4,
             vol=.03,share=.8,T=60,price=110,m5=False,step=False,weak3=False)
        self.assertEqual(review('us',p,x,.6),(0,'回调观察'))
        x.price=114;x.m5=True;x.r1=.035;x.L=.7
        self.assertEqual(review('us',p,x,.3),(0,'修复'))
        x.hard=True
        self.assertEqual(review('us',p,x,.3),(1.,'公司风险'))

    def test_retry_does_not_change_existing_books(self):
        days=[(NOW.date()-timedelta(days=j)).isoformat() for j in range(139,-1,-1)]
        prices={d:(100,100,101,99,100) for d in days}
        raw={s:('fixture',prices) for s in list(POOL)+[v[1] for v in MARKETS.values()]}
        state=dict(markets={},start=NOW.isoformat(),policy=POLICY)
        with patch('live.screen',return_value={}):
            advance(state,raw,[],NOW)
            frozen=json.dumps(state)
            advance(state,raw,[story('NVIDIA launches a GPU')],NOW+timedelta(minutes=5))
            self.assertEqual(json.dumps(state),frozen)
        out=view(state,[],{},NOW)
        self.assertEqual(sum(len(m['books']) for m in out['markets'].values()),9)
        self.assertNotIn('references',out['markets']['us'])
        with self.assertRaises(ValueError):
            validate(raw,state,NOW-timedelta(days=1))
