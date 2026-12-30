"""Publication-dated research briefs. No market feed or portfolio inputs."""
from datetime import date, datetime, timedelta, timezone
from html import unescape
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit

from sector_map import CHAIN, READINGS
from voices import download, parallel

SG=timezone(timedelta(hours=8))
DAYS=30
DIRECTORY='https://data.eastmoney.com/report/zw_industry.jshtml?infocode='
ROUNDUP=re.compile(
    r'週報|週評|週刊|周報|日報|月報|市場回顧|報市|盘点|投资早参|新闻点评|本周|上周|周报|周刊|双周|周评|周度|周观点|周策略|周跟踪|周总结|周回顾|日报|早报|晨报|早会|晨会|收盘|盘前|盘后|'
    r'日评|日度|每日|月报|月刊|月度回顾|月度跟踪|月评|行情|复盘|市场回顾|大盘|资金流向|涨跌幅|'
    r'异动|本周观点|一周回顾|一周要闻|热点速递|新闻汇总|ETF联接|基金季报|基金跟踪|指数跟踪|'
    r'weekly|biweekly|monthly (?:wrap|report|review)|daily (?:brief|digest|report|note)|'
    r'(?:market|trading|equity|fund flow|stock|crypto) (?:update|wrap|recap|review|roundup|round-up)|'
    r'week (?:ahead|in review)|morning (?:call|brief)|closing bell|fund flows|market movers|round.up|newsletter',re.I)

def recent(d,now):
    try:
        return 0<=(now.astimezone(SG).date()-date.fromisoformat(d)).days<DAYS
    except (TypeError,ValueError):
        return False

def eligible(title):
    return bool(title and not ROUNDUP.search(title) and not re.search(
        r'\bETFs?\b|ETF|基金产品|科技指数|投资组合周|股票池|金股|招股书|通报|招聘|lawsuit|podcast|webinar|transcript',title,re.I))

def code_of(row):
    m=re.search(r'(?:infocode=|H3_)(AP\d+)(?:_1\.pdf)?$',row['url'])
    return m[1] if m else row['url']

def approved(row,now):
    return (recent(row.get('date'),now) and eligible(row.get('title')) and
            row.get('topics') and all(t in CHAIN for t in row['topics']) and
            all(row.get(k) for k in ('observation','outlook','check','keywords','url','source','kind')) and
            not row.get('rule') and row['url'].startswith('https://'))

def collection(block,now):
    # Prefer the fuller reviewed synopsis when a new copy has the same canonical ID.
    merged={}
    keys=set()
    for r in [x[1] for x in READINGS]+block.get('reports',[]):
        if not approved(r,now):continue
        alias=r['source'],re.sub(r'[\W_]+','',r['title'].casefold())
        if alias in keys or code_of(r) in merged:continue
        keys.add(alias)
        merged[code_of(r)]=r
    return sorted(merged.values(),key=lambda x:x['date'],reverse=True)

# Only links published on these research indexes. Never follow news redirects.
PUBLISHERS={
    '摩根士丹利':('https://www.morganstanley.com/insights','/insights/articles/'),
    '高盛研究':('https://www.goldmansachs.com/insights','/insights/articles/'),
    'ABI Research':('https://www.abiresearch.com/press/','/press/'),
    'Rystad Energy':('https://www.rystadenergy.com/news','/news/'),
    'TrendForce':('https://www.trendforce.com/presscenter/news?page=1','/presscenter/news/'),
}
THEMES={
    'memory':r'\b(?:dram|nand|hbm\d*|ssd|flash memory|memory chip\w*)\b',
    'cyber':r'cyber.?security|ai security|data protection|ai safety|network security',
    'robot':r'robot(?:s|ic\w*)?|humanoids?|physical ai|industrial automation',
    'healthcare':r'health.?care|medical|biopharma|drug discovery|biotech',
    'power':r'electricity|grid hardware|power grid|energy storage|nuclear energy|power capacity|cooling load',
    'crypto':r'digital assets?|stablecoins?|blockchain|tokeni[sz]ation|crypto(?:currency)?',
    'quantum':r'quantum (?:comput|technolog|sensing|communicat)',
    'chips':r'semiconductor|chip(?:s|maker|set|\s+design)|wafer|foundr(?:y|ies)|advanced packaging|\bgpu',
    'cloud':r'data cent(?:er|re)|cloud computing|servers?|compute capacity|infrastructure for ai',
    'models':r'foundation model|large language model|frontier model|\bllm|model inference|inference platform',
    'software':r'enterprise ai|corporate .+\bai\b|ai agent|agentic ai|software|saas|ai adoption|automation platform',
}
def topic_en(text):
    return next((k for k,p in THEMES.items() if re.search(p,text,re.I)),None)

def index(source):
    home,path=PUBLISHERS[source]
    host='https://'+urlsplit(home).hostname
    links=re.findall(r'href=["\'](?:'+re.escape(host)+')?('+path+r'[a-zA-Z0-9_.-]{6,200}/?)["\']',download(home))
    return [dict(source=source,url=host+p) for p in dict.fromkeys(links)
            if topic_en(p.replace('-',' ')) and eligible(p.replace('-',' '))][:8]

def strip(raw):
    return ' '.join(unescape(re.sub(r'<[^>]+>',' ',raw)).split())

def page_data(html,source):
    # Use article publication metadata, not lastModified or related-story dates.
    if source=='ABI Research':
        stamp=re.search(r'<span[^>]*>\s*(\d{1,2} [A-Za-z]{3} 20\d\d)\s*</span>',html)
        d=datetime.strptime(stamp[1],'%d %b %Y').date().isoformat() if stamp else ''
    elif source=='TrendForce':
        stamp=re.search(r'\b(\d{1,2} [A-Z][a-z]+ 20\d\d)\b',strip(html))
        d=datetime.strptime(stamp[1],'%d %B %Y').date().isoformat() if stamp else ''
    else:
        stamp=re.search(r'(?:content_publishedAt"\s+content="|"datePublished"\s*:\s*")(\d{4}-\d\d-\d\d)',html)
        d=stamp[1] if stamp else ''
    h=re.search(r'<h1\b[^>]*>(.*?)</h1>',html,re.S|re.I)
    title=strip(h[1]) if h else ''
    if not d or not eligible(title) or not topic_en(title):return
    body=html[h.end():]
    body=re.split(r'<(?:footer|aside)\b|important disclosures|related insights|these findings are from|related research|legal and compliance|<h\d[^>]*>\s*(?:About |Contact )',body,1,flags=re.I)[0]
    if re.search(r'subscribe to (?:continue|read)|sign in to (?:read|continue)|purchase (?:the|this) report',body,re.I):return
    paras=[strip(p) for p in re.findall(r'<p\b[^>]*>(.*?)</p>',body,re.S|re.I)]
    paras=list(dict.fromkeys(p for p in paras if len(p)>80 and not re.search(
        r'all rights reserved|licensed|disclaimer|not investment advice|terms of use|affiliate|financial advisor|past performance|no guarantee|forward-looking statements|newsletter|you agree|jurisdiction|subscribe',p,re.I)))
    if len(paras)>=3 and sum(map(len,paras))>=850:return d,title,paras

def hk_page(item):
    return item.get('source')=='招银国际' and re.fullmatch(r'https://www\.cmbi\.com\.hk/article/\d+\.html\?lang=cn',item['url'])

def file_pages(item):
    code=code_of(item)
    if re.fullmatch(r'AP\d+',code) and item['url']==DIRECTORY+code:
        link='https://pdf.dfcfw.com/pdf/H3_'+code+'_1.pdf'
        if not re.search(r'href=["\']'+re.escape(link)+r'(?:\?[\d.]+pdf)?["\']',download(item['url'])):return
    elif hk_page(item):
        pdf=re.search(r'(?:src|href)="(/upload/20\d{4}/\d+\.pdf)"',download(item['url']))
        if not pdf:return
        link='https://www.cmbi.com.hk'+pdf[1]
    else:return
    raw=subprocess.check_output(['curl','-fsS','--compressed','--proto','=https','--max-time','18','--connect-timeout','5',
        '--max-filesize','19000000',link],stderr=subprocess.DEVNULL)
    if not raw.startswith(b'%PDF-'):return
    # Isolate parsing and limit its lifetime and memory. Persist only derived briefs.
    parsed=subprocess.run([sys.executable,__file__,'--parse'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        env={k:os.environ[k] for k in ('PATH','PYTHONPATH') if k in os.environ},timeout=28,check=True)
    return link,json.loads(parsed.stdout)

def date_cn(page):
    text=re.sub(r'\s+','',page)
    text=re.split('相关报告|相关研究|近期报告|数据来源|资料来源|《',text,1)[0][:550]
    m=re.search(r'(?<!\d)(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?:日|年|\b|[^\d])',text)
    if m:
        return date(*map(int,m.groups())).isoformat()

def roundup_body(pages):
    # Running heads and contents catch roundups hidden behind a thematic title.
    for p in pages[:7]:
        lead=re.sub(r'\s+','',p)[:260].split('《')[0]
        if re.search(r'行业(?:研究/)?(?:周报|月报|日报|周观点|周度|周跟踪|周策略|月度回顾)|行业[一二三四五]?周刊|本周行情|周度策略|周度回顾|证券周刊|市场周评|双周刊',lead):return True
    return False

def extract():
    import io
    import resource
    if sys.platform=='linux':
        resource.setrlimit(resource.RLIMIT_AS,(950_000_000,950_000_000))
    from pypdf import PdfReader
    pdf=PdfReader(io.BytesIO(sys.stdin.buffer.read()))
    if not 2<=len(pdf.pages)<=140:sys.exit(1)
    print(json.dumps([p.extract_text() for p in pdf.pages],ensure_ascii=False))

# Match a concrete subject to its predicate in the same clause. A headline,
# mention in the index, price move or recommendation cannot cast a vote.
MEASURES=[
 ('装机量',r'装机(?:量|规模)?|installations?'),('需求',r'需求|采购量|demand|procurement'),('订单',r'订单|在手合同|orders?'),
 ('出货量',r'出货量?|交付量|shipments?|deliveries'),('产能',r'产能|扩产|capacity'),
 ('资本开支',r'资本开支|资本支出|capex|capital spending'),
 ('设备投入',r'设备投资|设备需求|equipment (?:spending|demand)'),
 ('价格',r'合约价|价格|报价|售价|prices?|pricing'),('利用率',r'开工率|稼动率|利用率|utili[sz]ation'),
 ('成本',r'成本|costs?'),('库存',r'库存|inventor(?:y|ies)'),
 ('收入',r'营收|营业收入|销售额|revenue|sales'),('渗透率',r'渗透率|adoption|penetration'),
 ('商业化',r'商业化|规模落地|deployments?|commerciali[sz]ation'),
 ('支出',r'预算|支出|spending|budgets?'),('毛利率',r'毛利率|gross margins?'),
 ('市场规模',r'市场规模|market size'),('利润',r'净利润|盈利|profits?')]
PATTERNS={
 '高位':r'旺盛|强劲|维持高位',
 '增长':r'放量|回暖|提升|增长|高增|回升|增加|扩[张大]|上升|上涨|上行|改善|accelerat|expand|increas|growth|growing|grow\b|rise|rising|rose|climb',
 '回落':r'下降|下滑|下行|减少|下跌|回落|走弱|收缩|declin|contracting|shrinking|falling|fall\b|decreas|drop',
 '分化':r'分化|diverg|uneven',
 '平稳':r'持平|平稳|基本稳定|flat\b|remain stable'}
FUTURE=re.compile(r'预计|预期将|估计|有望|展望|未来|将(?:达|会|在|从|延|带|推|进|有|维|显|持|超)|we expect|will\b|expects?|projected|likely to|forecast|could\b|may\b|anticipated',re.I)
RISK=re.compile(r'不及预期|受限于|推迟|承压|制约|瓶颈|延迟|供应受限|低于预期|不确定性|constraints?|delay|bottleneck|uncertainty|headwinds?',re.I)
NOISE=re.compile(r'估值|股价|图表|解决了|评级|建议|首予|配置|个股|增持|行业周|[图表]\d|同比涨跌|收盘价|涨跌幅|市盈率|证券代码|目标价|来源[:：]|Wind|推荐|建议关注|免责声明|敬请|请务必|分析师|风险提示[:：]?|看好|买入|基金|[\w.-]+@|https?:|[●◆■➢☐]|[|]{2}|^(这|其[一二三]|该|其中|此外|上述|同时|我们|相关|如下|公司的|预计其|分别|增长|[：:，、；])|[《》]|\.{3}',re.I)
TERMS={
 'memory':'HBM DRAM NAND DDR SSD 存储芯片 内存 闪存',
 'chips':'先进封装 晶圆 半导体 国产替代 代工 PCB GPU 良率',
 'robot':'具身智能 机器人 关节 减速器 量产 执行器 工业场景',
 'software':'软件 智能体 AI应用 SaaS 企业服务 办公',
 'cloud':'算力 数据中心 光纤 光模块 服务器 液冷 CPO 云厂商',
 'models':'大模型 世界模型 推理 多模态 训练 Token',
 'cyber':'网络安全 数据安全 AI安全 安全预算 安全投入',
 'healthcare':'AI制药 医疗器械 研发外包 创新药 授权 医药 医疗',
 'power':'电力 储能 电网 核电 电价 新能源 光伏 发电',
 'crypto':'加密资产 数字资产 区块链 代币化 稳定币',
 'quantum':'量子计算 量子通信 量子传感 量子科技'}
def signal(sentence):
    if re.search(r'并未|难以|尚无|未能|迟迟|没有|未出现|暂未|远低于|[不未]能|尚未|未必|仍未|无明显|[不会将]再|不[会再]|增速|放缓|降幅|跌幅|增幅|同比增长[-−]|放慢|not\b|slow(?:er|ing)',sentence,re.I):return ''
    found=[]
    for name,p in MEASURES:
        for match in re.finditer(p,sentence,re.I):
            local=re.split('[，；。,.]',sentence[match.end():match.end()+22])[0]
            if re.match(r'(?:抵消|对冲|增量|和|与|端|成本|前置|结构|加速向)',local):continue
            for direction,matcher in PATTERNS.items():
                m=re.search(matcher,local,re.I)
                if m and m.start()<(18 if sentence.isascii() else 7):
                    found.append((match.start(),m.start(),name+direction))
    if len({x[2][-2:] for x in found})>1:return ''
    return min(found)[2] if found else ''

def validate_pages(pages):
    n=len(pages)
    if n<2 or sum(map(len,pages))<1500 or sum(len(p.strip())>100 for p in pages)<n*.70:return False
    if re.search(r'以下为报告摘要|试看版|仅供试读|订阅后查看|登录后查看',''.join(pages[:2])):return False
    return not roundup_body(pages)

def from_pdf(item,pages,now,link=None):
    if not pages or not validate_pages(pages) or not eligible(item['title']):return
    if re.search('建筑材料|汽车零部件|非银金融|银行业|房地产行业|基础化工|有色金属|消费类电池',item['title']):return
    day=date_cn(pages[0])
    if not recent(day,now):return
    content=[re.sub(r'\s+','',p) for p in pages]
    full=''.join(content)
    topics=[t for t in item['topics'] if t in TERMS]
    matches={t:[w for w in TERMS[t].split() if full.casefold().count(w.casefold())>=3] for t in topics}
    if not matches:return
    topic=max(matches,key=lambda t:(sum(w in item['title'] for w in matches[t]),len(matches[t])))
    words=matches[topic]
    if not words or not any(w in full[:2700] for w in words):return
    facts={'now':[],'later':[],'risk':[]}
    for i,p in enumerate(content,1):
        if i>1 and re.search(r'分析师声明|投资评级说明|评级体系|法律声明|分析师承诺',p[:140]) and len(p)>640:continue
        for raw in re.split(r'[。；！？•⚫◼➢◆□\ue000-\uf8ff]',p):
            s=re.sub(r'^(?:[（(]?\d[）)､、]|分析：|观点\d：|[◆✓➔])','',raw.strip('，：: ')).replace('扩扩大','扩大')
            if not 16<=len(s)<=78 or NOISE.search(s) or s.count('（')!=s.count('）') or s.count('“')!=s.count('”'):continue
            if re.search(r'\d{2}[.]\d{2}[.]\d{2}|成本抵消|利润率增速|(?:20\d\d){2}|[0-9]{7}|[□※]|表格|资料|股份有限公司',s):continue
            if re.search(r'风险|面临|受限|承压',s) and not RISK.search(s):continue
            hits=sum(w in s for w in words)
            if not hits and not re.search('资本开支|下游|供给|终端|产能|成本|交付|订单|库存|渗透率|原材料',s):continue
            future=FUTURE.search(s) or any(int(y)>int(day[:4]) for y in re.findall(r'(20\d\d)年',s))
            phase='risk' if RISK.search(s) else 'later' if future else 'now'
            # Do not assign the observed trend of an opening clause to a forecast.
            marker=FUTURE.search(s)
            tag=signal(s[marker.start():] if phase=='later' and marker else s)
            if phase=='later' and marker and not tag:
                tag=signal(re.split('[，。；]',s[:marker.start()])[-1][-5:]+s[marker.start():])
            if phase=='now':
                if not tag and not re.search('目前|当前|截至|在用|已投产|已经|现阶段',s):continue
                if not re.search('同比|环比|[0-9]%|[0-9]亿|截至|目前|当前|近年来|持续|维持高位|已经|现阶段',s):continue
            if phase=='later' and not tag and not re.search('有望|预计|预测|展望|将达到|将突破',s):continue
            if phase=='later' and not tag and re.search(r'增长率|增速|下降|增长|预期|放缓',s):continue
            if phase!='risk' and not hits:continue
            if phase=='risk' and not re.search('风险|制约|承压|不及预期|可能|若|低于预期|瓶颈|推迟|延迟|受限',s):continue
            if re.search('预计|有望|或将',s) and phase=='risk':continue
            score=3*bool(tag)+min(hits,2)*3+int(i>1)*3+2*bool(re.search('[0-9][%亿万]',s))+int('同比' in s)
            facts[phase].append((score,i,s,tag))
    if not facts['now'] or not facts['later']:return
    if not facts['risk']:
        for i,p in enumerate(content,1):
            if '风险提示' not in p:continue
            limits=re.findall(r'(?:[；。]|风险提示[:：]?)([\u4e00-\u9fffA-Za-z]{2,16}(?:不及预期|放缓|不确定性|加剧|收紧))(?:的?风险)?[；。]',p)
            risks=[s for s in limits if not re.search('推荐|个股|标的',s)]
            if risks:facts['risk'].append((1,i,'需留意'+'、'.join(risks[:3]),''))
    if not facts['risk']:return
    # No title-only fallback. Use distinct sections and retain auditable page anchors.
    a=max(facts['now'])
    b=max(facts['later'],key=lambda r:r[0]+4*(r[1]!=a[1]))
    c=max(facts['risk'],key=lambda r:r[0]+3*(r[1] not in [a[1],b[1]]))
    if len({a[1],b[1],c[1]})<2 or a[1]==b[1]==1 or not (a[3] or b[3]):return
    return dict(title=item['title'],topics=[topic],source=item['source'],date=day,
        url=link or 'https://pdf.dfcfw.com/pdf/H3_'+code_of(item)+'_1.pdf',kind='研报全文 · 自动分段提要',
        current=a[3] or '未给出可比方向',forward=b[3] or '未给出可比方向',observation=a[2]+'。',outlook=b[2]+'。',check=c[2]+'。',
        keywords=words[:5],pages=len(content),refs=[a[1],b[1],c[1]])

def from_article(item,html,now):
    parsed=page_data(html,item['source'])
    if not parsed:return
    d,title,paras=parsed
    if not recent(d,now):return
    topic=topic_en(title)
    if not any(re.search(THEMES[topic],p,re.I) for p in paras):return
    claims={}
    for j,p in enumerate(paras):
        for s in re.split(r'(?<=[.!?])\s+(?=[A-Z])',p):
            if not 55<=len(s)<=210 or re.search(r'^(?:It |They |This |These |We |I |Our |He |She |But |And |In addition)|[\u201c\u201d"]|said |please |recommend|click here|herein',s,re.I):continue
            tag=signal(s)
            if RISK.search(s):key='risk'
            elif tag:
                ahead=any(int(y)>int(d[:4]) for y in re.findall(r'\b(20\d\d)\b',s))
                key='later' if FUTURE.search(s) or ahead else 'now'
            else:continue
            claims.setdefault(key,[]).append((s,tag,j))
    if len(claims)!=3:return
    chosen=next(((a,b,c) for a in claims['now'][:8] for b in claims['later'][:8]
                 for c in claims['risk'][:8] if len({a[2],b[2],c[2]})==3),None)
    if not chosen:return
    a,b,c=chosen
    return dict(item,title=title,date=d,topics=[topic],kind='机构研究文章 · 全文分段提要（英文）',pages=0,
        observation=a[1]+' · '+a[0],outlook=b[1]+' · '+b[0],check=c[0],current=a[1],forward=b[1],
        keywords=list(dict.fromkeys(k for k,p in MEASURES if re.search(p,' '.join(v[0] for v in chosen),re.I)))[:5])

def refresh(block,now):
    # The pre-upgrade cache also contains headlines and directory entries.
    # Only official linked PDFs are valid reading candidates from that cache.
    retained=collection(block,now)
    known={code_of(r) for r in retained}
    queue={code_of(r):r for r in block.get('rows',[]) if eligible(r.get('title'))
           and recent(r.get('date'),now) and (r['url'].startswith(DIRECTORY) or hk_page(r))}
    feeds=parallel(index,PUBLISHERS)
    for rows in feeds.values():
        for r in rows or []:queue[code_of(r)]=r
    attempts={k:v for k,v in block.get('attempts',{}).items() if k in queue and
              now-datetime.fromisoformat(v)<timedelta(hours=20)}
    todo=[k for k in queue if k not in known and k not in attempts]
    pdfs=[k for k in todo if k.startswith('AP') or hk_page(queue[k])]
    chosen=[k for k in pdfs if hk_page(queue[k])][:4]+[k for k in pdfs if k.startswith('AP')][:12]
    chosen+=[k for k in todo if k not in pdfs][:16]
    def read(k):
        r=queue[k]
        if k in pdfs:
            result=file_pages(r)
            if not result or result[0] in known:return
            return from_pdf(r,result[1],now,result[0])
        return from_article(r,download(r['url']),now)
    parsed=parallel(read,chosen)
    for k in chosen:attempts[k]=now.isoformat()
    block.update(attempts=attempts,reports=[r for r in block.get('reports',[]) if approved(r,now)]+
                 [r for r in parsed.values() if r],overseas=sum(bool(x) for x in feeds.values()))
    block['rows']=[v for k,v in queue.items() if k.startswith('AP') or hk_page(v)]

if __name__=='__main__' and sys.argv[1:]==['--parse']:
    extract()
