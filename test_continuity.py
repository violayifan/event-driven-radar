"""Keep restored cases separate from live votes and from the trading ledger."""
from copy import deepcopy
from datetime import datetime
from unittest import TestCase

from continuity import align_history, extend, history_cards, restore
from live import encode
from wire import MARKETS, UTC, classify

AT=datetime(2026,12,30,4,tzinfo=UTC)

def archived():
    stories=[]
    for i in range(9):
        steps=[]
        for j in range(4):
            x=dict(date='2026-12-0'+str(j+1),text=f'Note {i}/{j}',source='Source',
                   url='https://example.org/'+str(j),windows=[])
            if i<8:
                x.update(anchor='2026-12-07',targets=['hk00100'],tone=1,
                         windows=[dict(m='hk',target='hk00100',day='2026-12-07',first=.04,latest=.10)])
            steps.append(x)
        stories.append(dict(title=str(i),topic='models',topics=['models'],thesis='Observation',steps=steps))
    return dict(tracking=dict(stories=stories),markets={m:dict(date='2026-12-08') for m in MARKETS})

def report(title):
    return classify(dict(topic='models',title=title,source='Reuters',url='https://news.google.com/extra',
                         seen=AT.isoformat(),published=AT.isoformat()))

class Continuity(TestCase):
    def setUp(self):
        self.reg=dict(schema=1,stories=[],pending=[],initialized=True)
        self.old=archived()
        restore(self.reg,self.old,AT)

    def test_shared_sources_preserve_each_story_and_do_not_replace_live_state(self):
        frozen=encode(self.reg)
        restore(self.reg,None,AT)
        self.assertEqual(frozen,encode(self.reg))
        self.assertEqual(self.reg['stories'],[])
        cards=history_cards(self.reg,AT)
        self.assertEqual(len(cards),9)
        self.assertEqual(sum(len(s['steps']) for s in cards),36)
        self.assertEqual(sum(len(k['baseline']) for s in cards for k in s['steps']),32)
        self.assertEqual(cards[2]['steps'][1]['links'][0]['title'],'Note 2/1')
        self.assertNotIn('seen',cards[0]['steps'][0])

    def test_incomplete_recovery_cannot_commit(self):
        bad=archived()
        bad['tracking']['stories'][0]['steps'].pop()
        target=dict(schema=1,stories=[])
        with self.assertRaises(ValueError):
            restore(target,bad,AT)
        self.assertNotIn('history',target)

    def test_original_anchor_and_previous_quote_survive_later_prices(self):
        dates={m:['2026-12-04','2026-12-07','2026-12-08','2026-12-09'] for m in MARKETS}
        px={v[1]:{d:(1.,1.,1.,1.,1.) for d in dates[m]} for m,v in MARKETS.items()}
        px['hk00100']={d:(10.,p,13.,9.,100) for d,p in zip(dates['hk'],[10.,10.4,11.,12.])}
        original=deepcopy(self.old)
        align_history(self.reg,px,dates)
        node=history_cards(self.reg,AT)[0]['steps'][0]
        self.assertEqual(node['quotes'][0]['day'],'2026-12-07')
        self.assertAlmostEqual(node['quotes'][0]['latest'],.20)
        self.assertEqual(node['baseline'][0]['latest'],.10)
        self.assertEqual(node['baseline'][0]['end'],'2026-12-08')
        self.assertEqual(original,self.old)

    def test_automatic_continuation_is_idempotent_and_does_not_expire(self):
        x=report('MiniMax 正式发布 M5 大模型')
        extend(self.reg,[x,x],AT)
        extend(self.reg,[x],AT)
        extend(self.reg,[],AT)
        card=history_cards(self.reg,AT)[0]
        self.assertEqual(len(card['steps']),5)
        self.assertEqual(card['steps'][-1]['links'][0]['url'],x['url'])
        self.assertEqual(self.reg['stories'],[])

    def test_unrelated_mentions_do_not_become_company_updates(self):
        extend(self.reg,[report('Other Firm launches service for MiniMax users')],AT)
        extend(self.reg,[report('Anthropic 正式发布 Claude 6')],AT)
        self.assertEqual(len(history_cards(self.reg,AT)[0]['steps']),4)
