"""New synthetic follow-up. Six mixed-language chats, 20 messages each."""
import random,sys
sys.stdout.reconfigure(encoding='utf-8')
from intelligence import leads
from ingest import extract
sets=[
('Nagpur', ['नाशिक में हूँ अभी','मैं दिल्ली में हूँ, अभी खाना खा रही हूँ','Just pulled into the station in Amritsar','bhai lucknow mein hu abhi'],['अभी नागपुर में हूँ','I am in the Nagpur office','मेरी माँ दिल्ली में हैं','Can we go to Goa?']),
('Mumbai',['अभी पुणे में हूं','Patna pahunch gaya boss','I am inside a bakery in Nashik','Train just got to Surat, getting off here'],['He reached Kolkata','क्या तुम पुणे में हो?','I am in Bombay today','My friend is in Delhi']),
('Bhopal',['Reached Indore with the kids','I am in Kolkata buying tickets','main Jaipur mein hoon abhi','अभी मुंबई में हूँ'],['Going to Pune next month','Would love to be in Patna','कल दिल्ली में था','I was in Surat last night']),
('-', ['मैंने अभी डॉक्टर को फोन किया','I rang the mechanic a moment ago','mene driver ko call kia abhi','Just got off the line after dialling mom'],['I received a call','मुझे फोन आया','Maya ne call kiya','I called off practice']),
('-', ['मैंने दीदी को कॉल की','abhi plumber ko phone lagaya','I just dialed the front desk','gave the coach a ring just now'],['My handset is charging','I am on a conference call','Call me after work','उसने कॉल किया']),
('+', ['मैंने किसी को फोन नहीं किया','I made no calls this evening','maine kisi ko call nhi kiya','Nobody got a call from me today'],['I lost my network','The line is busy','I phoned my aunt','I have an incoming call'])]
tp=fp=0
for i,(place,positive,negative) in enumerate(sets):
    kind={'-':'No outgoing calls','+':'Outgoing call'}.get(place,'At location')
    rows=[('Diya',s,True) for s in positive]+[('Diya',s,False) for s in negative]+[('Manu',s,False) for s in positive]+[('Diya','Forwarded: '+s,False) for s in positive]+[('Diya',s,False) for s in ['ok','thx!','<Media omitted>','what?']]
    random.Random(7781+i).shuffle(rows)
    raw='\n'.join('22/09/2026, 17:%02d - %s: %s'%(j,a,b) for j,(a,b,_) in enumerate(rows))
    es=extract('chat.txt',raw.encode(),330)['events']
    assert len(es)==20
    for j,e in enumerate(es):e.update(id=j,linked=True,stamp=e['time'])
    a=dict(id=1,kind=kind,place=place,archived=False,start='2026-09-22T17:00',end='2026-09-22T18:00')
    got=leads(dict(subject='Diya Kapur',revision=1,claims=[a],events=es))
    hits={v['event'] for v in got['items'] if v['label']=='Possible mismatch'}
    for j,(sender,s,y) in enumerate(rows):
        if j in hits:
            if y:tp+=1
            else:fp+=1
        if y!=(j in hits):print('miss' if y else 'false',s)
print('Fresh 120 messages, caught',tp,'of 24, false flags',fp)
