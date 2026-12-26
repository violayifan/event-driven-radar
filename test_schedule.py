"""Verify the published schedule, the Singapore ledger windows and retry safety."""
from datetime import datetime, timedelta
from pathlib import Path
import json
import re
import subprocess
from unittest import TestCase
from unittest.mock import patch

from build import build, ledger, verify
from feeds import SG, UTC
from universe import MARKETS, STOCKS, TOPICS

MONDAY = datetime(2026,12,21,tzinfo=SG)


def at(h,m):
    return MONDAY.replace(hour=h,minute=m).astimezone(UTC)


class Schedule(TestCase):
    def test_window_boundaries(self):
        for h,m,slot in [(0,37,None),(6,29,None),(6,30,'AM'),(11,59,'AM'),
                         (12,0,None),(12,37,None),(17,29,None),(17,30,'PM'),(23,59,'PM')]:
            with self.subTest(hour=h,minute=m):
                rows=ledger([],at(h,m),[],{},[])
                expected=['2026-12-21 '+slot] if slot else []
                self.assertEqual([r['key'] for r in rows],expected)

    def test_week_and_rollover(self):
        config=Path('.github/workflows/radar.yml').read_text()
        self.assertEqual(re.findall(r"- cron: '([^']+)'",config),
                         ['37 * * * 1-5','37 0,6,12,18 * * 0,6'])
        self.assertEqual(config.count("timezone: 'Asia/Singapore'"),2)
        times=[MONDAY+timedelta(days=d,hours=h,minutes=37) for d in range(7)
               for h in (range(24) if d<5 else [0,6,12,18])]
        self.assertEqual(len(times),128)
        history=[]
        for t in times:
            history=ledger(history,t.astimezone(UTC),[],{},[])
        self.assertEqual(len(history),14)
        self.assertEqual(len(set(r['key'] for r in history)),14)
        actual=[datetime.fromisoformat(r['seen']).astimezone(SG) for r in reversed(history)]
        self.assertEqual(actual,[t for t in times if t.hour in (6,17 if t.weekday()<5 else 18)])
        # Exercise the real dashboard clock without network or DOM access.
        script=Path('site/index.html').read_text().split('<script>')[1].split('</script>')[0]
        clock=script[script.index('const HOUR='):script.index('function updateClock')]
        check='''let t=Date.parse('2026-12-21T00:36:59+08:00');
        const slots=[];
        for(let i=0;i<129;i++){ t=nextRun(t); slots.push(t); }
        console.log(JSON.stringify(slots));'''
        slots=json.loads(subprocess.check_output(['node','-e',clock+check]))
        self.assertEqual(slots,[int(t.timestamp()*1000) for t in times+[times[0]+timedelta(days=7)]])

    def test_first_success_and_same_slot_retries(self):
        # A failed collection must not write any of the three snapshot files.
        with patch('build.collect',return_value=({}, {}, {})),patch('build.read',return_value={}),patch.object(Path,'write_text') as save:
            with self.assertRaises(ValueError):
                build(at(6,37))
            save.assert_not_called()
        stock=dict(s='usANT.OQ',name='ANT',score=81,weight=5,confidence='中等',price=10,action='候选')
        with patch('build.follow',return_value={'state':'待开盘'}):
            history=ledger([],at(7,37),[stock],{},[stock])
            for h in (8,9,10,11,12,13,14,15,16):
                history=ledger(history,at(h,37),[],{},[])
        self.assertEqual(len(history),1)
        self.assertEqual(history[0]['seen'],at(7,37).isoformat())
        self.assertEqual(history[0]['picks'][0]['score'],81)
        with patch('build.follow',return_value={'state':'到期','net':4}):
            ledger(history,at(17,15),[],{},[])
        self.assertAlmostEqual(history[0]['net'],.2)
        history=ledger(history,at(17,37),[],{},[])
        self.assertEqual(len(history),2)
        self.assertEqual(history[1]['picks'][0]['result']['state'],'到期')

    def test_legacy_pm_record_remains_frozen(self):
        old=dict(key='2026-12-21 PM',seen=at(16,30).isoformat(),picks=[],top=[],net=0)
        self.assertEqual(ledger([old],at(18,37),[],{},[]),[old])

    def test_reject_insufficient_or_reversing_data(self):
        now=at(6,37)
        d=MONDAY.date()-timedelta(days=3)
        prices={(d-timedelta(days=i)).isoformat():() for i in range(80)}
        px={s:prices for s in list(STOCKS)+[v[1] for v in MARKETS.values()]}
        feeds={(t,r):[{}] for t in TOPICS for r in ('CN','US')}
        verify(px,feeds,now,{})
        with self.assertRaisesRegex(ValueError,'news'):
            verify(px,dict(list(feeds.items())[:7]),now,{})
        with self.assertRaisesRegex(ValueError,'coverage'):
            verify({s:v for s,v in px.items() if s not in STOCKS or not s.startswith('hk')},feeds,now,{})
        with self.assertRaisesRegex(ValueError,'Stale'):
            verify(px,feeds,now,{'markets':{'cn':{'date':MONDAY.date().isoformat()}}})
