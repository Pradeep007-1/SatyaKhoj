import unittest,json
from pathlib import Path
from ingest import extract
from records import compare

def records(data):
    return extract("test.json",json.dumps(data).encode(),330)['events']

class HistoryTests(unittest.TestCase):
    def test_google_ist(self):
        rows=extract("history.json",Path("demo/india-history.json").read_bytes(),330)['events']
        self.assertEqual(rows[0]['time'],'2026-12-18T19:00:00')
        self.assertEqual(rows[-1]['time'],'2026-12-19T00:18:00')
        self.assertEqual(rows[-1]['nearby'],'Jaipur')
        self.assertEqual(rows[1]['ref'],'$.locations[1]')
        row=dict(rows[-1],linked=True,stamp=rows[-1]['time'])
        a=dict(id=2,start='2026-12-18',end='2026-12-20',kind='At location',place='Delhi')
        self.assertEqual(compare(a,row),'conflict')
        self.assertEqual(compare(dict(a,place='Jaipur'),row),'context')
        self.assertEqual(compare(a,dict(row,linked=False)),'unlinked')
        self.assertEqual(compare(a,dict(row,accuracy=500000)),'context')

    def test_path(self):
        row=records({'semanticSegments':[{'startTime':'2026-12-18T23:58:00+05:30','timelinePath':[{'point':'28.123°, 77.9°','durationMinutesOffsetFromStartTime':'8'}]}]})[0]
        self.assertEqual(row['time'],'2026-12-19T00:06:00')
        self.assertEqual(row['lat'],28.123)
        self.assertEqual(row['ref'],'$.semanticSegments[0].timelinePath[0]')

    def test_visit(self):
        row=records({'timelineObjects':[{'placeVisit':{'location':{'latitudeE7':285800000,'longitudeE7':773300000,'name':'Noida'},'duration':{'startTimestampMs':'1700000000000'}}}]})[0]
        self.assertEqual(row['location'],'Noida')
        self.assertEqual(row['time'],'2023-11-15T03:43:20')

    def test_ist_explicit(self):
        row=records([dict(timestamp='18/12/2026 20:03 IST',lat=28.58,lng=77.33)])[0]
        self.assertEqual(row['time'],'2026-12-18T20:03:00')
        self.assertEqual(row['nearby'],'Noida')

    def test_message(self):
        row=extract('chat.txt',b'18/12/2026, 8:42 PM - Neel: I am in New Delhi with Rohan.',330)['events'][0]
        self.assertEqual(row['source'],'Neel')
        self.assertTrue(row['mentioned'])
        self.assertIn('New Delhi',row['entities']['place'])
        self.assertIsNone(row['lat'])

    def test_bad_lat(self):
        with self.assertRaises(ValueError):
            records([dict(timestamp='2026-12-18 19:23',lat=93,lon=81)])
