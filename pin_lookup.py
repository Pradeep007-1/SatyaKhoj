"""Display-only geocoding. Never write derived coordinates into evidence."""
import re
from functools import lru_cache
from contextlib import closing
from places import aliases, connect, fold, regions
from language import clean
from ingest import distance

REGIONS={fold(v):k for k,v in regions.items()}
GENERIC=set("home office school college work hotel airport station market hospital house bank park shop restaurant university mall unknown india road hostel cafe".split())

@lru_cache(maxsize=8192)
def lookup(key,state):
    with closing(connect()) as db:
        for candidate in dict.fromkeys([aliases.get(key,key), key]):
            rows=db.execute("""SELECT name,state,lat,lon,pop FROM places
                WHERE key=? AND (?='' OR state=?) ORDER BY pop DESC,id LIMIT 2""",
                (candidate,state,state)).fetchall()
            if rows:break
    if not rows:return None
    n,s,lat,lon,pop=rows[0]
    if len(rows)>1 and (pop<100000 or pop<20*max(1,rows[1][4])):
        return 'ambiguous'
    return dict(name=n,region=regions[s],lat=lat,lon=lon)

def resolve(name,state=''):
    parts=[clean(v.strip()) for v in name.split(',') if v.strip()]
    if parts and parts[-1]=='india':parts.pop()
    if len(parts)>1 and fold(parts[-1]) in REGIONS:state=parts.pop()
    region=REGIONS.get(fold(state),'')
    if state and not region:return None
    for part in parts[::-1][:3]:
        key=fold(part)
        if not 3<=len(key)<=80 or key in GENERIC or not re.fullmatch(r"[a-zA-Z0-9 .’'-]+",part):continue
        pin=lookup(key,region)
        if pin:return pin

def locate(e):
    if e['lat'] is not None and e['lon'] is not None:return
    text=e['type'].casefold() in ('message','email') or e.get('mentioned')
    label=e['location']
    candidates=[label] if label else []
    if not label and e['type'].lower() in ('message','email','record','receipt'):
        body=clean(e['detail'][:600].split(': ',1)[-1])
        # Exact city-only messages and bounded phrases after a location cue.
        if len(body)<=50:candidates.append(body.strip(' .!?'))
        for m in re.finditer(r'\b(?:at|in|inside|reached|location:|city:)\s+([a-z]+(?: [a-z]+){0,2})',body):
            words=m[1].split()
            candidates.extend(' '.join(words[:i]) for i in range(len(words),0,-1))
        for m in re.finditer(r'([a-z]+) (?:mein|me |में|pahunch|pohanch)',body):candidates.append(m[1])
        text=True
    for value in candidates[:10]:
        place=resolve(value,e.get('state',''))
        if place=='ambiguous':
            e['mapIssue']='Multiple places match. Add a state or coordinates.'
            return
        if place:
            e['mapPlace']={**place,'mention':bool(text)}
            return
    if label:e['mapIssue']='No reliable offline match for this place.'

def add_references(claims,events):
    mapped=[]
    for a in claims:
        if a['archived'] or a['kind']!='At location':continue
        p=resolve(a['place'])
        if isinstance(p,dict):
            a['mapPlace']=p
            mapped.append(a)
    for e in events:
        if e.get('failed'):continue
        locate(e)
        pin=e.get('mapPlace',e)
        if pin.get('lat') is None or pin.get('lon') is None or e.get('inconsistent'):continue
        for a in mapped:
            if a['start']<=e['stamp']<a['end']:
                p=a['mapPlace']
                km=distance((p['lat'],p['lon']),(pin['lat'],pin['lon']))
                e.setdefault('mapKm',{})[str(a['id'])]=round(km,1)
