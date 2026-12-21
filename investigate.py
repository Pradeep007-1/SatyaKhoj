"""Read-only case questions and offline image transcription."""
import io,re,hashlib,threading
from pathlib import Path
from datetime import datetime
from PIL import Image, ImageOps
from dateutil.parser import parse

ocr_lock=threading.Lock()
def scan(data):
    import tesserocr
    try:
        with Image.open(io.BytesIO(data),formats=['PNG','JPEG']) as image:
            w,h=image.size
            if w*h>18000000 or max(w,h)>12000: raise ValueError()
            page=ImageOps.exif_transpose(image).convert('RGBA')
            bg=Image.new('RGB',page.size,'white')
            bg.paste(page,mask=page.getchannel('A'))
            page=ImageOps.autocontrast(bg.convert('L'))
            if w<900 and max(w,h)<1600:page=page.resize((2*page.width,2*page.height))
            if page.resize((1,1)).getpixel((0,0))<100:page=ImageOps.invert(page)
    except Exception as err:
        raise ValueError('Use a readable PNG or JPEG under 18 megapixels.') from err
    with ocr_lock,tesserocr.PyTessBaseAPI(path=str(Path(__file__).parent/'models'),lang='eng+hin',psm=tesserocr.PSM.SINGLE_BLOCK) as engine:
        engine.SetImage(page)
        text=engine.GetUTF8Text().strip()[:4000]
    if not text:raise ValueError('No text found. Try a clearer crop.')
    day=re.search(r'\b(?:\d{4}[-/.]\d\d?[-/.]\d\d?|\d\d?[-/. ](?:\d\d?|[a-z]{3,9})[-/. ]\d{4})\b',text,re.I)
    tm=re.search(r'\b\d{1,2}:\d{2}(?::\d\d)?(?:[ ]?[AP]M)?\b',text,re.I)
    stamp=''
    if day and tm:
        try:stamp=parse(day[0]+' '+tm[0],dayfirst=not day[0][:4].isdigit()).isoformat(timespec='seconds')
        except ValueError:pass
    place=re.search(r'^(?:location|branch|city|address|place)\s*[:\-]\s*(.+)$',text,re.I|re.M)
    amount=re.search(r'(?:grand\s+total|total|amount paid|payable)\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([\d,]+(?:\.\d{1,2})?)',text,re.I)
    return dict(text=text,stamp=stamp,place=place[1].strip() if place else '',amount=amount[1] if amount else '',sha=hashlib.sha256(data).hexdigest())

def image_record(name,data,form):
    if not name.lower().endswith(('.png','.jpg','.jpeg')):raise ValueError('Choose a JPEG or PNG.')
    read=scan(data)
    if form.get('digest')!=read['sha']:raise ValueError('Image changed. Read it again.')
    try:t=datetime.fromisoformat(form['stamp'])
    except (KeyError,ValueError):raise ValueError('Confirm the date and time.')
    if t.tzinfo:raise ValueError('Use the case time zone.')
    kind=form.get('category')
    if kind not in ('Receipt','Record'):raise ValueError('Select an image type.')
    body=form.get('transcript','').strip()
    if not body or len(body)>4000:raise ValueError('Confirm the text (up to 4,000 characters).')
    amount=form.get('amount','').strip()[:40] if kind=='Receipt' else ''
    e=dict(time=t.isoformat(timespec='seconds'),original=read['stamp'] or 'Time supplied by reviewer',
           type=kind,detail=body,location=form.get('place','').strip()[:160],lat=None,lon=None,
           source=name,ref='Image 1 · OCR',raw=read['text'],ocr=True,amount=amount,mentioned=True)
    return dict(sha=read['sha'],events=[e],skip=0,errors=[])

def ask(case,question):
    from intelligence import multi_rank,doc,clock,CLOCK,leads
    q=question.casefold().strip()
    if not 2<=len(q)<=350:raise ValueError('Use 2–350 characters.')
    pool=[e for e in case['events'] if not e.get('failed')]
    dates=re.findall(r'\b(?:\d{4}-\d\d-\d\d|\d\d?/\d\d?/\d{4})\b',q)
    times=re.findall(CLOCK,q,re.I)
    scope=[]
    if len(dates)>1 or len(times)>2:raise ValueError('Ask about one date and one time range.')
    if dates:
        d=parse(dates[0],dayfirst='/' in dates[0]).date().isoformat()
        from datetime import timedelta
        tomorrow=(datetime.fromisoformat(d)+timedelta(days=1)).date().isoformat()
        scope.append(d)
    if times:
        lo,hi=clock(times[0]),clock(times[-1])
        if len(times)==1 and re.search(r'\b(?:between|from)\b',q):raise ValueError('Include AM or PM on both times.')
        overnight=hi<lo
        def inside(e):
            t=e['stamp'][11:16]
            if dates and e['stamp'][:10]!=(tomorrow if overnight and t<hi else d):return False
            return (t>=lo or t<hi) if overnight else lo<=t<hi if lo!=hi else t==lo
        pool=list(filter(inside,pool))
        fmt=lambda t:datetime.strptime(t,'%H:%M').strftime('%I:%M %p').lstrip('0')
        scope.append(fmt(lo)+(' – '+fmt(hi) if hi!=lo else ''))
    elif dates:pool=[e for e in pool if e['stamp'][:10]==d]
    def matches(pattern):return bool(re.search(pattern,q))
    title='Related records'
    evidence={}
    summary=''
    if matches(r'conflict|contradict|mismatch|विरोध|गलत|farak'):
        textids={i['event'] for i in leads(case)['items'] if i['label']=='Possible mismatch'}
        pool=[e for e in pool if 'conflict' in e['results'].values() or e['id'] in textids]
        title='Potential conflicts, including text leads'
        for e in pool:
            evidence[e['id']]='Text lead · check wording' if e['id'] in textids else 'Conflicts with '+', '.join('S-'+str(k).zfill(2) for k,v in e['results'].items() if v=='conflict')
        n=sum(e['id'] in textids for e in pool)
        summary=f'{len(pool)-n} structured records and {n} text leads need review.'
    elif matches(r'\bcalls?\b|phoned|कॉल|फोन'):
        direction='outgoing' if matches(r'outgoing|dialled|made|kiya|किया') else 'incoming' if matches(r'incoming|received|आया') else ''
        pool=[e for e in pool if e['type'].lower() in ('call','outgoing call','incoming call','missed call') and direction in e['type'].lower()]
        title=(direction.title()+' call records').strip().capitalize()
    elif matches(r'receipt|payment|bills?|रसीद|भुगतान'):
        pool=[e for e in pool if e['type'].lower()=='receipt']
        title='Receipts'
    elif matches(r'where|location|gps|कहाँ|कहां|kahan|kaha|wi-?fi'):
        pool=[e for e in pool if e['linked'] and not e.get('inconsistent') and e['type'].lower() in ('location','gps','wifi','wi-fi')]
        if matches('wi-?fi'):pool=[e for e in pool if 'wi' in e['type'].lower()]
        title='Linked device locations'
    else:
        if matches('messages?|whatsapp|मैसेज'):pool=[e for e in pool if e['type'].lower()=='message']
        ranked=multi_rank(q,[doc(e) for e in pool])
        pool=[pool[i] for score,i in ranked if score>=.30][:10]
    before=len(pool)
    if matches(r'\b(first|earliest)\b|पहला'):pool=sorted(pool,key=lambda e:e['stamp'])[:1]
    elif matches(r'\b(last|latest)\b|आखिरी|अंतिम'):pool=sorted(pool,key=lambda e:e['stamp'],reverse=True)[:1]
    if not pool:summary="I couldn't find a matching record in this case."
    elif title=='Linked device locations':
        visits=[]
        for e in pool:
            if not visits or visits[-1]!=e['location']:visits.append(e['location'])
        summary=' → '.join(visits[:8])+(' …' if len(visits)>8 else '')
    elif 'call records' in title.lower():
        summary=' · '.join(f"{kind} ({sum(e['type']==kind for e in pool)})" for kind in sorted({e['type'] for e in pool}))
    elif title=='Related records':
        summary='Closest text matches. Check the sources before drawing a conclusion.'
    return dict(summary=summary if len(pool)==before else ('Check the selected record against the original claim.' if title.startswith('Potential') else summary),evidence=evidence,title=title,scope=' · '.join(scope),ids=[e['id'] for e in pool],revision=case['revision'])
