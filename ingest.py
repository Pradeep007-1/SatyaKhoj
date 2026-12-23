"""Local evidence parsing. Keep clock values, references and inferred places separate."""
import os, csv, io, json, hashlib, math, re, warnings, threading
from pathlib import Path
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from messages import EvidenceError, android, chat, mail_rows
from dateutil.parser import parse, UnknownTimezoneWarning
from scipy.spatial import cKDTree
import numpy as np

ROOT=Path(__file__).resolve().parent/'models'
towns=json.loads((ROOT/'towns.json').read_text())
def xyz(lat,lon):
    a,b=map(math.radians,(lat,lon))
    return math.cos(a)*math.cos(b), math.cos(a)*math.sin(b), math.sin(a)
tree=cKDTree([xyz(r[1],r[2]) for r in towns])
index={}
for name,lat,lon,pop in towns:
    index.setdefault(name.casefold(),[]).append((lat,lon,pop))
aliases={'kanyakumari':'kanniyakumari','mangalore':'mangaluru','hubli':'hubballi','baroda':'vadodara','vizag':'visakhapatnam','bombay':'mumbai','bangalore':'bengaluru','gurgaon':'gurugram','calcutta':'kolkata','madras':'chennai','sri vijaya puram':'port blair','panaji':'panjim','pondicherry':'puducherry','mysore':'mysuru','allahabad':'prayagraj','trivandrum':'thiruvananthapuram','cochin':'kochi'}
def city(name):
    key=name.strip().casefold()
    matches=index.get(aliases.get(key,key),[])
    return matches[0] if len(matches)==1 else None

def distance(a,b):
    return 12742*math.asin(min(1, math.dist(xyz(*a),xyz(*b))/2))

def enrich(e):
    lat,lon=e.get('lat'),e.get('lon')
    try:
        lat,lon=float(lat),float(lon)
        if not(-90<=lat<=90 and -180<=lon<=180):raise ValueError()
        if lat==0 and lon==0:raise ValueError()
    except (TypeError, ValueError):
        e['lat']=e['lon']=None
        return
    e.update(lat=lat,lon=lon)
    _,idx=tree.query(xyz(lat,lon))
    n,x,y,_=towns[int(idx)]
    km=distance((lat,lon),(x,y))
    if km<35:
        e['nearby']=n
        e['nearKm']=round(km,1)
    if not e['location']:
        e['location']=('Near '+n if km<35 else f'{lat:.5f}, {lon:.5f}')
        e['derived']=True

def assess_coordinates(a,e):
    target=city(a['place'])
    if not target:return 'context'
    km=distance((e['lat'],e['lon']),target[:2])
    e.setdefault('distances',{})[str(a['id'])]=round(km,1)
    accuracy=e.get('accuracy')
    error=(accuracy or 0)/1000
    if km-error>50:return 'conflict'
    return 'context'

@lru_cache(maxsize=1)
def recognizer():
    import intelligence
    import onnxruntime as ort
    from tokenizers import Tokenizer
    opts=ort.SessionOptions()
    if os.getenv("RENDER"):
        intelligence.model.cache_clear()
        opts.enable_cpu_mem_arena = False
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    opts.intra_op_num_threads=2
    tok=Tokenizer.from_file(str(ROOT/'ner.json'))
    tok.enable_truncation(max_length=128)
    tok.enable_padding()
    return tok,ort.InferenceSession(str(ROOT/'ner.onnx'),opts,providers=['CPUExecutionProvider'])

ner_lock=threading.Lock()
def recognize(items):
    if not items:return
    with ner_lock:
        tok,session=recognizer()
        for start in range(0,len(items),8):
            part=items[start:start+8]
            texts=[t[:600] for e,t in part]
            tokens=tok.encode_batch(texts)
            batch={k:np.array([getattr(t,v) for t in tokens],dtype=np.int64)
                for k,v in [('input_ids','ids'),('attention_mask','attention_mask'),('token_type_ids','type_ids')]}
            result=session.run(None,batch)[0].argmax(axis=2)
            for (e,_),text,enc,labels in zip(part,texts,tokens,result):
                spans=[]
                for (a,b),k in zip(enc.offsets,labels):
                    kind={3:'person',4:'person',5:'organization',6:'organization',7:'place',8:'place'}.get(k)
                    if not kind or b<=a:continue
                    if spans and spans[-1][0]==kind and a-spans[-1][2]<=1 and (k%2==0 or a==spans[-1][2]):
                        spans[-1][2]=b
                    else:spans.append([kind,a,b])
                entities={}
                for kind,a,b in spans:
                    value=text[a:b].strip(' .,;:')
                    if len(value)>1 and value not in entities.setdefault(kind,[]):entities[kind].append(value)
                e['entities']=entities
                if not e['location'] and entities.get('place'):
                    e['location']=entities['place'][0]
                    e['mentioned']=True

def parse_time(value,zone):
    if len(str(value))>128:raise ValueError()
    clean=str(value).strip().replace('\u202f',' ').replace('\u200e','')
    if re.fullmatch(r'\d{10}|\d{13}',clean):
        return datetime.fromtimestamp(int(clean)/(1000 if len(clean)==13 else 1),zone).replace(tzinfo=None)
    if not re.search(r'\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d+ [a-zA-Z]+ \d{4}',clean) or not re.search(r'\d:\d\d',clean):raise ValueError()
    with warnings.catch_warnings():
        warnings.simplefilter('error',UnknownTimezoneWarning)
        t=parse(clean,dayfirst=not bool(re.match(r'^\d{4}[-/]',clean)),tzinfos={'IST':19800})
    return t.astimezone(zone).replace(tzinfo=None) if t.tzinfo else t

def coords(value):
    if isinstance(value,dict):
        if 'latitudeE7' in value:return float(value['latitudeE7'])/1e7,float(value['longitudeE7'])/1e7
        value=value.get('latLng') or value.get('point') or ''
    match=re.search(r'(-?\d+(?:\.\d+)?)°?\s*,\s*(-?\d+(?:\.\d+)?)',str(value))
    return (float(match[1]),float(match[2])) if match else (None,None)

def google_rows(obj):
    if not isinstance(obj,(dict,list)):raise ValueError()
    path='$'
    if isinstance(obj,dict):
        key=next((k for k in ('locations','timelineObjects','semanticSegments','rawSignals','features','records','messages','sms') if isinstance(obj.get(k),list)),None)
        if not key:raise ValueError()
        path+='.'+key
        obj=obj[key]
    for i,r in enumerate(obj):
        ref=f'{path}[{i}]'
        if not isinstance(r,dict):yield {},ref,r;continue
        try:
            if 'timelinePath' in r:
                for j,p in enumerate(r['timelinePath']):
                    code=f'{ref}.timelinePath[{j}]'
                    try:
                        lat,lon=coords(p.get('point'))
                        t=p.get('time') or p.get('timestamp')
                        if not t and 'durationMinutesOffsetFromStartTime' in p:
                            t=(datetime.fromisoformat(r['startTime'])+timedelta(minutes=float(p['durationMinutesOffsetFromStartTime']))).isoformat()
                        yield dict(timestamp=t,latitude=lat,longitude=lon,type='GPS',detail='Timeline point',source='Google Timeline'),code,p
                    except (KeyError,ValueError,TypeError,AttributeError):yield {},code,p
            elif 'placeVisit' in r or 'visit' in r:
                k='placeVisit' if 'placeVisit' in r else 'visit'
                v=r[k];loc=v.get('location') or v.get('topCandidate',{}).get('placeLocation',{})
                lat,lon=coords(loc)
                dur=v.get('duration',{})
                yield dict(timestamp=r.get('startTime') or dur.get('startTimestamp') or dur.get('startTimestampMs'),latitude=lat,longitude=lon,location=loc.get('name') if isinstance(loc,dict) else '',type='Location',detail='Visit start',source='Google Timeline'),ref+'.'+k,r
            elif 'activitySegment' in r or 'activity' in r:
                a=r.get('activitySegment') or r.get('activity',{})
                for k in ('start','end'):
                    point=a.get(k+'Location') or a.get(k)
                    if not point:
                        yield {},ref+'.'+k,r
                        continue
                    lat,lon=coords(point)
                    t=r.get(k+'Time') or a.get('duration',{}).get(k+'Timestamp') or a.get('duration',{}).get(k+'TimestampMs')
                    yield dict(timestamp=t,latitude=lat,longitude=lon,type='GPS',detail='Trip '+k,source='Google Timeline'),ref+('.activitySegment.'+k+'Location' if 'activitySegment' in r else '.activity.'+k),r
            elif 'position' in r:
                p=r['position']
                lat,lon=coords(p.get('LatLng') or p.get('latLng') or p.get('point'))
                yield dict(timestamp=p.get('timestamp') or r.get('timestamp'),latitude=lat,longitude=lon,type='GPS',source='Google Timeline',accuracy=p.get('accuracyMeters')),ref+'.position',r
            elif r.get('geometry',{}).get('type')=='Point':
                lon,lat=r['geometry']['coordinates'][:2]
                yield dict(r.get('properties',{}),latitude=lat,longitude=lon,type='GPS'),ref,r
            else:yield r,ref,r
        except (KeyError,ValueError,TypeError,AttributeError):yield {},ref,r

def infer_fields(first, loc, direction):
    """Infer a category from populated fields, never from the filename."""
    if first('message','messagetext') and first('sender','from','author'):
        return 'Message','sender and message'
    if first('merchant','vendor','shop','store','receiptno','invoiceno') and first('amount','total','grandtotal','amountpaid'):
        return 'Receipt','merchant or invoice and amount'
    if first('ssid','bssid','wifissid','accesspoint'):
        return 'Wi-Fi','wireless network identifier'
    if direction in ('incoming','outgoing','missed') and first('phone','phonenumber','caller','callee','callduration','durationseconds'):
        return direction.title()+' call','call direction and phone or duration'
    if loc and first('lat','latitude','latitudee7','lon','lng','longitude','longitudee7') is None and not first(
            'message','messagetext','text','description','detail','subject','sender','merchant','amount','source'):
        return 'Location','place field without coordinates'
    return None,None


# Use the existing offline encoder only for unstructured notes. A suggested
# category is never substituted for the recorded type or used as a verdict.
EXAMPLES = {
    'Wi-Fi': ('Connected to the WiFi network',
              'WiFi association succeeded, connected to SSID'),
    'Receipt': ('Payment receipt, total amount paid at checkout INR',
                'Customer paid the purchase invoice by card'),
    'Call': ('Incoming phone call received, duration in seconds',
             'Outgoing voice call dialled to mobile number'),
    'Location': ('GPS location update recorded by the device',
                 'Device location history position latitude longitude'),
}

def suggest_types(events):
    non_event=re.compile(r"[?]|\b(?:not|never|didn't|please|will|tomorrow|going to|scheduled|remind|plan to|could you|can you|send me|share your|don't|failed|cancelled|requested)\b",re.I)
    notes=[e for e in events if e['type']=='Record' and len(e['detail'].split())>=4
           and not non_event.search(e['detail'])][:32]
    wireless=re.compile(r'\b(?:wi[- ]?fi|ssid|access point)\b',re.I)
    connection=re.compile(r'\b(?:connected|disconnected|associated|joined|roamed)\b',re.I)
    for e in notes:
        if wireless.search(e['detail']) and connection.search(e['detail']):
            e['suggestedType']='Wi-Fi'
    notes=[e for e in notes if 'suggestedType' not in e]
    if not notes:return
    from intelligence import embedding, infer
    anchors=np.stack([embedding(text) for phrases in EXAMPLES.values() for text in phrases])
    for i in range(0,len(notes),4):
        part=notes[i:i+4]
        vectors=infer('minilm',[e['detail'][:400] for e in part])
        for e,vector in zip(part,vectors):
            scores=(anchors @ vector).reshape(len(EXAMPLES),2).max(axis=1)
            best,second=np.argsort(scores)[-2:][::-1]
            if scores[best]>=0.56 and scores[best]-scores[second]>=0.12:
                e['suggestedType']=tuple(EXAMPLES)[best]


def extract(name, data, offset, *, interval=5, video_start='', audio_language=''):
    if not data or len(data) > 12*1024**2:
        raise EvidenceError('Choose a nonempty file under 12 MB.')
    from media import suffix
    ext=suffix(name)
    try:
        from audio_evidence import MIME, audio_extract
        if ext in MIME:
            parsed = audio_extract(name,data,ext,audio_language)
        else:
            parsed = _extract(name, data, offset, interval, video_start, ext)
        if len(json.dumps(parsed, ensure_ascii=False, allow_nan=False).encode()) > 10*1024**2:
            raise EvidenceError('Too many extracted details. Split the export.')
        return parsed
    except EvidenceError:
        raise
    except Exception as err:
        raise EvidenceError('Unreadable or malformed evidence. Check file contents, dates and encoding.') from err


def _extract(name, data, offset, interval, video_start, ext):
    zone = timezone(timedelta(minutes=offset))
    events, errors, prose = [], [], []
    from media import IMAGES, VIDEOS, photo_record, video_records
    if ext in VIDEOS or ext in IMAGES:
        if ext in VIDEOS:
            events = video_records(ext, data, interval, video_start, zone)
        else:
            events = [photo_record(name, data, zone)]
        for event in events:
            enrich(event)
            if event.get('content'):
                prose.append((event, event['content']))

    def add(r,ref,raw, *, mail=False, sms=False):
        if len(events)+len(errors)>=5000:
            raise EvidenceError('Split the file into at most 5,000 records.')
        if not r or not isinstance(r,dict):
            errors.append(ref)
            return
        try:
            row={re.sub(r'[ _-]', '', str(k).strip().lower()):v for k,v in r.items()}
            if len(row)!=len(r) or None in r or any(isinstance(x,(dict,list)) for k,x in row.items()
                                                   if k in ('type','sender','body','message','detail','timestamp','location')):
                raise ValueError()
            def first(*keys):
                return next((row[k] for k in keys if row.get(k) not in ('',None)),None)
            info = chat(row, 'Android SMS Backup' if sms else ext.upper()+' message') if ext in ('csv','json','xml') else None
            if sms and not info:
                raise ValueError()
            recognized={'type','category','eventtype','calltype','sender','message','body','merchant',
                        'source','text','detail','subject','description','ssid','bssid','wifissid',
                        'accesspoint','phone','number','phonenumber','caller','callee','amount',
                        'vendor','invoice','receiptno','shop','store','invoiceno','location','city',
                        'placename','place','address','lat','latitude','latitudee7','direction','device'}
            if not info and not any(row[k] not in (None,'') for k in recognized.intersection(row)):
                raise ValueError()
            stamp=first('timestamp','timestampms','datetime','recordedat','starttime','utc','transactiontime','connectedat','calltime','sentat','datems','dateutc','datesent') or (str(row.get('date',''))+' '+str(row.get('time',''))).strip()
            if row.get('date') and not first('timestamp','timestampms','datetime'):
                stamp=(str(row['date'])+' '+str(row.get('time') or '')).strip()
            try:
                t=parse_time(stamp,zone)
                if not 2 <= t.year <= 9998:
                    raise ValueError()
            except (ValueError,TypeError,OverflowError,OSError,UnknownTimezoneWarning):
                if not (mail or info):
                    raise
                t=None
            loc=str(first('location','place','address','city','placename') or '').strip()
            lat,lon=first('lat','latitude'),first('lon','lng','longitude')
            if 'latitudee7' in row:lat,lon=float(row['latitudee7'])/1e7,float(row['longitudee7'])/1e7
            explicit=str(first('type','eventtype','category','calltype') or '').strip()
            direction=str(first('direction','calldirection') or '').strip().lower()
            inferred,basis=(None,None) if explicit else infer_fields(first,loc,direction)
            typ=explicit or inferred or ('GPS' if lat is not None else str(first('source') or 'Record').strip())
            if first('calltype') and typ.lower() in ('incoming','outgoing','missed'):
                typ=typ.title()+' call'
            if typ.casefold() in ('call','calls','phone') and direction in ('incoming','outgoing','missed'):typ=direction.title()+' call'
            if typ.casefold()=='wifi':typ='Wi-Fi'
            source=str(first('sender','from','author','device','source','provider','ssid','wifissid','bssid','accesspoint','platform','merchant','vendor','shop','store','caller','phone','number','phonenumber') or '').strip()
            detail=str(first('detail','message','messagetext','description','text','subject') or typ)
            if info:
                attrs,detail=info
                typ,source='Message',attrs.get('Sender','')
                loc=str(first('location','city','place') or '')
                if not explicit and basis!='sender and message':
                    basis='message body and participant'
            e=dict(time=t.isoformat(timespec='milliseconds' if t.microsecond else 'seconds') if t else None,original=str(stamp),location=loc,type=typ,detail=detail,ref=ref,raw=raw,lat=lat,lon=lon,source=source)
            if mail:
                e.update(metadata=r['metadata'],content=r['content'],truncated=r['truncated'])
            elif info:
                e['metadata']=attrs
            elif ext=='txt':
                e['metadata']={'Method':'Timestamped chat','Sender':source}
            if basis:e['inferredFrom']=basis
            if not explicit and not inferred and lat is None and first('source') and typ.casefold() in ('wifi','wi-fi','location','gps','outgoing call'):
                e['inferredFrom']='source field'
            if typ.casefold()=='receipt':
                amount=first('amount','total','grandtotal','amountpaid')
                if amount is not None:
                    e['amount']=str(amount)
                    if detail==typ:e['detail']=' · '.join(filter(None,[source,str(amount)]))
            state=first('state','province','region')
            if isinstance(state,str) and state.strip():e['state']=state.strip()
            if first('accuracy','accuracymeters') is not None:
                accuracy=float(first('accuracy','accuracymeters'))
                if math.isfinite(accuracy) and accuracy>=0:e['accuracy']=accuracy
            enrich(e)
            if typ.lower() in ('gps','location') and (not e['location'] or (lat is not None or lon is not None) and e['lat'] is None):raise ValueError()
            if typ.lower() in ('email','message','receipt','record') and (detail!=typ or mail):
                prose.append((e,str(detail+' '+row['content'] if mail else detail)))
            events.append(e)
        except (ValueError,TypeError,OverflowError,OSError,KeyError,UnknownTimezoneWarning):errors.append(ref)
    if ext in ('csv','xls','xlsx'):
        from cdr import read
        events, errors = read(ext,data,zone)
    if not events and ext in ('csv','json','txt'):
        from wifi import read as read_wifi
        wifi_result = read_wifi(ext, data, zone)
        if wifi_result:
            events, errors = wifi_result
    if events:
        pass
    elif ext in ('eml','msg','mbox'):
        for row,ref in mail_rows(ext,data):
            add(row,ref, (row['detail']+'\n'+row['content']) if row else '',mail=True)
    elif ext=='xml':
        for row,ref in android(data):
            add(row,ref,json.dumps(row,ensure_ascii=False),sms=True)
    elif ext in ('csv','json','txt'):
        text=data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
        if '\0' in text or text.count('\n')+text.count('\r')>100000:
            raise EvidenceError('Invalid text or too many lines.')
        lines=text.splitlines()
        if ext=='csv':
            reader=csv.DictReader(io.StringIO(text,newline=''),strict=True)
            if not reader.fieldnames or any(not k.strip() for k in reader.fieldnames) or len(reader.fieldnames)>128 or len(set(reader.fieldnames))!=len(reader.fieldnames):
                raise EvidenceError('Check the CSV header for missing or duplicate fields.')
            last=reader.line_num
            for row in reader:
                while last<len(lines) and not lines[last].strip():last+=1
                add(row,'Line '+str(last+1),'\n'.join(lines[last:reader.line_num]))
                last=reader.line_num
        elif ext=='json':
            def unique(pairs):
                if len(dict(pairs)) != len(pairs):
                    raise EvidenceError('Duplicate JSON keys are ambiguous.')
                return dict(pairs)
            if text.count('{')+text.count('[')>50000 or text.count(',')>300000:
                raise EvidenceError('JSON is too complex. Split the export.')
            obj=json.loads(text,object_pairs_hook=unique)
            for row,ref,original in google_rows(obj):
                if ref.startswith(('$.messages[','$.sms[')) and isinstance(row,dict):
                    fields={re.sub(r'[ _-]', '', k.lower()):v for k,v in row.items()}
                    if not chat(fields,'JSON'):
                        add(None,ref,'')
                        continue
                add(row,ref,json.dumps(original,ensure_ascii=False)[:4000])
        else:
            for i,line in enumerate(lines,1):
                if not line.strip():continue
                ref=f'Line {i}'
                m=re.match(r'^\[?([\d./-]+,?\s+\d+:\d+(?::\d+)?(?:\s?[ap]m)?(?:Z|[+-]\d\d:?\d\d)?)(?:\]\s*|\s+-\s+)(.*)',line.replace('\u200e',''),re.I)
                if not m:errors.append(ref);continue
                add(dict(timestamp=m[1],type='Message',sender=m[2].split(': ',1)[0] if ': ' in m[2] else '',detail=m[2]),ref,line)
    elif ext not in IMAGES and ext not in VIDEOS:
        raise EvidenceError('Unsupported file extension.')
    if not events:
        raise EvidenceError('No valid records. Check the format, fields and timestamps.')
    if sum(len(s) for _,s in prose)>3000000:raise EvidenceError('Split the message export into smaller files.')
    recognize(prose[:150])
    suggest_types(events)
    return dict(name=name,sha=hashlib.sha256(data).hexdigest(),events=events,skip=len(errors),errors=errors[:20],offset=0)
