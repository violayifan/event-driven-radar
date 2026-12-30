"""Evidence weights are policy choices, not estimated probabilities."""
from datetime import datetime, timedelta
import re
import unicodedata
from urllib.parse import urlsplit

REVISION=4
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


# Factual tests precede positive words such as "approval", "order" and "deployment".
ROUTINE=re.compile(r'会议决议|董事会决议|监事会决议|会议通知|召开.{0,16}股东|制度|章程|核查意见|独立财务顾问|法律意见书|作废.{0,20}限制性股票|暂时闲置募集|募集资金.{0,10}置换|证券变动月报|股东会资料|committee meeting|notice of meeting',re.I)
HALT=re.compile(r'(?:judge|court|regulator).{0,40}(?:blocks?|freezes?|halts?|suspends?|bars? |rejects?)|(?:冻结|暂停|叫停|禁止|撤销|驳回|否决|暂缓).{0,16}(?:交易|审批|牌照|授权|许可|上市|发行|交付|投产|项目)|(?:暂停|暂缓|取消|推迟|停止).{0,12}(?:发布|订单|部署|并网)|(?:trading|perps?|perpetuals?|approvals?|projects?|orders?|launch)\s+(?:is |are )?(?:halted|blocked|frozen|suspended|cancelled|canceled|delayed)|(?:halts?|freezes?|blocks?|suspends?|cancels?)\s+(?:(?:planned|stock|perpetuals?|its|new|regulatory|single-stock)\s+){0,3}(?:approvals?|authorization|trading|derivatives|ipo|orders?|deployments?|launch|perp)',re.I)
ORDERED=re.compile(r'(?:签下|敲定|斩获|拿下|达成|赢得|锁定|同意|获(?:得)?).{0,16}(?:大单|订单|合同|供货协议|采购协议|购电协议|租用)|(?:已租|包租|签约租用|已订购).{0,22}(?:算力|产能|机柜|芯片|GPU|TPU|服务器)|(?:wins?|secures?|signs?|inks?|lands?)\s+(?:\S+\s+){0,6}(?:contract|order|supply agreement|power purchase agreement|deal)\b|agrees? to (?:rent|buy|lease|purchase)',re.I)
MILESTONE=re.compile(r'量产下线|批量出货|验收通过|通过.{0,10}验收|投入运营|正式商用|商业化落地|正式投运|成功并网|成功投运|交付完成|完成交付|完成.{0,15}(?:流片|试产|验证|芯片设计|加速器设计)|量子.{0,14}(?:纠错突破|保真度提升)|(?:system|computer|reactor|plant).{0,22}(?:passes (?:customer )?acceptance|accepted|goes live|starts? operations)|(?:begins?|starts?) (?:commercial |nuclear )?power generation|(?:accepts?|accepted) (?:its |the )?(?:\d+[ -]qubit|first commercial)|enters? production|begins? mass production|first grid connection',re.I)
UPGRADE=re.compile(r'上调(?:全年|季度|明年)?(?:营收|业绩|销售|盈利|利润|出货|收入)(?:预测|指引|目标|预期)|(?:营收|收入|净利|订单|新增用户|订阅|出货量|渗透率|装机量).{0,8}(?:同比|环比).{0,5}(?:增长|上升|增幅|大增)|(?:raises?|lifts?|boosts?) (?:its |full.year )?(?:sales|revenue|profit|earnings|shipment) (?:guidance|outlook|forecast)|(?:sales|revenue|earnings|backlog|orders) (?:jump|grow|surge|double|beat|rise)\w*',re.I)
WEAK=re.compile(r'下调.{0,12}(?:指引|盈利|预期|出货|预测|目标价)|(?:出货量|订单|收入|利润|营收|需求|算力开支).{0,7}(?:同比|环比)?.{0,3}(?:收缩|骤降|疲弱|下跌|下滑|下调|不及预期|减少|削减)|销量遇冷|业绩变脸|亏损超预期|(?:orders?|sales|earnings|demand|revenue|backlog) (?:weaken|shrink|miss|decline|drop|plunge|slip|slide)\w*|cuts? .{0,16}(?:forecast|revenue guidance|sales outlook)',re.I)
INCIDENT=re.compile(r'被盗|遭窃|窃取|stole (?:the )?code|遭(?:到|受)?黑客|数据(?:外泄|泄漏|泄露)|模型代码.{0,6}失窃|遭入侵|遭遇攻击|遭勒索|(?:data|code|records?|passwords?|funds?|credentials?)\s+(?:was |were |is |are |has been )?(?:stolen|leaked|exposed)|(?:confirms?|suffers?|hit by).{0,18}(?:breach|attack|hack|ransomware)',re.I)
FORECAST=re.compile(r'预计|预期|预测|预判|forecast|projects?|expects?|sees|predicts?',re.I)

def business_direction(a,filing):
    if filing and ROUTINE.search(a) and not re.search('立案|处罚|减持|终止|违约|业绩预告|重大合同|中标',a):
        return 0,'例行公告','治理、会议或程序性披露，未确认业绩影响',True
    if re.search(r'暂无获批|尚无获批|未有获批|等待批准|仍待审批|申请.{0,6}许可|未签署|尚无订单|pending approval|seeks? approval|awaits? approval|appl(?:y|ies|ied) for|no approvals?',a,re.I):
        return 0,'待核','申请或谈判尚无正式结果',True
    if re.search(r'(?:取消|解除|撤销|lift\w*|end\w*)\s*.{0,8}(?:禁令|限制|停产|冻结|ban\b|suspension|halt\b)|(?:恢复|重启).{0,6}(?:供应|生产|交易|交付|并网)',a,re.I):
        return 1,'恢复','限制解除或经营恢复',True
    if (re.search(r'或将|拟于|计划|拟发布|拟签|拟采购|可能|讨论|考虑|considering|plans? to |may |could |in talks|set for',a,re.I)
            and not re.search('已敲定|已签约|已同意|已租|已中标|已获|已投产',a)
            and not INCIDENT.search(a) and not HALT.search(a)
            and re.search(r'签署|采购|交付|订单|投产|量产|并网|部署|合作|推出|deploy|mass production|partnership|orders?\b|launch',a,re.I)):
        return 0,'待核','计划或意向尚未兑现',True
    if re.search(r'申请遭拒|许可被驳回|(?:rejects?|cancels?|canceled|cancelled|scraps?|suspends?|halts?|freezes?)\s+(?:[\w-]+ ){0,5}(?:plan|application|license|orders?|projects?|deliveries|deployment|launch|production|sale|contracts?|approval|trading)\b',a,re.I) or HALT.search(a):
        return -1,'监管或执行受阻','审批、交易或项目被暂停或否决',False
    if INCIDENT.search(a) and not re.search('阻止|防范|防止|演练|演习|模拟|未被|protects?|prevents?|simulation',a,re.I):
        return -1,'安全事件','发生入侵、数据泄露或资产损失',False
    if re.search(r'交付.{0,5}(?:受阻|困难|难题|成.{0,4}坎)|虽.{0,10}但|承压.{0,15}(?:抵消|支撑)|(?:增收不增利|亏损.{0,6}同步|喜忧参半)|(?:beats?|grows?).{0,16}but.{0,18}(?:cuts?|miss\w*)',a,re.I):
        return 0,'分化','有利与不利因素并存，暂不合并判断',True
    if WEAK.search(a):
        return -1,'经营承压','业绩、订单或需求转弱',False
    if re.search(r'(?:订单|投产|项目|量产|芯片|并网|交付).{0,12}(?:取消|推迟|延迟|停止|受阻|延期|中断)|订单.{0,5}锐减',a):
        return -1,'风险','项目进度或订单受损',False
    if re.search(r'拟涨价|酝酿涨价|拟提价|酝酿提价|拟议涨价',a):
        return 0,'待核','定价意向尚待确认',True
    if re.search(r'行业指南|发布.{0,12}(?:指南|征求意见|研究报告|白皮书)|开源大模型.{0,8}(?:边界|探讨|技术演进)|\b(?:hosts?|conference|seminar|webinar|awards?|prize)\b',a,re.I):
        return 0,'跟踪','行业讨论或公开资料，缺少可归因的业务变化',True
    if ORDERED.search(a):
        return 1,'订单','已有签约、采购或租用线索',False
    if MILESTONE.search(a):
        return 1,'投产','交付、验收或技术里程碑',False
    if UPGRADE.search(a):
        return 1,'景气','收入、订单或经营指引改善',False
    if (FORECAST.search(a) or attribution(a)) and re.search(r'支出.{0,12}(?:扩大|增长|上升)|预算.{0,10}(?:增加|扩张)|需求.{0,8}(?:走强|增长|上升)|(?:demand|spending|budgets?).{0,12}(?:rise|grow|increase|expand|surge)',a,re.I):
        return 1,'需求改善','行业需求或预算预期改善',True
    if re.search(r'推理成本.{0,8}(?:下降|降低|减少)|(?:训练|推理)提速|(?:性能|良率|推理效率|算力利用率).{0,6}提升\d+|reduces? inference costs?|improves? yields?',a,re.I):
        return 1,'技术进展','成本、性能或良率改善线索',True

def stock_tone(r,s):
    roles=r.get('roles')
    if roles:
        return roles.get(s,[0])[0]
    return r['tone']

def direction(a,sev,pos,noise,filing=False):
    """Return direction, label, explanation and whether this is only contextual."""
    if re.search('早报|新闻速览|早间速递|今日要闻|市场综述|早报速递',a) and re.search('[；;/]',a):
        return 0,'待核','多条消息混排，需分别核对事件主体',True
    if REVERSAL.search(a):
        return 0,'待核','否认、未落实或存在反向表述',True
    if re.search(r'传闻|据传|市传|rumou?r|could feature|eyes? .{0,24}partnership|in talks|considering |拟签署',a,re.I):
        return 0,'待核','传闻或疑问需核对',True
    if re.search(r'移出黑名单|解除限制|(?:drops?|remov\w*|takes).{0,68}blacklist|comes off a .{0,25}blacklist',a,re.I):
        return 0,'分化','限制名单调整需核对实际受益主体',True
    if ('?' in a or '？' in a or '消息人士' in a) and not (INCIDENT.search(a) or MILESTONE.search(a) or HALT.search(a) or ORDERED.search(a)):
        return 0,'待核','传闻或疑问需核对',True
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
    decision=business_direction(a,filing)
    if decision and (decision[0]<=0 or not sev or decision[1]=='恢复'):
        return decision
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
    if pos=='订单' and not re.search(r'中标|签约|签署|签订|新增订单|取得订单|orders? (?:jump|grow)|(?:new|awarded|signed) contract',a,re.I):
        return 0,'跟踪','仅提及订单或合作，未见明确新增交易',True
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
