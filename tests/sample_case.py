"""Fictional data for disposable test databases only."""
from records import db, get, insert_id, log, save_file


def seed(extract):
    cid=insert_id("""INSERT INTO cases(title,subject,incident,zone,officer,reference,sample)
    VALUES('Harbour Road warehouse theft','Rohan Mehra','2026-12-18',330,'Ananya Rao','FIR 248/2026',1)""")
    c=get('cases',cid)
    log(cid,c['officer'],'Sample case registered',c['title'])
    for n,(body,kind,place,start,end) in enumerate([
        ('I was at Lakeview Apartments from 8 pm until 10 pm.','At location','Lakeview Apartments','20:00','22:00'),
        ('I did not make any calls between 9 pm and 10 pm.','No outgoing calls','','21:00','22:00'),
        ('I was at Lakeview Apartments from 7 pm to 8 pm.','At location','Lakeview Apartments','19:00','20:00'),
        ('I stayed at home from 11 pm to midnight.','At location','Lakeview Apartments','23:00','00:00')]):
        db().execute("INSERT INTO claims(cid,body,kind,place,start,\"end\",ref) VALUES(?,?,?,?,?,?,?)",
          (cid,body,kind,place,'2026-12-18T'+start+':00',('2026-12-18T' if n<3 else '2026-12-19T')+end+':00',f'Interview A · p. {n+1}'))
    log(cid,c['officer'],'Statements recorded','4 claims from Interview A')
    data={
     'location_history.csv':[
     '19:34:00,GPS,Lakeview Apartments,Device position',
     '20:05:00,GPS,Lakeview Apartments,Device position',
     '20:23:18,GPS,Civic Square,Device position',
     '20:42:16,GPS,Harbour Road,Device position',
     '21:08:41,GPS,East Wharf,Device position',
     '21:37:05,GPS,Central Market,Device position',
     '21:54:00,GPS,Lakeview Apartments,Device position'],
     'network_log.csv':['19:05:03,Wi-Fi,Lakeview Apartments,Connected to LV-4B','19:55:00,Wi-Fi,Lakeview Apartments,Session active','21:56:18,Wi-Fi,Lakeview Apartments,Reconnected to LV-4B'],
     'call_detail.csv':['20:12:04,Incoming call,,Received · 3 min 11 s','21:14:07,Outgoing call,,Dialled · 2 min 34 s','21:32:11,Incoming call,,Missed call'],
     'messages.txt':['18/12/2026, 19:31 - Rohan: Just got home','18/12/2026, 20:31 - Neel: Are you coming?','18/12/2026, 21:02 - Rohan: Will call you','18/12/2026, 21:55 - Neel: Okay'],
     'card_payments.csv':['20:40:00,Receipt,Harbour Road,Parking fee · INR 60','21:34:00,Receipt,Central Market,Card payment · INR 340']}
    for name,lines in data.items():
        text='\n'.join(lines) if name.endswith('txt') else 'timestamp,type,location,detail\n'+'\n'.join('2026-12-18 '+v for v in lines)
        card=name.startswith('card')
        save_file(extract,c,name,text.encode(),'Card •• 4082' if card else 'Handset 01',int(not card))
        log(cid,c['officer'],'Evidence registered',name)
