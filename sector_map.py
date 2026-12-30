"""Sourced industry relationships and dated readings. Display only."""
# Ordered inputs, conversion and downstream uses. These are industry exposures,
# not assertions about a contractual relationship between any two issuers.
CHAIN={
 'chips':('EDA、IP 与设备','晶圆制造、测试、先进封装','AI 加速卡与边缘芯片','先进封装良率、产能利用率','订单可能受重复预订放大，设备收入还要等验收。'),
 'memory':('晶圆与材料','DRAM、HBM、NAND','服务器内存与终端存储','分产品合约价、库存周转','HBM 紧缺和消费级 NAND 降价可以同时发生。'),
 'power':('燃料、机组与电网设备','发电、输配电、冷却','数据中心、工业用电','已并网容量、购电协议期限','签约容量到计费负荷之间还隔着建设与接网。'),
 'cloud':('计算卡、存储、光模块与电力','数据中心与云平台','训练、推理、企业租用','上架率、算力租金、折旧','投建快于负荷增长时，折旧可能先于收入上升。'),
 'models':('算力、算法与数据','训练、评测与推理服务','API、智能体及行业模型','付费调用量、单位推理成本','推理降价能否扩大毛利，取决于新增用量与实际成本。'),
 'software':('模型接口与企业数据','办公、CRM、ERP 和创作工具','订阅、按量计费与续约','净留存率、付费席位、ARR','智能体用量增长也可能替代原有席位，需对比两种收入。'),
 'healthcare':('影像设备、临床数据与模型','院内软件、辅助诊断与药物研发','准入、采购、支付与复购','注册进度、付费医院、合同回款','试验结果、监管许可和实际采购是不同阶段。'),
 'cyber':('身份、资产及攻击情报','检测、响应与访问控制','企业安全预算与续订','新增合同、续约率、交付成本','被攻击方与防护供应商的方向可能相反。'),
 'robot':('传感器、控制器、执行器','本体集成、训练与控制','工厂、物流及专业服务','真实交付、单机成本、故障率','演示成功不代表批量部署的可靠性和回款。'),
 'quantum':('低温系统、光子器件与控制芯片','量子处理器、纠错与集成','云接入、科研与专用计算','逻辑比特质量、系统验收与合同额','技术纪录与能计入收入的商业合同需要分开核对。'),
 'crypto':('网络、算力与托管','交易所、稳定币与结算','支付、资产管理和交易服务','净流入、真实交易量、费率','链上划转可能是内部活动，不能直接折算为交易所收入。')
}
# upstream, downstream, relationship type, mechanism
EDGES=[
 ('chips','memory','制造协同','逻辑芯片与高带宽内存共用封装和互连能力'),
 ('chips','cloud','设备供给','加速卡交付决定可上架算力'),
 ('memory','cloud','设备供给','HBM 带宽与 SSD 成本影响服务器配置'),
 ('power','cloud','用电约束','接网、供电和散热决定项目投产时间'),
 ('cloud','models','算力服务','训练集群和推理租金进入模型成本'),
 ('cloud','software','托管服务','企业应用按计算、存储和网络用量付费'),
 ('models','software','能力供给','模型能力及调用价格影响智能体毛利'),
 ('models','healthcare','技术依赖','临床文书和影像解读需专门验证'),
 ('software','healthcare','工作流','医院系统接入影响部署、收费与续约'),
 ('chips','healthcare','设备供给','成像和边缘处理依赖专用硬件'),
 ('chips','robot','设备供给','传感与控制器随本体交付产生需求'),
 ('models','robot','技术依赖','多模态感知和动作规划需要模型支持'),
 ('cloud','robot','算力服务','仿真训练与端侧推理的成本结构不同'),
 ('chips','quantum','器件供给','控制、读出及光子器件参与系统集成'),
 ('quantum','cloud','算力服务','量子系统可通过云平台提供远程接入'),
 ('cyber','cloud','风险控制','身份治理和隔离能力影响企业云采购'),
 ('cyber','software','风险控制','智能体权限、密钥和数据访问需要防护'),
 ('cyber','healthcare','风险控制','医疗数据访问和审计是上线条件之一'),
 ('cyber','crypto','风险控制','托管与密钥防护影响平台损失风险'),
 ('power','crypto','用电约束','电价影响工作量证明矿企的单位成本'),
 ('chips','crypto','设备供给','专用矿机芯片影响挖矿效率，非全部数字资产适用'),
 ('quantum','cyber','风险传导','长期迁移需求与短期安全订单需要分别判断')
]
# Publication date or original report period. Keep reference research separate
# from the rolling news feeds. No full reports or subscriber-only material.
READINGS=[
 ('crypto','2026-12-18','CoinShares','数字资产周度研究','CoinShares 将比特币的回落放在流动性敏感资产同步承压的背景中。对照 ETF 资金流、美元利率和科技股风险偏好，有助于区分共同冲击与行业消息。','https://coinshares.com/uk/insights/research-data/market-update-18-12-2026/'),
 ('crypto','2026-12-10','Grayscale','2027 数字资产展望','报告将代币化、价值储藏和 AI 与区块链的交集列为观察方向。核对实际结算和手续费，避免把基础设施试点直接当成利润。','https://research.grayscale.com/reports/2027-digital-asset-outlook-the-future-will-be-tokenized'),
 ('crypto','2026-11-02','香港金管局','Project Ensemble 试点 · 政策原文','试点将代币化央行货币结算扩展至全天候运作。商业影响需结合参与机构、使用量和支付场景判断。','https://www.hkma.gov.hk/eng/news-and-media/press-releases/2026/11/20261102-5/'),
 ('software','2026-12-14','瑞银','AI 投资的需求验证','瑞银认为，企业扩大部署和新应用可能提高人均 AI 支出。算力租金下降也要求核对需求能否跟上投资计划。','https://www.ubs.com/global/en/wealthmanagement/insights/chief-investment-office/house-view/daily/2026/latest-14122026.html'),
 ('software','2026-11-17','香港金融研究院','金融机构的 AI 应用与治理','研究从辅助功能到自主执行的演进，重点关注金融业的采用、合规和治理。采购评估需纳入可审计性与人工复核。','https://www.hkma.gov.hk/eng/news-and-media/press-releases/2026/11/20261117-3/'),
 ('cloud','2026','香港交易所','从对话走向执行','多步骤智能体需要多次调用模型、协调和读取数据。跟踪算力时需同时观察 CPU、存储与网络。','https://www.hkex.com.hk/News/News-Centre/Equity-Market-Pulse/-/media/3833F3847E8D4F56B14A4ECE0A5AD45A.ashx#page=9'),
 ('healthcare','2026-12-21','招商证券国际','AI 与生物医药研究 · 香港研报目录','公开题录关注 AI 如何从单一工具走向科研智能体。商业化跟踪应区分试用、正式合作和里程碑付款。','https://www.cmschina.com.hk/Research/HK-Research'),
 ('cyber','2026','香港生产力促进局','企业第三方及云端安全治理','专题研究指出外判 IT 与云服务管理存在供应商评估缺口。采购和合规整改进度需要分别核对。','https://www.hkpc.org/zh-HK/about-us/media-centre/press-releases/2026/hkpc-announces-hk-enterprise-cybersecurity-landscape-2026'),
 ('chips','2026-12-01','WSTS','秋季全球半导体展望','WSTS 上调行业预期，存储与先进逻辑芯片是重要驱动。应拆分价格与出货量，避免把行业收入增速等同于单家设备厂订单。','https://www.wsts.org/76/Global-Semiconductor-Market-More-Than-Doubles-to-18T-in-2026-Projected-to-Reach-26T-in-2027'),
 ('chips','2025-06','OECD','半导体价值链','研究按设计、晶圆制造、封装测试区分供应环节。一个环节扩产不保证其余环节同步受益。','https://www.oecd.org/en/publications/mapping-the-semiconductor-value-chain_4154cdbf-en.html'),
 ('memory','2026-12-29','TrendForce','一季度存储价格分化','机构预计 2027 年一季度常规 DRAM 合约价环比涨 3%–8%，整体 NAND 合约价跌 3%–8%。分开跟踪企业级 SSD 与消费存储。','https://www.trendforce.com/presscenter/news/20261229-13376.html'),
 ('cloud','2026-12-17','高盛研究','美国数据中心可用电力','高盛根据项目排期并考虑落地折扣，预计美国数据中心电力容量 2027 年增加约 28 GW。接网延误会推迟算力交付。','https://www.goldmansachs.com/insights/articles/how-fast-will-power-capacity-for-us-data-centers-grow'),
 ('cloud','2025-11','OECD','AI 基础设施竞争','算力供应涉及芯片设计制造、服务器、数据中心和云平台。比较云平台时还需核对采购承诺和算力利用率。','https://www.oecd.org/en/publications/competition-in-artificial-intelligence-infrastructure_623d1874-en/full-report/component-5.html'),
 ('models','2026','Menlo Ventures','企业 AI 部署支出','报告把模型接口与应用收入分开估计，指出企业支出偏向前沿模型。跟踪应用厂商能否在推理成本之外留住利润。','https://menlovc.com/perspective/2026-the-state-of-enterprise-ai/'),
 ('models','2026','Stanford HAI','模型能力进展','分任务评测技术进步，在垂直业务中需单独验证可靠性与成本。','https://hai.stanford.edu/ai-index/2026-ai-index-report/technical-performance'),
 ('software','2026-12-28','国盛证券','2027 计算机行业策略 · 公开摘要','报告关注编码工具向其他企业任务扩散，以及端云协同。企业收入增长和算力支出之间的差距值得跟踪。','https://www.nxny.com/report/view_6566099.html'),
 ('software','2026-12-24','万联证券','计算机行业年度策略 · 公开摘要','报告关注 AI 应用落地和安全需求。可用企业续费率与安全预算变化验证这两条路径。','https://data.eastmoney.com/report/zw_industry.jshtml?infocode=AP202612241833089463'),
 ('software','2026','Stanford HAI','AI 经济与企业采用','企业采用率用于观察普及程度，付费席位和续约数据更接近软件厂商收入。','https://hai.stanford.edu/ai-index/2026-ai-index-report/economy'),
 ('healthcare','2026-11','摩根士丹利','AI 医疗产业圆桌','研究讨论降低医院运营负担、缩短研发周期等机会。院内软件核对工作流与付费部署，研发平台核对合作及里程碑收入。','https://www.morganstanley.com/insights/articles/ai-healthcare-investing-roundtable-institute-2026'),
 ('healthcare','2024-11','国家卫健委','卫生健康行业 AI 应用场景','场景覆盖医学影像、病历分析和辅助诊疗。场景清单与具体产品审批要分开核对。','https://www.nhc.gov.cn/wjw/c100175/202411/5bcb3c4edd064e31ac5d279caf5830f4/files/1733227133524_47343.pdf#page=3'),
 ('cyber','2026-12-03','世界经济论坛','年度网络安全趋势','机构回顾 AI 风险、地缘因素与韧性建设。安全事件提升防护关注度，预算转化仍要看采购。','https://www.weforum.org/stories/cybersecurity/5-cybersecurity-trends-that-defined-2026'),
 ('cyber','2026-08-26','Gartner','AI 安全市场展望','机构预计 2027 年保护 AI 的市场支出将接近 48 亿美元。应进一步区分数据、模型和应用防护。','https://www.gartner.com/en/newsroom/press-releases/2026-08-26-gartner-forecasts-the-market-for-securing-ai-will-reach-almost-5-billion-in-2027'),
 ('power','2026','IEA','能源与 AI 的关键问题','电力需求集中于特定地区，全球供电充足也可能伴随局部接网瓶颈。重点跟踪变压器交期和实际送电。','https://www.iea.org/reports/key-questions-on-energy-and-ai/executive-summary'),
 ('power','2026-12-17','高盛研究','电网接入和项目兑现','拟建项目与可供电产能之间存在差距。发电、输配电及备用电源的兑现节奏需要分别观察。','https://www.goldmansachs.com/insights/articles/how-fast-will-power-capacity-for-us-data-centers-grow'),
 ('quantum','2026-12','OECD','量子技术产业生态','研究区分低温、激光与半导体等使能器件、核心系统和应用服务。上游供货与整机收入是不同环节。','https://www.oecd.org/content/dam/oecd/en/publications/reports/2026/12/quantum-science-and-technology-ecosystems_7651a0aa/6257198f-en.pdf#page=12'),
 ('robot','2026','工信部、国务院国资委','人形机器人实景实训专项行动','政策把真实场景的训练、部署和验证列为重点。量产前应跟踪现场任务的完成质量。','https://www.miit.gov.cn/zwgk/zcwj/wjfb/tz/art/2026/art_f291ccd3da4c47ce95741de63cc088e6.html'),
 ('robot','2026-01-08','国际机器人联合会','全球机器人技术趋势','工业自动化与信息系统进一步结合，通用具身智能仍面临工业可靠性验证。','https://ifr.org/ifr-press-releases/news/top-5-global-robotics-trends-2026'),
 ('crypto','2026-06','BIS','稳定币交易的构成','同一交易中可能包含多次划转，逐条统计会夸大独立支付活动。观察交易平台时还应核对净流入和费率。','https://www.bis.org/publications/working-paper-1359-anatomy-stablecoin-transactions')
]
