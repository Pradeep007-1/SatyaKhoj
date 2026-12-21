import unittest
from pin_lookup import resolve,add_references
from ingest import extract
from records import compare

class PinTests(unittest.TestCase):
    def annotate(self,name,raw):
        e=extract(name,raw.encode(),330)['events'][0]
        e.update(stamp=e['time'],linked=True)
        a=dict(id=4,kind='At location',place='Mumbai',archived=False,start='2026-12-21T20:00',end='2026-12-21T21:00')
        before=compare(a,e)
        add_references([a],[e])
        self.assertEqual(before,compare(a,e))
        return e
    def test_names(self):
        for name in ['Delhi','दिल्ली','New Delhi','Connaught Place','Noida','Pune','Mumbai','Bangalore','Jaipur']:
            self.assertIsInstance(resolve(name),dict,name)
        self.assertEqual(resolve('Bangalore'),resolve('Bengaluru'))
        self.assertEqual(resolve('Delhi')['region'],'Delhi')
        self.assertEqual(resolve('Rampur'),'ambiguous')
        self.assertEqual(resolve('Udaipur, Tripura')['region'],'Tripura')
        self.assertIsNone(resolve('Home'))
        self.assertIsNone(resolve('Del'))
    def test_geo(self):
        e=self.annotate('loc.csv','timestamp,city\n2026-12-21 20:15,Delhi')
        self.assertIsNone(e['lat'])
        self.assertFalse(e['mapPlace']['mention'])
        self.assertAlmostEqual(e['mapKm']['4'],1150,delta=20)
    def test_chat(self):
        e=self.annotate('msg.txt','21/12/2026, 20:20 - Jay: I am in Delhi')
        self.assertTrue(e['mapPlace']['mention'])
        self.assertIsNone(e['lon'])
    def test_real(self):
        e=self.annotate('track.csv','timestamp,location,lat,lon\n2026-12-21 20:15,Delhi,28.61,77.21')
        self.assertNotIn('mapPlace',e)
        self.assertEqual(e['lat'],28.61)
        self.assertAlmostEqual(e['mapKm']['4'],1150,delta=20)
    def test_state(self):
        e=self.annotate('place.csv','timestamp,city,state\n2026-12-21 20:15,Udaipur,Tripura')
        self.assertEqual(e['mapPlace']['region'],'Tripura')
    def test_window(self):
        e=self.annotate('place.json','[{"timestamp":"2026-12-21 21:00","location":"Delhi"}]')
        self.assertNotIn('mapKm',e)
