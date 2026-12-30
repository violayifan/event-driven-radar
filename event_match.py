"""Cross-industry event comparison. Match business facts, not a word in isolation."""
from datetime import datetime
from math import log2
import re
import unicodedata

from feeds import SG
from news_rules import normalized, same_projection

def priority(row):
    # A doubling of source weight offsets six hours. Never refresh the clock on a repost.
    t=datetime.fromisoformat(row['published']).timestamp()
    return t+21600*log2(row['weight']),row['weight'],t

# Stable action families shared by all feeds. Separating progress from reversals
# prevents a denial, an approval or a later cancellation from swallowing the original.
ACTIONS={
 'stop':r'暂停|叫停|冻结|阻止|禁令|禁售|halt\w*|block(?:s|ed|ing)?\b|freez\w*|suspend\w*|\bbans?\b',
 'cancel':r'取消|终止|撤单|撤销|cancell?\w*|revok\w*|terminat\w*',
 'incident':r'遭黑客|入侵|失窃|遭窃|窃取|被盗|泄露|泄漏|外泄|盗取|被窃|stolen|stole|hack(?:ed|ers?|ing)?\b|breach\w*|leaks?\b',
 'outage':r'宕机|服务中断|故障|outage|disruption',
 'approve':r'获准|获批|通过审批|获得许可|approv\w*|grants? permission',
 'order':r'敲定|订单|锁定|采购|签约|中标|合同|包租|已租|租用|订购|斩获|orders?\b|contracts?\b|leases?\b|deals?\b',
 'delivery':r'投运|交付|上线运行|部署|投产|量产|并网|验收|deploy\w*|deliver\w*|acceptance|accepts?\b|accepted|mass production|commission\w*',
 'release':r'推出|发布|亮相|首发|面世|开源|上线|launch\w*|unveil\w*|rolls? out|releases?\b',
 'fund':r'融资|募资|funding|financing|raises? \$',
 'expand':r'扩产|扩建|增产|扩大产能|capacity expansion|expands? capacity',
 'earnings':r'净利|营收|收入|earnings|revenue|profit',
 'outlook':r'预期|预警|指引|预计|forecast|guidance|outlook',
}
PRODUCTS={
 'tpu':r'(?<![a-z])tpu(?:s|\d+)?\b|tpu(?=[^a-z])|张量处理器',
 'gpu':r'(?<![a-z])gpu(?![a-z])|图形处理器',
 'hbm':r'hbm|高带宽内存','dram':r'dram','nand':r'nand|闪存','ssd':r'ssd|固态硬盘',
 'perps':r'perpetual|perps?\b|永续合约','stablecoin':r'stablecoin|稳定币','etf':r'etf',
 'robot':r'机器人|humanoid|robotics?','quantum':r'量子|qubit|quantum',
 'nuclear':r'核电|核能|反应堆|nuclear|reactor','solar':r'光伏|太阳能|solar',
 'data':r'数据中心|智算中心|data ?cent(?:er|re)','server':r'服务器|servers?\b',
 'model':r'大模型|语言模型|gemini|llm|language model|model code',
 'code':r'源代码|代码被盗|源码|model code|source code','optics':r'光模块|optical transceivers?',
}
DETAILS={
 'parity':r'追平|持平|比肩|赶上|match(?:es|ing)?\b|catch up',
 'capacity':r'产量|产能|output|capacity|production',
 'compute':r'算力|comput(?:e|ing) power',
 'judge':r'法院|法官|court|judge|ruling',
 'equity':r'个股|股票|single[ -]stock|equity|stock perp',
 'india':r'印度|india|c-dac','korea':r'韩国|korea',
 'system':r'量子计算机|量子系统|quantum (?:comput|system)|qubit',
 'network':r'黑客|网安|网络安全|cyber|hack',
 'power':r'购电|供电|power (?:purchase|supply)|\bppa\b',
 'volume':r'出货|交付|下线|shipment|deliver',
 'service':r'服务|service|platform|平台',
}
def tags(patterns,title):
    return frozenset(k for k,p in patterns.items() if re.search(p,title))

def fingerprint(r):
    a=unicodedata.normalize('NFKC',r['title']).casefold()
    a=re.sub(r'^stock market today, [a-z.]+ \d+: ','',a)
    a=re.sub(r'[，。！,;]\s*(?:网安股|股价|科技股|shares? |lifting shares|sending shares).*(?:涨|跌|%|slip|jump).*','',a)
    year=datetime.fromisoformat(r['published']).astimezone(SG).year
    a=re.sub(r'明年|next year',str(year+1)+'年',a)
    a=re.sub(r'今年|this year',str(year)+'年',a)
    a=re.sub(r'去年|last year',str(year-1)+'年',a)
    a=re.sub(r'(\d),(?=\d{3}(?:[^\d]|$))',r'\1',a)
    a=re.sub(r'(?:\d{5,6}\.(?:hk|ss|sz)|(?:nasdaq|nyse):\s*[a-z]+)','',a)
    a=re.sub(r'(?<![a-z0-9])([1-4])q(\d\d)(?!\d)',r'20\2年q\1',a)
    a=re.sub(r'第?([一二三四1234])季(?:度)?',lambda m:'q'+m[1].translate(str.maketrans('一二三四','1234')),a)
    a=re.sub(r'(\d+(?:\.\d+)?)\s*万(?=[台套只股个])',lambda m:str(int(float(m[1])*10000)),a)
    # A reaction in the share price is not a change in units ordered or contract value.
    a=re.sub(r'(?:股价|股|shares?|stock).{0,8}?(?:涨|跌|rise|gain|fall|drop|jump)\w{0,2}\s*\d+(?:\.\d+)?%', ' ',a)
    key=normalized(a)
    # Match order amounts, specific model revisions and delivered capacity separately
    # from unrelated share moves or commentary dates.
    quantities=frozenset(re.findall(r'(?:[$¥€]\s*)?\d+(?:\.\d+)?\s*(?:万台|台|兆瓦|吉瓦|美元|亿元|万元|gw\b|mw\b|[- ]qubits?\b|units?\b|million\b|billion\b|%)',a))
    facets=tags({
        'model-ip':r'大模型|gemini|ai model|model code|模型代码|模型.{0,5}源码',
        'customer-data':r'用户数据|个人信息|客户资料|customer data|user records',
        'equity-derivatives':r'单股|股票永续|single[ -]stock|stock perp|equity derivatives|perpetuals?|perps?\b',
        'quantum-system':r'量子计算机|量子系统|quantum comput|quantum system|qubit',
        'reactor':r'核电站|核反应堆|nuclear plant|reactor',
        'datacenter':r'数据中心|data ?cent(?:er|re)',
        'humanoid':r'人形机器人|humanoid',
    },a)
    places=tags({'india':'印度|india|c-dac','korea':'韩国|korea','japan':'日本|japan',
                 'us':r'美国|united states|u\.s\.','uk':'英国|united kingdom',
                 'china':'中国|china','germany':'德国|germany','singapore':'新加坡|singapore'},a)
    partners=frozenset(re.findall(r'\b(?:kalshi|c-dac|openai|spacex|xai|cftc|sec|sk hynix|samsung)\b',a))
    models=frozenset(re.findall(r'(?<![a-z])(?:hbm|tpu|gpu|gemini|gpt|claude|llama|blackwell|cuda|mi|m|h|b|a)[ -]?\d+(?:\.\d+)?[a-z]?',a))
    nums=frozenset(re.findall(r'(?<![a-z\d])\d+(?:\.\d+)?(?:%|亿|万|gw|mw|nm|gb|tb|台|兆瓦|吉瓦|美元|元|年)?',a))
    periods=frozenset(re.findall(r'q[1-4]|[上本下]季度?|(?:this|next|last) quarter|20\d\d',a))
    return dict(key=key,facets=facets,places=places,partners=partners,quantities=quantities,grams={key[i:i+2] for i in range(len(key)-1)},models=models,
        numbers=nums,periods=periods,products=tags(PRODUCTS,a),details=tags(DETAILS,a),
        action=next((k for k,v in ACTIONS.items() if re.search(v,a)),r['kind']),
        clock=datetime.fromisoformat(r['published']))

def matches(a,x,b,y):
    delta=abs((x['clock']-y['clock']).total_seconds())
    if delta>72*3600 or a['tone']!=b['tone'] or a.get('roles')!=b.get('roles'):
        return False
    if x['key']==y['key'] and x['numbers']==y['numbers']:
        return True
    if a.get('named') or b.get('named'):
        return False
    if same_projection(a,b):
        return True
    if a['tier'].startswith('机构') and b['tier'].startswith('机构') and a['origin']!=b['origin']:
        return False
    if x['periods'] and y['periods'] and x['periods']!=y['periods']:
        return False
    if x['models'] and y['models'] and x['models']!=y['models']:
        return False
    if x['quantities'] and y['quantities'] and x['quantities']!=y['quantities']:
        return False
    if x['places'] and y['places'] and x['places'].isdisjoint(y['places']):
        return False
    if delta<=36*3600 and a['hits'] and a['tone'] and x['facets']&y['facets']:
        shared=x['facets']&y['facets']
        if shared & {'model-ip','customer-data'} and x['action']==y['action']=='incident':
            return True
        if x['action']==y['action']=='stop' and x['partners']&y['partners']:
            return True
        if a['kind']==b['kind']=='投产' and x['places']&y['places']:
            return bool(x['partners']&y['partners'] or x['quantities']&y['quantities'] or
                        (not x['quantities'] and not y['quantities'] and len(x['products']&y['products'])>=1))
    if x['numbers']!=y['numbers']:
        return False
    if x['products'] and y['products'] and x['products']!=y['products']:
        return False
    overlap=len(x['grams']&y['grams'])
    common=overlap/max(1,min(len(x['grams']),len(y['grams'])))
    if x['action']!=y['action']:
        return False
    if overlap>=10 and common>=.82 and overlap/len(x['grams']|y['grams'])>=.48:
        return True
    # Looser paraphrase matching needs independent anchors beyond topic or ticker.
    if delta>36*3600 or not a['tone']:
        return False
    features=len(x['products']&y['products'])+len(x['details']&y['details'])
    shared_model=bool(x['models']&y['models'])
    if not a['hits']:
        return bool(x['numbers'] and features and overlap>=6 and common>=.38)
    if x['action'] not in ACTIONS or x['action'] in ('earnings','outlook'):
        return False
    if features>=2 and common>=.44 and overlap>=7:
        return True
    if (features>=2 and (len(a['hits'])>=2 or shared_model or x['numbers'])
            and (overlap>=5 or len(x['details']&y['details'])>=2)):
        return True
    return bool((shared_model or x['numbers']) and features and common>=.4 and overlap>=6)
