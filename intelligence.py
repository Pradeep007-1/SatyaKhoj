"""Offline semantic retrieval and claim triage. Neural outputs never modify assessments."""
import re
import sys, os
import language
import threading
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
import numpy as np
import onnxruntime as ort
from dateutil.parser import parse

ROOT = Path(__file__).resolve().parent
from tokenizers import Tokenizer

lock = threading.Lock()

@lru_cache(maxsize=1 if os.getenv("RENDER") else 3)
def model(name):
    options = ort.SessionOptions()
    if os.getenv("RENDER"):
        from ingest import recognizer
        recognizer.cache_clear()
        options.enable_cpu_mem_arena = False
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    session = ort.InferenceSession(str(ROOT/'models'/f'{name}.onnx'), options,
                                   providers=['CPUExecutionProvider'])
    tok = Tokenizer.from_file(str(ROOT/'models'/('tokenizer.json' if name=='minilm' else name+'.json')))
    tok.enable_truncation(max_length=160)
    if name=='multi':tok.enable_padding(pad_id=1,pad_token='<pad>')
    else:tok.enable_padding()
    return session, tok

def infer(name, texts):
    with lock:
        session, tok = model(name)
        batch=tok.encode_batch(texts)
        data={key:np.array([getattr(row,attr) for row in batch],dtype=np.int64)
              for key,attr in [('input_ids','ids'),('token_type_ids','type_ids'),('attention_mask','attention_mask')]}
        output=session.run(None,data)[0]
    if name=='nli':
        scores=np.exp(output-output.max(axis=1,keepdims=True))
        return scores/scores.sum(axis=1,keepdims=True)
    mask=data['attention_mask'][:,:,None].astype(np.float32)
    pooled=(output*mask).sum(1)/mask.sum(1)
    return pooled/np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-9)

@lru_cache(maxsize=4096)
def embedding(text):
    return infer('minilm',[text])[0]

@lru_cache(maxsize=512)
def relation(premise,hypothesis):
    return infer('nli',[(premise,hypothesis)])[0]

@lru_cache(maxsize=4096)
def multilingual(text):
    return infer('multi',[text])[0]

def multi_rank(query,docs):
    v=multilingual(query[:500])
    return sorted(((float(v @ multilingual(text[:500])),i) for i,text in enumerate(docs)),reverse=True)

def rank(query,docs):
    if not docs: return []
    v=embedding(query[:600])
    return sorted(((float(v @ embedding(text[:600])),i) for i,text in enumerate(docs)),reverse=True)

DATE=r'\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{4}|\d{1,2}\s+[a-z]{3,9}\s+\d{4}|[a-z]{3,9}\s+\d{1,2},?\s+\d{4})\b'
CLOCK=r'\b(?:\d{1,2}:\d{2}(?:\s?[ap]m)?|\d{1,2}\s?[ap]m|midnight|noon)\b'
TYPES=['At location','No outgoing calls','Outgoing call']
EXAMPLES=['I stayed at my home','I was at the office','I remained inside the mall','I never made any calls','I did not call anyone','I made no phone calls','I phoned him','I made a call','I called someone']

def clock(t):
    return {'midnight':'00:00','noon':'12:00'}.get(t.lower()) or parse(t).strftime('%H:%M')

def split_claims(text, incident):
    text=text.strip()
    if not text or len(text)>2000:raise ValueError('Use 1–2,000 characters.')
    clauses=[v.strip() for v in re.split(r'(?<=[.!?])\s+|[;\n]+|\s+(?:and|but|then)\s+(?=(?:i\s+)?(?:did|made|never|called|phoned|stayed|was|remained)\b)',text,flags=re.I) if v.strip()]
    if len(clauses)>10:raise ValueError('Process up to ten clauses at a time.')
    drafts=[]
    previous=None
    for body in clauses:
        s=body.replace('’',"'")
        s=re.sub(r'(?:सुबह|subah)\s*(\d{1,2})(?:\s*(?:बजे|baje))?',r'\1 am',s,flags=re.I)
        s=re.sub(r'(?:शाम|रात|shaam|sham|raat)\s*(\d{1,2})(?:\s*(?:बजे|baje))?',r'\1 pm',s,flags=re.I)
        dates=re.findall(DATE,s,re.I)
        times=re.findall(CLOCK,s,re.I)
        inferred=False
        short=re.search(r'\b(?:from|between)\s+(\d{1,2})\s*(?:to|until|and|[-–])\s*(\d{1,2})\s*([ap]m)\b',s,re.I)
        if short and len(times)==1 and int(short[1])<int(short[2])<=12:
            times=[short[1]+short[3],short[2]+short[3]]
            inferred=True
        place=re.search(r"\b(?:at|inside|in)\s+(?!\d)(.+?)(?=\s+(?:from|between|on|until|at|during|all|for|throughout|since)\b|[,.!?]|$)",s,re.I)
        loc=place[1].strip() if place else ''
        score,index=rank(s,EXAMPLES)[0]
        kind=TYPES[index//3] if score>.34 else ''
        if re.search(r'\b(call(?:ed|s|ing)?|phon(?:e|ed)|dial(?:led|ed)?)\b',s,re.I):
            kind='No outgoing calls' if re.search(r"\b(?:not|never|no|didn't|didnt)\b",s,re.I) else 'Outgoing call'
            if re.search(r'\b(incoming|received|missed|answered|would|will|plan|might)\b',s,re.I):kind=''
        elif loc or re.search(r'\bhome\b',s,re.I):
            kind='At location'
            if not loc:loc='Home'
            if re.search(r"\b(not|never|wasn't|wasnt|left|going)\b",s,re.I):kind=''
        else: kind=''
        if kind!='At location':loc=''
        if kind and TYPES[index//3]!=kind and score>.55:
            note_model='Check the claim type. The wording is ambiguous'
        else:
            note_model=''
        if re.search(r'[ऀ-ॿ]|\b(?:tha|thi|maine|mene|nahi|nhi|kiya|kia)\b',s,re.I):
            hindi=language.clean(s)
            call=language.phone(hindi)
            if isinstance(call,bool):
                kind=TYPES[2 if call else 1]
                loc=''
            elif m:=re.search(r'([a-z]+) (?:mein|me|में) (?:tha|thi|hu|था|थी|हूँ|हूं)',hindi):
                kind=TYPES[0]
                loc=m[1].title()
        start=end=''
        note=[note_model] if note_model else []
        if inferred: note.append('Check the inferred AM/PM')
        try:
            if len(dates)>1 or len(times)>2:raise ValueError()
            if dates:
                d=dates[0]
                date=parse(d,dayfirst=not bool(re.match(r'^\d{4}',d))).date().isoformat()
            else:
                date=incident
            if len(times)==2:
                a,b=map(clock,times)
                if a==b:raise ValueError()
                start=date+'T'+a
                end=(datetime.fromisoformat(date)+timedelta(days=int(b<a))).date().isoformat()+'T'+b
                if not dates:note.append('Using the incident date')
                if b<a:note.append('Ends the following day')
            elif not times and not dates and previous and re.search(r'\b(?:during that time|during this time|that time|during that period|in that window)\b',s,re.I):
                start,end=previous
                note.append('Check the time window carried over from the previous claim')
            else: note.append('Enter the exact time window')
        except (ValueError,OverflowError):
            note.append('Check date and times manually')
        previous=(start,end) if start and end else None
        if not kind:note.append('No reliable claim type. Skip or correct this clause')
        drafts.append(dict(body=body,kind=kind,place=loc,start=start,end=end,note=' · '.join(note)))
    return drafts

def doc(e):
    return ' '.join([e['type'],e['location'],e.get('locality',''),e.get('region',''),e['detail']])[:600]

def search_case(c,q):
    if not q.strip():return []
    events=c['events'][:1000]
    engine=multi_rank if re.search(r'[ऀ-ॿ]|\b(kaha|kab|kisne|kahan|kisko|ko|kiya|tha)\b',q,re.I) else rank
    ranked=engine(q,[doc(e) for e in events])
    best=ranked[0][0] if ranked else 0
    return [events[i]['id'] for score,i in ranked[:8] if score>=max(.14, best*.58)]

def text_sender(e):
    if e['type'].casefold()=='message' and e.get('source') and e['source']!=e['type']:
        return e['source'].strip().casefold()
    if e['type'].casefold()=='message' and ': ' in e['detail']:
        return e['detail'].split(': ',1)[0].strip().casefold()
    return ''

# Resolve explicit statements before semantic ranking. Never promote these
# text leads to structured assessments or turn a place mention into a GPS fix.
def _call_direction(s):
    if re.search(r"\b(?:incoming|answered|received|missed|picked? up|pick up|waiting|expecting|on a call|called off|called out|called in sick|called a taxi|called a cab)\b",s):
        return None
    if re.search(r"\bi (?:have |had )?(?:never |did not |didn't |haven't |not )(?:make|made|place|placed|dial\w*|call\w*|phon\w*|ring|rang)\b",s):
        # A denial about one recipient does not rule out other outgoing calls.
        if re.search(r"\b(?:anyone|anybody|any|a|calls|numbers|ever|at all)\b",s) or re.search(r"(?:call|phone|ring|dial)[.! ]*$",s):
            return False
        return None
    if re.search(r"\bi (?:have |had )?(?:(?:made|placed|dialled|dialed) (?:zero|no) (?:outgoing )?(?:calls?|phone calls?|numbers?)|(?:called|rang|phoned) (?:nobody|no one))\b",s):
        return False
    if re.search(r"\bi (?:have |had |just |already |also |recently ){0,4}(?:phoned|rang|called|dialled|dialed|(?:placed|made|returned) (?:\w+ ){0,4}calls?)\b",s):
        return True
    return None

def _place_relation(s,target):
    from ingest import city, distance, aliases
    s=s.removeprefix('right now ')
    key=target.casefold().strip()
    if not key:return None
    if re.search(r"\b(?:heading|travelling|traveling|driving|flying|leaving|left|en route|on my way|booked|planning|yesterday|last (?:week|night|month|year)|ago|used to)\b",s):
        return None
    if not re.search(r"^(?:i(?:'m| am| was| stayed| remained| arrived| reached| got| have| just| checked)|currently|still here|typing this from|just (?:got|arrived|reached|checked)|checked in|arrived|reached)\b",s):
        return None
    negative=bool(re.search(r"\b(?:not|nowhere|never|outside)\b",s))
    if re.search(r"\b(?:not only|if|unless|wish|thinking|talking|meeting with|from the|looking for|working for)\b",s):
        return None
    if negative:
        return False if re.search(r"\b(?:not (?:at|in|inside)|nowhere (?:near|close to)|outside) "+re.escape(key)+r"\b",s) else None
    if not re.search(r"\b(?:at|in|inside|arrived|reached|home|checked into|typing this from)\b",s):
        return None
    if re.search(r"\b(?:at|in|inside|reached|typing this from) "+re.escape(key)+r"\b",s):
        return True
    # A uniquely indexed city and an explicit arrival/presence phrase.
    origin=city(key)
    if origin:
        for m in reversed(list(re.finditer(r"(?=\b(?:at|in|inside|reached|typing this from) ([\w -]+))",s))):
            words=m[1].strip().split()
            for size in range(min(4,len(words)),0,-1):
                name=' '.join(words[:size])
                dest=city(name)
                if not dest:continue
                if aliases.get(name,name)==aliases.get(key,key):return True
                if distance(origin[:2],dest[:2])>50:return False
                return None
        return None
    # For non-city places retain the local language model, but only for
    # explicit first-person assertions with a location construction.
    if not re.search(r"\b(?:at|in|inside|home)\b",s):return None
    ent,_,con=relation(s,'I am at '+target)
    if con>=.75:return False
    if ent>=.78:return True
    return None

def _classify(e,text,a,matching):
    sender=text_sender(e)
    if sender and sender not in matching:return 'Other speaker'
    s=' '.join(text.casefold().replace('’',"'").split())
    if e['type'].lower()!='message':return 'Related wording'
    if re.match(r"^i (rang|called|dialled|phoned) ",s):s=s.split(". ",1)[0]
    if not sender or re.search(r'\b(?:forwarded|quoted|said|wrote|says|told me)\b|[“”"]',s):
        return 'Check authorship'
    s=re.sub(r'^(?:guys|bhai|yaar|bro|hey)[ ,]+','',s)
    if '?' in s and re.search(r"^(?:i'm|i am|currently) (?:in|at) [^,]+,",s):s=s.split(',')[0]
    if language.context(s):return 'Related wording'
    if re.search(r"\b(?:will|shall|might|plan|going to|tomorrow|later|gonna|would|could|if|maybe|should|yesterday|last week)\b|\?|['’]ll\b",s):
        return 'Intent or question'
    if a['kind']=='At location':
        agreement=language.presence(language.clean(s),a['place'])
        if agreement=='skip':return 'Related wording'
        if agreement is None:agreement=_place_relation(s,a['place'])
    else:
        made=language.phone(s)
        if made=='skip':return 'Related wording'
        if made is None:made=_call_direction(s)
        agreement=None if made is None else made==(a['kind']=='Outgoing call')
    if agreement is None:return 'Related wording'
    return 'Possible agreement' if agreement else 'Possible mismatch'

_REASONS={
 'Related wording':'Check the speaker and context before using this record.',
 'Other speaker':'This sender name differs from the subject. Check authorship before attribution.',
 'Intent or question':'Check whether this refers to the time under review.',
 'Check authorship':'Verify the writer and any quoted text before comparing this message.',
 'Possible mismatch':'The wording may contradict the claim. Check the speaker, place and time.',
 'Possible agreement':'The wording may agree with the claim. Verify the source and time.'}

def leads(c):
    results=[]
    texts=[e for e in c['events'] if e['linked'] and not e.get('failed') and e['type'].casefold() in ('message','email','receipt','record')]
    active=[a for a in c['claims'] if not a['archived']]
    subject=c['subject'].strip().casefold()
    matching={subject,subject.partition(' ')[0]}
    limited=len(active)>30
    for a in active[:30]:
        eligible=[e for e in texts if a['start']<=e['stamp']<a['end']]

        location=a['kind']=='At location'
        query='I am at '+a['place'] if location else 'making a phone call or phoning someone'
        bodies=[]
        for e in eligible:
            body=e['detail'].strip()
            prefix,sep,tail=body.partition(': ')
            if sep and prefix.casefold()==text_sender(e):body=tail.strip()
            bodies.append(body[:400])
        candidates=[]
        engine=multi_rank if any(re.search(r'[ऀ-ॿ]|\b(?:abhi|maine|kiya|nhi|gayi|gaya|hu)\b',t,re.I) for t in bodies) else rank
        for score,i in engine(query,bodies):
            e,text=eligible[i],bodies[i]
            if not text:continue
            cue=r'\b(?:at|in|inside|home|arrived|reached|near|nowhere)\b' if location else r'\b(?:call\w*|phone\w*|dial\w*|rang|ring)\b'

            category=_classify(e,text,a,matching)
            if category not in ("Possible mismatch","Possible agreement") and score<.48 and not re.search(cue,text,re.I):continue
            priority={'Possible mismatch':2,'Possible agreement':1}.get(category,0)
            candidates.append((priority,dict(claim=a['id'],event=e['id'],label=category,reason=_REASONS[category])))
        # Stable ordering preserves MiniLM relevance within each group.
        candidates.sort(key=lambda pair:-pair[0])
        results.extend(item for _,item in candidates[:max(3,sum(k==2 for k,_ in candidates))])

    return dict(items=results,limited=limited,revision=c['revision'])
