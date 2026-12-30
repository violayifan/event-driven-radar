"""One-time recovery from the repository's last pre-migration release.

The original notes and published windows are read-only. They are never inserted
into the news feed, the event confirmation pool, or the trading engine.
"""
from datetime import datetime
import json
import re
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from news_rules import eligible, preferred, quality, stock_tone
from timelines import chapters, observation, stamp, uid
from tracking import window
from wire import MARKETS, MATCH, POOL, SG, UTC, clock, market

REVISION='06c9a5a93e8ab7740fe9b8f4082ed5d6c7d88a54'

def validate_history(history):
    series=history['series']
    cases=[s['original'] for s in series]
    nodes=[x for c in cases for x in c['steps']]
    if (history['revision']!=REVISION or len(cases)!=9 or len(nodes)!=36 or
        len({s['id'] for s in series})!=9 or sum(len(x['windows']) for x in nodes)!=32):
        raise ValueError('Incomplete historical timelines')
    for node in nodes:
        if (urlsplit(node['url']).scheme!='https' or not urlsplit(node['url']).hostname
            or [w['target'] for w in node['windows']]!=node.get('targets',[])):
            raise ValueError('Invalid story link or price target')

def restore(registry,old,now):
    if 'history' in registry:
        validate_history(registry['history'])
        return
    series=[]
    for i,c in enumerate(old['tracking']['stories']):
        names=sorted({t for x in c['steps'] for t in x.get('targets',[]) if t in POOL})
        series.append(dict(id='history-'+str(i),index=i,original=c,symbols=names,steps=[],windows=[],current={}))
    history=dict(revision=REVISION,restored=now.isoformat(),series=series,
                 through={k:v['date'] for k,v in old['markets'].items()})
    validate_history(history)
    registry['history']=history

def recover():
    path=Path('events.json')
    registry=json.loads(path.read_text(encoding='utf-8'))
    if registry.get('schema')!=1 or not registry.get('initialized'):
        raise ValueError('Expected the existing automatic event registry')
    if 'history' in registry:
        validate_history(registry['history'])
        return
    subprocess.run(['git','fetch','--no-tags','--depth=1','origin',REVISION],check=True)
    def previous(name):
        return json.loads(subprocess.check_output(['git','show',REVISION+':'+name]))
    old=previous('paper-state.json')
    # Cross-check the saved publication against the source before importing.
    actual=[dict(title=c['title'],topic=c['topic'],thesis=c['thesis'],
                 steps=[{k:v for k,v in x.items() if k!='windows'} for x in c['steps']])
            for c in old['tracking']['stories']]
    if actual!=previous('events.json'):
        raise ValueError('Archived publication does not match its sources')
    restore(registry,old,datetime.now(UTC).replace(microsecond=0))
    path.write_text(json.dumps(registry,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n',encoding='utf-8')

def day(ts):
    return stamp(ts).astimezone(SG).date().isoformat()

def direct_subject(r,s):
    if r.get('roles') and stock_tone(r,s)!=r['tone']:
        return False
    if s in r.get('named',[]):
        return True
    title=r['title']
    hit=MATCH[s].search(title)
    if not hit or re.search(r'商标获批|成功率.{0,20}倍|实测|unconfirmed|launched by|tied to|outgrowing|for users of|challenge[s]? |(?:former|rival) ',title,re.I):
        return False
    # A peer, benchmark, customer or topic mention alone does not continue a company case.
    if hit.start()>26 or re.search(r'for .{0,18}$|from $|相比|比肩|对标|超越|追平|相较',title[:hit.start()],re.I):
        return False
    return True

def extend(registry,rows,now):
    """Append named follow-ups. If promoted, link the independent timeline instead."""
    history=registry.get('history')
    if not history:
        return
    owned={s['id'] for story in registry['stories'] for s in story['steps']}
    rows=sorted(rows,key=lambda a:a['seen'])
    for line in history['series']:
        case=line['original']
        last=case['steps'][-1]['date']
        known={uid(s['url']) for s in case['steps']}|{s['id'] for s in line['steps']}
        for r in rows:
            if not (set(line['symbols']) & set(r['hits']) and set(case['topics']) & set(r['topics'])):
                continue
            if (not eligible(r) or day(r['published'])<=last or max(stamp(r['seen']),stamp(r['published']))>now
                or uid(r['url']) in known or uid(r['url']) in owned or r['comment'] or quality(preferred(r,now))<.75):
                continue
            if not r['direct'] and r['kind'] not in ('价格承压','需求承压','需求改善','技术进展','待核','跟踪'):
                continue
            targets=[k for k in r['hits'] if k in line['symbols'] and direct_subject(r,k)]
            if not targets:
                continue
            event=observation(r,now)
            p=event['profile']
            if not p or (not r['tone'] and not p['follow']):
                continue
            if not r['direct'] and not p['follow'] and len(set(r['hits']))>2:
                continue
            event['hits']=targets
            line['steps'].append(event)
            known.add(event['id'])
        line['steps'].sort(key=lambda s:(s['published'],s['seen'],s['id']))

def align_history(registry,px,dates):
    history=registry.get('history')
    if not history:
        return
    for line in history['series']:
        case=line['original']
        # Preserve each original observation date, including after-hours announcements.
        for i,node in enumerate(case['steps']):
            for j,target in enumerate(node.get('targets',[])):
                m=target if target in MARKETS else market(target)
                anchor=node.get('anchor',node['date'])
                if anchor<=dates[m][0]:
                    continue
                result=window(px,case['topic'],target,anchor,node.get('tone') or 1)
                if 'day' in result:
                    line['current'][str(i)+'-'+str(j)]=result
        start=next((s['anchor'] for s in case['steps'] if s.get('anchor')),None)
        if start and all(start>dates[m][0] for m in MARKETS):
            line['windows']=[window(px,case['topic'],m,start) for m in MARKETS]
        for step in line['steps']:
            quotes=[]
            for s in step['hits']:
                m=market(s)
                when=stamp(step['seen'])
                anchor=next((d for d in dates[m] if clock(m,d,True)>when),None)
                if anchor and anchor>dates[m][0]:
                    quotes.append(window(px,case['topic'],s,anchor,stock_tone(step,s) or 1))
            if quotes:
                step['quotes']=quotes
    history['aligned']=True

def history_cards(registry,now):
    history=registry.get('history')
    if not history:
        return []
    result=[]
    for line in history['series']:
        c=line['original']
        past=[]
        for i,node in enumerate(c['steps']):
            saved=[dict(w,end=history['through'][w['m']]) for w in node['windows']]
            current=[line['current'].get(str(i)+'-'+str(j),w) for j,w in enumerate(saved)]
            link=dict(title=node['text'],source=node['source'],url=node['url'],date=node['date'])
            past.append(dict(stage='历史节点',date=node['date'],tone=node.get('tone',0),links=[link],
                             quotes=current,baseline=saved,anchor=node.get('anchor')))
        tail=chapters(line)
        latest=max(l['published'] for t in tail for l in t['links']) if tail else past[-1]['date']
        latestDate=day(latest) if tail else latest
        elapsed=(now.astimezone(SG).date()-datetime.fromisoformat(latestDate).date()).days
        status='已归档' if elapsed>=30 else '观察中' if elapsed>=7 else '跟踪中'
        links=[]
        for auto in registry['stories']:
            if day(auto['latest'])<past[-1]['date']:
                continue
            direct=bool(set(line['symbols']) & set(auto['symbols']))
            if not direct and not (auto['topic'] in c['topics'] and c['topic']!='models'):
                continue
            links.append(dict(id=auto['id'],title=auto['title'],latest=auto['latest'],direct=direct))
        result.append(dict(id=line['id'],previousIndex=line['index'],history=True,title=c['title'],
            topic=c['topic'],topics=c['topics'],symbols=line['symbols'],thesis=c['thesis'],first=past[0]['date'],
            latest=latest,status=status,originalCount=len(past),steps=past+tail,stage=tail[-1]['stage'] if tail else '历史跟踪',
            windows=line['windows'],related=sorted(links,key=lambda l:(l['direct'],l['latest']),reverse=True)))
    return result

if __name__=='__main__':
    recover()
