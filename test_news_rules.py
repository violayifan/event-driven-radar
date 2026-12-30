"""News direction, provenance, time and scoring checks. No network calls."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from news_rules import preferred, support
from signals import evidence, impact, short_signal, visible
from tracking import clusters
from live import news_cards
from wire import UTC, classify, merge, rss, semi_feed

NOW=datetime(2026,12,30,2,tzinfo=UTC)
MU='usMU.OQ'
DOWN='美光科技(MU.US)跌逾2% 多家机构预警存储涨价周期临近拐点'

def article(title,source='证券之星',host='',hours=0):
    when=(NOW-timedelta(hours=hours)).isoformat()
    return classify(dict(title=title,source=source,host=host,url='https://news.google.com/'+source,
                         topic='memory',published=when,seen=when))

class News(TestCase):
    def test_warning_and_syndicated_copy(self):
        a=article('美股异动| '+DOWN+'_全球市场_财经',hours=2)
        b=article('美股异动 | '+DOWN+' 提供者 智通财经','英为财情 Investing.com')
        archive=merge([dict(a,tone=1,kind='景气',rules=1)],[b],NOW)
        self.assertEqual(len(archive),1)
        self.assertEqual(archive,merge(archive,[a,b],NOW))
        card=news_cards(archive)[0]
        self.assertEqual((card['tone'],card['kind'],card['origin']),(-1,'价格承压','智通财经'))
        self.assertEqual(len(card['also']),1)
        self.assertEqual(card['seen'],a['seen'])
        self.assertEqual(clusters(archive),[])
        at=visible(archive,NOW)
        self.assertLess(impact(MU,at)[0],0)
        self.assertFalse(evidence(MU,at).bad)
        self.assertEqual(evidence(MU,at).T,0)

    def test_relative_comparison_is_not_a_contract(self):
        a=article('NAND Prices Could Fall 8% and Micron May Deal With It Better Than Sandisk','Benzinga')
        b=article('NAND Prices Could Fall 8% Next Quarter: Why Micron Is Better Positioned Than Sandisk','Yahoo Finance')
        self.assertEqual((a['tone'],b['tone'],a['score']),(-1,-1,0))
        self.assertIn('相对',a['why'])
        self.assertEqual(len(merge([a],[b],NOW)),1)
        self.assertEqual(article('Micron signs a deal with a cloud provider')['kind'],'订单')
        self.assertEqual(article('Micron may deal with it better')['tone'],0)
        self.assertEqual(article('NAND Contract Prices May Turn Lower in Q1 2027')['tone'],-1)

    def test_merge_never_adds_confirmation_or_late_quality_early(self):
        title='Micron launches new HBM chips'
        old=article(title,hours=3)
        new=article(title,'SemiAnalysis','newsletter.semianalysis.com')
        rows=merge([old],[new],NOW)
        then=visible(rows,NOW-timedelta(hours=1))
        self.assertEqual(then[0]['weight'],.5)
        self.assertEqual(visible(rows,NOW)[0]['weight'],1.2)
        self.assertEqual(visible(rows,NOW)[0]['url'],old['url'])
        self.assertEqual(len(rows),1)
        self.assertEqual(merge(rows,[new,old],NOW),rows)
        self.assertEqual(clusters(rows),[])

    def test_time_number_product_and_polarity_boundaries(self):
        base='Micron NAND prices could fall 8% Q1'
        for other in (base.replace('8%','3%'),base.replace('Q1','Q2'),base.replace('NAND','DRAM'),base.replace('fall','rise')):
            self.assertEqual(len(merge([article(base)],[article(other,'CNBC')],NOW)),2)
        self.assertEqual(len(merge([article(base,hours=74)],[article(base)],NOW)),2)
        self.assertEqual(article('Micron denies order cuts')['tone'],0)
        self.assertEqual(article('澜起科技量产两款客户端PMIC产品 拓展内存模组配套芯片布局')['tone'],1)
        self.assertEqual(article('美光宣布订单取消')['tone'],-1)
        self.assertEqual(article('DRAM prices up, NAND flash down in 1Q27')['tone'],0)
        self.assertEqual(article('存储概念股集体下跌，美光科技跌超2%')['tone'],0)

    def test_same_research_different_languages(self):
        a=article('集邦咨询：2027年Q1存储价格分化，DRAM涨幅收敛、NAND转跌','凤凰网')
        b=article('DRAM Contract Price Increases to Moderate in 1Q27; NAND Flash Prices Turn Downward','TrendForce','www.trendforce.com')
        rows=merge([a],[b],NOW)
        self.assertEqual(len(rows),1)
        self.assertEqual(preferred(rows[0])['source'],'TrendForce')
        self.assertEqual(rows[0]['tone'],-1)
        self.assertEqual(news_cards(rows)[0]['tier'],'机构原文')

    def test_strong_source_and_single_weak_risk(self):
        title='Micron launches new DRAM'
        strong=article(title,'SemiAnalysis','newsletter.semianalysis.com')
        weak=article(title)
        self.assertGreater(evidence(MU,visible([strong],NOW)).H,evidence(MU,visible([weak],NOW)).H)
        neg='Micron cuts guidance'
        def score(r):
            x=SimpleNamespace(bad=[dict(r,age=0)],level=0,H=0,r1=-.02,r3=-.03,r5=-.04,vol=.02,
                m5=False,m10=False,m20=False,L=.2,vr=1.4,low=True,P=.4)
            short_signal(x)
            return x.short
        self.assertEqual(score(article(neg)),0)
        self.assertGreater(score(article(neg,'TrendForce','www.trendforce.com')),score(article(neg,'CNBC')))
        self.assertFalse(evidence(MU,visible([article(neg)],NOW)).hard)
        self.assertTrue(evidence(MU,visible([article(neg,'Reuters')],NOW)).hard)

    def test_named_research_and_impostor(self):
        a=article('SemiAnalysis 调降 AI 算力开支，部署削减','PANews')
        b=article('据SemiAnalysis预测，AI 投资规模将下降','Market')
        self.assertEqual((a['tone'],a['origin'],a['tier']),(-1,'SemiAnalysis','机构引述'))
        self.assertEqual(support([a,b]),max(a['weight'],b['weight']))
        self.assertNotEqual(article('SemiAnalysis expands team','SemiAnalysis','semianalysis.com.example.org')['tier'],'机构原文')
        self.assertNotEqual(article('高盛集团股价上涨')['tier'],'机构引述')
        self.assertNotEqual(article('SemiAnalysis founder attends an event','CNBC')['tier'],'机构引述')

    def test_direct_feed_and_old_news_are_read_only(self):
        x='<rss><channel><item><title>Micron launches NAND</title><link>https://newsletter.semianalysis.com/p/test</link><pubDate>Wed, 23 Dec 2026 14:03:11 GMT</pubDate></item></channel></rss>'
        with patch('wire.subprocess.check_output',return_value=x.encode()):
            rows=semi_feed(NOW)
        self.assertEqual(rows[0]['tier'],'机构原文')
        self.assertEqual(visible(rows,NOW),[])
        self.assertTrue(news_cards(rows)[0]['historical'])
        with patch('wire.subprocess.check_output',return_value=x.replace('newsletter.semianalysis.com','semianalysis.com.bad.example').encode()):
            with self.assertRaises(ValueError):
                semi_feed(NOW)

    def test_rss_origin_from_source_domain(self):
        msg='<rss><channel><item><title>Micron launches HBM - TrendForce</title><source url="https://www.trendforce.com">TrendForce</source><link>https://news.google.com/articles/test</link><pubDate>Tue, 29 Dec 2026 16:46:03 GMT</pubDate></item></channel></rss>'
        with patch('wire.fetch',return_value=msg.encode()):
            row=rss(('memory','US'),NOW)[0]
        self.assertEqual((row['tier'],row['weight']),('机构原文',1.2))
