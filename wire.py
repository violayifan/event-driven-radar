"""Public inputs for the live paper accounts. No brokerage credentials."""
from datetime import datetime, timedelta, time
from email.utils import parsedate_to_datetime
from subprocess import CalledProcessError
import json
import subprocess
from html import unescape
from news_rules import REVISION, grade, direction, normalized, shape, same_projection
import re
from urllib.parse import urlencode, urlsplit
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from feeds import fetch, batch, cutoff, alternative, SG, UTC, NOISE
from universe import MARKETS, market, WATCH_ONLY, TOPICS

# One primary industry per listing. Shared issuer aliases link the A/H lines.
THEMES = {t:v[:4] for t,v in TOPICS.items()}
THEMES.update(
    chips=('芯片与制造','AI芯片 OR 中芯国际 OR 芯片设备 OR 台积电','Nvidia OR TSMC OR ASML OR AMD','芯片|半导体|GPU|NVIDIA|foundry|semiconductor|晶圆'),
    memory=('存储','存储芯片 OR 闪存 OR 内存 OR 美光','Micron OR HBM OR NAND OR DRAM OR Sandisk','存储|闪存|内存|HBM|DRAM|NAND|memory chip|SSD|flash prices'),
    cloud=('云与算力','云计算 OR 光模块 OR 服务器','Azure OR AWS OR cloud computing OR AI servers','云计算|云服务|光模块|服务器|Azure|AWS|cloud computing|AI servers'),
)
GROUPS = {
'models': {
'model': 'hk00020 商汤|SenseTime;hk00100 MiniMax|稀宇;hk02513 智谱|Z.ai|GLM-;hk06682 第四范式|4Paradigm;hk09888 百度|Baidu|文心一言;sz002230 科大讯飞|讯飞星火;sz300418 昆仑万维|天工大模型;usANT.OQ Anthropic|Claude;usGOOGL.OQ Alphabet|Google|Gemini|谷歌;usMETA.OQ Meta Platforms|Llama|Meta AI',
'software': 'sh688111 金山办公|WPS AI'},
'cyber': {
'security': 'hk00700 腾讯安全|腾讯云安全|Tencent Cloud Security;sh601360 三六零|360安全;sh688561 奇安信;sz002268 电科网安;sz300369 绿盟科技;sz300454 深信服;usCRWD.OQ CrowdStrike;usFTNT.OQ Fortinet|飞塔;usNET.N Cloudflare;usOKTA.OQ Okta;usPANW.OQ Palo Alto Networks|派拓网络;usS.N SentinelOne;usZS.OQ Zscaler'},
'quantum': {
'qcomm': 'hk00728 中国电信|China Telecom;sh603232 格尔软件;sh688027 国盾量子',
'quantum':'usIBM.N IBM|国际商业机器;usIONQ.N IonQ;usQBTS.OQ D-Wave|D Wave;usQUBT.OQ Quantum Computing Inc|QUBT;usRGTI.OQ Rigetti'},
'robot': {
'robot':'hk09880 优必选|UBTECH;sz300024 新松机器人|新松公司;usTSLA.OQ Tesla|Optimus|特斯拉',
'component':'hk02498 速腾聚创|RoboSense;hk02525 禾赛|Hesai;sh601689 拓普集团;sh688017 绿的谐波;sz002050 三花智控;sz002472 双环传动;usTER.OQ Teradyne|Universal Robots',
'automation':'sh688777 中控技术;sz300124 汇川技术;usROK.N Rockwell Automation|罗克韦尔自动化',
'surgical':'usISRG.OQ Intuitive Surgical|达芬奇手术机器人'},
'chips': {
'equipment':'hk00522 ASMPT|ASM Pacific;sh688012 中微公司;sz002371 北方华创;usAMAT.OQ Applied Materials|应用材料;usASML.OQ ASML|阿斯麦;usLRCX.OQ Lam Research|泛林半导体',
'foundry':'hk00981 中芯国际|SMIC;sh688981 中芯国际|SMIC;hk01347 华虹半导体|华虹宏力;usTSM.N TSMC|Taiwan Semiconductor|台积电',
'packaging':'sh600584 长电科技|JCET','sensor':'sh603501 豪威集团|韦尔股份|豪威科技',
'compute':'sh688041 海光信息|海光DCU;sh688256 寒武纪;usAMD.OQ AMD|超威半导体;usAVGO.OQ Broadcom|博通;usINTC.OQ Intel|英特尔;usMRVL.OQ Marvell|迈威尔;usNVDA.OQ NVIDIA|英伟达'},
'memory': {
'dram':'sz300223 北京君正;usMU.OQ Micron|美光',
'flash':'hk03986 兆易创新|GigaDevice;sh603986 兆易创新|GigaDevice;usSNDK.OQ Sandisk|闪迪',
'module':'sz301308 江波龙|Longsys;sh688525 佰维存储|Biwin',
'interface':'hk06809 澜起科技|Montage Technology;sh688008 澜起科技|Montage Technology;usSIMO.OQ Silicon Motion|慧荣科技',
'disk':'usSTX.OQ Seagate|希捷;usWDC.OQ Western Digital|西部数据|西数硬盘',
'system':'usNTAP.OQ NetApp;usP.N Pure Storage|Everpure'},
'cloud': {
'server':'hk00992 联想集团|联想服务器|Lenovo;sh603019 中科曙光;sz000977 浪潮信息;usDELL.N Dell Technologies|Dell|戴尔',
'network':'sz000938 紫光股份|新华三;usANET.N Arista Networks|Arista',
'optics':'sz300308 中际旭创;sz300502 新易盛',
'cloud':'hk09988 阿里巴巴|阿里云|Alibaba;usAMZN.OQ Amazon|AWS|亚马逊;usMSFT.OQ Microsoft|Azure|微软;usORCL.N Oracle|甲骨文',
'software':'sh600588 用友网络|用友'},
'crypto': {
'exchange':'hk00863 OSL集团|OSL Group|OSL交易所;hk03887 HashKey;usCOIN.OQ Coinbase;usHOOD.OQ Robinhood',
'treasury':'usMSTR.OQ MicroStrategy|Strategy Inc','mining':'usMARA.OQ MARA Holdings|Marathon Digital|MARA;usRIOT.OQ Riot Platforms|Riot Blockchain',
'payment':'sz300663 ST科蓝|科蓝软件'},
'power': {
'generation':'hk00002 中电控股|CLP Holdings;hk00902 华能国际;hk01816 中广核电力|中国广核;sh600011 华能国际;sh600900 长江电力;sh601985 中国核电;sz003816 中国广核|中广核电力;usCEG.OQ Constellation Energy;usNRG.N NRG Energy;usVST.N Vistra',
'grid':'sh600406 国电南瑞;usETN.N Eaton|伊顿','datacenter':'usVRT.N Vertiv|维谛技术'}
}
POOL, MATCH = {}, {}
for t, roles in GROUPS.items():
    for role, group in roles.items():
        for row in group.split(';'):
            s, names = row.split(' ',1)
            aliases = names.split('|')
            POOL[s] = dict(name=aliases[0], m=market(s), topic=t, role=role, watch=s in WATCH_ONLY)
            ticker = s[2:].split('.')[0]
            if market(s)=='us' and len(ticker)>2 and ticker not in ('NET','ANT','IBM'):
                aliases.append(ticker)
            MATCH[s] = re.compile('|'.join('(?<![a-z0-9])'+re.escape(n)+'(?![a-z0-9])' if n.isascii() else re.escape(n) for n in aliases),re.I)

def clock(m,d,opening=False):
    zone = ZoneInfo(MARKETS[m][3])
    return datetime.combine(datetime.fromisoformat(d).date(),time(9 if opening else MARKETS[m][4],30),zone).astimezone(UTC)

def quote(s, now):
    m = market(s)
    end = cutoff(m,now)
    try:
        raw = json.loads(fetch('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='+s+',day,,,350,qfq'))['data'][s]
        rows = {}
        for row in raw.get('qfqday') or raw['day']:
            o,c,h,l,v = map(float,row[1:6])
            if row[0]<=end and 0<l<=min(o,c)<=max(o,c)<=h and (s not in POOL or v>0):
                rows[row[0]] = (o,c,h,l,v)
        if len(rows)>=21 and max(rows)==end:
            return '腾讯',rows
    except (LookupError,ValueError,TypeError,OSError,AttributeError,CalledProcessError):
        rows = {}
    try:
        provider, other = alternative(s,now)
        if not rows or max(other)>max(rows):
            return provider,other
    except (LookupError,ValueError,TypeError,OSError,AttributeError,CalledProcessError):
        if not rows:
            raise
    return '腾讯',rows

RISK = {
    38:r'禁售|出口管制|限制出口|export (?:curbs?|ban|restrictions?)|blocked from|blacklist',
    37:r'立案|调查|制裁|被罚|违约|破产|regulatory probe|investigat|sanction|bankrupt|fined',
    36:r'订单(?:取消|削减|下降|下滑)|砍单|下调.{0,8}(?:指引|预期)|需求(?:下滑|疲软)|cuts? (?:outlook|guidance)|lowers? forecast|orders? (?:cut|cancel|fall)|loses? contract|weak demand',
    35:r'停产|暂停|中断|召回|延期|推迟|被叫停|(?:CEO|首席执行官|董事长).{0,20}(?:离职|辞职|下台|steps down|leaves|resigns)|halt|delay|recall|outage|disruption',
    33:r'被盗|泄露|遭(?:受|遇).{0,10}攻击|漏洞|breach|hacked|hit by|data leak',
    22:r'裁员|layoffs?|cuts? jobs',18:r'被诉|诉讼|被起诉|索赔|lawsuit|sued|litigation'}
POSITIVE = {
    '订单':r'签署|签约|合同|中标|订单|签订|采购|\b(?:wins?|secures?|contracts?|orders?|partnership|partners? with|(?:signs?|secures?|lands?|inks?|announces?) (?:a |an |the )?(?:\S+ ){0,4}deal with)\b',
    '投产':r'投产|量产|交付|部署|并网|\bdeploy|\bdelivery|\bships?\b|mass production',
    '景气':r'涨价|提价|价格上涨|上调.{0,6}指引|超预期|盈利增长|获批|approval|approved|raises? (?:guidance|prices)|beats? estimates',
    '发布':r'发布|开源|上线|推出|技术突破|首发|\blaunch|\bunveil|rolls? out|\brelease|\bbreakthrough'}
DENIAL = r'不实|辟谣|澄清|未受影响|并未|不涉及|could one|could this|may launch|否认|有望|传闻|没被盗|被曝|传出|据报|rumou?r|denies|denied|not affected|no impact|unaffected|[?？]'
CHAT = r'股价|涨跌|领涨|个股|盘点|主力|涨停|price target|stock (?:price|jumps|surges)|shares (?:rise|fall)|analyst rating|should you'
LINK = {
    'dram':r'HBM|DRAM|内存涨价','flash':r'NAND|闪存','foundry':r'晶圆代工|foundry',
    'equipment':r'光刻机|晶圆设备|lithography','compute':r'算力芯片|AI芯片|GPU',
    'server':r'AI服务器|AI servers','optics':r'光模块|transceiver','quantum':r'量子计算机|quantum computer',
    'model':r'大模型|foundation model','robot':r'人形机器人|humanoid','cloud':r'云计算|云服务|cloud computing',
    'generation':r'购电协议|power purchase agreement','exchange':r'虚拟资产交易所|crypto exchange'}

DENIAL_RE=re.compile(DENIAL,re.I)

def classify(x):
    a=x['title']
    hits=sorted(set(x.get('named',[]))|{s for s,regex in MATCH.items() if regex.search(a)})
    tagged={POOL[s]['topic'] for s in hits}
    topics=sorted(tagged|{t for t,v in THEMES.items() if re.search(v[3],a,re.I)})
    if x.get('host')=='newsletter.semianalysis.com' or re.search(r'Semi[ -]?Analysis',a,re.I):
        topics=sorted(set(topics)|{section(a)})
    if not topics:
        topics=[x['topic']]
    topic=next((t for t in topics if t in tagged),topics[0])
    sev=next((v for v,r in RISK.items() if re.search(r,a,re.I)),0)
    pos=next((k for k,r in POSITIVE.items() if re.search(r,a,re.I)),'')
    tier,weight,origin=grade(x)
    tone,kind,why,context=direction(a,sev,pos,DENIAL_RE.search(a) or NOISE.search(a))
    comment=bool(re.search(CHAT+'|slips|shares? slide|intraday|slumps|stock falls|stocks? drop|rating downgrade',a,re.I))
    if kind in ('价格承压','研究观点'):
        comment=False
    names={POOL[s]['name'] for s in hits}
    subject=(bool(hits) and (x.get('named') or MATCH[hits[0]].search(a).start()<=30) and len(names)==1 and not comment
             and not re.search(r'黑名单移除|移出|解除限制|drops?.{0,38}blacklist|remov.{0,55}blacklist|hit by .{0,20}delay|延期回复|回应|前总裁|副总裁|former CEO|warns of|detects |reports on|protects |criticizes|sues |finds |discovers |发现.{0,12}漏洞|阻止|协助|预警',a,re.I))
    direct=bool(subject and not context) if tone<0 else bool(hits and not comment and not context)
    scope='行业' if kind in ('价格承压','需求承压') or not hits else '公司' if direct else '相关'
    return dict(x,hits=hits,topics=topics,topic=topic,tone=tone,kind=kind,why=why,scope=scope,
                score=sev if tone<0 and direct else 0,direct=direct,comment=comment,
                hard=bool(tone>0 and (pos in ('订单','投产','景气') or x.get('named'))),
                tier=tier,weight=weight,origin=origin,rules=REVISION)

RESEARCH={
    'semi': ('"SemiAnalysis" OR "Semi Analysis"','"SemiAnalysis"'),
    'outlook':('集邦咨询 OR Omdia OR 大摩 OR 摩根大通 存储 OR 芯片 OR AI',
               'TrendForce OR Omdia OR Counterpoint OR "Morgan Stanley" NAND OR DRAM OR semiconductor'),
}
def section(a):
    if re.search(r'HBM|DRAM|NAND|存储|内存|flash prices|memory prices|memory chip',a,re.I):
        return 'memory'
    if re.search(r'cybersecurity|网络安全|勒索',a,re.I):
        return 'cyber'
    if re.search(r'data ?cent(?:er|re)|cloud|云计算|算力开支|数据中心',a,re.I):
        return 'cloud'
    if re.search(r'GPT|DeepSeek|language model|model releases?|frontier model|大模型',a,re.I):
        return 'models'
    if re.search(r'nuclear|solar|power grid|电网|核电',a,re.I):
        return 'power'
    return 'chips'

def semi_feed(now):
    # Public newsletter metadata only. The legacy WordPress feed is no longer current.
    raw=subprocess.check_output(['curl','-fsSL','--compressed','--proto','=https','--connect-timeout','7',
        '--max-time','25','--max-filesize','8000000','-A','Mozilla/5.0','https://newsletter.semianalysis.com/feed'],
        stderr=subprocess.PIPE)
    channel=ET.fromstring(raw).find('channel')
    out=[]
    for item in channel.findall('item'):
        url=item.findtext('link','').strip()
        title=unescape(item.findtext('title','').strip())[:210]
        stamp=parsedate_to_datetime(item.findtext('pubDate')).astimezone(UTC)
        if not title or not re.match(r'https://(?:newsletter\.)?semianalysis\.com/',url) or not now-timedelta(days=62)<=stamp<=now:
            continue
        out.append(classify(dict(topic=section(title),source='SemiAnalysis',host='newsletter.semianalysis.com',
            title=title,url=url,published=stamp.isoformat(),seen=now.isoformat())))
    if not out:
        raise ValueError('No recent public research')
    return out

def rss(key,now):
    t,lang=key
    us=lang=='US'
    query=RESEARCH[t][int(us)] if t in RESEARCH else THEMES[t][2 if us else 1]
    args=dict(q=query+(' when:7d' if t=='semi' else ' when:3d'),hl='en-US' if us else 'zh-CN',gl=lang,ceid='US:en' if us else 'CN:zh-Hans')
    root=ET.fromstring(fetch('https://news.google.com/rss/search?'+urlencode(args)))
    keep=[]
    for n in root.findall('./channel/item'):
        url=n.findtext('link','')
        src=n.findtext('source','').strip()[:80]
        a=n.findtext('title','').removesuffix(' - '+src).strip()[:210]
        when=parsedate_to_datetime(n.findtext('pubDate')).astimezone(UTC)
        if not src or not url.startswith('https://news.google.com/') or not now-timedelta(days=3)<=when<=now:
            continue
        host=urlsplit(n.find('source').get('url','')).hostname or ''
        if t=='semi' and not re.search('Semi[ -]?Analysis',a+' '+src,re.I):
            continue
        if t=='outlook' and not re.search(r'HBM|DRAM|NAND|memory|semiconductor|chips?|data ?center|AI服务器|半导体|芯片|存储|内存',a,re.I):
            continue
        if t not in RESEARCH and not re.search(THEMES[t][3],a,re.I) and not any(MATCH[s].search(a) for s in POOL if POOL[s]['topic']==t):
            continue
        keep.append(classify(dict(title=a,source=src,host=host,url=url,topic=section(a) if t in RESEARCH else t,published=when.isoformat(),seen=now.isoformat())))
    seen=set()
    result=[]
    for x in sorted(keep,key=lambda a:(a['weight']>=.95,bool(a['hits']),bool(a['tone']),a['published']),reverse=True):
        k=x['origin'],x['tone'],x['kind'] if t in RESEARCH else ''
        if k not in seen:
            result.append(x)
            seen.add(k)
    return result[:14]

def notices(now):
    cn={s[2:]:s for s in POOL if market(s)=='cn'}
    args=dict(sr=-1,page_size=100,page_index=1,ann_type='A',stock_list=','.join(cn),client_source='web',
              begin_time=(now-timedelta(days=3)).date(),end_time=now.astimezone(SG).date()+timedelta(days=1))
    results=[]
    for x in json.loads(fetch('https://np-anotice-stock.eastmoney.com/api/security/ann?'+urlencode(args)))['data']['list']:
        syms=[cn[r['stock_code']] for r in x['codes'] if r['stock_code'] in cn]
        if not syms or not re.fullmatch('AN[0-9]+',x['art_code']):
            continue
        dt=max(x.get('eiTime') or '',x.get('display_time') or '',x['notice_date'])
        stamp=datetime.fromisoformat(dt[:19]).replace(tzinfo=SG).astimezone(UTC)
        if stamp<=now:
            url='https://data.eastmoney.com/notices/detail/'+syms[0][2:]+'/'+x['art_code']+'.html'
            results.append(classify(dict(topic=POOL[syms[0]]['topic'],title=x['title'][:210],named=syms,source='公司公告 · 东方财富',
                                        published=stamp.isoformat(),seen=now.isoformat(),url=url)))
    return results

def merge(prior,fresh,now):
    buckets={}
    result=[]
    known=set()
    for old in sorted(prior+fresh,key=lambda x:x['seen']):
        published=datetime.fromisoformat(old['published'])
        if not now-timedelta(days=62)<=published<=now:
            continue
        r=dict(old) if old.get('rules')==REVISION else classify(old)
        if 'copies' in r:
            r['copies']=list(r['copies'])
        key=normalized(r['title'])
        if not key or (r['source'],key,r['published']) in known:
            continue
        known.add((r['source'],key,r['published']))
        sig=r['topic'],r['tone'],tuple(r['hits'])
        grams={key[i:i+3] for i in range(len(key)-2)}
        fingerprint=shape(r)
        group=buckets.setdefault(sig,[])
        for when,k,g,f,event in reversed(group):
            if abs((published-when).total_seconds())>259200:
                continue
            exact=key==k and f==fingerprint
            similar=(len(grams)>7 and f==fingerprint and event['kind']==r['kind']
                     and len(grams&g)>=.72*len(grams|g))
            if not (exact or similar or same_projection(event,r)):
                continue
            # Keep the original URL and first seen as the frozen trade identity.
            sources={v['source'] for v in [event]+event.get('copies',[])}
            for item in [r]+r.get('copies',[]):
                if item['source'] not in sources:
                    event.setdefault('copies',[]).append({k:item[k] for k in (
                        'source','title','url','published','seen','tier','weight','origin')})
                    sources.add(item['source'])
            break
        else:
            result.append(r)
            group.append((published,key,grams,fingerprint,r))
    return sorted(result,key=lambda x:x['published'],reverse=True)

def collect_news(now,old):
    keys=[(t,l) for t in THEMES for l in ('CN','US')]
    feeds=batch(lambda k:rss(k,now),keys)
    if len(feeds)<8 or not any(feeds.values()):
        raise ValueError('Insufficient RSS coverage')
    filings=batch(notices,[now])
    reports=batch(lambda k:rss(k,now),[(t,l) for t in RESEARCH for l in ('CN','US')])
    cached=next((r for r in old if r.get('semiChecked')),None)
    checked=cached and datetime.fromisoformat(cached['semiChecked'])
    reload=not checked or now-checked>=timedelta(hours=1)
    letters=batch(semi_feed,[now]).get(now,[]) if reload else []
    rows=merge(old,[n for feed in (feeds,reports) for group in feed.values() for n in group]+filings.get(now,[])+letters,now)
    if not rows:
        raise ValueError('Empty news')
    if letters:
        checked=now
        for r in rows:
            r.pop('semiChecked',None)
        rows[0]['semiChecked']=now.isoformat()
    return rows,dict(feeds=len(feeds),announcements=bool(filings),researchFeeds=len(reports),
                     semiChecked=checked.isoformat() if checked else None,semiOk=bool(letters) or not reload)
