"""Cross-market expansion and isolation of read-only analysis."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from desk import overview, geography, hk_research, broker_page, pull, macro_cards
from voices import verified, discover, cards, AUTHORS, NOTES, when
from sector_map import CHAIN, EDGES, READINGS
from wire import THEMES, POOL, MARKETS, classify, merge, SG
from paper import MODES, new_account
from live import advance, encode, view
from news_rules import grade

AT=datetime(2026,12,30,9,tzinfo=timezone.utc)

def item(title,topic='software'):
    return classify(dict(title=title,topic=topic,source='Reuters',url='https://news.google.com/1',
                         seen=AT.isoformat(),published=AT.isoformat()))

class Sectors(unittest.TestCase):
    def test_markets_covered(self):
        self.assertEqual(set(THEMES),set(CHAIN))
        self.assertEqual(set(CHAIN),{r[0] for r in READINGS})
        self.assertEqual(set(CHAIN),{k for e in EDGES for k in e[:2]})
        for t in ['software','healthcare']:
            for m in MARKETS:
                self.assertGreaterEqual(sum(a['m']==m and a['topic']==t and not a['watch'] for a in POOL.values()),3)
        self.assertEqual(POOL['sh688111']['topic'],'software')
        self.assertEqual(POOL['usTEM.OQ']['topic'],'healthcare')
        self.assertNotIn('usNOW.N',item('Markets now await a decision')['hits'])
        self.assertNotIn('usCRM.N',item('Cloud CRM software deployment')['hits'])

    def test_catalyst_scope(self):
        for text,tone in [('联影医疗提交上市申请',0),('联影医疗获得三类医疗器械注册证',1),
            ('Tempus AI receives FDA clearance',1),('Recursion Pharmaceuticals misses primary endpoint',-1),
            ('医疗机构宣布启动临床试验',0),('金蝶国际订阅收入同比增长20%',1),
            ('金山办公续费率下滑',-1),('50余家支付机构遭AI攻击！金蝶、用友紧急发布预警',-1),
            ('CollabNet VersionOne - Enterprise Software Delivery',0)]:
            with self.subTest(text):
                self.assertEqual(item(text)['tone'],tone)
        self.assertIn('healthcare',item('讯飞医疗发布医疗大模型')['topics'])
        self.assertIn('hk02506',item('讯飞医疗发布医疗大模型')['hits'])

    def test_new_listings_do_not_replay_last_open(self):
        prices={(AT.date()-timedelta(days=i)).isoformat():(100.,100.,102.,98.,120.) for i in reversed(range(135))}
        raw={s:('fixture',prices) for s in list(POOL)+[v[1] for v in MARKETS.values()]}
        raw[MARKETS['us'][1]]=('fixture',dict(list(prices.items())[:-1]))
        state=dict(markets={})
        for m,(_,s,*_) in MARKETS.items():
            date=max(raw[s][1])
            names=[dict(s=k) for k,v in POOL.items() if v['m']==m and v['topic'] not in ('software','healthcare')]
            books={k:new_account() for k in MODES}
            books['joint']['pending']=[{'s':'usNVDA.OQ','op':'开空'}]
            state['markets'][m]=dict(date=date,asof=AT.isoformat(),today=dict(stocks=names),books=books,
                                      references={k:new_account() for k in MODES},histories={},risks=[])
        prev=[encode(v['books']) for v in state['markets'].values()]
        with patch('live.screen',return_value={}),patch('live.schedule') as trade, patch('live.settle') as settle:
            advance(state,raw,[],AT)
            trade.assert_not_called()
            settle.assert_not_called()
        self.assertEqual(sum(len(m['today']['stocks']) for m in state['markets'].values()),len(POOL))
        self.assertEqual(prev,[encode(v['books']) for v in state['markets'].values()])
        self.assertEqual(len(state['tracking']['baskets']),33)

    def test_independent_desk(self):
        a={'news':[],'markets':{'cash':1.0}}
        original=encode(a)
        state={'macro':{'rows':[]},'broker':{'rows':[]},'x':{}}
        overview(state,a,AT)
        self.assertEqual(encode(a),original)
        for f in ['signals.py','paper.py','industry.py','tracking.py']:
            for module in ['desk','voices','sector_map']:
                self.assertNotIn('from '+module+' import',Path(f).read_text())

    def test_research_regions_and_directory(self):
        for n,g in [('招商证券国际','hk'),('中金公司','cn'),('招商证券','cn'),('高盛','global'),('摩根士丹利','global'),('TrendForce','tw')]:
            self.assertEqual(geography(n),g)
        html='<table><tr><td><a onclick="reportClick(1)">医疗与AI行业报告</a></td><td>团队</td><td>2026-12-28</td></tr></table>'
        with patch('desk.download',return_value=html):
            self.assertIn('healthcare',hk_research(AT)[0]['topics'])
        data=dict(title='人形机器人投资报告',infoCode='AP202612301',orgSName='中信证券',publishDate='2026-12-29 00:00:00')
        with patch('desk.download',return_value=json.dumps(dict(data=[data,dict(data,orgSName='某制药公司')]))):
            self.assertEqual(len(broker_page(1,AT)),1)

    def test_no_network_when_cached(self):
        cache={k:{'checked':AT.isoformat()} for k in ('x','broker','macro')}
        with patch('desk.parallel') as network,patch('desk.public_posts') as posts:
            pull(cache,AT+timedelta(minutes=5))
            network.assert_not_called()
            posts.assert_not_called()

    def test_verified_public_x_only(self):
        user='xiaomustock'
        pid='2138124859872071722'
        addr='https://x.com/'+user+'/status/'+pid
        with patch('voices.download',return_value='<a href="'+addr+'">post</a><a href="https://x.com/fake/status/'+pid+'">x</a>'):
            self.assertEqual(discover(user),[pid])
        fake={'author_url':'https://x.com/fake','url':addr,'html':'<p>AI study</p>'}
        with patch('voices.download',return_value=json.dumps(fake)):
            self.assertIsNone(verified((user,pid)))
        self.assertLess(when(pid),AT)
        self.assertTrue(all(a in AUTHORS for a,*_ in NOTES))
        self.assertTrue(all(v['url'].startswith('https://x.com/') for v in cards({},AT)))
        self.assertGreaterEqual(len({v['user'] for v in cards({},AT)}),10)
