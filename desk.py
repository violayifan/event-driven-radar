"""Independent reading desk. This module runs after portfolio construction."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import urlencode,urlsplit
import xml.etree.ElementTree as ET

from sector_map import CHAIN, EDGES, READINGS
from voices import AUTHORS, cards, download, parallel, public_posts, subjects

UTC=timezone.utc
SG=timezone(timedelta(hours=8))
CACHE=Path('desk-state.json')
OFFICIAL=[
 ('2026-12-27','国内','国家统计局','1—11 月规模以上工业企业利润同比增长 14.8%','工业利润','行业分化仍需核对。电子制造景气与软件、医疗的现金回款是不同指标。','https://www.stats.gov.cn/sj/zxfbhjd/202612/t20261227_1966160.html'),
 ('2026-12-21','国内','全国银行间同业拆借中心 · 政府转载','12 月一年期 LPR 为 3.0%，五年期以上为 3.5%','信用成本','贷款报价利率提供融资成本参照。继续观察企业中长期融资和信用需求。','https://jrjgj.suzhou.gov.cn/szdfjr/jrsx/202612/ab7b6f91f4c9447ca2857f633149631d.shtml'),
 ('2026-12-10','香港','香港金管局','香港基本利率调整至 4.5%','港元流动性','基本利率与实际拆息可能不同步。关注港元资金成本和长久期资产的估值变化。','https://www.hkma.gov.hk/eng/news-and-media/press-releases/2026/12/20261210-3/'),
 ('2026-12-09','美国','美联储','联邦基金目标区间上调 25 个基点至 4.00%–4.25%','政策利率','政策收紧会提高折现率压力。对照下一次通胀、就业与债券收益率，避免仅据会议标题推断股价。','https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm')
]
MACRO={
 '美国':('Federal Reserve OR US Treasury yields OR CPI inflation OR US payrolls','US',r'Fed\b|inflation|Treasur(y|ies)|CPI|FOMC|payrolls|jobless claims|PCE|US GDP'),
 '国内':('央行 OR 逆回购 OR LPR OR 制造业PMI OR 人民币中间价','CN',r'中国人民银行|央行|LPR|PMI|逆回购|降准|人民币|社融|工业企业利润'),
 '香港':('香港金管局 OR 港元拆息 OR 香港银行同业拆息 OR HIBOR','HK',r'港元|香港金管局|金管局|HIBOR|港幣|港汇|港匯'),
 '全球':('ECB OR BOJ OR Brent crude OR dollar index','US',r'ECB|BOJ\b|central bank|Brent|crude oil|dollar index|Treasur(y|ies)')
}
FILTERS={
 'chips':r'集成电路|PCB|晶圆|光刻|半导体|电子制造|封测|先进封装|芯片',
 'memory':r'存储|存儲|内存|闪存',
 'models':r'基础模型|多模态|推理模型|模型能力|语言模型|大模型',
 'software':r'软件|计算机行业|应用层|AI应用|AI互联网|云ERP|SaaS|智能体|AI办公|Agentforce',
 'healthcare':r'医疗|医药|药物研发|AI制药|生物科技|创新药|诊断|医院|health care',
 'robot':r'机器人|工业自动化|智能制造|机械臂',
 'power':r'电网|电力|电气设备|核电|发电|燃气轮机|变压器|电源设备|光伏|储能',
 'cyber':r'网络安全|网安|信息安全|数据安全|安全软件|AI安全|零信任',
 'quantum':r'量子',
 'crypto':r'数字资产|加密资产|数字货币|区块链|虚拟资产|交易所代币',
 'cloud':r'算力|数据中心|CPO\b|光纤|光模块|AIDC|云计算|服务器'
}
LENS=[
 (r'原油|石油|Brent|crude oil','能源成本','油价与通胀预期','区分供给中断和需求变化，跟踪能源成本向运输、制造和利率预期的传导。'),
 (r'就业|失业|payroll|jobless|employment','就业','美国就业需求','就业走弱可能同时压低利率预期和企业需求，需结合工资变化判断。'),
 (r'通胀|CPI|PCE|inflation','通胀','通胀与利率预期','对比核心与整体通胀，检查利率预期和长期成长股估值是否同向变化。'),
 (r'国债|收益率|treasur|yield|bond market','债市','债券收益率','收益率上行会抬高长久期资产的折现压力，也可能提高新建算力项目融资成本。'),
 (r'汇率|人民币|港汇|港匯|dollar index|forex|yen','汇率','汇率与资金流','区分出口收入折算和进口设备成本，核对企业实际币种敞口。'),
 (r'逆回购|流动性|拆息|HIBOR|港元|港幣|liquidity','资金面','银行间流动性','操作规模应扣除到期量，结合短端资金价格观察实际松紧。'),
 (r'PMI|GDP|工业|零售|manufacturing','增长','经济活动','企业订单和库存应与总量指标交叉验证，留意软硬件采购的时滞。'),
 (r'Fed\b|ECB|BOJ|央行|金管局|利率|LPR|FOMC|政策|central bank','货币政策','央行政策','区分正式决议、官员讲话和市场定价，观察融资条件与风险偏好。')
]
def lens(title):
    return next(((k,name,note) for p,k,name,note in LENS if re.search(p,title,re.I)),
                ('跨市场','全球风险偏好','核对事件是否改变利率、汇率或企业融资成本。'))

def clean(text):
    return ' '.join(unescape(re.sub(r'<[^>]*>',' ',text)).split())


def yields(now):
    # Retain the last two actually published US observations. The source date is a US date.
    base='https://home.treasury.gov/resource-center/data-chart-center/interest-rates/'
    year=now.year
    rates={}
    for y in [year,year-1]:
        root=ET.fromstring(download(base+'pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value='+str(y)))
        for node in root.findall('.//{*}properties'):
            row={child.tag.split('}')[-1]:child.text for child in node}
            if not all(row.get(k) for k in ('NEW_DATE','BC_2YEAR','BC_10YEAR')):continue
            day=row['NEW_DATE'][:10]
            if day<=now.date().isoformat():
                rates[day]=(float(row['BC_2YEAR']),float(row['BC_10YEAR']))
        if len(rates)>=2:break
    if len(rates)<2:return []
    prev,d=sorted(rates)[-2:]
    if (now.date()-datetime.fromisoformat(d).date()).days>10:return []
    short,long=rates[d]
    delta=round(100*(long-rates[prev][1]))
    diff=round(100*(long-short))
    caption=f'美债 10 年期 {long:.2f}%（{delta:+d} bp），2 年期 {short:.2f}%'
    note=f'10 年与 2 年利差 {diff:+d} bp。'
    note+=('长端收益率上行，需观察高估值软件和数据中心融资的折现压力。' if delta>0 else
           '长端收益率回落，结合盈利预期判断估值支撑是否持续。' if delta<0 else '长端日变动有限，继续跟踪政策预期和期限溢价。')
    return [dict(date=d,region='美国',category='美债曲线',label='美债曲线',title=caption,source='美国财政部',grade=3,
                 published=d+'T00:00:00+00:00',summary=note,sourceType='官方日度数据',
                 url=base+'TextView?type=daily_treasury_yield_curve&field_tdr_date_value='+str(d[:4]))]

def macro_feed(key,now):
    if key=='UST':return yields(now)
    official={'Fed':('美国','美联储','https://www.federalreserve.gov/feeds/press_monetary.xml'),
              'ECB':('全球','欧洲央行','https://www.ecb.europa.eu/rss/press.html')}
    if key in official:
        region,authority,url=official[key]
    else:
        region=key
        query,gl,pattern=MACRO[key]
        hl={'CN':'zh-CN','HK':'zh-HK','US':'en-US'}[gl]
        params=dict(q='('+query+') when:7d',hl=hl,gl=gl,ceid={'CN':'CN:zh-Hans','HK':'HK:zh-Hant','US':'US:en'}[gl])
        url='https://news.google.com/rss/search?'+urlencode(params)
    rows=[]
    for x in ET.fromstring(download(url)).findall('./channel/item'):
        try:
            stamp=parsedate_to_datetime(x.findtext('pubDate')).astimezone(UTC)
            link=x.findtext('link','')
            if not link.startswith('https://') or urlsplit(link).hostname!=urlsplit(url).hostname:continue
            if not now-timedelta(days=35 if key in official else 7)<=stamp<=now:continue
            source=authority if key in official else x.findtext('source','')[:60].strip()
            title=clean(x.findtext('title','')).removesuffix(' - '+source)[:180]
            if not title or not source or (key not in official and not re.search(pattern,title,re.I)):continue
            if re.search(r'推荐|立省|advertorial|buy now|stock picks|彩票|sweepstakes',title,re.I):continue
            if key=='国内' and (re.search('韩国|日本|俄罗斯|英国|越南|欧洲央行|批准|数字人民币面客|数字人民币钱包',title) or not re.search('中国|逆回购|人民银行|LPR|PMI|人民币|社融|降准|降息',title)):continue
            if key=='香港' and not re.search('息|汇率|匯率|匯價|資金|资金|流動性|流动性|銀行體系|HIBOR',title,re.I):continue
            if key=='香港' and not re.search('拆息|匯率|匯價|汇率|利率|资金|資金|流動性|流动性|銀行體系|HIBOR',title,re.I):continue
            if key=='全球' and not re.search(r'ECB|BOJ\b|Brent|crude oil|dollar index',title,re.I):continue
            grade=3 if key in official else 2 if re.search('Reuters|Bloomberg|新华社|第一财经|财联社|香港經濟日報|CNBC|证券时报|MarketWatch|Financial Times|WSJ|中国证券报|央視|华尔街日报',source,re.I) else 1
            channel,label,note=lens(title)
            if region=='香港' and channel=='资金面':
                note='比较隔夜与一个月拆息，区分年末短期资金需求和持续融资压力，再看港股利率敏感行业。'
            if region=='国内' and '中间价' in title:
                note='观察中间价和离岸汇率是否同向。人民币走强有利于降低部分进口成本，也可能压低出口收入折算。'
            if region=='美国' and re.search('minutes|await|preview',title,re.I):
                note='市场正等待政策信息。关注对通胀、就业和后续利率路径的措辞，暂不视为新决议。'
            rows.append(dict(title=title,url=link,source=source,date=stamp.astimezone(SG).date().isoformat(),
                region=region,category=channel,label=label,summary=note,sourceType='政策发布' if grade==3 else '报道标题',
                published=stamp.isoformat(),grade=grade))
        except (TypeError,ValueError,AttributeError):
            continue
    return sorted(rows,key=lambda r:(r['date'],r['grade'],r['published']),reverse=True)[:25]

def macro_cards(items,now):
    rows=[dict(date=d,region=r,source=s,title=t,category=c,label=c,summary=b,url=u,grade=3,sourceType='政策与统计',
               published=d+'T00:00:00+08:00') for d,r,s,t,c,b,u in OFFICIAL if d<=now.astimezone(SG).date().isoformat()]
    fixed={r['url'] for r in rows}
    rows+= [x for x in items if x['url'] not in fixed and now-timedelta(days=45)<=datetime.fromisoformat(x['published'])<=now]
    seen=set()
    out=[]
    for row in sorted(rows,key=lambda v:(v['date'],v['grade'],v['published']),reverse=True):
        k=row['region'],re.sub(r'[\W_]+','',row['title'].casefold())[:44]
        if k in seen:continue
        seen.add(k)
        out.append(row)
    return out

def topic_tags(title):
    return sorted(set([t for t in subjects(title) if t in CHAIN]+[k for k,p in FILTERS.items() if re.search(p,title,re.I)]))


HK_LIST='https://www.cmschina.com.hk/Research/HK-Research'
GLOBAL={
 '高盛':('goldmansachs.com','Goldman Sachs|高盛'),
 '摩根士丹利':('morganstanley.com','Morgan Stanley|大摩|摩根士丹利'),
 '摩根大通':('jpmorgan.com',r'J\.?P\.?\s?Morgan|摩根大通'),
 '瑞银':('ubs.com',r'\bUBS\b|瑞银'),
 'Gartner':('gartner.com','Gartner'),
 'IDC':('idc.com',r'\bIDC\b'),
 'Omdia':('omdia.com','Omdia'),
 'Counterpoint':('counterpointresearch.com','Counterpoint Research'),
 'SEMI':('semi.org',r'\bSEMI\b'),
 '国际能源署':('iea.org',r'\bIEA\b|国际能源署'),
 '彭博新能源财经':('about.bnef.com','BloombergNEF|BNEF|彭博新能源财经'),
 '国际机器人联合会':('ifr.org','International Federation of Robotics'),
 'CoinShares':('coinshares.com','CoinShares'),
 '麦肯锡':('mckinsey.com','McKinsey|麦肯锡'),
 'IQVIA':('iqvia.com','IQVIA'),
 'PitchBook':('pitchbook.com','PitchBook'),
 'CB Insights':('cbinsights.com','CB Insights'),
 '招银国际':('cmbi.com.hk','招银国际|招銀國際|CMB International'),
 '交银国际':('bocomgroup.com','交银国际|交銀國際|BOCOM International'),
 '招商证券国际':('cmschina.com.hk','招商证券国际|招商香港|招商證券國際'),
 '中信证券':('citics.com','中信证券'),
 '华泰证券':('htsc.com.cn','华泰证券'),
 '中金公司':('cicc.com','中金公司|中金研报'),
}
def geography(name):
    if re.search(r'香港|中银国际|招商证券国际|招银国际|交银国际|中泰国际|建银国际',name):return 'hk'
    if name=='TrendForce':return 'tw'
    if re.search('证券|研究院|智库|金鼎|中金公司|太平洋|国家卫健委|工信部|大公国际|咨询|金融界',name) and name!='凯捷研究院':return 'cn'
    return 'global'

def hk_research(now):
    rows=[]
    for block in re.findall(r'<tr\b[^>]*>(.*?)</tr>',download(HK_LIST),re.S|re.I):
        if 'reportClick(' not in block:continue
        values=[clean(v) for v in re.findall(r'<td\b[^>]*>(.*?)</td>',block,re.S|re.I)]
        if len(values)<3:continue
        title,d=values[0],values[-1]
        if not re.fullmatch(r'\d{4}-\d\d-\d\d',d) or not re.search('[一-鿿]',title) or d>now.astimezone(SG).date().isoformat():continue
        themes=topic_tags(title)
        if themes:
            rows.append(dict(title=title[:180],topics=themes,source='招商证券国际',date=d,kind='券商题录',url=HK_LIST))
    return rows

def global_query(q,now):
    lang='CN' if re.search('[一-鿿]',q) else 'US'
    params=dict(q=q+' when:14d',hl='zh-CN' if lang=='CN' else 'en-US',gl=lang,ceid='CN:zh-Hans' if lang=='CN' else 'US:en')
    entries=ET.fromstring(download('https://news.google.com/rss/search?'+urlencode(params)))
    results=[]
    for item in entries.findall('./channel/item'):
        node=item.find('source')
        if node is None:continue
        link=item.findtext('link','')
        if not link.startswith('https://news.google.com/'):continue
        d=parsedate_to_datetime(item.findtext('pubDate')).astimezone(UTC)
        if not now-timedelta(days=14)<=d<=now:continue
        src=(node.text or '').strip()[:50]
        title=clean(item.findtext('title','')).removesuffix(' - '+src)[:185]
        tags=topic_tags(title)
        if not tags or re.search('lawsuit|we are hiring|hiring for|诉讼|招募|征集|招聘',title,re.I):continue
        host=urlsplit(node.get('url','')).hostname or ''
        for name,(site,pattern) in GLOBAL.items():
            first=host==site or host.endswith('.'+site)
            if not first and not (re.search(pattern,title,re.I) and re.search(
                r'(?:forecast|project|report|analyst|outlook|estimate|sees|predict|expects|research|warns|according to|revises|upgrades?|downgrades?|预计|研究|认为|预测|看好|研报|上调|下调|发布|展望|指出|[:：])',title,re.I)):continue
            results.append(dict(date=d.astimezone(SG).date().isoformat(),title=title,topics=tags,source=name,
                                via=src,kind='机构原文' if first else '机构引述',url=link))
            break
    return sorted(results,key=lambda x:x['date'],reverse=True)[:12]

QUERIES=[
 '("Morgan Stanley" OR "Goldman Sachs" OR UBS) (software OR AI OR semiconductor) outlook',
 '(Omdia OR "Counterpoint Research" OR Gartner OR IDC OR SEMI) (AI OR software OR chips) forecast',
 '("Goldman Sachs" OR "Morgan Stanley" OR IQVIA OR McKinsey) (healthcare OR robotics OR drug discovery) research',
 '(BloombergNEF OR IEA) (electricity OR power OR data centers) outlook',
 '(CoinShares OR Grayscale OR "Galaxy Research") (bitcoin OR crypto OR stablecoin OR digital asset) (outlook OR flows OR research)',
 '(Gartner OR IDC OR PitchBook) (cybersecurity OR quantum computing) forecast',
 '(招银国际 OR 交银国际 OR 招商香港) (科技 OR 医疗 OR 算力 OR 软件 OR 机器人)',
 '(中金公司 OR 华泰证券 OR 中信证券) (人工智能 OR 半导体 OR 存储 OR 创新药) 研报'
]
def professional(key,now):
    if isinstance(key,int):return broker_page(key,now)
    if key=='hk':return hk_research(now)
    return global_query(key,now)

def institution_key(r):
    return r['source'],re.sub(r'[\W_]+','',r['title'].casefold())[:65]

def broker_page(page,now):
    day=now.astimezone(SG).date()
    args=dict(industryCode='*',pageSize=100,industry='*',rating='*',ratingChange='*',
              beginTime=day-timedelta(days=15),endTime=day,pageNo=page,p=page,fields='',qType=1,
              orgCode='',author='',rcode='',beginRating='*',endRating='*')
    raw=json.loads(download('https://reportapi.eastmoney.com/report/list?'+urlencode(args,safe='*')))
    rows=[]
    for v in raw['data']:
        code=v['infoCode']
        if not re.fullmatch('AP[0-9]+',code):continue
        title=clean(v['title'])[:180]
        topics=topic_tags(title)
        d=v['publishDate'][:10]
        if not topics or not v.get('orgSName') or d>day.isoformat():continue
        if not re.search('证券|研究院|智库|大公国际|咨询|太平洋',v['orgSName']):continue
        rows.append(dict(title=title,topics=topics,source=v['orgSName'][:45],date=d,kind='券商题录' if '证券' in v['orgSName'] or v['orgSName']=='太平洋' else '研究题录',
            url='https://data.eastmoney.com/report/zw_industry.jshtml?infocode='+code))
    return rows

def broker_summary(url):
    # Only public text. Extract one short observation when present; do not infer an analyst rating.
    if not re.fullmatch(r'https://data\.eastmoney\.com/report/zw_industry\.jshtml\?infocode=AP\d+',url):return ''
    page=download(url)
    body=page.split('class="ctx-content">',1)[-1].split('</div>',1)[0] if 'class="ctx-content">' in page else ''
    for p in re.findall(r'<p[^>]*>(.*?)</p>',body,re.S):
        for sentence in re.split(r'[。！？]',clean(p)):
            if 14<=len(sentence)<=46 and not sentence.startswith(('风险','声明','免责声明')) and re.search('需求|增长|降本|下降|风险|技术|渗透|资本开支|订单|产能|商业化|扩产|收入',sentence) and not re.search('推荐|证券代码|评级|标的|建议买入',sentence):
                return sentence+'。'
    return ''

def research_cards(items,news,now):
    rows=list(item for item in items if item['date']>=(now-timedelta(days=31)).date().isoformat())
    for x in news:
        if x.get('tier') not in ('机构原文','机构引述'):continue
        tags=[k for k in x['topics'] if k in CHAIN]
        if not tags:continue
        date=datetime.fromisoformat(x['published']).astimezone(SG).date().isoformat()
        rows.append(dict(title=x['title'],url=x['url'],source=x['origin'],via=x['source'],date=date,topics=tags,
                         kind=x['tier'],summary=x['why'] if x['tone'] else '标题未给出确定方向，需查看公开原文。',rule=True))
    unique={}
    for r in rows:
        if re.search(r'风险提示|免责声明',r.get('excerpt','')):
            r={k:v for k,v in r.items() if k!='excerpt'}
            r['kind']='研究题录'
        unique.setdefault(institution_key(r),dict(r,region=geography(r['source'])))
    return sorted(unique.values(),key=lambda r:r['date'],reverse=True)[:260]

def pull(state,now):
    stamp=now.isoformat()
    def due(k,minutes):
        last=state.get(k,{}).get('checked')
        return not last or now-datetime.fromisoformat(last)>=timedelta(minutes=minutes)
    if due('macro',30):
        groups=parallel(lambda k:macro_feed(k,now),list(MACRO)+['Fed','ECB','UST'])
        old=state.get('macro',{}).get('rows',[])
        pooled={x['url']:x for v in groups.values() for x in v or []}
        for x in old:
            if datetime.fromisoformat(x['published'])>=now-timedelta(days=7):pooled.setdefault(x['url'],x)
        state['macro']=dict(rows=macro_cards(list(pooled.values()),now)[:130],checked=stamp,feeds=sum(bool(a) for a in groups.values()))
    if due('broker',90):
        old=state.get('broker',{}).get('rows',[])
        pages=parallel(lambda i:professional(i,now),[1,2,3,'hk']+QUERIES)
        gathered={institution_key(x):x for page in pages.values() for x in page or []}
        for model in old:
            if model.get('excerpt') or institution_key(model) not in gathered:
                gathered[institution_key(model)]=model
        ranked=sorted(gathered.values(),key=lambda r:r['date'],reverse=True)
        to_read=[]
        for t in CHAIN:
            first=next((v for v in ranked if t in v['topics'] and v['url'].startswith('https://data.eastmoney.com/') and v['date']>=(now-timedelta(days=7)).date().isoformat()),None)
            if first and 'excerpt' not in first:to_read.append(first['url'])
        for url,sentence in parallel(broker_summary,dict.fromkeys(to_read)).items():
            if sentence:
                next(r for r in ranked if r['url']==url).update(excerpt=sentence,kind='公开摘要')
        state['broker']=dict(rows=ranked[:230],checked=stamp,feeds=sum(bool(p) for p in pages.values()),total=len(pages))
    if due('x',90):
        state['x']=public_posts(state.get('x',{}),now)
    return state

def overview(state,data,now):
    macro=state.get('macro',{})
    broker=state.get('broker',{})
    x=state.get('x',{})
    return dict(chain=CHAIN,edges=EDGES,readings=[[*r,geography(r[2])] for r in READINGS],
        macro=macro_cards(macro.get('rows',[]),now),research=research_cards(broker.get('rows',[]),data['news'],now),
        posts=cards(x,now),authors=AUTHORS,checks={k:{a:v for a,v in block.items() if a in ('checked','feeds','profiles','total')}
            for k,block in state.items()})

def main():
    now=datetime.now(UTC).replace(microsecond=0)
    state=json.loads(CACHE.read_text()) if CACHE.exists() else {}
    state=pull(state,now)
    out=Path('public')
    data=json.loads((out/'live.json').read_text())
    brief=json.loads((out/'brief.json').read_text())
    desk=dict(brief,desk=overview(state,data,now))
    (out/'insights.json').write_text(json.dumps(desk,ensure_ascii=False,separators=(',',':'),allow_nan=False))
    CACHE.write_text(json.dumps(state,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n')
    print('desk coverage',desk['desk']['checks'])

if __name__=='__main__':
    main()
