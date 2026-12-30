"""Forward additions, duplicate deliveries, reactivation, and market clock checks."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from datetime import datetime, timedelta
from unittest import TestCase

from live import encode, publish
from timelines import cards, update
from tracking import align_timelines
from wire import MARKETS, POOL, UTC, classify, merge

AT=datetime(2026,12,1,0,0,tzinfo=UTC)

def report(n,title,source='Reuters',d=0,topic='models',host='',lag=0):
    when=AT+timedelta(days=d)
    return classify(dict(title=title,source=source,topic=topic,host=host,
        url='https://news.google.com/'+str(n),published=when.isoformat(),
        seen=(when+timedelta(hours=lag)).isoformat()))

def empty():
    return dict(schema=1,stories=[],initialized=True)

class Timeline(TestCase):
    def test_no_ticker_release_progress_and_reversal(self):
        book=empty()
        events=[
            report(1,'OpenAI 计划推出 GPT-6 大模型',d=0),
            report(2,'OpenAI 正式发布 GPT-6 大模型',d=1),
            report(3,'OpenAI 暂停 GPT-6 服务',d=2),
            report(4,'OpenAI 宣布恢复 GPT-6 服务',d=4)]
        update(book,events,AT)
        self.assertFalse(book['stories'])
        update(book,events,AT+timedelta(days=1))
        story=book['stories'][0]
        identity=story['id']
        opened=story['opened']
        self.assertEqual(len(story['steps']),2)
        self.assertFalse(story['symbols'])
        update(book,events,AT+timedelta(days=2))
        self.assertEqual(len(book['stories']),1)
        self.assertTrue(cards(book,AT+timedelta(days=2))[0]['reversal'])
        update(book,events,AT+timedelta(days=4))
        view=cards(book,AT+timedelta(days=4))[0]
        self.assertEqual([v['stage'] for v in view['steps']],['早期线索','技术进展','进度受阻','恢复进展'])
        self.assertEqual((view['id'],view['opened']),(identity,opened))
        self.assertEqual(view['latest'],events[-1]['published'])

    def test_versions_and_unrelated_issues_are_separate(self):
        a=report(1,'OpenAI 正式发布 GPT-6 大模型')
        b=report(2,'OpenAI 正式发布 GPT-7 大模型',d=3)
        c=report(3,'OpenAI GPT-6 模型代码被盗',d=4)
        reg=update(empty(),[c,b,a],AT+timedelta(days=4))
        self.assertEqual(len(reg['stories']),3)
        self.assertEqual(len({s['id'] for s in reg['stories']}),3)

    def test_first_party_only_and_source_independence(self):
        weak=report(1,'Micron NAND prices could fall 8%',source='证券之星',topic='memory')
        other=report(2,'Micron NAND prices could fall 8%',source='东方财富',topic='memory')
        reg=update(empty(),merge([],[weak,other],AT),AT)
        self.assertFalse(reg['stories'])
        direct=report(3,weak['title'],source='TrendForce',topic='memory',host='www.trendforce.com',d=1)
        all_news=merge([],[weak,other,direct],AT+timedelta(days=1))
        self.assertEqual(len(all_news),1)
        update(reg,all_news,AT+timedelta(days=1))
        self.assertEqual(len(reg['stories']),1)
        self.assertIn('机构原文',reg['stories'][0]['reason'])
        self.assertEqual(len(reg['stories'][0]['steps']),1)

    def test_multisource_support_and_repeated_runs(self):
        a=report(1,'Micron NAND prices fall 8%',source='Press A',topic='memory')
        b=report(2,'Micron NAND prices drop 10%',source='Press A',d=1,topic='memory')
        c=report(3,'Micron NAND prices slide 11%',source='Press B',d=2,topic='memory')
        reg=update(empty(),[a,b],AT+timedelta(days=1))
        self.assertFalse(reg['stories'])
        update(reg,[a,b,c],AT+timedelta(days=2))
        self.assertIn('多来源',reg['stories'][0]['reason'])
        again=json.loads(encode(reg))
        update(again,[b,c,c,a],AT+timedelta(days=2,minutes=5))
        self.assertEqual(encode(again),encode(reg))

    def test_secondary_report_adds_investigation_once(self):
        a=report(1,'Google Gemini 4 model code stolen in cybersecurity breach')
        b=report(2,'Google Gemini 4 model code stolen, FBI investigation begins','Press B',d=1)
        a['copies']=[b]
        book=update(empty(),[a],AT)
        self.assertEqual(len(cards(book,AT)[0]['steps']),1)
        update(book,[a],AT+timedelta(days=1))
        update(book,[a],AT+timedelta(days=2))
        result=cards(book,AT+timedelta(days=2))[0]
        self.assertEqual(result['sources'],1)
        self.assertEqual([v['stage'] for v in result['steps']],['风险披露','调查进展'])

    def test_archive_and_reopen(self):
        a=report(1,'OpenAI 正式发布 GPT-6 大模型')
        book=update(dict(stories=[]),[a],AT)
        key=book['stories'][0]['id']
        self.assertTrue(book['stories'][0]['imported'])
        self.assertEqual(cards(book,AT+timedelta(days=9))[0]['status'],'观察中')
        update(book,[],AT+timedelta(days=80))
        self.assertEqual(cards(book,AT+timedelta(days=80))[0]['status'],'已归档')
        late=report(2,'OpenAI 宣布恢复 GPT-6 服务',d=90)
        update(book,[late],AT+timedelta(days=90))
        self.assertEqual(len(book['stories']),1)
        current=cards(book,AT+timedelta(days=90))[0]
        self.assertEqual((current['id'],current['status'],len(current['steps'])),(key,'跟踪中',2))

    def test_ignore_routine_and_stale_imports(self):
        entries=[report(1,'Micron NAND prices fall 8%',lag=96),report(2,'台积电召开董事会会议'),
                 report(3,'OpenAI denies GPT-6 release rumors'),report(4,'OpenAI 正式发布 GPT-6 大模型',d=7)]
        self.assertEqual(update(empty(),entries,AT+timedelta(days=5))['stories'],[])

    def test_first_open_and_price_path(self):
        a=report(1,'Micron NAND prices fall 8%',topic='memory',lag=15)
        book=update(empty(),[a],AT+timedelta(days=1))
        days=['2026-11-30','2026-12-01','2026-12-02']
        dates={m:days for m in MARKETS}
        px={v[1]:{d:(1.,1.,1.,1.,1.) for d in days} for v in MARKETS.values()}
        px['usMU.OQ']={d:(100.,c,105.,90.,20.) for c,d in zip((100.,100.,95.),days)}
        align_timelines(book,px,dates,AT+timedelta(days=2))
        result=book['stories'][0]['steps'][0]['quotes'][0]
        self.assertEqual(result['day'],'2026-12-02')
        self.assertAlmostEqual(result['latest'],-.05)
        self.assertAlmostEqual(result['drawdown'],-.05)
        self.assertEqual(result['direction'],-1)

    def test_publisher_migrates_and_appends_without_another_market_close(self):
        old_dir=Path.cwd()
        with TemporaryDirectory() as root:
            try:
                os.chdir(root)
                Path('site').mkdir()
                Path('site/index.html').write_text('<!--snapshot-->')
                Path('events.json').write_text('[{"title":"fixed legacy story"}]')
                hours=AT.replace(hour=22)
                daily={(hours.date()-timedelta(days=i)).isoformat():(10,10,11,9,100) for i in range(130)}
                raw={s:('fixture',daily) for s in list(POOL)+[v[1] for v in MARKETS.values()]}
                news=[report(10,'OpenAI 正式发布 GPT-6 大模型',lag=18)]
                with patch('live.datetime',wraps=datetime) as dt, patch('live.screen',return_value={}), \
                     patch('live.collect_news',side_effect=lambda t,p:(news,{})), \
                     patch('live.batch',side_effect=lambda f,keys:{k:raw[k] for k in keys}):
                    dt.now.return_value=hours
                    publish()
                    frozen=Path('paper-state.json').read_bytes()
                    registry=json.loads(Path('events.json').read_text())
                    self.assertNotIn('legacy',encode(registry))
                    self.assertEqual(len(registry['stories']),1)
                    news.append(report(11,'OpenAI 暂停 GPT-6 服务',lag=22))
                    dt.now.return_value=hours+timedelta(minutes=5)
                    publish()
                    emitted=Path('events.json').read_bytes()
                    review=json.loads(Path('public/review.json').read_text())
                    self.assertTrue(review['review'])
                    self.assertEqual(len(review['stories'][0]['steps']),2)
                    self.assertEqual(review['stories'][0]['stage'],'进度受阻')
                    publish()
                    self.assertEqual(Path('events.json').read_bytes(),emitted)
                    self.assertEqual(Path('paper-state.json').read_bytes(),frozen)
            finally:
                os.chdir(old_dir)
