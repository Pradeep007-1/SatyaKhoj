import io
import unittest
from datetime import date, time
from openpyxl import Workbook
from ingest import extract
from records import compare
from messages import EvidenceError
from cdr import resolve_sites


def parse(text):
    return extract('cdr.csv',text.encode(),330)['events']


def workbook(rows):
    book=Workbook()
    for row in rows:
        book.active.append(row)
    buf=io.BytesIO()
    book.save(buf)
    return extract('calls.xlsx',buf.getvalue(),330)['events']


class CDR(unittest.TestCase):
    def test_formats(self):
        for sep in ',;\t|':
            for label,expected in [('MOC','Outgoing call'),('OUT','Outgoing call'),('MTC','Incoming call'),
                                   ('IN','Incoming call'),('Missed','Missed call'),('SMS-MO','SMS record'),
                                   ('unknown','CDR review')]:
                text='Call Date,Call Time,Call Type,Calling Number,Called Number,Duration (sec),First Cell ID\n18/12/2026,20:17:12,{},001,002,00:02:14,ABC'.format(label)
                e=parse(text.replace(',',sep))[0]
                self.assertEqual((e['type'],e['cdr']['seconds'],e['cdr']['a']),(expected,134,'001'))
                e.update(linked=True,stamp=e['time'])
                claim=dict(start='2026-12-18T20',end='2026-12-18T21',kind='No outgoing calls')
                self.assertEqual(compare(claim,e),'conflict' if expected=='Outgoing call' else 'context')
                e['linked']=False
                self.assertEqual(compare(claim,e),'unlinked')

    def test_conflicting_direction(self):
        self.assertEqual(parse('timestamp,calltype,direction,caller\n2026-12-18 20:00,MOC,in,001')[0]['type'],'CDR review')

    def test_excel_time(self):
        rows=workbook([['Summary'],['Date','Time','Call Type','A Party','B Party'],
                       [date(2026,12,18),time(20,17),'Outgoing','001','002']])
        self.assertEqual(rows[0]['time'],'2026-12-18T20:17:00')
        self.assertEqual(rows[0]['ref'],'Sheet · Row 3')

    def test_unsafe_or_invalid(self):
        with self.assertRaises(EvidenceError):
            workbook([['timestamp','calltype'],['2026-12-18 20:00','=1+1']])
        for name in ('fake.xls','fake.xlsx'):
            with self.assertRaises(EvidenceError):
                extract(name,b'not a workbook',330)
        for text in ('date,time,calltype,call type\n18/12/2026,14:00,OUT,MTC',
                     'timestamp,calltype\nbad,OUT','Cell ID,lat,lon\n1,300,90'):
            with self.assertRaises(EvidenceError):
                parse(text)

    def test_reference(self):
        sites=parse('Cell ID,LAC,lat,lon\n1,2,26,77\n1,3,26,78')
        for i,s in enumerate(sites):s['id']=i+1
        events=parse('timestamp,Call Type,Cell ID,LAC\n2026-12-18T14:31:00Z,MOC,1,2\n2026-12-18T14:45:00Z,IN,1,')
        resolve_sites(events,sites)
        self.assertEqual(events[0]['time'],'2026-12-18T20:01:00')
        self.assertEqual(events[0]['cdr']['coords'],[26,77])
        self.assertIsNone(events[0]['lat'])
        self.assertEqual(events[1]['cdr']['basis'],'Ambiguous site')
        self.assertIsNone(events[1]['cdr']['coords'])

    def test_basic_call(self):
        e=parse('timestamp,direction,phone,durationseconds\n2026-12-18 20:17:12,outgoing,222,134')[0]
        self.assertEqual(e['type'],'Outgoing call')
        self.assertEqual(e['cdr']['peer'],'222')


    def test_city_screening(self):
        row=parse('timestamp,calltype,cellid,latitude,longitude\n2026-12-18 20:00,OUT,J01,26.912,75.818')[0]
        row.update(stamp=row['time'],linked=True)
        a=dict(id=1,kind='At location',start='2026-12-18T20:00:00',end='2026-12-18T21:00:00',place='Delhi')
        self.assertEqual(compare(a,row),'conflict')
        self.assertEqual(row['cdr']['near'],'Jaipur')
        self.assertIsNone(row['lat'])
        for place in ['Jaipur','Home','Unknown']:
            self.assertEqual(compare(dict(a,place=place),row),'context')
        for changes,label in [({'linked':False},'unlinked'),({'failed':True},'context'),
                              ({'stamp':a['end']},'outside'),({'type':'CDR review'},'context'),
                              ({'type':'Missed call'},'context')]:
            self.assertEqual(compare(a,dict(row,**changes)),label)
        self.assertEqual(compare(dict(a,kind='No outgoing calls'),row),'conflict')

    def test_mixed_lines(self):
        events=parse('timestamp,calltype,msisdn,latitude,longitude\n2026-12-18 20:00,OUT,001,26.91,75.82\n2026-12-18 20:01,IN,002,26.91,75.82')
        resolve_sites(events,[])
        self.assertTrue(all(e['cdr'].get('issue') for e in events))

    def test_reference_only_case(self):
        from tests.test_formats import Integration
        api=Integration()
        api.setUp()
        self.addCleanup(api.doCleanups)
        api.post('/claim',kind='At location',place='Delhi',body='I was in Delhi.',
                 start='2026-12-18T20:00',end='2026-12-18T21:00')
        def upload(name,text):
            return api.post('/import',linked='1',files=(io.BytesIO(text.encode()),name))
        c=upload('calls.csv','Date,Time,Call Type,Cell ID\n18/12/2026,20:17,MOC,102')
        self.assertEqual(c['claims'][0]['status'],'unknown')
        c=upload('tower.csv','Cell ID,Latitude,Longitude\n102,26.912,75.818')
        self.assertEqual(c['claims'][0]['status'],'conflict')
        self.assertEqual(c['events'][0]['cdr']['reference'],c['undated'][0]['id'])
        c=upload('other.csv','Cell ID,Latitude,Longitude\n102,28.65,77.23')
        self.assertEqual(c['claims'][0]['status'],'unknown')

    def test_operator_aliases_and_durations(self):
        preamble='\n'.join(f'Report note {i}' for i in range(1,21))+'\n'
        text=(preamble+
              'Call Date,Call Time,Type of Call,Calling Party,Called Party,Billed Dur,First CGI,Service Provider,Site Lat,Site Lon\n'
              '18/12/2026,20:17:00,MOC,9800000001,9800000002,02:14,404-45-1234-56789,TestTel,26.912,75.818\n'
              '18/12/2026,20:25:00,MTC,9800000002,9800000001,45 sec,404-45-1234-56789,TestTel,26.912,75.818\n'
              '18/12/2026,20:30:00,OUT,9800000001,9800000003,120.0,404-45-1234-56789,TestTel,26.912,75.818')
        rows=parse(text)
        self.assertEqual(len(rows),3)
        self.assertEqual([r['cdr']['seconds'] for r in rows],[134,45,120])
        self.assertEqual(rows[0]['cdr']['cell'],'404-45-1234-56789')
        self.assertEqual(rows[0]['cdr']['network'],'TestTel')
        self.assertEqual(rows[0]['cdr']['coords'],[26.912,75.818])
