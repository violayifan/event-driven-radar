"""Research universe. One primary theme per security, with indirect proxies flagged separately."""
MARKETS = {
    'us': ('美股', 'usSPY.AM', 'SPY', 'America/New_York', 16),
    'hk': ('港股', 'hkHSI', '恒生指数', 'Asia/Hong_Kong', 16),
    'cn': ('A股', 'sh000300', '沪深300', 'Asia/Shanghai', 15),
}
# Theme, Chinese search, English search, title filter, investment mechanism.
TOPICS = {
 'models': ('大模型','大模型 OR MiniMax OR 智谱','Anthropic OR Claude OR OpenAI','大模型|MiniMax|智谱|Anthropic|Claude|OpenAI|GPT-|DeepSeek|科大讯飞','看推理成本、付费调用、API 单价和毛利。单一缓存环节降本不代表整体利润同比例改善。'),
 'cyber': ('网络安全','网络安全 OR 数据泄露 OR 勒索软件','cybersecurity OR CrowdStrike OR ransomware','安全|泄露|勒索|cyber|ransomware|breach|CrowdStrike|Palo Alto|Okta','分开普通故障、受攻击公司与安全厂商。验证客户预算、合同和订阅续费。'),
 'quantum': ('量子科技','量子计算 OR 量子通信 OR 量子安全','quantum computing OR IonQ OR Rigetti','量子|quantum|IonQ|Rigetti|D-Wave','区分硬件突破和安全迁移需求。看在手订单、交付和收入兑现。'),
 'robot': ('具身智能','人形机器人 OR 具身智能 OR 优必选','humanoid OR Optimus OR robotics','机器人|具身|优必选|humanoid|Optimus|robotics|UBTECH','整机需求向执行器和感知环节传导。验证排产、实际交付、良率和回款。'),
 'chips': ('芯片与存储','AI芯片 OR HBM OR 中芯国际','Nvidia OR Micron OR HBM','芯片|半导体|存储|HBM|Nvidia|Micron|GPU|台积电|寒武纪|中芯国际|AMD|semiconductor','核对芯片订单和存储库存。推理效率提升可能降低单次调用用量。'),
 'cloud': ('云与软件','云计算 OR 阿里云 OR 腾讯云','Azure OR AWS OR cloud computing','云计算|阿里云|腾讯云|云服务|Azure|AWS|cloud computing|Microsoft cloud|Google Cloud','云资源与软件按量或席位计费。资本开支及折旧可能先于收入上升。'),
 'crypto': ('加密资产','比特币 OR 香港虚拟资产 OR 稳定币','Bitcoin OR stablecoin OR Coinbase','比特币|稳定币|虚拟资产|数字货币|Bitcoin|stablecoin|Coinbase|crypto|HashKey','区分平台交易量与持币风险。A 股仅列数字人民币技术对照，不映射币价。'),
 'power': ('能源与电力','核电 OR 数据中心用电 OR 电网投资','nuclear power OR data center power OR Vistra','核电|核能|电网|电力|用电|nuclear|power plant|data center power|Vistra|Constellation Energy','数据中心负荷影响电力需求，区分可研、长协和并网。看投资回报与融资成本。'),
}
POOL = '''
usANT.OQ Anthropic Claude订阅与API models Anthropic|Claude
hk00100 MiniMax 多模态与API models MiniMax|稀宇
hk02513 智谱 GLM与企业服务 models 智谱|Z.ai|GLM-
sz002230 科大讯飞 星火与行业应用 models 科大讯飞|讯飞星火
sz300418 昆仑万维 天工与AI应用 models 昆仑万维|天工大模型
usCRWD.OQ CrowdStrike 终端防护 cyber CrowdStrike
usPANW.OQ PaloAlto 安全平台 cyber Palo Alto Networks|派拓网络
usOKTA.OQ Okta 身份管理 cyber Okta
sh688561 奇安信 政企安全 cyber 奇安信
sz300454 深信服 安全与云 cyber 深信服
sz002268 电科网安 信息安全 cyber 电科网安
hk00700 腾讯控股 腾讯云安全/非主业 cyber 腾讯安全|腾讯云安全|Tencent Cloud Security
usIONQ.N IonQ 离子阱硬件 quantum IonQ
usRGTI.OQ Rigetti 超导硬件 quantum Rigetti
usQBTS.OQ D-Wave 量子退火 quantum D-Wave|D Wave
sh688027 国盾量子 量子通信与计算 quantum 国盾量子
sh603232 格尔软件 安全迁移/收入待验 quantum 格尔软件
hk00728 中国电信 量子通信/非主业 quantum 中国电信|China Telecom
hk09880 优必选 人形整机 robot 优必选|UBTECH
hk02525 禾赛科技 激光雷达/多场景 robot 禾赛|Hesai
sz002050 三花智控 执行器/热管理 robot 三花智控
sh601689 拓普集团 汽车部件与执行器 robot 拓普集团
sh688017 绿的谐波 精密减速器 robot 绿的谐波
usTSLA.OQ Tesla Optimus/汽车为主 robot Tesla|Optimus|特斯拉
usTER.OQ Teradyne 协作机器人/测试 robot Teradyne|Universal Robots
usNVDA.OQ NVIDIA GPU与网络 chips NVIDIA|英伟达
usAMD.OQ AMD GPU与CPU chips AMD|超威半导体
usMU.OQ Micron HBM与存储 chips Micron|美光
hk00981 中芯国际 晶圆代工 chips 中芯国际|SMIC
hk01347 华虹宏力 特色工艺代工 chips 华虹半导体|华虹宏力
sh688256 寒武纪 AI加速芯片 chips 寒武纪
sh688981 中芯国际 晶圆代工 chips 中芯国际|SMIC
usMSFT.OQ Microsoft Azure与软件 cloud Microsoft|Azure|微软
usAMZN.OQ Amazon AWS/零售 cloud AWS|Amazon|亚马逊
hk09988 阿里巴巴 阿里云与电商 cloud 阿里云|阿里巴巴|Alibaba
sz000938 紫光股份 云网基础设施 cloud 紫光股份|新华三
sh600588 用友网络 企业软件 cloud 用友
usCOIN.OQ Coinbase 交易平台 crypto Coinbase
usMSTR.OQ Strategy 比特币储备 crypto MicroStrategy|Strategy Inc
hk00863 OSL集团 数字资产平台 crypto OSL
hk03887 HashKey 数字资产交易 crypto HashKey
sz300663 ST科蓝 数字人民币IT/间接 crypto 科蓝软件
usVST.N Vistra 发电与售电 power Vistra
usCEG.OQ Constellation 核电与售电 power Constellation Energy
hk01816 中广核电力 核电运营 power 中广核电力
hk00902 华能国际 电力运营 power 华能国际
sh601985 中国核电 核电运营 power 中国核电
sh600406 国电南瑞 电网设备 power 国电南瑞
'''
STOCKS = {s:(n,role,t,alias) for s,n,role,t,alias in (x.split(' ',4) for x in POOL.strip().splitlines())}
WATCH_ONLY = {'hk00700','hk00728','sh603232','sz300663'}


def market(s):
    return s[:2] if s[:2] in MARKETS else 'cn'


def yahoo(s):
    if s.startswith('us'):
        return s[2:].split('.')[0]
    if s.startswith('hk'):
        return s[3:]+'.HK'
    return s[2:]+('.SS' if s.startswith('sh') else '.SZ')
