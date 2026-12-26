"""Offline year study. Run python3 annual.py in the repository root.

The first 2026-12-26 research snapshot is reported on the site. Reruns can
change because Google News reorders its historical results, dates are not
first-seen times and price series can be revised. Keep the trial/ inputs to
replay a specific run. Nothing here changes the published trading screens.
"""
import json
import re
import statistics as st
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, quote
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
from xml.etree import ElementTree as ET
from feeds import fetch, batch, POS, NEG, NOISE, UTC
from universe import market, yahoo, MARKETS, TOPICS, STOCKS, WATCH_ONLY
from research import simulate, pct, statistics

CACHE = Path('trial')
START, CUT, END = '2025-10-26', '2026-10-26', '2026-12-27'


def get(key, url):
    p = CACHE / key
    if not p.exists():
        time.sleep(.65)
        p.write_bytes(fetch(url))
    return p.read_bytes()


def years(s):
    if s == 'sh000300':
        r = json.loads(get(s, 'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh000300&scale=240&ma=no&datalen=480'))
        return {x['day']:tuple(float(x[k]) for k in ('open','close','high','low','volume')) for x in r}
    ticker = '^HSI' if s=='hkHSI' else yahoo(s)
    zone = ZoneInfo(MARKETS[market(s)][3])
    data = json.loads(get(s, 'https://query1.finance.yahoo.com/v8/finance/chart/'+quote(ticker)+'?range=2y&interval=1d'))['chart']['result'][0]
    q = data['indicators']['quote'][0]
    adj = data['indicators']['adjclose'][0]['adjclose']
    rows = {}
    for i,ts in enumerate(data['timestamp']):
        d = datetime.fromtimestamp(ts,zone).date().isoformat()
        o,c,h,l,v = (q[k][i] for k in ('open','close','high','low','volume'))
        if not all([o,c,h,l,v,adj[i]]) or not 0<l<=min(c,o)<=max(c,o)<=h:
            continue
        f = adj[i]/c
        rows[d] = (o*f,c*f,h*f,l*f,v)
    return rows


def news(key):
    topic,region,d,e = key
    _,zh,en,kw,_ = TOPICS[topic]
    q = '('+(zh if region=='CN' else en)+') after:'+d+' before:'+e
    params = dict(q=q,hl='zh-CN' if region=='CN' else 'en-US',gl=region,ceid='CN:zh-Hans' if region=='CN' else 'US:en')
    root = ET.fromstring(get('-'.join(key),'https://news.google.com/rss/search?'+urlencode(params,quote_via=quote)))
    out = []
    for item in root.findall('./channel/item'):
        source = item.findtext('source','')
        title = item.findtext('title','').removesuffix(' - '+source)
        ts = parsedate_to_datetime(item.findtext('pubDate')).astimezone(UTC)
        if not re.search(kw,title,re.I) or NOISE.search(title):
            continue
        tone = -1 if NEG.search(title) else 1 if POS.search(title) else 0
        if not tone:
            continue
        for s,(_,_,t,names) in STOCKS.items():
            if t==topic and s not in WATCH_ONLY and any(a.lower() in title.lower() for a in names.split('|')):
                local = ts.astimezone(ZoneInfo(MARKETS[market(s)][3])).date().isoformat()
                if START<=local<END:
                    out.append(dict(s=s,topic=t,m=market(s),day=local,title=title,source=source,url=item.findtext('link'),tone=tone))
    return out


def prepare():
    days = [f'{2025+i//12}-{1+i%12:02}-26' for i in range(9,23)]+[END]
    px = batch(years,[x[1] for x in MARKETS.values()]+list(STOCKS))
    keys = [(t,r,d,e) for d,e in zip(days,days[1:]) for t in TOPICS for r in ('CN','US')]
    feed = batch(news,keys)
    if len(px)!=len(STOCKS)+3 or len(feed)!=len(keys):
        raise ValueError('Incomplete retrieval. Re-run to retry missing keys and preserve existing series.')
    items = sorted([n for v in feed.values() for n in v],key=lambda a:(a['day'],a['s'],a['tone'],a['title']))
    rows,seen,nextday = [],set(),{}
    for x in items:
        s,m = x['s'],x['m']
        b,r = px[MARKETS[m][1]],px[s]
        k = (s,re.sub(r'[\W_]','',x['title'].lower()))
        if k in seen:
            continue
        seen.add(k)
        ds = list(b)
        i = next((j for j,d in enumerate(ds) if d>x['day']),None)
        if i is None or i<20 or i+5>=len(ds) or any(d not in r for d in ds[i-20:i+6]):
            continue
        cutoff = CUT if x['day']<CUT else END
        if ds[i+5]>=cutoff or i<nextday.get(s,0):
            continue
        tr = simulate([r],ds[i+1:i+6],m)
        if tr is None:
            continue
        nextday[s] = i+6
        def ret(n):
            return pct(r[ds[i]][1],r[ds[i-n]][1])
        gap = pct(r[ds[i]][1],st.mean(r[d][1] for d in ds[i-19:i+1]))
        ex = ret(1)-pct(b[ds[i]][1],b[ds[i-1]][1])
        env = pct(b[ds[i]][1],b[ds[i-5]][1])
        heat = '过热' if gap>=10 or ret(1)>=7 or ret(5)>=12 else '温和' if ex>0 and gap>0 else '未确认'
        rows.append(dict(**x,**tr,anchor=ds[i],segment='train' if x['day']<CUT else 'validation',heat=heat,ex=ex,gap=gap,env=env,
                         alpha=tr['net']-pct(b[ds[i+5]][1],b[ds[i+1]][0])))
    return rows,len(feed),len(items)


def main():
    CACHE.mkdir(exist_ok=True)
    rows,n,articles = prepare()
    train = [r for r in rows if r['segment']=='train']
    val = [r for r in rows if r['segment']=='validation']
    prior = st.mean(x['alpha']>0 for x in train)
    def freq(a):
        return (sum(x['alpha']>0 for x in a)+10*prior)/(len(a)+10)
    for x in val:
        group = [a for a in train if (a['heat'],a['tone'])==(x['heat'],x['tone'])]
        x['forecast'] = freq(group)
    def summary(rs):
        return dict(**statistics(rs),alpha=st.median(x['alpha'] for x in rs) if rs else None,beat=sum(x['alpha']>0 for x in rs))
    out = dict(feeds=n,articles=articles,train=summary(train),validation=summary(val),prior=prior,
               brier=st.mean((x['forecast']-(x['alpha']>0))**2 for x in val),
               baseline=st.mean((prior-(x['alpha']>0))**2 for x in val),groups=[],themes=[])
    for sign in [1,-1]:
        for h in ['过热','温和','未确认']:
            a = [x for x in train if x['heat']==h and x['tone']==sign]
            v = [x for x in val if x['heat']==h and x['tone']==sign]
            out['groups'].append([sign,h,summary(a),freq(a),summary(v)])
    for t in TOPICS:
        out['themes'].append([t,summary([x for x in train if x['topic']==t]),summary([x for x in val if x['topic']==t])])
    (CACHE/'result.json').write_text(json.dumps(out,ensure_ascii=False))
    (CACHE/'rows.json').write_text(json.dumps(rows,ensure_ascii=False))
    print(out)


if __name__=='__main__':
    main()
