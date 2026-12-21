"""Additional synthetic stress cases. Each target competes with nine other messages."""
from intelligence import leads,TYPES
import random,json
from pathlib import Path
# 0 location, 1 no outgoing calls, 2 outgoing call. 1 = conflict, 0 = don't flag.
cases=[
(0,'Nagpur','Just arrived in Mumbai by train.',1),
(0,'Patna','Currently at the airport in Chennai.',1),
(0,'Lucknow',"I'm staying in Jaipur tonight.",1),
(0,'Bengaluru','I am at my desk in Bangalore.',0),
(0,'Surat','I was in Hyderabad yesterday evening.',0),
(0,'Delhi','I am in a cab heading to Jaipur.',0),
(0,'Mumbai','I booked a room in Indore for Saturday.',0),
(0,'Kolkata','I am nowhere close to Kolkata.',1),
(0,'Agra','I reached the hotel in Bhopal just now.',1),
(0,'Indore','My sister is in Ahmedabad.',0),
(1,'','I just rang my aunt.',1),
(1,'','I have called the courier twice.',1),
(1,'','I returned his call a minute ago.',1),
(1,'','I got an incoming call from work.',0),
(1,'','I did not pick up his call.',0),
(1,'','I am expecting a phone call.',0),
(1,'','I called off our meeting.',0),
(2,'','I have made no calls whatsoever.',1),
(2,'','I never rang anybody.',1),
(2,'','I am waiting for you to phone me.',0)]
def evaluate():
    rows=[]
    for i,(k,p,text,truth) in enumerate(cases):
        distract='I am in Goa' if not k else ('I phoned Dad' if k==1 else 'I made no calls')
        entries=[('Asha',text),('Vikram',distract),('Asha','He said "'+distract+'"'),('Asha','Are you in Pune?'),('Asha','Please call me tomorrow'),('Asha','I am waiting for a taxi'),('Dev',distract),('Asha','I charged my phone'),('Asha','Any news?'),('Asha','I will be in Chennai tomorrow')]
        ev=[dict(id=j,linked=True,source=s,type='Message',detail=t) for j,(s,t) in enumerate(entries)]
        random.Random(123+i).shuffle(ev)
        for j,e in enumerate(ev):e['stamp']='2026-11-20T20:%02d'%j
        a=dict(id=1,kind=TYPES[k],place=p,start='2026-11-20T20:00',end='2026-11-20T21:00',archived=False)
        out=leads(dict(subject='Asha Patel',claims=[a],events=ev,revision=1))
        hits=[x['event'] for x in out['items'] if x['label']=='Possible mismatch']
        rows.append(dict(text=text,truth=truth,hits=hits))
    print('caught',sum(r['truth'] and 0 in r['hits'] for r in rows),'of',sum(r['truth'] for r in rows),'false flags',sum(len(r['hits'])-int(r['truth'] and 0 in r['hits']) for r in rows))
    Path('work').mkdir(exist_ok=True)
    Path('work/inbox.json').write_text(json.dumps(rows,indent=2))
if __name__=='__main__':evaluate()
