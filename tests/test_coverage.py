import unittest,json
from pathlib import Path
from contextlib import closing
from places import connect,regions,search,annotate
from intelligence import leads,split_claims
from ingest import extract
from records import db
from server import app

class Coverage(unittest.TestCase):
    def test_index(self):
        with closing(connect()) as con:
            self.assertEqual(con.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertEqual(set(regions),{row[0] for row in con.execute('SELECT DISTINCT state FROM places')})
            self.assertEqual(len(regions),36)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM places').fetchone()[0],549026)

    def test_islands_and_borders(self):
        for query,region in [('Kavaratti','14'),('Kibithu','30'),('Port Blair','01'),('Minicoy','14'),('Leh','41'),('Kargil','41'),('Dwarka','09'),('Kanyakumari','25'),('Gangtok','29')]:
            with self.subTest(query=query):
                row=search(query,region)[0]
                annotate([row])
                self.assertEqual(row['localKm'],0)
                self.assertEqual(row['region'],regions[region])

    def test_name_resolution(self):
        self.assertEqual(search('Bangalore')[0]['name'],'Bengaluru')
        self.assertEqual(search('Srinagar','12')[0]['region'],'Jammu and Kashmir')
        self.assertEqual(search('Srinagar','39')[0]['region'],'Uttarakhand')

    def test_bad_location(self):
        for lat,lon in [(0,0),(90.001,10),(-100,75),(28,181)]:
            with self.assertRaises(ValueError):
                extract('a.json',json.dumps([dict(timestamp='2026-12-18 21:00',lat=lat,lon=lon,location='Delhi')]).encode(),330)

    def test_speaker_fields(self):
        c={'claims':[dict(id=1,start='2026-12-18',end='2026-12-19',kind='At location',place='Home',archived=False)],'revision':1,'subject':'Rohan Mehra'}
        for sender,expected in [('Neel','Other speaker'),('','Check authorship')]:
            c['events']=[dict(id=2,detail='I am at the market',type='Message',source=sender,linked=True,stamp='2026-12-18T21:00')]
            self.assertEqual(leads(c)['items'][0]['label'],expected)
            c['events'][0]['failed']=True
            self.assertEqual(leads(c)['items'],[])

    def test_chained_time(self):
        a,b=split_claims('I stayed in Delhi from 8 PM to 10 PM on 18 December 2026. I did not call anyone during that time.', '2026-12-20')
        self.assertEqual(a['start'],b['start'])
        self.assertEqual(a['place'],'Delhi')
        self.assertEqual(b['kind'],'No outgoing calls')
