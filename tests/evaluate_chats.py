"""Synthetic WhatsApp scenarios with fresh wording. Run with python -m tests.evaluate_chats."""
from intelligence import leads
from ingest import extract
from random import Random

SCENARIOS = [
    ('At location','Kolkata',
     ['I am at the airport in Ranchi now', 'पटना में हूँ अभी, चाय पी रहा हूँ', 'abhi Delhi mein hu bhai', 'Just checked in at the hotel in Bengaluru', 'I reached Nagpur at noon and I am still here'],
     ['I am in Kolkata near the gate','Are you in Lucknow?', 'Mera bhai Delhi mein hai', 'I was in Pune last year', 'I will reach Delhi tonight']),
    ('At location','Hyderabad',
     ['Currently in Kochi with the team', 'जयपुर में हूं अभी', 'main pune me hu yaar', 'Just landed in Mumbai, bag is missing', 'I am in Surat near the mall'],
     ['Hyderabad mein hu','I booked tickets to Mumbai','I fly to Delhi tomorrow','She is in Kolkata','I am looking for a hotel in Chennai']),
    ('No outgoing calls','',
     ['I rang the mechanic twice', 'अभी मैंने मम्मी को फोन किया', 'mene papa ko call kiya', 'I placed a voice call to reception', 'Phoned the driver five minutes ago'],
     ['My brother rang me twice','No outgoing calls from me', 'Call me when you arrive','Picked up a call from my boss','मैंने किसी को फोन नहीं किया']),
    ('Outgoing call','',
     ['I have not dialled anyone', 'I placed no outgoing calls', 'मैंने कोई कॉल नहीं की', 'maine kisi ko phone nahi kiya', 'I called no one'],
     ['I phoned the hostel', 'My phone has no charge','I did not call Priya, I called Asha', 'Dad never called me', 'I answered the landline'])
]
def run():
    rng=Random(929)
    caught=missed=wrong=total=0
    for i,(kind,place,positives,controls) in enumerate(SCENARIOS):
        rows=[('Nisha',text,True) for text in positives]+[('Nisha',text,False) for text in controls]
        rows += [('Dev',text,False) for text in positives]
        rows += [('Nisha','Forwarded: '+text,False) for text in positives]
        filler=['ok','2 mins','Where are the keys?','I am trying','<Media omitted>','thanks','नेट नहीं है','What time?','yes','pick up milk','haan','Voice message omitted','kal milte hain','send photo','Chalo','No reply','lunch break','😀','see you','too much traffic']
        rows += [(rng.choice(['Dev','Nisha','Om']),rng.choice(filler),False) for _ in range(55)]
        rng.shuffle(rows)
        chat='\n'.join(f'14/03/2026, 19:{j*60//75:02d} - {sender}: {text}' for j,(sender,text,_) in enumerate(rows))
        events=extract('chat.txt',chat.encode(),330)['events']
        assert len(events)==len(rows)
        for j,event in enumerate(events):
            event.update(id=j,stamp=event['time'],linked=True)
        claim=dict(id=i+1,archived=False,kind=kind,place=place,start='2026-03-14T19:00',end='2026-03-14T20:00')
        result=leads(dict(subject='Nisha Rao',claims=[claim],revision=1,events=events))
        hits={item['event'] for item in result['items'] if item['label']=='Possible mismatch'}
        for j,(_,text,target) in enumerate(rows):
            total+=1
            if target and j in hits:caught+=1
            if target and j not in hits:
                missed+=1
                print('Missed',text)
            if not target and j in hits:
                wrong+=1
                print('False flag',text)
    print(total,'messages',caught,'caught',missed,'missed',wrong,'false flags')

if __name__=='__main__':run()
