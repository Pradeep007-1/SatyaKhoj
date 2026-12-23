"""Audio derivatives stay attached to undated evidence events, never clock-time observations."""
import hashlib
import json
import re
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from messages import EvidenceError

MIME = {'wav':'audio/wav','mp3':'audio/mpeg','m4a':'audio/mp4'}
LOCK = threading.Lock()
ROOT = Path(__file__).resolve().parent


def clock(seconds):
    return f'{int(seconds)//60:02d}:{int(seconds)%60:02d}'


def audio_extract(name, data, ext, language=''):
    if language not in ('','hi','en'):
        raise EvidenceError('Select English, Hindi or automatic language detection.')
    if not (ROOT/'models/whisper-small/model.bin').is_file():
        raise EvidenceError('Offline speech model unavailable. Install the local audio package.')
    if not LOCK.acquire(blocking=False):
        raise EvidenceError('Another recording is processing. Try again when it finishes.')
    try:
        proc=subprocess.run([sys.executable,'-B',str(ROOT/'audio_worker.py'),ext,language],
            input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=300,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode:
            raise EvidenceError('Audio worker failed. Check the local model installation and recording.')
        result=json.loads(proc.stdout)
    except subprocess.TimeoutExpired as exc:
        raise EvidenceError('Audio processing timed out. Use a shorter clip.') from exc
    finally:
        LOCK.release()
    if 'error' in result:
        raise EvidenceError(result['error'])
    segments=result['segments']
    events=[]
    for row in segments or [dict(start=0,end=result['duration'],text='')]:
        start,end=row['start'],row['end']
        voice=row.get('speaker')
        meta={'Method':'Whisper small · local','Language':result['language'],
              'Recording seconds':result['duration'],'Offset seconds':start,'End seconds':end}
        if result.get('speakerError'):
            meta['Speaker analysis']='Unavailable'
        if result.get('claimError'):
            meta['Claim model']='Unavailable'
        audio=dict(start=start,end=end,speaker=voice,bookmark=False,note='')
        if row.get('draft'):
            audio['draft']=row['draft']
        events.append(dict(type='Audio',time=None,original='',lat=None,lon=None,location='',
            ref=clock(start)+' – '+clock(end),source=name,metadata=meta,audio=audio,
            detail=row['text'] or 'No speech recognized',raw=row['text']))
    return dict(name=name,sha=hashlib.sha256(data).hexdigest(),events=events,skip=0,errors=[],offset=0)


def prepare_drafts(parsed, incident):
    """A draft must agree with the transcript parser before it is compared."""
    from intelligence import split_claims
    for e in parsed['events']:
        audio=e['audio']
        d=audio.pop('draft',None)
        if not d:
            continue
        text=re.sub(r'\b([ap])\.\s*m\.?',r'\1m',e['raw'],flags=re.I)
        text=re.sub(r'\b([A-Za-z]+) (\d{1,2}), (\d{4})\b',r'\2 \1 \3',text)
        try:
            claims=split_claims(text,incident)
        except ValueError:
            continue
        if len(claims)!=1:
            continue
        a=claims[0]
        if not a['kind'] or a['kind']!=d.get('kind') or not a['start'] or not a['end']:
            continue
        if a['kind']=='At location' and a['place'].casefold()!=str(d.get('place')).casefold():
            continue
        if not all(a[k][-5:]==d.get(k) for k in ('start','end')):
            continue
        a['body']=e['raw']
        audio['claim']=a


def preview_audio(events,undated,compare):
    """Recompute after a new import, link change, clock correction or integrity check."""
    for segment in undated:
        draft=segment.get('audio',{}).get('claim')
        if not draft or segment.get('failed') or not segment['linked']:
            continue
        # compare() annotates distance fields. Keep provisional checks out of saved assessments.
        claim=dict(draft,id=-1)
        for key in ('start','end'):
            claim[key]=datetime.fromisoformat(claim[key]).isoformat()
        ids=[]
        for e in events:
            if not (e.get('cdr') or e['type'].lower() in ('gps','location','outgoing call')):
                continue
            test={k:v for k,v in e.items() if k!='distances'}
            if 'cdr' in e:
                test['cdr']={k:v for k,v in e['cdr'].items() if k!='distanceKm'}
            if compare(claim,test)=='conflict':
                ids.append(e['id'])
        draft.update(conflicts=ids[:20],count=len(ids))
