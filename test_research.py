from datetime import datetime, timedelta
from unittest import TestCase
from feeds import cutoff, merge_news, UTC
from research import (drawdown, simulate, first_session, clusters, select, statistics,
                      event_window, evaluate, heatmap, market_view, analogues)
from build import verify, ledger

NOW = datetime(2026, 12, 26, 7, tzinfo=UTC)
SYMBOL = 'usANT.OQ'
DAYS = [(NOW.date()-timedelta(days=x)).isoformat() for x in range(95,1,-1)
        if (NOW.date()-timedelta(days=x)).weekday()<5]


def candles(slope=0):
    return {d:(100+i*slope,101+i*slope,102+i*slope,99+i*slope,100) for i,d in enumerate(DAYS)}


def article(source,title,hours):
    t=(NOW-timedelta(hours=hours)).isoformat()
    return dict(source=source,title=title,topic='models',published=t,seen=t,
                hits=[SYMBOL],tone=1,url='https://example.org')


class Research(TestCase):
    def setUp(self):
        self.row=candles(1)
        self.b=candles()
        self.px={SYMBOL:self.row,'usSPY.AM':self.b}

    def test_cutoff_across_timezones(self):
        now=datetime(2026,12,24,8,tzinfo=UTC)
        self.assertEqual(cutoff('cn',now),'2026-12-24')
        self.assertEqual(cutoff('hk',now),'2026-12-23')
        self.assertEqual(cutoff('us',now),'2026-12-23')

    def test_first_session_excludes_existing_open(self):
        t=datetime(2026,12,23,14,30,tzinfo=UTC)
        self.assertEqual(first_session(SYMBOL,t,self.b),'2026-12-24')
        self.assertIsNone(first_session(SYMBOL,NOW,self.b))

    def test_next_open_and_cost(self):
        w=event_window(self.px,'models',{'anchor':DAYS[29]},SYMBOL)
        self.assertEqual(w['trade']['start'],DAYS[30])
        self.assertAlmostEqual(w['trade']['net'],100*(135/130-1)-.4)
        self.assertAlmostEqual(w['prior'],100*(129/124-1))

    def test_incomplete_window_and_pre_listing(self):
        self.assertIsNone(event_window(self.px,'models',{'anchor':DAYS[-5]},SYMBOL)['trade'])
        self.assertIn('note',event_window(self.px,'models',{'anchor':'2026-12-25'},SYMBOL))
        self.px[SYMBOL]=dict(list(self.row.items())[40:])
        self.assertIn('note',event_window(self.px,'models',{'anchor':DAYS[20]},SYMBOL))

    def test_missing_session_no_filling(self):
        del self.row[DAYS[-2]]
        s=evaluate(SYMBOL,self.px,{},[],[],[],{},NOW)
        self.assertEqual(s['action'],'数据不足')
        self.assertEqual(heatmap(self.px,'us','models',DAYS[0])[-1][0],DAYS[-3])

    def test_no_one_price_fill(self):
        self.row[DAYS[1]]=(10,10,10,10,100)
        self.assertIsNone(simulate([self.row],DAYS[1:6],'cn'))

    def test_no_lookahead_in_rolling_ranking(self):
        a=heatmap(self.px,'us','models',DAYS[0])
        self.row[DAYS[-1]]=(100,300,300,99,100)
        b=heatmap(self.px,'us','models',DAYS[0])
        self.assertEqual(a[:-1],b[:-1])
        self.assertEqual(a[0][4],0)

    def test_drawdown_and_nonoverlap(self):
        self.assertAlmostEqual(drawdown([100,120,90,110]),-25)
        self.assertEqual(analogues(self.row,self.b,'us')['n'],(len(DAYS)-21)//5)
        self.assertEqual(statistics([]),{'n':0})

    def test_multi_source_and_dedup(self):
        a,b,c=article('A','one!',5),article('B','ONE',4),article('B','two',2)
        merged=merge_news([a],[b,c],NOW)
        self.assertEqual(len(merged),2)
        self.assertEqual(clusters(merged)[0]['seen'],c['seen'])
        self.assertFalse(clusters([a,article('A','two',2)]))
        self.assertFalse(clusters([a,article('B','three',90)]))

    def test_overheat_and_risk_veto(self):
        facts={SYMBOL:dict(date='2026-09-30',seen=NOW.isoformat(),margin=12)}
        step=dict(date='2026-12-24',targets=[SYMBOL],tone=1)
        stories=[dict(topic='models',steps=[step])]
        macro=market_view(self.px,'us')
        def run():
            return evaluate(SYMBOL,self.px,facts,[],stories,[],macro,NOW)
        self.assertEqual(run()['action'],'候选')
        self.row[DAYS[-1]]=(200,205,210,199,130)
        self.assertEqual(run()['action'],'等回调')
        step['tone']=-1
        self.assertEqual(run()['action'],'回避')

    def test_selection_limit(self):
        stocks=[dict(action='候选',topic=t,score=93-i) for i,t in enumerate('aabcd')]
        picks=select(stocks)
        self.assertEqual([x['topic'] for x in picks],list('abc'))
        self.assertEqual(sum(x['weight'] for x in picks),15)

    def test_snapshot_freezes_and_skips_gap(self):
        t=datetime.fromisoformat(DAYS[-7]+'T02:00:00+00:00')
        pick=dict(s=SYMBOL,name='test',weight=5,score=80,price=120,confidence='中等',action='候选')
        self.row[DAYS[-7]]=(200,202,203,199,200)
        h=ledger([],t,[pick],self.px,[pick])
        self.assertEqual(h[0]['picks'][0]['result']['state'],'跳过')
        self.assertEqual(ledger(h,t+timedelta(minutes=3),[],self.px,[])[0]['picks'][0]['score'],80)

    def test_no_publish_with_missing_benchmark(self):
        with self.assertRaises(ValueError):
            verify(self.px,{},NOW,{})


    def test_repeated_news_preserves_first_observation(self):
        first=article('A','Launch: Model-X',2)
        again=dict(first,title='LAUNCH model x',seen=NOW.isoformat(),source='B')
        merged=merge_news([first],[again],NOW)
        self.assertEqual(merged,[first])
        self.assertFalse(clusters(merged))

    def test_close_and_delay_at_each_exchange(self):
        for m,hour in [('cn',7),('hk',8),('us',21)]:
            instant=datetime(2026,12,23,hour,30,tzinfo=UTC)
            with self.subTest(market=m):
                self.assertEqual(cutoff(m,instant-timedelta(seconds=1)),'2026-12-22')
                self.assertEqual(cutoff(m,instant),'2026-12-23')
