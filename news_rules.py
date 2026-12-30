"""Evidence weights are policy choices, not estimated probabilities."""
from datetime import datetime, timedelta
import re
import unicodedata
from urllib.parse import urlsplit

REVISION=2
# First-party domains, then aliases for attributed research in other publications.
FIRMS={
    'SemiAnalysis':('semianalysis.com',r'(?<![a-z])Semi[ -]?Analysis(?![a-z])'),
    'TrendForce':('trendforce.com',r'TrendForce|集邦(?:科技|咨询|資訊|科技咨询)?'),
    'Omdia':('omdia.com',r'\bOmdia\b'),
    '法国巴黎银行':('bnpparibas.com',r'BNP Paribas|法巴|法国巴黎银行'),
    'Counterpoint':('counterpointresearch.com',r'Counterpoint Research|Counterpoint调研'),
    'Gartner':('gartner.com',r'\bGartner\b|高德纳'),
    'IDC':('idc.com',r'\bIDC\b'),
    '摩根士丹利':('morganstanley.com',r'Morgan Stanley|摩根士丹利|大摩'),
    '摩根大通':('jpmorgan.com',r'J\.?P\.?\s?Morgan(?: Chase)?|摩根大通|小摩'),
    '高盛':('goldmansachs.com',r'Goldman Sachs|高盛'),
    '瑞银':('ubs.com',r'\bUBS\b|瑞银'),
    '美银':('bofa.com',r'Bank of America|BofA|美银'),
    '花旗':('citi.com',r'\bCiti(?:group)?\b|花旗'),
    'Bernstein':('bernsteinresearch.com',r'\bBernstein\b|伯恩斯坦'),
    '中信证券':('citics.com',r'中信证券|CITIC Securities'),
    '中金公司':('cicc.com',r'中金公司|\bCICC\b'),
    '华泰证券':('htsc.com.cn',r'华泰证券|Huatai Securities'),
}
CREDIT=re.compile(r'(?:提供者|稿源[：:]?|来源[：:])\s*([^_|\s]{2,18})\s*$')
PORTAL=re.compile(r'证券之星|stockstar|搜狐|新浪|雪球|东方财富|富途|moomoo|tradingview|yahoo finance|英为财情|investing\.com|智通财经|格隆汇|网易',re.I)
WIRE=re.compile(r'^(?:Reuters|路透社?|Bloomberg|彭博社?|财联社|华尔街日报|Financial Times|The Wall Street Journal|Dow Jones|Associated Press|CNBC)$',re.I)
VIEWS=re.compile(r'调降|调升|展望|警示|预判|判断|预计|预测|估计|测算|调研|研报|报告|分析师|指出|预警|警告|看好|看空|认为|表示|评级|上调|下调|forecasts?|estimates?|expects?|predicts?|analysts?|warns?|reports?|sees|says|projects?|raises?|cuts?|research|upgrades?|downgrades?',re.I)

def attribution(title):
    for firm,(_,pattern) in FIRMS.items():
        hit=re.search(pattern,title,re.I)
        if not hit:
            continue
        before,after=title[:hit.start()],title[hit.end():]
        if (re.search(r'据$|援引$|引述$|根据$|according to\s*$|citing\s*$|per\s+$',before,re.I)
            or re.match(r'^\s*[:：,，—-]',after) or VIEWS.match(after.lstrip()) or (firm=='SemiAnalysis' and re.match(r"(?:\d{4}|pours cold water|predicts|cuts\b|cautions|['’]s |warns|calls for)",after.strip(),re.I))
            or re.search(r'^(?:最新|团队|发布的?|一份|数据|报告|的研究|研究部门|行业|在研报中|维持|称|将|lifts\b|notes\b|estimates\b)',after.lstrip(),re.I)
            or re.search(r'\b(?:says|reports|warns|estimates?|downgrades?|upgrades?|by|from)\s*$',before,re.I)):
            return firm
    return ''

def grade(r):
    src,title=r['source'],r['title']
    host=r.get('host','').lower().rstrip('.')
    if r.get('named') and r['url'].startswith('https://data.eastmoney.com/notices/'):
        return '公司公告',1.25,'公告/'+','.join(sorted(r['named']))
    for name,(site,_) in FIRMS.items():
        if host==site or host.endswith('.'+site):
            return '机构原文',1.20,name
    cited=attribution(title)
    if cited:
        return '机构引述',.75 if PORTAL.search(src) else .95,cited
    credit=CREDIT.search(title)
    if credit or PORTAL.search(src):
        return '转载平台',.50,credit[1] if credit else src
    if WIRE.fullmatch(src):
        return '财经媒体',1.,src
    return '一般报道',.80,src

# Industry forecasts and relative comparisons are not issuer defaults or short orders.
CYCLE_DOWN=re.compile(
    r'(?:涨价|提价|涨势|价格上行|上涨|涨幅|提价潮).{0,14}(?:见顶|触顶|收敛|转弱|结束|降温|收窄|放缓|逆转|回落|拐点|到头|终结)|'
    r'(?:价格|报价|合约价|售价|均价|存储|内存|NAND|DRAM|HBM|闪存).{0,18}(?:承压|走弱|转弱|下行|下滑|疲软|过剩|回落|降价|转跌|下跌|下调|下挫|跌幅|跌价|暴跌|下修|将跌|或跌)|'
    r'(?:下调|下修|削减).{0,12}(?:合约价|价格预期|报价|价格预测)|'
    r'\b(?:prices?|pricing|price gains?|price growth|price increases?|ASP|NAND|DRAM|HBM)\b.{0,48}\b(?:fall(?:ing|s)?|drop(?:ping|s)?|downturn|downward|turn lower|oversupply|plung\w*|slid(?:e|ing)|declin\w*|weak\w*|cool\w*|slow\w*|plung\w*|tumb\w*|slide|slump\w*|under pressure|peak(?:ing|s)?|soften\w*)\b|'
    r'\b(?:falling|declining|slowing|weaker|lower)\s+(?:\w+\s+){0,2}(?:prices?|pricing)\b',re.I)
CYCLE_UP=re.compile(r'(?:涨价|提价|价格(?:将|或|继续|预计)?(?:上涨|上调|走强|飙升|反弹)|(?:DRAM|NAND|HBM|内存|存储).{0,10}涨幅扩大)|\bprices?\s+(?:(?:may|will|could|to|expected to|set to)\s+)?(?:rise|rising|surge|increase|jump|climb|rebound)\b',re.I)
MARKET_MOVE=re.compile(r'美股异动|盘中跌|跌逾|跌超|股价下跌|股价大涨|股价暴跌|大跌|暴涨|(?:stock|shares?) (?:fall|drop|slip|climb|rise|slide|rally|tumble|crash|jump|surge)\w*',re.I)
VIEW_DOWN=re.compile(r'看空|下调(?:目标价|评级)|调降|下行风险|下调盈利预测|降至卖出|降级|downgrad\w*|cuts? (?:its )?price target|reduces? (?:its )?target|sell rating',re.I)
VIEW_UP=re.compile(r'上调(?:目标价|评级)|调升评级|上调盈利预测|[调升]至买入|upgrades?\b|raises? (?:its )?price target|initiates?.{0,14}buy rating',re.I)
REVERSAL=re.compile(r'否认|并未|尚未|未获|不实|假消息|暂未|不会|没有|未受影响|辟谣|无意|澄清|did not|does not|will not|denies|not expected|no signs of|rules out|unaffected|no (?:deal|order|contract|breach)',re.I)
RELATIVE=re.compile(r'更具韧性|更能应对|较.{1,15}更抗跌|better (?:positioned|than)|more resilient|weather.{0,18}better|better able',re.I)

def direction(a,sev,pos,noise):
    """Return direction, label, explanation and whether this is only contextual."""
    if re.search('科技早报|新闻速览|早间速递|今日要闻|市场综述|早报速递',a) and re.search('[；;]',a):
        return 0,'待核','多条消息混排，需分别核对事件主体',True
    if REVERSAL.search(a):
        return 0,'待核','否认、未落实或存在反向表述',True
    if re.search(r'传闻|消息人士|据传|rumou?r|could feature|eyes? .{0,24}partnership|in talks|considering |plans? to |拟签署|\?|？',a,re.I):
        return 0,'待核','传闻或疑问需核对',True
    if re.search(r'移出黑名单|解除限制|(?:drops?|remov\w*|takes).{0,68}blacklist|comes off a .{0,25}blacklist',a,re.I):
        return 0,'分化','限制名单调整需核对实际受益主体',True
    if re.search(r'调降.{0,20}(?:开支|投资|支出)|(?:开支|资本支出|部署|需求).{0,8}(?:削减|大降|下修|下调)|(?:cut|reduce|trim)\w*.{0,20}(?:capex|spending outlook)|consumer demand weakens|weaker demand',a,re.I):
        return -1,'需求承压','投资、部署或需求预期下降',True
    if (re.search(r'存储(?:芯片|概念)?股.{0,9}(?:下挫|下跌|大跌)|存储芯片.{0,8}直线下挫|存储股集体|美股全线收跌',a)
            and not re.search(r'涨价周期|价格|需求|预警|报价|合约价',a)):
        return 0,'跟踪','行情波动，缺少新的经营催化',True
    if re.search(r'价格(?:跌势结束|下行周期结束|止跌反弹)|(?:价格|报价|需求)(?:降幅|跌幅)收窄|涨幅扩大',a):
        return 0,'待核','需区分价格水平与变化速度',True
    if CYCLE_DOWN.search(a) or re.search(r'softer (?:memory|NAND|DRAM) pric|NAND (?:flash )?(?:down|turns lower)|NAND price drop|NAND oversupply',a,re.I):
        if re.search(r'DRAM',a,re.I) and re.search(r'NAND',a,re.I) and re.search(r'DRAM.{0,33}(?:涨幅收|涨势放缓|increases? to moderate)',a,re.I):
            return -1,'价格承压','NAND 价格走弱，DRAM 涨幅趋缓',True
        if re.search(r'止跌|跌势结束|下行周期结束|跌幅收窄|价格下跌.{0,12}受益|benefits? from (?:falling|lower)|bottoming out|decline (?:ends|eases)',a,re.I):
            return 0,'待核','下跌缓和或受益方需分辨',True
        if re.search(r'(?:DRAM|HBM|NAND).{0,18}(?:上涨|走强|反弹|涨价|rising|rise|rally|keep rising|prices up)',a,re.I) and re.search(r'(?:而|但|while|whereas|反之|, NAND|，NAND)',a,re.I):
            return 0,'分化','细分产品价格方向不同',True
        if RELATIVE.search(a):
            return -1,'价格承压','行业价格承压，比较的是相对抗压能力',True
        return -1,'价格承压','涨价动能减弱或价格存在下行风险',True
    if re.search(r'算法优化.{0,12}通缩|通缩冲击|软件优化.{0,10}通缩效应冲击|AI deflation',a,re.I):
        return -1,'需求承压','成本下降可能压低算力支出，需观察用量增长',True
    if sev:
        return -1,'风险','经营、监管或安全风险',False
    if re.search(r'订单(?:量|金额)?(?:下滑|下降|大减|减少|缩水|流失)|丢单|未能中标|流标|减持|预亏|亏损扩大|业绩不及预期|盈利下滑|利润下滑|earnings miss|misses? (?:estimates|expectations)|ransomware attack|orders? (?:fall|decline|drop|slump)',a,re.I):
        return -1,'风险','订单、业绩或经营承压',False
    if VIEW_DOWN.search(a):
        return -1,'研究观点','评级或盈利预期转弱',True
    if VIEW_UP.search(a) and not re.search(r'process upgrades|technology upgrades|product upgrades|system upgrades',a,re.I):
        return 1,'研究观点','评级或盈利预期转强',True
    if re.search(r'裁撤|涨价未果|取消|终止合同|暂停交付|suspends? (?:shipments|deliveries)|cancels? .{0,20}(?:deal|order)',a,re.I):
        return -1,'风险','订单或交付受阻',False
    if re.search(r'^(?:evaluating|analyzing|reviewing|comparing)\b|contract prices?|price contracts?|long.term contracts? meet|how to |term contracts?.{0,30}drop',a,re.I) and not CYCLE_UP.search(a):
        return 0,'跟踪','研究评述或价格描述，未确认新订单',True
    if noise or MARKET_MOVE.search(a):
        return 0,'跟踪','行情描述或评论，未确认新催化',True
    if CYCLE_UP.search(a):
        return 1,'景气','产品价格改善线索',True
    if pos:
        return 1,pos,{'订单':'订单或合作线索','投产':'量产或交付进展','景气':'经营改善或审批进展','发布':'产品或技术发布'}[pos],False
    return 0,'跟踪','标题不足以确定方向',True

def normalized(title):
    text=unicodedata.normalize('NFKC',title).casefold().strip()
    text=CREDIT.sub('',text)
    text=re.sub(r'(?:_(?:全球市场|滚动新闻|行业研究|研报|财经频道|财经|证券之星|新浪财经|新浪网|市场分析|股市|公司|股票|东方财富网))+$','',text)
    text=re.sub(r'^(?:美股异动|港股异动|盘中异动|快讯|大行评级|异动解读|外媒报道)\s*[|丨:｜•-]*\s*','',text)
    text=re.sub(r'\s*[-|]\s*[^|]+?\((?:nasdaq|nyse):[a-z.]+\)\s*$','',text)
    return re.sub(r'[\W_]+','',text)

def shape(r):
    """Keep different products, figures, reporting periods and named forecasts apart."""
    a=unicodedata.normalize('NFKC',r['title']).lower()
    products=tuple(sorted(set(re.findall(r'nand|dram|hbm\d*[e]?|ssd',a))))
    numbers=tuple(re.findall(r'\d+(?:\.\d+)?%?',a))
    return products,numbers

def projection(r):
    if r['kind']!='价格承压':
        return None
    text=unicodedata.normalize('NFKC',r['title']).lower()
    chips,nums=shape(r)
    amounts=tuple(n for n in nums if n.endswith('%'))
    if len(chips)!=1 or not amounts or not r['hits']:
        return None
    periods=re.findall(r'\b20\d\d\b|q[1-4]|(?:本|下|上)季|(?:this|next|last) quarter',text)
    return chips,amounts,periods

def forecast_quarter(text):
    q=re.search(r'(?:(20\d\d)年?\s*Q([1234])|([1234])Q(\d\d)(?!\d)|Q([1234])\s*(20\d\d))',text,re.I)
    if q:
        return (q[1] or q[6] or '20'+q[4],q[2] or q[3] or q[5])

def same_projection(a,b):
    if (a['origin']==b['origin'] and a['tier'].startswith('机构') and a['kind']==b['kind']=='需求承压'
            and not a['hits'] and all(re.search('通缩|deflation',x['title'],re.I) for x in [a,b])):
        years=[re.findall(r'20\d\d',r['title']) for r in [a,b]]
        return bool(years[0]) and years[0]==years[1] and shape(a)[1]==shape(b)[1]
    if (a['kind']==b['kind']=='价格承压' and a['origin']==b['origin'] and a['tier'].startswith('机构')
            and all(re.search('NAND',v['title'],re.I) and re.search('DRAM',v['title'],re.I) for v in [a,b])):
        q=forecast_quarter(a['title'])
        if q and q==forecast_quarter(b['title']) and not any('%' in v['title'] for v in [a,b]):
            return True
    x,y=projection(a),projection(b)
    if not x or not y or x[:2]!=y[:2] or (x[2] and y[2] and x[2]!=y[2]):
        return False
    if a['origin']!=b['origin'] and a['tier'].startswith('机构') and b['tier'].startswith('机构'):
        return False
    if bool(RELATIVE.search(a['title']))!=bool(RELATIVE.search(b['title'])):
        return False
    return abs((datetime.fromisoformat(a['published'])-datetime.fromisoformat(b['published'])).total_seconds())<=3600

def preferred(r,at=None):
    # A later source may raise confidence only after it has actually been observed.
    choices=[r]+[v for v in r.get('copies',[]) if at is None or all(datetime.fromisoformat(v[k])<=at for k in ('seen','published'))]
    return max(choices,key=lambda v:(v.get('weight',1),v.get('origin')!=v['source']))

def quality(r):
    return r.get('weight',1.)

def origin(r):
    return r.get('origin',r['source']).casefold().strip()

def support(rows):
    weights={}
    for r in rows:
        k=origin(r)
        weights[k]=max(weights.get(k,0),quality(r))
    return sum(weights.values())

def eligible(r):
    # An initial history import is for reading only. Never issue a new trade on old news.
    return datetime.fromisoformat(r['seen'])-datetime.fromisoformat(r['published'])<=timedelta(hours=72)
