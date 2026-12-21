import unittest
from intelligence import split_claims, leads, search_case

class OfflineTests(unittest.TestCase):
    def test_multi(self):
        out=split_claims("I stayed at Home from 8 to 10 PM. I did not call anyone during that time.",'2026-12-18')
        self.assertEqual([a['kind'] for a in out],['At location','No outgoing calls'])
        self.assertEqual(out[1]['end'],'2026-12-18T22:00')
        self.assertIn('carried over',out[1]['note'])

    def test_midnight(self):
        a=split_claims('I stayed at Home from 11 pm to midnight on 18 December 2026.','2026-12-20')[0]
        self.assertEqual(a['end'],'2026-12-19T00:00')

    def test_unknown(self):
        a=split_claims('I was not at Home.','2026-12-20')[0]
        self.assertFalse(a['kind'])
        self.assertFalse(a['start'])

    def test_search(self):
        events=[dict(id=1,type='Receipt',detail='Card payment INR 340',location='Central Market'),dict(id=2,type='GPS',detail='Device position',location='Home')]
        self.assertEqual(search_case(dict(events=events),'Where did someone spend money?')[0],1)

    def check_text(self,body,label):
        a=dict(start='2026-12-18T20:00',end='2026-12-18T22:00',kind='At location',id=1,place='home',archived=False)
        e=dict(id=2,type='Message',stamp='2026-12-18T20:30',detail=body,linked=True)
        c=dict(subject='Rohan Mehra',claims=[a],events=[e],revision=1)
        self.assertEqual(leads(c)['items'][0]['label'],label)
        e['linked']=False
        self.assertEqual(leads(c)['items'],[])
        e.update(linked=True,stamp=a['end'])
        self.assertEqual(leads(c)['items'],[])

    def test_speaker(self):
        self.check_text('Neel: I am at the market','Other speaker')

    def test_future(self):
        self.check_text('Rohan: I am going to be at the market later','Intent or question')

    def test_agree(self):
        self.check_text('Rohan: I am at home','Possible agreement')

    def test_conflict(self):
        self.check_text('Rohan: I am at the market','Possible mismatch')

if __name__=='__main__':unittest.main()
