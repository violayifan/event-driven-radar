"""Persistent event timelines built only from observed, deduplicated news."""
from datetime import datetime
from hashlib import sha256
import re

from event_match import fingerprint
from news_rules import eligible, origin, preferred, quality, stock_tone
from wire import POOL, THEMES, SG

# These are semantic categories, not a list of stories.
LABELS={'incident':'安全事件','regulation':'监管变化','pricing':'供需与价格',
        'business':'订单与交付','release':'产品与技术','supply':'产能与投资',
        'finance':'业绩与指引','operations':'经营变化'}
OBJECTS={'tpu':'TPU','gpu':'GPU','hbm':'HBM','dram':'DRAM','nand':'NAND','ssd':'SSD',
         'perps':'股票永续合约','stablecoin':'稳定币','etf':'ETF','quantum':'量子计算',
         'robot':'机器人','nuclear':'核电','solar':'光伏','data':'数据中心','optics':'光模块',
         'server':'服务器','model':'大模型','code':'源代码'}
ACTORS={'OpenAI':r'openai|chatgpt|(?<![a-z])gpt[- ]?\d','DeepSeek':r'deepseek|深度求索',
        'SK 海力士':r'sk\s*hynix|海力士','三星':r'samsung|三星电子','华为':r'huawei|华为',
        'SpaceX':r'spacex','xAI':r'(?<![a-z])xai(?![a-z])','Kalshi':r'kalshi'}
OUTCOME=re.compile(r'否认|辟谣|澄清|证实|撤销|推迟|延期|违约|叫停|暂停|终止|取消|召回|恢复|修复|复产|整改|调查|获批|批准|驳回|撤回|确认|回应|deni(?:es|ed)|confirm\w*|resum\w*|delay\w*|approv\w*|reject\w*|overturn\w*|revers\w*|cancel\w*|patch\w*|restor\w*|resolved|investigat\w*',re.I)
DENIED=re.compile(r'否认|辟谣|澄清|消息不实|并未|denies|denied|debunk',re.I)
BLOCKED=re.compile(r'撤销|推迟|延期|叫停|暂停|终止|取消|召回|驳回|违约|delay\w*|halts?|blocks?|reject\w*|suspend\w*|cancel\w*|recall',re.I)
RECOVERY=re.compile(r'恢复|修复|复产|解除限制|重启|撤销禁令|resum\w*|patch\w*|restor\w*|overturn\w*|resolved',re.I)
PROGRESS=re.compile(r'开始交付|出货|首批|部署|验收|正式投运|试产|量产|投产|并网|落地|ships?\b|deploy\w*|deliver\w*|acceptance|production',re.I)
EXCLUDE=re.compile(r'易部署|模拟对抗|有望加速|估值考验|市传|投资者如何|代理商|延期回复|问询函回复|诉讼期限|投资者提醒|投资者警报|股市必读|美股盘前|盘点|trending stocks|stocks to (?:watch|buy)|investor alert|deadline in lawsuit|class action reminder|price target',re.I)
PRESS=re.compile(r'^(?:预测|prediction:|why |stock market today|market take|市场观察|分析[:：]|key facts:|the \d+ biggest)|[?？]|技术解析|模拟对抗|大盘|股暗盘|rival |former .{0,25}researchers|投资建议|safest semiconductor|倒计时|trending|valuations?',re.I)
DETAIL=re.compile(r'公司确认|正式确认|证实|向SEC|confirm\w*|regulatory filing|disclosed|承认|披露',re.I)
def phase(a):
    if DENIED.search(a):return '澄清或否认'
    if RECOVERY.search(a):return '恢复进展'
    if BLOCKED.search(a):return '进度受阻'
    if re.search(r'调查|追查|介入|立案|investigat|probe',a,re.I):return '调查进展'
    if DETAIL.search(a):return '正式披露'
    return ''

def uid(url):
    return sha256(url.encode()).hexdigest()[:20]

def stamp(value):
    return datetime.fromisoformat(value)

def describe(row):
    """Identify the actor and the underlying project independently of direction."""
    a=row['title']
    if row['kind'] in ('例行公告','研究观点') or EXCLUDE.search(a) or PRESS.search(a):
        return None
    f=fingerprint(row)
    products=set(f['products'])
    actors={POOL[s]['name'] for s in row['hits']}
    actors.update(k for k,v in ACTORS.items() if re.search(v,a,re.I))
    if not actors:
        # A named company or lab may not yet have a listed instrument.
        m=re.match(r'^(?:全球首个[！!])?(?:中国消费级人形机器人量产再突破：)?([\u4e00-\u9fff]{2,6}?)(?:机器人|科技|智能|电子|集团|半导体|M\d\b|M\d)',a)
        if m and m[1] not in ('中国','人形','消费级','全球','国产','新一代'):
            actors.add(m[1])
    if re.search('gpt[- ]?[0-9]|claude|大模型|chatgpt',a,re.I):
        products.add('model')
    if 'equity-derivatives' in f['facets']:
        products.add('perps')
    kind=row['kind']
    action=f['action']
    follow=bool(OUTCOME.search(a))
    if re.search(r'超越|远超|高于|领先|胜过|outperform|beats?\b',a,re.I) and kind in ('发布','技术进展') and not row['roles']:
        return None
    if re.search(r'量产|mass production',a,re.I) and kind in ('投产','待核'):
        family='business'
    elif kind=='价格承压' or re.search(r'价格|涨价|报价|涨幅|prices?|pricing',a,re.I):
        family='pricing'
    elif kind=='订单' or re.search(r'订单|采购合同|租赁协议',a):
        family='business'
    elif kind=='安全事件' or action in ('incident','outage') or re.search(r'遭(?:遇|受)?攻击|被黑|入侵|漏洞|网络安全事件|cyber attack|vulnerability',a,re.I):
        family='incident'
    elif products & {'perps','stablecoin','etf'} or re.search('监管|禁令|管制|出口限制|法官|法院|regulator|court|judge|export (?:ban|curb|control)',a,re.I):
        family='regulation'
    elif kind in ('价格承压','需求改善','需求承压') or re.search('供需|价格|提价|涨价|报价|pricing|prices?|supply glut|oversupply',a,re.I):
        family='pricing'
    elif action=='earnings' or re.search('业绩|季度指引|营收|earnings|profit warning|guidance',a,re.I):
        family='finance'
    elif kind=='订单' or action=='order' or re.search('供货|中标|采购|租用|敲定|协议|agreement|purchase',a,re.I):
        family='business'
    elif action in ('expand','fund') or re.search('扩产|建厂|开工|投资建设|破土|plant construction|capex',a,re.I):
        family='supply'
    elif action=='release' or kind in ('技术进展','发布') or re.search('突破|里程碑|breakthrough|milestone',a,re.I):
        family='release'
    elif kind=='投产' or PROGRESS.search(a):
        family='business'
    elif follow or row['score']>=33:
        family='operations'
    else:
        return None
    if not actors and not (products or f['facets']):
        return None
    cue=bool(re.search(r'拟签|拟发布|洽谈|计划|考虑|将发布|拟投产|rumou?r|plans? to|in talks|reportedly',a,re.I))
    major=bool(re.search(r'里程碑|重大突破|全球首次|首次实现|first commercial|breakthrough|milestone|首款|正式发布',a,re.I))
    if not row['tone'] and not (follow or cue or major or action in ('release','delivery','expand')):
        return None
    if re.search('demand share|share of .{0,16}demand|需求占比|需求份额',a,re.I):stage='需求份额变化'
    elif phase(a):stage=phase(a)
    elif cue and not row['tone']:stage='早期线索'
    elif action=='approve':stage='审批进展'
    elif kind=='投产' or PROGRESS.search(a) and family=='business':stage='交付与验证'
    elif family=='incident':stage='风险披露'
    elif family=='pricing':stage='供需变化'
    elif family=='business':stage='订单进展'
    elif family=='release':stage='技术进展'
    else:stage=LABELS[family]
    return dict(family=family,stage=stage,follow=follow,major=major,actors=sorted(actors),products=sorted(products),
                models=sorted(re.sub(r'[ -]','',s) for s in f['models']),places=sorted(f['places']),
                facets=sorted(f['facets']),amounts=sorted(re.sub(r'\s+','',s) for s in f['quantities']),quantified=bool(f['quantities']))

def relation(a,b):
    """A subject, a concrete object and a compatible event family must agree."""
    x,y=a['profile'],b['profile']
    span=abs((stamp(a['published'])-stamp(b['published'])).total_seconds())/86400
    actors=set(x['actors'])&set(y['actors'])
    amounts=set(x['amounts'])&set(y['amounts'])
    objects=set(x['products'])&set(y['products'])
    versions=set(x['models'])&set(y['models'])
    facets=set(x['facets'])&set(y['facets'])
    same=x['family']==y['family']
    bridge=y['follow'] or x['follow'] or '交付与验证' in (x['stage'],y['stage'])
    if x['models'] and y['models'] and not versions:
        return 0
    if x['places'] and y['places'] and not set(x['places'])&set(y['places']):
        return 0
    if x['products'] and y['products'] and not (objects or versions or facets):
        return 0
    if span>30 and not (span<=180 and actors and (versions or len(actors)>=2 and objects) and bridge):
        return 0
    if same and x['family']=='pricing' and not objects and not versions:
        return 0
    if same and x['family']=='pricing' and objects & {'dram','nand','hbm','ssd','optics','gpu'}:
        return 6+len(objects)
    if not actors:
        return 0
    if same and x['family']=='business' and not (x['follow'] or y['follow']):
        if x['stage']==y['stage']=='订单进展' and x['amounts'] and y['amounts'] and not amounts:
            return 0
    if same and x['family']=='business' and amounts and span<=7:
        return 11
    if same and x['family']=='release' and not (versions or len(actors)>=2 or objects-{'model'} or y['follow']):
        return 0
    if same and x['family']=='operations' and not (versions or objects or facets):
        return 0
    if not same and 'operations' in (x['family'],y['family']) and not (versions or objects or facets):
        return 0
    if not same:
        pair={x['family'],y['family']}
        if not (bridge and ('operations' in pair or pair<={'business','release','supply','regulation'})):
            return 0
        if not (objects or versions or len(actors)>=2):
            return 0
    if not (objects or versions or facets or len(actors)>=2):
        if not (same and span<=5 and (x['family'] in ('incident','finance') or bridge and x['stage']!=y['stage'])):
            return 0
    if x['family']=='business' and len(x['actors'])>=2 and len(y['actors'])>=2 and len(actors)<2 and not versions:
        return 0
    return (4 if same else 1)+min(3,len(actors))+2*len(objects)+4*len(versions)+len(facets)

def cause(step):
    """One high-quality, concrete release or a particularly specific material event."""
    p=step['profile']
    if step['comment'] or p['stage']=='早期线索':
        return ''
    if not step['tone']:
        return '权威来源 · 技术里程碑' if p['major'] and quality(step)>=1.0 and step['kind']=='跟踪' else ''
    if step['tier'] in ('机构原文','公司公告') and step['weight']>=1.2:
        return step['tier']+' · 实质进展'
    if step['weight']>=1 and p['family']!='operations':
        return '高权重报道 · 关键事件'
    if step['weight']<.8:
        return ''
    if (step['roles'] and step['kind']=='订单') or (p['family']=='incident' and p['actors'] and p['facets']):
        return '重点事件 · 明确主体与影响'
    if p['family']=='release' and p['actors'] and p['models'] and step['kind'] in ('发布','技术进展'):
        return '重点发布 · 明确产品版本'
    if p['family'] in ('business','supply') and p['quantified'] and (p['products'] or p['actors']):
        return '量化进展 · 订单或交付'
    return ''

def qualify(steps):
    votes={}
    for step in steps:
        reason=cause(step)
        if reason:
            return reason,step
        if not step['tone'] or step['comment'] or step['profile']['stage']=='早期线索':
            continue
        votes[origin(step)]=max(votes.get(origin(step),0),quality(step))
        if len(votes)>=2 and sum(votes.values())>=1.5:
            return '关联进展 · 多来源支持',step
    return '',None

def additional(r,at):
    # Extract a new factual phase from coverage of the same event, never a second vote.
    updates={}
    for item in r.get('copies',[]):
        label=phase(item['title'])
        if not label or PRESS.search(item['title']) or not eligible(item) or max(stamp(item['seen']),stamp(item['published']))>at:
            continue
        if label in ('正式披露','调查进展','恢复进展','澄清或否认','进度受阻'):
            updates.setdefault(label,{k:item[k] for k in ('url','source','published','seen','title','weight','tier')})
    return updates

def observation(r,at):
    best=preferred(r,at)
    step={k:r[k] for k in ('seen','published','tone','topics','hits','kind','roles','comment')}
    step.update({k:best[k] for k in ('title','source','tier','origin','weight','url')})
    if quality(best)>=1 and not PRESS.search(best['title']):
        step['comment']=False
    step['reported']=best['published']
    step['id']=uid(r['url'])
    step['copies']=len(r.get('copies',[]))
    step['updates']=additional(r,at)
    step['profile']=describe(r)
    return step

def summarize(line):
    steps=line['steps']
    first=next(s for s in steps if s['id']==line['trigger'])
    p=first['profile']
    label='、'.join(POOL[s]['name'] for s in first['hits'] if stock_tone(first,s)>0 and first['roles'])
    if not label:
        label='、'.join(p['actors'][:2])
    products=' / '.join(OBJECTS[v] for v in OBJECTS if v in p['products'])
    if p['family']=='pricing' and products:
        label=''
        products=' / '.join(OBJECTS[v] for v in OBJECTS if v in ('dram','nand','hbm','ssd','optics','gpu','tpu') and any(v in s['profile']['products'] for s in steps)) or products
    if p['family']=='incident' and 'model-ip' in p['facets']:
        products='模型代码'
    if p['models'] and p['family']=='release':
        products=p['models'][0].upper()
    heading=' '.join(s for s in [label,products] if s)
    line['title']=(heading or THEMES[first['topics'][0]][0])+' · '+LABELS[p['family']]
    focus={'incident':'cyber','pricing':'memory' if set(p['products'])&{'dram','nand','hbm','ssd'} else None}.get(p['family'])
    if 'tpu' in p['products'] or 'gpu' in p['products']:focus='chips'
    line['topic']=focus or first['topics'][0]
    line['topics']=sorted({t for s in steps for t in s['topics']}|{line['topic']})
    line['symbols']=sorted({t for s in steps for t in s['hits']})
    line['first']=min(s['published'] for s in steps)
    line['latest']=max(d['published'] for s in steps for d in [s]+list(s['updates'].values()))

def update(registry,rows,now):
    """Reconsider recent evidence every run, retaining older admitted events indefinitely."""
    stories=registry['stories']
    by_id={s['id']:s for line in stories for s in line['steps']}
    candidates=[]
    fresh={}
    for r in sorted(rows,key=lambda v:(v['seen'],-v['weight'],v['published'],v['title'])):
        if eligible(r) and max(stamp(r['published']),stamp(r['seen']))<=now:
            fresh.setdefault(uid(r['url']),r)
    for ids in registry.get('pending',[]):
        steps=[observation(fresh[k],now) for k in ids if k in fresh and k not in by_id]
        steps=[s for s in steps if s['profile']]
        if steps:
            candidates.append(dict(seed=steps[0]['id'],steps=steps))
            by_id.update({s['id']:s for s in steps})
    for r in sorted(fresh.values(),key=lambda x:(x['seen'],x['published'],x['url'])):
        key=uid(r['url'])
        if key in by_id:
            old=by_id[key]
            best=preferred(r,now)
            if quality(best)>old['weight']:
                old.update({k:best[k] for k in ('title','source','tier','origin','weight','url')})
                old['reported']=best['published']
            old['copies']=max(len(r.get('copies',[])),old['copies'])
            old['updates'].update(additional(r,now))
            continue
        step=observation(r,now)
        if not step['profile']:
            continue
        matches=[]
        for line in stories+candidates:
            # Use a stable seed; do not chain unrelated events through a shared company.
            seed=next(s for s in line['steps'] if s['id']==line['seed'])
            fit=relation(seed,step)
            if fit:
                matches.append((fit,line))
        if matches:
            line=max(matches,key=lambda v:v[0])[1]
            line['steps'].append(step)
        else:
            line=dict(seed=key,steps=[step])
            candidates.append(line)
        by_id[key]=step
    registry['pending']=[]
    for group in candidates:
        reason,trigger=qualify(group['steps'])
        if not trigger:
            registry['pending'].append([s['id'] for s in group['steps']])
            continue
        group.update(id='evt-'+group['seed'],opened=now.isoformat(),reason=reason,trigger=trigger['id'],
                     imported=not registry.get('initialized'),windows=[])
        stories.append(group)
    registry['initialized']=True
    for line in stories:
        line['steps'].sort(key=lambda s:(s['published'],s['seen'],s['id']))
        summarize(line)
    return registry

def chapters(line):
    """Fold repeated coverage into the same stage while keeping real changes visible."""
    reports=[]
    for step in line['steps']:
        data={k:step[k] for k in ('title','source','published','url','weight','tier','seen','tone')}
        data.update(stage=step['profile']['stage'],reported=step['reported'],quotes=step.get('quotes',[]),extra=False)
        reports.append(data)
        for stage,item in step['updates'].items():
            if stage!=data['stage'] and item['url']!=data['url']:
                reports.append(dict(item,stage=stage,extra=True,tone=0,quotes=[]))
    groups=[]
    for item in sorted(reports,key=lambda r:(r['published'],r['seen'],r['url'])):
        label=item['stage']
        if label=='供需变化':
            names=[v for v in ('NAND','DRAM','HBM') if v in item['title'].upper()]
            label=(' / '.join(names)+' ' if names else '')+('价格承压' if item['tone']<0 else '景气改善' if item['tone']>0 else label)
        # Repeated headlines about a disclosure are corroboration, not new progress.
        group=next((g for g in reversed(groups) if g['stage']==label and g['tone']==item['tone']
                    and (stamp(item['published'])-stamp(g['published'])).total_seconds()<=72*3600),None)
        if group and any(g['tone'] and g['tone']==-item['tone'] for g in groups[groups.index(group)+1:]):
            group=None
        if not group:
            group=dict(stage=label,tone=item['tone'],published=item['published'],seen=item['seen'],links=[],quotes=item['quotes'])
            groups.append(group)
        if not any(z['url']==item['url'] for z in group['links']):
            link={k:item[k] for k in ('title','source','url','weight','tier','extra')}
            group['links'].append(dict(link,published=item.get('reported',item['published'])))
        if not group['quotes'] and item['quotes']:
            group['quotes']=item['quotes']
    for chapter in groups:
        chapter['links'].sort(key=lambda x:(-x['weight'],x['published']))
    return groups

def cards(registry,now):
    items=[]
    for line in registry['stories']:
        trail=chapters(line)
        age=(now-stamp(line['latest'])).days
        status='已归档' if age>=30 else '观察中' if age>=7 else '跟踪中'
        signs=[x['tone'] for x in trail if x['tone']]
        start=next(s for s in line['steps'] if s['id']==line['trigger'])
        entry={k:line[k] for k in ('id','title','topics','topic','opened','imported','reason','first','latest','symbols','windows')}
        entry.update(status=status,steps=trail,triggerTitle=start['title'],triggerUrl=start['url'],
                     observed=min(s['seen'] for s in line['steps']),stage=trail[-1]['stage'],
                     reversal=len(signs)>1 and signs[-1]!=signs[-2],
                     sources=len({origin(s) for s in line['steps']}))
        items.append(entry)
    return sorted(items,key=lambda x:(x['latest'],x['id']),reverse=True)
