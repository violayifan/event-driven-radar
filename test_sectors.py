"""Cross-market expansion and isolation of read-only analysis."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from desk import overview, geography, hk_research, broker_page, pull, macro_cards
from voices import verified, discover, cards, AUTHORS, NOTES, when
from reports import (eligible, recent, collection, from_pdf, from_article, signal,
                     DIRECTORY, file_pages, refresh)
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
        html=('<a href="https://www.cmbi.com.hk/article/42.html?lang=cn">'
              '<div class="date"><div class="year">2026</div><div class="day-month">12-28</div></div>'
              '<div class="title"><table><tr><td>医疗与AI行业报告</td></tr></table></div></a>')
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


class FullReports(unittest.TestCase):
    item=dict(source='测试证券',title='储能需求与行业风险',url=DIRECTORY+'AP12345',topics=['power'],date='2026-12-30')
    filler='本页展示历史口径与统计范围。'*32
    pages=['报告日期：2026年12月24日。'+filler,
           '目前美国储能设备出货量同比增长两成，多家供应商进入交付期。'+filler,
           '预计储能设备订单增长将延续至下一年度，海外需求继续扩大。'+filler,
           '若储能设备的交付进度不及预期，新增订单可能延后。'+filler]

    def test_filters_roundups_and_titles(self):
        for t in ('非银金融ETF双周报：非银金融：资本市场稳市预期升温，关注金融量子安全的投资机会',
                  '计算机行业周报：模型进展','大模型行情复盘','半导体月报','医药市场回顾',
                  'Weekly Semiconductor Outlook','AI Market Recap','Monthly Report on AI','Crypto market update'):
            self.assertFalse(eligible(t),t)
        self.assertTrue(eligible('2027年半导体行业年度策略'))
        self.assertIsNone(from_pdf(self.item,[self.pages[0],'行业周报 '+self.pages[1]]+self.pages[2:],AT))
        legacy=dict(self.item,excerpt='一句话',kind='公开短摘')
        results=overview(dict(broker=dict(rows=[legacy],reports=[legacy])),dict(news=[legacy]),AT)
        self.assertNotIn(legacy['title'],[r['title'] for r in results['research']])

    def test_full_pdf_required(self):
        r=from_pdf(self.item,self.pages,AT)
        self.assertEqual((r['date'],r['refs'],r['current'],r['forward']),
                         ('2026-12-24',[2,3,4],'出货量增长','订单增长'))
        for p in ([self.pages[0]],self.pages[:-1],['']*6,
                  ['摘要。本报告仅供试读。'+self.pages[0]]+self.pages[1:],
                  [self.pages[0].replace('12月24','11月29')]+self.pages[1:]):
            self.assertIsNone(from_pdf(self.item,p,AT))
        for s in ('储能需求同比增长-3%','渗透率不会增长','服务器出货量增速放缓'):
            self.assertFalse(signal(s))
        with patch('reports.download') as get:
            self.assertIsNone(file_pages(dict(self.item,url='https://example.org/source.pdf')))
            get.assert_not_called()

    def test_publication_day_retention_and_dedupe(self):
        for bad in ('2026-11-30','2026-12-31','2026-12','2026','',None,'2026-12-65'):
            self.assertFalse(recent(bad,AT))
        self.assertTrue(recent('2026-12-01',AT))
        self.assertFalse(recent('2026-12-01',AT.replace(hour=16)))
        full=from_pdf(self.item,self.pages,AT)
        block=dict(reports=[full,dict(full,title='新标题'),dict(full,date='2025-12-30')])
        rows=collection(block,AT)
        self.assertEqual(sum(x['url']==full['url'] for x in rows),1)
        self.assertTrue(all(recent(r['date'],AT) for r in rows))
        self.assertFalse(collection(block,AT+timedelta(days=31)))
        self.assertEqual({r['topics'][0] for r in rows},set(CHAIN))
        self.assertIn('global',{geography(r['source']) for r in rows if r['pages']})

    def test_foreign_article_has_body_and_original_date(self):
        paragraphs=[
            'Data center power capacity has expanded by seven gigawatts as operators bring new computing facilities online.',
            'Data center capacity will grow as newly completed grid projects connect operators to regional networks.',
            'The grid faces delays as new substations require approvals and long transmission lines can take years to complete.']
        html=('<script>{"datePublished":"2026-12-28","lastModified":"2026-12-30"}</script>'
              '<h1>Power capacity for AI data centers</h1>'+''.join('<p>'+p+'</p>' for p in paragraphs+
              ['Additional context and methodology for the underlying project survey in regional electricity networks '+str(i)+'.' for i in range(7)]))
        item=dict(source='高盛研究',url='https://www.goldmansachs.com/insights/articles/test')
        r=from_article(item,html,AT)
        self.assertEqual(r['date'],'2026-12-28')
        self.assertEqual(r['current'],'产能增长')
        for bad in (html.split('<p>')[0],html.replace('2026-12-28','2026-09-28'),
                    html.replace('datePublished','lastSeen'),html.replace('Power capacity','Weekly power capacity'),
                    html.replace('delays','issues'),html+'<p>Subscribe to continue</p>'):
            self.assertIsNone(from_article(item,bad,AT))

    def test_cache_expiry_and_failure(self):
        r=from_pdf(self.item,self.pages,AT)
        block=dict(rows=[self.item,dict(self.item,title='储能双周报',url=DIRECTORY+'AP87')],
                   reports=[r,dict(r,date='2026-10-11',url='https://example.org/old')])
        with patch('reports.index',return_value=[]),patch('reports.file_pages') as read:
            refresh(block,AT)
            self.assertEqual(block['reports'],[r])
            read.assert_not_called()
            block['reports']=[]
            read.side_effect=TimeoutError
            refresh(block,AT)
            refresh(block,AT+timedelta(minutes=100))
            self.assertFalse(block['reports'])
            self.assertEqual(read.call_count,1)
            refresh(block,AT+timedelta(hours=21))
            self.assertEqual(read.call_count,2)
