"""Discover public X post links; use the official oEmbed response to verify each author.
No login, private timeline, trading integration or third-party HTML in the page.
"""
import html
import json
import re
import subprocess
from xml.etree.ElementTree import ParseError
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

# Public account, display name, expertise and typical subjects.
AUTHORS={
 'xiaomustock':('川沐 Trumoo','美股与利率','macro'),
 'aleabitoreddit':('Serenity（白毛女）','美股与光通信','cloud'),
 'NickTimiraos':('Nick Timiraos','货币政策记者','macro'),
 'elerianm':('Mohamed El-Erian','宏观经济','macro'),
 'JustinLin610':('林俊旸','大模型研究','models'),
 'dotey':('宝玉','中文 AI 技术观察','models'),
 'op7418':('歸藏','AI 产品实测','software'),
 'Alibaba_Qwen':('通义千问团队','模型官方账号','models'),
 'Kimi_Moonshot':('Kimi 团队','模型官方账号','models'),
 'Yuchenj_UW':('Yuchen Jin','AI 基础设施','cloud'),
 'AndrewYNg':('吴恩达 Andrew Ng','AI 工程与教育','software'),
 'karpathy':('Andrej Karpathy','模型与开发工具','models'),
 'DrJimFan':('Jim Fan','具身智能研究','robot'),
 'dylan522p':('Dylan Patel','算力与半导体','chips'),
 'EricTopol':('Eric Topol','数字医疗研究','healthcare'),
 'EricBalchunas':('Eric Balchunas','基金与 ETF','crypto'),
 'sama':('Sam Altman','模型公司管理者','models'),
 'brian_armstrong':('Brian Armstrong','交易平台管理者','crypto'),
 'IonQ_Inc':('IonQ 团队','量子计算企业账号','quantum'),
 'preskill':('John Preskill','量子信息研究','quantum'),
 'NatBullard':('Nat Bullard','能源研究','power'),
 'KimZetter':('Kim Zetter','网络安全记者','cyber')
}

# Concise editorial readings of public posts, verified against their canonical IDs.
# Snapshot date is derived from the post, never the last fetch time.
NOTES=[
 ('xiaomustock','2129922665985221020','memory models','他将模型缓存优化与存储需求变化联系起来。这个归因仍需验证，缓存层优化不能直接等同于全面替代 HBM。'),
 ('xiaomustock','2127266928813367403','healthcare robot','他关注 AI 制药、机器人和物理 AI 的机会，同时提示线下验证能力可能制约研发速度。这是个人判断。'),
 ('IonQ_Inc','2130773130683580503','quantum','公司介绍与霍尼韦尔航空航天推进量子导航的合作，重点是卫星定位不可用场景。合作披露不等于交付收入。'),
 ('aleabitoreddit','2073793206408667392','memory chips','作者从美光广岛投资计划讨论对设备商和材料商的潜在传导。属于历史投资观点，须核对最新资本开支与交付。'),
 ('sama','2135841878721589325','models','他认为模型在部分任务上出现质变，呼吁政策关注，同时强调企业自身的安全责任。'),
 ('brian_armstrong','2134800986153886047','crypto','他更关注比特币、数字美元、代币化资产和自动化金融服务。发言者经营交易平台，需留意利益关联。'),
 ('EricBalchunas','2130675700268945713','crypto','他关注比特币和以太币等杠杆基金获准发行的进展及产品结构，不能据此推断实际流入。'),
 ('NatBullard','2124974908904243377','power cloud','他引用阿拉巴马州电力公司的案例，讨论数据中心大客户收入有可能分担当地电网成本。'),
 ('KimZetter','2128175178379395433','cyber quantum','她转述美国机构加快后量子安全迁移的公开提醒。迁移进度和企业新增订单仍要分开看。'),
 ('xiaomustock','2138124859872071722','macro','他复盘时认为，美债收益率突然上升是自己忽略的风险信号。'),
 ('xiaomustock','2138083344793604406','cyber models','他提出一个问题，闭源代码外泄是否会缩小开源模型与闭源模型的差距。'),
 ('xiaomustock','2137401641875935694','macro','他在年末复盘中强调减少不确定性过高的交易，降低横向比较对决策的干扰。'),
 ('aleabitoreddit','2137934273386860871','cloud chips','作者把连续波激光器和光学 I/O 视为 2027 年值得关注的互补技术，提到 SIVE 与非上市的 Ayar。'),
 ('aleabitoreddit','2137587009795621143','cloud chips','作者从高速光模块价格变化判断光通信需求可能处于上行初期，并关注 COHR、LITE 等供应商。'),
 ('NickTimiraos','2136825735897612674','macro','他认为 2027 年值得留意的通胀压力更可能来自商品市场，而工资并非唯一线索。'),
 ('NickTimiraos','2130739263675523121','macro','他解读 12 月美联储加息决定，认为政策利率路径预期偏鹰。'),
 ('dotey','2138054552997798119','models software','宝玉讨论以持续改进代码来处理算法问题的启发式学习思路，引用了翁家翌的观点。'),
 ('dotey','2137993430240219217','cyber models','他梳理谷歌模型安全事件，关注员工凭证和云端测试环境的访问边界。'),
 ('op7418','2138120583703646329','software models','歸藏分享用单目手机视频做背景替换和混合现实效果的测试，关注创作工具的操作门槛。'),
 ('JustinLin610','2106251514046238813','models','林俊旸认为论文社区的投票热度低估了 DeepSeek V4.1 Flash 的研究价值。'),
 ('Kimi_Moonshot','2138113841242529881','healthcare software models','Kimi 团队宣布面向生命科学研究的插件，整合科研工具与数据库。该用途不等于临床许可。'),
 ('Alibaba_Qwen','2128672205282435077','models software','千问团队公布开放权重的多模态模型，强调激活参数规模与长上下文支持。'),
 ('Yuchenj_UW','2131253852045517277','software','他用最后一次手写代码的设想，表达了对编程工作向智能体转移的预期。'),
 ('AndrewYNg','2131164355777700156','software models','吴恩达主张在提高模型能力之外，也要加强人使用 AI 的训练。'),
 ('AndrewYNg','2130005290460541181','software','他介绍智能体运行环境的工程课程，重点放在通过实操学习如何构建运行框架。'),
 ('karpathy','2105819303471976479','models software','Karpathy 认为理解和核验语言模型输出会占用更多时间，建议用受控语言让说明更清晰。'),
 ('DrJimFan','2077414142340988962','robot models','Jim Fan 介绍机器人长上下文研究，重点是让动作策略利用更长的历史信息，同时控制推理成本。'),
 ('dylan522p','2120617704101155270','cloud software models','Dylan Patel 看好持续运行的智能体对推理需求的拉动，同时指出现有协作工具的体验仍有不足。'),
 ('EricTopol','2128858987504505207','healthcare','Eric Topol 转述一项低剂量 CT 筛查研究，关注 AI 辅助识别的表现。单项研究不足以判断商业落地。'),
]

TAGS={
 'macro':r'美债|国债|收益率|利率|美联储|通胀|央行|美元指数|利差|treasur(?:y|ies)|\bfed\b|yields?|rate cuts?|rate hikes?|inflation|fomc|payrolls|tariffs?',
 'chips':r'半导体|芯片|光刻|英伟达|晶圆|TSMC|Nvidia|semiconductor|GPUs?|TPUs?|\bASIC|foundry|SIVE|TSEM|optical I/O',
 'memory':r'存储|内存|美光|NAND|DRAM|HBM|flash memory|Micron',
 'cloud':r'数据中心|算力|光模块|光通信|云端|cloud|datacenter|data center|optical|optics|lasers?|COHR|LITE\b|hyperscaler',
 'models':r'开源模型|大模型|模型权重|推理模型|语言模型|LLMs?|model weights|inference|GPT[- ]?\d|Qwen|Gemini|ChatGPT|DeepSeek|Claude|AI model',
 'cyber':r'泄漏|凭证|安全漏洞|被盗|入侵|黑客|cyber|hacked|breach|ransomware|vulnerabilit',
 'quantum':r'量子|qubit|quantum',
 'robot':r'具身智能|机器人|robot|humanoid|physical AI',
 'crypto':r'比特币|以太坊|稳定币|加密货币|BTC\b|bitcoin|crypto|ethereum|stablecoin',
 'power':r'电力|电网|核电|能源|发电|电价|electricity|energy|power grid|nuclear|solar',
 'software':r'编程|智能体|应用软件|办公软件|AI应用|插件|agent[sic]*\b|SaaS|coding|software|AI apps?',
 'healthcare':r'医疗|影像诊断|医学|临床|制药|healthcare|medical|clinical|radiolo|drug discovery|life science|diagnos|cancer',
}

def subjects(text):
    return [k for k,p in TAGS.items() if re.search(p,text,re.I)]

def download(url):
    return subprocess.check_output(['curl','--proto','=https','--compressed','-fsSL','-A','Mozilla/5.0',
        '--connect-timeout','4','--max-time','9','--max-filesize','3500000',url],stderr=subprocess.DEVNULL).decode()

def parallel(fn,keys):
    def safe(key):
        try:
            return key,fn(key)
        except (ParseError,ValueError,KeyError,IndexError,TypeError,AttributeError,OSError,subprocess.SubprocessError,OverflowError):
            return key,None
    with ThreadPoolExecutor(5) as pool:
        return dict(pool.map(safe,keys))

def when(pid):
    return datetime.fromtimestamp(((int(pid)>>22)+1288834974657)/1000,timezone.utc)

def url(user,pid):
    return 'https://x.com/'+user+'/status/'+pid

def discover(user):
    # Public profile indexes are link discovery only. Drop other authors and quotes.
    pages=['https://sopilot.net/zh/rank/creators/'+user,'https://offmedian.com/kol/'+user]
    if user=='aleabitoreddit':
        pages.insert(0,'https://www.trackserenity.com/zh')
    for page in pages:
        try:
            body=html.unescape(download(page))
        except (OSError,subprocess.SubprocessError,UnicodeError):
            continue
        ids=set(re.findall(r'''href\s*=\s*["']https?://(?:twitter|x)\.com/'''+user+r'/status/(\d{18,20})(?!\d)',body,re.I))
        if ids:
            return sorted(ids,key=int,reverse=True)[:6]
    return []

def verified(pair):
    user,pid=pair
    response=json.loads(download('https://publish.twitter.com/oembed?url=https://twitter.com/'+user+'/status/'+pid+'&omit_script=true'))
    if (response['author_url'].lower()!='https://x.com/'+user.lower() or
            response['url'].lower()!=url(user,pid).lower()):
        return None
    p=re.search(r'<p[^>]*>(.*?)</p>',response['html'],re.S)
    if not p:
        return None
    raw=html.unescape(re.sub(r'<[^>]*>',' ',p[1]))
    return ' '.join(re.sub(r'(?:https?://|pic\.twitter\.com/)\S+','',raw).split())

def public_posts(cache,now):
    cut=now-timedelta(days=90)
    items={v['id']:v for v in cache.get('posts',[]) if when(v['id'])>=cut}
    ids=parallel(discover,AUTHORS)
    known={p for _,p,_,_ in NOTES}
    seen=cache.get('seen',[])
    pending=[(u,p) for u,lst in ids.items() for p in (lst or []) if p not in items and p not in known and p not in seen and cut<=when(p)<=now]
    # Round-robin the authors so one high-volume account cannot fill the budget.
    pending=sorted(pending,key=lambda pair:ids[pair[0]].index(pair[1]))[:25]
    for (u,p),text in parallel(verified,pending).items():
        if not text:
            continue
        seen.append(p)
        topics=subjects(text)
        if not topics or len(text)<24 or re.search(r'giveaway|抽奖|邀请码|advertorial|#ad\b',text,re.I):
            continue
        # Automatically discovered posts are short marked excerpts, never attributed paraphrases.
        excerpt=' '.join(text.split()[:19])[:90]
        if excerpt==text:
            excerpt=text[:max(15,len(text)*3//4)]
        items[p]=dict(user=u,id=p,topics=topics,text=excerpt.rstrip()+'…',excerpt=True)
    return dict(posts=sorted(items.values(),key=lambda v:v['id'],reverse=True)[:160],
                seen=seen[-500:],profiles=sum(bool(v) for v in ids.values()),checked=now.isoformat())

def cards(cache,now):
    saved=[dict(user=u,id=p,topics=t.split(),text=s,excerpt=False) for u,p,t,s in NOTES]
    posts=[]
    used=set()
    for item in saved+cache.get('posts',[]):
        if item['id'] in used:continue
        used.add(item['id'])
        if item['user'] not in AUTHORS or not re.fullmatch(r'\d{18,20}',item['id']):
            continue
        t=when(item['id'])
        if t<=now:
            posts.append(dict(item,published=t.isoformat(),url=url(item['user'],item['id']),archive=(now-t).days>30))
    return sorted(posts,key=lambda r:r['published'],reverse=True)
