"""Public daily quotes, TTM operating results and timestamped RSS metadata."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, time, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlencode, urlsplit
from zoneinfo import ZoneInfo
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from universe import MARKETS, STOCKS, TOPICS, market, yahoo

UTC = timezone.utc
SG = ZoneInfo('Asia/Singapore')


def fetch(url):
    return subprocess.check_output(['curl','-fsSL','--proto','=https','--connect-timeout','7',
        '--max-time','20','--max-filesize','5000000','--retry','1','-A','Mozilla/5.0',url], stderr=subprocess.PIPE)


def batch(fn, keys):
    values = {}
    with ThreadPoolExecutor(4) as pool:
        tasks = {pool.submit(fn,k):k for k in keys}
        for job in as_completed(tasks):
            k = tasks[job]
            try:
                values[k] = job.result()
            except (ValueError,TypeError,IndexError,KeyError,ET.ParseError,AttributeError,subprocess.CalledProcessError) as e:
                print('No result', k, type(e).__name__, e.stderr[:120] if isinstance(e,subprocess.CalledProcessError) else str(e)[:70])
    return {k:values[k] for k in keys if k in values}


def cutoff(m, now):
    local = now.astimezone(ZoneInfo(MARKETS[m][3]))
    return (local.date()-timedelta(days=int(local.time()<time(MARKETS[m][4],30)))).isoformat()


def prices(s, now):
    url = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='+s+',day,,,135,qfq'
    r = json.loads(fetch(url))['data'][s]
    rows = {}
    for x in r.get('qfqday') or r['day']:
        o,c,h,l,v = map(float,x[1:6])
        if x[0]<=cutoff(market(s),now) and 0<l<=min(c,o)<=max(c,o)<=h and (v>0 or s not in STOCKS):
            rows[x[0]] = (o,c,h,l,v)
    if len(rows)<6 or list(rows)!=sorted(rows):
        raise ValueError('Incomplete history')
    return '腾讯',rows


def alternative(s, now):
    if s=='sh000300':
        r=json.loads(fetch('https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh000300&scale=240&ma=no&datalen=135'))
        return '新浪',{x['day']:tuple(float(x[k]) for k in ('open','close','high','low','volume')) for x in r if x['day']<=cutoff('cn',now)}
    t='^HSI' if s=='hkHSI' else yahoo(s)
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(t)+'?range=6mo&interval=1d'
    r=json.loads(fetch(url))['chart']['result'][0]
    meta=r['meta']
    zone=ZoneInfo(MARKETS[market(s)][3])
    def day(ts):
        return datetime.fromtimestamp(ts,zone).date().isoformat()
    q=r['indicators']['quote'][0]
    adj=r['indicators']['adjclose'][0]['adjclose']
    rows={}
    for i,ts in enumerate(r['timestamp']):
        d=day(ts)
        if d>cutoff(market(s),now):
            continue
        o,c,h,l,v=(q[k][i] for k in ('open','close','high','low','volume'))
        if not v and d==day(meta['regularMarketTime']):
            # The last daily row on HK half days may contain only a zero-volume indication.
            bars=json.loads(fetch(url.replace('6mo&interval=1d','5d&interval=30m')))['chart']['result'][0]
            o=next((val for tm,val in zip(bars['timestamp'],bars['indicators']['quote'][0]['open'])
                    if datetime.fromtimestamp(tm,zone).isoformat().startswith(d+'T09:30:')),None)
            if o is not None:
                o=round(o,meta.get('priceHint',5))
            c,v=meta['regularMarketPrice'],meta['regularMarketVolume']
            h,l=meta['regularMarketDayHigh'],meta['regularMarketDayLow']
        if not all([o,c,h,l,v,adj[i]]) or not 0<l<=min(o,c)<=max(o,c)<=h:
            continue
        f=adj[i]/q['close'][i] if q['close'][i] else 1
        rows[d]=(o*f,c*f,h*f,l*f,v)
    if len(rows)<6:
        raise ValueError('No alternate history')
    f=meta['regularMarketPrice']/rows[max(rows)][1] if max(rows)==day(meta['regularMarketTime']) else 1
    return 'Yahoo',{d:tuple(round(v*f,5) for v in row[:4])+(row[4],) for d,row in rows.items()}


def financials(s,now):
    t=yahoo(s)
    keys=['trailingOperatingRevenue','trailingOperatingIncome','trailingNetIncome']
    end=now.replace(hour=0,minute=0,second=0,microsecond=0)
    params=urlencode(dict(symbol=t,type=','.join(keys),period1=int((end-timedelta(days=570)).timestamp()),period2=int(end.timestamp())),safe=',')
    raw=json.loads(fetch('https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/'+t+'?'+params))
    periods={}
    for item in raw['timeseries']['result']:
        k=item['meta']['type'][0]
        for x in item.get(k,[]):
            if x and x['periodType']=='TTM' and x['asOfDate']<=now.date().isoformat():
                periods.setdefault((x['asOfDate'],x['currencyCode']),{})[k]=x['reportedValue']['raw']
    d,cur=max(p for p,x in periods.items() if x.get(keys[0],0)>0 and keys[1] in x)
    rev,op,net=(periods[d,cur].get(k) for k in keys)
    return dict(date=d,currency=cur,revenue=rev/1e6,margin=100*op/rev,netMargin=None if net is None else net*100/rev,seen=now.isoformat())


POS=re.compile('签约|签署|获批|投产|量产|交付|中标|首发|发布|推出|上线|采购|签订|上调|超预期|盈利增长|开源|订单|launch|unveil|announc|approv|wins? |deal with|contract|partners? with|rolls? out|raises? guidance|beats? estimates',re.I)
NEG=re.compile('被盗|遭窃|停用|诉讼|泄露|下调|制裁|亏损扩大|取消|调查|推迟|叫停|延期|否认|辟谣|减持|警示|breach|lawsuit|downgrade|delay|probe|cuts? guidance|denies|hack|outage|recall|disrupt',re.I)
NOISE=re.compile('目标价|值得买|竞赛|工程实践|awards?|股东|分析师|获奖|或将|拟于|传闻|有望|概念股|涨停|股价|传出|rumou?r|should you|price target|stocks? to|shares? (rise|jump)|[?？]',re.I)


def headlines(key,now):
    topic,region=key
    _,zh,en,kw,_=TOPICS[topic]
    us=region=='US'
    params=dict(q=(en if us else zh)+' when:3d',hl='en-US' if us else 'zh-CN',gl=region,ceid='US:en' if us else 'CN:zh-Hans')
    root=ET.fromstring(fetch('https://news.google.com/rss/search?'+urlencode(params,quote_via=quote)))
    result=[]
    for x in root.findall('./channel/item'):
        link=x.findtext('link','')
        source=x.findtext('source','')[:60]
        title=x.findtext('title','').removesuffix(' - '+source).strip()
        dt=parsedate_to_datetime(x.findtext('pubDate')).astimezone(UTC)
        if not source or not re.search(kw,title,re.I) or urlsplit(link).netloc!='news.google.com' or not link.startswith('https://') or not now-timedelta(hours=72)<=dt<=now:
            continue
        tone=-1 if NEG.search(title) else int(bool(POS.search(title) and not NOISE.search(title)))
        hits=[s for s,(_,_,t,aliases) in STOCKS.items() if t==topic and any(a.lower() in title.lower() for a in aliases.split('|'))]
        result.append(dict(topic=topic,title=title[:160],url=link,source=source,published=dt.isoformat(),seen=now.isoformat(),tone=tone,hits=hits))
    pubs={}
    for item in sorted(result,key=lambda a:(bool(a['hits']),a['published']),reverse=True):
        pubs.setdefault(item['source'],item)
    return list(pubs.values())[:7]


def merge_news(old,new,now):
    index={}
    for x in old+new:
        if datetime.fromisoformat(x['published'])>=now-timedelta(days=62):
            key=(x['topic'],re.sub(r'[\W_]','',x['title'].casefold()))
            index.setdefault(key,x)
    return sorted(index.values(),key=lambda a:a['published'],reverse=True)


def collect(now):
    indices=[x[1] for x in MARKETS.values()]
    px=batch(lambda s:prices(s,now),indices)
    if px:
        px.update(batch(lambda s:prices(s,now),list(STOCKS)))
    px.update(batch(lambda s:alternative(s,now),[s for s in indices+list(STOCKS) if s not in px]))
    facts=batch(lambda s:financials(s,now),list(STOCKS))
    feeds=batch(lambda k:headlines(k,now),[(t,r) for t in TOPICS for r in ('CN','US')])
    return px,facts,feeds
