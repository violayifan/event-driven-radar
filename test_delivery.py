"""First paint, source safety and read-only fallback checks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from live import brief, publish_views
from paper import MODES, new_account


def fixture():
    stamp='2026-12-29T14:50:25+00:00'
    markets={}
    for m in ['cn','hk','us']:
        markets[m]=dict(date='2026-12-29',asof=stamp,books={k:new_account() for k in MODES},today={})
    book=markets['cn']['books']['joint']
    book['log']=[dict(n=k) for k in range(22)]
    book['pending']=[dict(s='sh601360',op='买入',fromWeight=0,toWeight=.03,url='https://news.google.com/alert')]
    item=dict(title='</script><script>bad()</script> [fake](url)',tone=1,topics=['cyber'],published=stamp)
    rows=[dict(item,url='https://news.google.com/'+str(i)) for i in range(30)]
    rows.append(dict(item,url='https://news.google.com/alert'))
    return dict(version='sample',asof=stamp,start=stamp,markets=markets,topics={'cyber':'网络安全'},
                stocks={'sh601360':dict(name='三六零')},news=rows,health={'feeds':18},events=[],stories=[],baskets=[])


class Delivery(TestCase):
    def test_brief_does_not_truncate_ledger(self):
        data=fixture()
        original=json.dumps(data)
        slim=brief(data)
        self.assertEqual(json.dumps(data),original)
        b=slim['markets']['cn']['books']['joint']
        self.assertEqual(b['logCount'],22)
        self.assertEqual(b['log'][0]['n'],10)
        self.assertIn(b['pending'][0]['url'],[v['url'] for v in slim['news']])
        self.assertNotIn('baskets',slim)

    def test_usable_first_response_and_safe_json(self):
        data=fixture()
        with TemporaryDirectory() as root:
            folder=Path(root)
            with patch('live.Path',side_effect=lambda p:folder/p):
                publish_views(data,folder)
            page=(folder/'index.html').read_text()
            self.assertNotIn('</script><script>bad()',page)
            raw=page.split('id="boot">')[1].split('</script>')[0]
            self.assertEqual(json.loads(raw),json.loads((folder/'brief.json').read_text()))
            self.assertIn('待执行 买入 三六零',page.split('id="boot">')[0])
            self.assertIn('待执行 买入 三六零',(folder/'mobile.md').read_text())
            self.assertNotIn('[fake](url)',(folder/'mobile.md').read_text())
            self.assertEqual(json.loads((folder/'live.json').read_text()),data)
            self.assertNotIn('Object.hasOwn(',page)
            self.assertNotIn('.at(-1)',page)
