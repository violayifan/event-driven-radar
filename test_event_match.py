"""All themes use one event identity, scoring and publication policy."""
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

from event_match import priority
from live import news_cards
from signals import impact, visible, evidence
from tracking import clusters
from wire import UTC, THEMES, classify, classify_batch, merge, collect_news

NOW=datetime(2026,12,30,1,tzinfo=UTC)
CHIP1='谷歌预计2027年AI芯片产量追平英伟达 Meta敲定TPU算力订单'
CHIP2='谷歌明年AI芯片产量或追平英伟达，Meta已敲定大笔TPU算力订单'

def record(title,source='凤凰网科技',topic='chips',hours=0):
    t=(NOW-timedelta(hours=hours)).isoformat()
    return dict(source=source,topic=topic,title=title,url='https://news.google.com/'+title,published=t,seen=t)

class Events(TestCase):
    def test_tpu_one_event_separate_roles(self):
        data=merge([], [record(CHIP1),record(CHIP2),
            record('谷歌AI芯片明年产量或追平英伟达，Meta已租大部分TPU算力','新浪网')],NOW)
        self.assertEqual(len(data),1)
        self.assertEqual(len(news_cards(data)[0]['also']),2)
        self.assertFalse(clusters(data))
        considered=visible(data,NOW)
        for sym,sign in [('usGOOGL.OQ',1),('usNVDA.OQ',-1),('usMETA.OQ',0)]:
            net=impact(sym,considered)[0]
            self.assertEqual((net>0)-(net<0),sign)
            ev=evidence(sym,considered)
            self.assertEqual(ev.T>0,sign==1)
            self.assertFalse(ev.bad)
        self.assertEqual(merge(data,[record(CHIP2)],NOW),data)

    def test_all_industries(self):
        examples={
            'software': ('金蝶国际明年发布企业软件','金蝶国际2027年发布企业软件',1),
            'healthcare': ('联影医疗明年暂停交付影像设备','联影医疗2027年暂停交付影像设备',-1),
            'chips': (CHIP1,CHIP2,1),
            'cloud': ('微软预计明年扩建3座数据中心','微软预计2027年扩建3座数据中心',0),
            'robot': ('元点机器人达成5000台消费级人形机器人量产交付','元点机器人官宣达成全球首个5000台消费级人形机器人量产交付',1),
            'models': ('MiniMax 明年发布 M5 新模型','MiniMax 2027年发布 M5 新模型',1),
            'quantum': ('Rigetti deploys 108-qubit quantum computer in India','Rigetti deploys its 108-qubit quantum system in India',1),
            'crypto': ('Judge freezes stock perpetuals approvals at Coinbase and Kalshi','US judge blocks Kalshi, Coinbase stock perpetuals',-1),
            'power': ('中国核电明年暂停2号机组投产','中国核电2027年暂停2号机组投产',-1),
            'cyber': ('谷歌承认Gemini 4模型代码被盗','谷歌遭黑客入侵，两款Gemini 4大模型代码被盗',-1),
            'memory': ('Micron NAND prices could fall 8% next quarter','Micron NAND prices could fall 8% next quarter - Micron (NASDAQ:MU)',-1)}
        self.assertEqual(set(examples),set(THEMES))
        for t,(a,b,sign) in examples.items():
            with self.subTest(t):
                pair=merge([],[record(a,'Reuters',t),record(b,'证券之星',t)],NOW)
                self.assertEqual(len(pair),1)
                self.assertEqual(pair[0]['tone'],sign)
                self.assertEqual(len(pair[0]['copies']),1)

    def test_separate_distinct_facts_and_phases(self):
        for old,new in [
            (CHIP1,CHIP1.replace('2027','2028')),
            (CHIP1,CHIP1.replace('TPU','GPU')),
            (CHIP1,CHIP1.replace('敲定','取消')),
            ('Meta signs a $3 billion GPU contract','Meta signs a $4 billion GPU contract'),
            ('Rigetti deploys 108-qubit system in India','Rigetti deploys 128-qubit system in India'),
            ('MiniMax发布M5模型','MiniMax发布M6模型'),
            ('Vistra agrees to buy a 2 GW reactor','Vistra agrees to buy a 5 GW reactor'),
            ('微软Q1签下订单','微软Q2签下订单'),
            ('Coinbase wins approval','Coinbase approval is blocked')]:
            with self.subTest(new):
                self.assertEqual(len(merge([],[record(old),record(new)],NOW)),2)

    def test_not_every_mention_is_a_catalyst(self):
        for a,tone in [
            ('暂未获批的稳定币许可申请',0),('审查7份稳定币许可申请，暂无获批案例',0),
            ('正在讨论签约人形机器人订单',0),('Google denies deployment plans',0),
            ('韩国发布人形机器人安全指南',0),('特斯拉机器人量产交付成第一道坎',0),
            ('IBM cancels quantum deployment',-1),('CrowdStrike announces a data breach',-1),
            ('Goldman Sachs: AI Security Spending to Grow 50%',1),
            ('Rigetti system passes customer acceptance',1),
            ('Vistra begins nuclear power generation',1)]:
            with self.subTest(a):
                self.assertEqual(classify(record(a))['tone'],tone)

    def test_global_source_priority(self):
        low=record('Micron launches HBM','证券之星')
        high=dict(record('行业趋势','SemiAnalysis',hours=4),host='newsletter.semianalysis.com')
        self.assertEqual(classify_batch([low,high])[0]['source'],'SemiAnalysis')
        seen=[]
        def inspect(x):
            seen.append(x['source'])
            return classify(x)
        with patch('wire.rss',return_value=[low]), patch('wire.notices',return_value=[]), \
             patch('wire.semi_feed',return_value=[high]), patch('wire.classify',side_effect=inspect):
            rows,_=collect_news(NOW,[])
        self.assertEqual(seen[0],'SemiAnalysis')
        self.assertEqual(len(rows),2)

    def test_blended_priority_and_repost_age(self):
        a=classify(record('TSMC wins a contract','Reuters',hours=3))
        b=classify(record('Micron launches new flash','证券之星'))
        c=classify(record('IBM wins a contract','Reuters',hours=10))
        d=classify(record('Intel wins a contract','Reuters',hours=2))
        self.assertGreater(priority(a),priority(b))
        self.assertGreater(priority(b),priority(c))
        self.assertGreater(priority(d),priority(a))
        copy=record(a['title'],'证券之星')
        cards=news_cards(merge([a],[copy,b,c,d],NOW))
        self.assertEqual([r['title'] for r in cards],[d['title'],a['title'],b['title'],c['title']])
        self.assertEqual(cards[1]['published'],a['published'])
