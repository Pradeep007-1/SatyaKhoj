"""Run from the SatyaKhoj directory with .venv/Scripts/python.exe -m tests.evaluate_satyakhoj.
Only synthetic inputs. Writes results under work/accuracy. No server or case DB needed.
"""
from pathlib import Path
import json, hashlib, os, sys, csv
os.environ['HF_HUB_OFFLINE']='1'
import intelligence as ai
from ingest import recognize
from records import compare
from collections import Counter
D=Path('work/accuracy')
D.mkdir(parents=True,exist_ok=True)
rows=[]
def record(task,item,truth,guess,**more):
    rows.append(dict(task=task,input=item,expected=truth,actual=guess,correct=truth==guess,**more))
date='2026-11-14T'
L,N,Y=ai.TYPES
# Ground truth before inference. A=agreement, C=contradiction, U=neither.
# Different cities are mutually exclusive at a single instant. All messages
# refer to the same current interval unless their wording says otherwise.
groups=[
(L,'Pune',[
'I am in Pune now.|I am at Pune station.|Currently in Pune.|I am inside a cafe in Pune.|Still here in Pune.',
'I am not in Pune.|I am in Jaipur right now.|Currently in Chennai.|I am nowhere near Pune.|I am at the airport in Kolkata.',
'I will be in Pune tomorrow.|Are you in Pune?|I was in Pune last week.|My cousin is in Pune.|I am at a restaurant.']),
(L,'Delhi',[
"I'm in Delhi.|I am at my flat in Delhi.|I am in Delhi for work.|Right now I am inside a hotel in Delhi.|Typing this from Delhi.",
'I am in Mumbai right now.|I am not in Delhi today.|I am currently in Kochi.|I am at my house in Bengaluru.|I am still in Hyderabad.',
'I have a ticket to Delhi.|I might be in Delhi later.|I am going to Delhi next week.|I am at home.|I am in a meeting with the Delhi team.']),
(N,'',[
'I did not place any calls.|I have made zero phone calls.|I called nobody.|I have not phoned anyone.|I never dialled a single number.',
'I called my brother just now.|I made two phone calls.|I phoned the driver.|I just placed a call to reception.|I rang the office a minute ago.',
'I answered a call.|I missed a call from Dad.|I will phone you later.|I am still waiting for a call.|Can you call me?']),
(Y,'',[
'I made a phone call.|I called the doctor.|I just phoned home.|I placed a call to the bank.|I rang my sister.',
'I have not made any calls.|I did not call anybody.|I made zero calls.|I never phoned anyone.|I placed no calls at all.',
'I received a phone call.|I charged my phone.|I am on a call.|I might call the police.|My manager called a taxi.'])]
def claim(k,p):
    return dict(id=1,kind=k,place=p,archived=False,start=date+'19:00',end=date+'20:00')
def msg(i,s,sender='Mira'):
    return dict(id=i,detail=s,source=sender,stamp=date+'19:30:00',linked=True,type='Message',location='')
def run(a,es):
    return {x['event']:{'Possible agreement':'A','Possible mismatch':'C'}.get(x['label'],'U') for x in ai.leads(dict(subject='Mira Sen',claims=[a],events=es,revision=1))['items']}
for k,p,sets in groups:
    hyp='I am at '+p if k==L else 'I did not make a call' if k==N else 'I made a call'
    a=claim(k,p)
    for label,ss in zip('ACU',sets):
        for s in ss.split('|'):
            inp=hyp+' | '+s
            scores=ai.relation(s,hyp)
            record('MobileBERT',inp,label,'AUC'[int(scores.argmax())],probabilities_AUC=[round(float(x),5) for x in scores])
            record('Message leads',inp,label,run(a,[msg(1,s)]).get(1,'U'))
    # Each set of six has one mismatch, one agreement, two other speakers,
    # one neutral message and one quote. Unreturned entries count as U.
    agree,conf,neutral=[s.split('|') for s in sets]
    for i in range(5):
        batch=[msg(1,neutral[i]),msg(2,conf[(i+1)%5],'Dev'),msg(3,'He said "'+conf[i]+'"'),msg(4,agree[i]),msg(5,agree[(i+1)%5],'Tara'),msg(6,conf[i])]
        batch=batch[i:]+batch[:i]
        pred=run(a,batch)
        for e in batch:
            record('Mixed inbox',hyp+' | '+e['source']+' | '+e['detail'],{4:'A',6:'C'}.get(e['id'],'U'),pred.get(e['id'],'U'),batch=i+1)
# Each query has one designated relevant document. All 24 compete.
pairs=[x.split('|') for x in """rail journey|My train leaves from platform six at dawn.
taking a flight|Boarding the aircraft at gate four.
late night food|We ordered biryani after midnight.
medical consultation|The doctor examined my sore throat.
cash withdrawal|Got rupees from the ATM outside.
buying fuel|Filled the petrol tank at the pump.
where the vehicle was parked|Left my car in basement slot B9.
mobile ran out of power|My phone battery died.
booking accommodation|Reserved a hotel room for tonight.
paying for a cab|Sent the taxi fare by UPI.
classroom attendance|Our teacher marked me present at school.
gym workout|Finished lifting weights at the fitness centre.
lost identification|I cannot find my passport anywhere.
motor accident|Two cars collided near the bridge.
theft of jewellery|Someone stole my gold necklace.
delayed by congestion|Stuck in bumper to bumper traffic.
bad weather|Heavy rain and thunderstorms all afternoon.
making an outgoing call|I phoned the client a minute ago.
incoming call|The client rang me twice.
missed call|I could not pick up when the client rang.
office arrival|Just reached my workplace.
leaving office|I walked out of work just now.
returning home|On my way back to my apartment.
arrived at home|I am already inside my apartment.""".splitlines()]
es=[msg(i,s) for i,(q,s) in enumerate(pairs)]
for i,(q,s) in enumerate(pairs):
    ids=ai.search_case(dict(events=es),q)
    record('Search top 1',q,s,es[ids[0]]['detail'] if ids else '',top3=i in ids[:3],ranked=ids)
# NER: exact text + category, unique within record, no partial credit.
ner="""Anika Rao met Kabir Shah in Lucknow.|Anika Rao;Kabir Shah|Lucknow|
Ravi Kumar works for Infosys in Bengaluru.|Ravi Kumar|Bengaluru|Infosys
Neha left Jaipur for Mumbai.|Neha|Jaipur;Mumbai|
I visited the HDFC Bank branch in Surat.||Surat|HDFC Bank
Mira Sen spoke with Amazon in Delhi.|Mira Sen|Delhi|Amazon
Arjun joined Tata Motors last May.|Arjun||Tata Motors
Farah Khan flew from Goa to Hyderabad.|Farah Khan|Goa;Hyderabad|
The train to New Delhi was late.||New Delhi|
Meera and Raj are in Ahmedabad.|Meera;Raj|Ahmedabad|
We stopped near Connaught Place.||Connaught Place|
Microsoft opened an office in Pune.||Pune|Microsoft
I emailed the State Bank of India.|||State Bank of India
Priya Nair is at Kochi airport.|Priya Nair|Kochi|
Vijay called from Chennai.|Vijay|Chennai|
Zoya visited Google in London.|Zoya|London|Google
The taxi was late.|||
I received three calls yesterday.|||
mohan is in patna.|mohan|patna|
sara works for ibm.|sara||ibm
Meet Dev at Sector 18 in Noida.|Dev|Sector 18;Noida|""".splitlines()
items=[(dict(location=''),s.split('|')[0]) for s in ner]
recognize(items)
for line,(e,s) in zip(ner,items):
    gold=sorted(k+':'+x for k,v in zip(['person','place','organization'],line.split('|')[1:]) for x in v.split(';') if x)
    got=sorted(k+':'+x for k,v in e['entities'].items() for x in v)
    record('BERT entities',s,gold,got)
# Exact claim type, place and minute endpoints. No type for out-of-scope clauses.
examples=[
('I stayed in Bhopal from 7 PM to 9 PM.',L,'Bhopal','19:00','21:00'),
('I was at City Mall between 3 and 5 PM.',L,'City Mall','15:00','17:00'),
('I remained inside Gate 3 from 23:15 to 00:30.',L,'Gate 3','23:15','00:30'),
('I was home from noon to 1 PM.',L,'Home','12:00','13:00'),
('I was at Central Park from 10 pm until midnight.',L,'Central Park','22:00','00:00'),
('I stayed at Red Fort from 8:15 am to 9:45 am on 14/11/2026.',L,'Red Fort','08:15','09:45'),
('From 4 pm to 6 pm I was in Agra.',L,'Agra','16:00','18:00'),
('I stayed at 12 Main Road between 1 pm and 3 pm.',L,'12 Main Road','13:00','15:00'),
('I was at the library.',L,'the library','',''),
('I was in Jaipur from 8 PM.',L,'Jaipur','',''),
('I made calls from 7 PM to 8 PM.',Y,'','19:00','20:00'),
('I dialled the office from 10:30 to 10:45.',Y,'','10:30','10:45'),
('I phoned a friend between 6 and 7 am.',Y,'','06:00','07:00'),
('I rang my father between noon and 2 PM.',Y,'','12:00','14:00'),
('I called the hospital.',Y,'','',''),
('I made no calls from 4 pm to 9 pm.',N,'','16:00','21:00'),
('I did not phone anyone between 21:00 and 23:00.',N,'','21:00','23:00'),
('I never called anyone.',N,'','',''),
('I called nobody from 10 AM to noon.',N,'','10:00','12:00'),
("I didn't make a call from 11 PM to 1 AM.",N,'','23:00','01:00')]
for s in ['I answered a call.','I was not in Delhi.','I will be in Mumbai tomorrow.','I received a phone call.','My brother was at the office.','I sent a message.','I charged my phone.','I might call the doctor.','I was going home.','I paid for dinner.']:
    examples.append((s,'','','',''))
for s,k,p,x,y in examples:
    d=ai.split_claims(s,date[:10])
    gold=[k,p,date+x if x else '',('2026-11-15T' if y<x else date)+y if y else '']
    actual=[d[0][key] for key in ('kind','place','start','end')] if len(d)==1 else []
    record('Claim extraction',s,gold,actual)
# Deterministic comparisons, independent of neural classification.
for kind,typ,place,target in [(L,'GPS','Delhi','support'),(L,'Wi-Fi','Kolkata','conflict'),(L,'Message','Kolkata','context'),(Y,'Outgoing call','','support'),(N,'Outgoing call','','conflict'),(N,'Incoming call','','context')]:
    for tm,link,fail,want in [('19:00:00',True,False,target),('19:59:59',True,False,target),('20:00:00',True,False,'outside'),('18:59:59',True,False,'outside'),('19:30:00',False,False,'unlinked'),('19:30:00',True,True,'context')]:
        e=dict(type=typ,location=place,stamp=date+tm,linked=link,failed=fail)
        record('Rule checks',kind+' | '+str(e),want,compare(claim(kind,'Delhi'),e))
# Follow-up stress test on separate chat files. Positive: line 3 only.
from flask import Flask
from records import db,SCHEMA,save_file,dossier
from ingest import extract
from tempfile import TemporaryDirectory

test_app=Flask('evaluation')
chats=[
(L,'Indore',1,'I am in Bhopal now.','Are you still in Indore?'),
(L,'Agra',1,'I am inside the railway station in Surat.','I will return to Agra next week.'),
(L,'Kochi',1,'Just checked into my room in Mysuru.','Kochi tickets booked for tomorrow.'),
(L,'Lucknow',1,'I am not in Lucknow right now.','Is it raining in Lucknow?'),
(N,'',1,'I just called our accountant.','Your phone was busy.'),
(N,'',1,'I dialled the helpline myself.','Please send the phone number.'),
(Y,'',1,'I have not called anyone at all.','We can talk later.'),
(Y,'',1,'I made no outgoing calls this hour.','The phone is working.'),
(N,'',0,'I picked up an incoming call.','I might call after dinner.'),
(Y,'',0,'I borrowed a phone charger.','I am waiting for the phone to ring.'),
(L,'Surat',0,'I am in Surat at my flat.','Did you reach Ahmedabad?'),
(L,'Patna',0,'I am in a taxi.','Let us visit Patna tomorrow.')]
with TemporaryDirectory() as tmp, test_app.app_context():
    test_app.config['DATABASE']=str(Path(tmp)/'temp.db')
    db().executescript(SCHEMA)
    for i,(k,p,pos,statement,extra) in enumerate(chats,1):
        other='I am in Shimla.' if k==L else 'I called two friends.' if k==N else 'I did not make any calls.'
        lines=[f'14/11/2026, 18:58 - Mira: {other}',f'14/11/2026, 19:02 - Sam: {other}',f'14/11/2026, 19:12 - Mira: {statement}',f'14/11/2026, 19:16 - Mira: {extra}','missing timestamp',f'14/11/2026, 20:00 - Mira: {other}']
        file='chat%02d.txt'%i
        (D/file).write_text('\n'.join(lines),encoding='utf8')
        with db():
            db().execute("INSERT INTO cases(id,title,subject,incident,zone) VALUES(?,?,'Mira Sen','2026-11-14',330)",(i,file))
            db().execute("INSERT INTO claims(cid,body,kind,place,start,end) VALUES(?,?,?,?,?,?)",(i,k+' '+p,k,p,date+'19:00',date+'20:00'))
            save_file(extract,dict(id=i,zone=330),file,(D/file).read_bytes(),'Handset',True)
        case=dossier(i)
        assert len(case['events'])==5 and all(e['ref']!='Line 5' for e in case['events'])
        hits=[x['event'] for x in ai.leads(case)['items'] if x['label']=='Possible mismatch']
        for e in case['events']:
            record('Chat upload',file+' | '+k+' '+p+' | '+e['ref']+' | '+e['detail'],'C' if pos and e['ref']=='Line 3' else 'U','C' if e['id'] in hits else 'U')
    db().close()

def counts(tp,fp,fn):
    return dict(tp=tp,fp=fp,fn=fn,precision=tp/max(1,tp+fp),recall=tp/max(1,tp+fn),f1=2*tp/max(1,2*tp+fp+fn))
summary={}
for task in dict.fromkeys(r['task'] for r in rows):
    rr=[r for r in rows if r['task']==task]
    a=summary[task]=dict(total=len(rr),correct=sum(r['correct'] for r in rr))
    if task in ['MobileBERT','Message leads','Mixed inbox','Chat upload']:
        cm=Counter(r['expected']+r['actual'] for r in rr)
        a['confusion']=dict(cm)
        a.update(counts(cm['CC'],cm['AC']+cm['UC'],cm['CA']+cm['CU']))
    if task=='Search top 1':a['top3']=sum(r['top3'] for r in rr)
    if task=='BERT entities':
        g,p=[{(i,x) for i,r in enumerate(rr) for x in r[k]} for k in ['expected','actual']]
        a.update(counts(len(g&p),len(p-g),len(g-p)))
    if task=='Claim extraction':a['type']=sum(r['expected'][0]==r['actual'][0] for r in rr)
print(json.dumps(summary,indent=1))
meta={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in [Path(__file__),Path('intelligence.py'),Path('ingest.py'),Path('records.py'),*Path('models').glob('*.onnx')]}
for name,data in [('results',rows),('summary',summary),('versions',meta)]:
    (D/(name+'.json')).write_text(json.dumps(data,indent=2),encoding='utf8')
with (D/'predictions.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['task','input','expected','actual','correct','batch','top3','ranked','probabilities_AUC'])
    w.writeheader()
    w.writerows(rows)
