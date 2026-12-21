import unittest
from intelligence import split_claims,leads
from investigate import ask,scan,image_record

def event(i,kind,t,**kw):
    return dict(id=i,type=kind,stamp=t,detail='sample',results={},linked=True,location='Depot')|kw

class InvestigationTests(unittest.TestCase):
    def test_overnight(self):
        events=[event(1,'GPS','2026-09-16T23:25:00'),event(2,'GPS','2026-09-17T00:20:00'),event(3,'GPS','2026-09-17T01:00:00')]
        self.assertEqual(ask(dict(events=events,revision=0),'Where was the device 16/09/2026 from 11 PM to 1 AM?')['ids'],[1,2])
    def test_filter(self):
        events=[event(1,'GPS','2026-09-16T12:00',linked=False),event(2,'GPS','2026-09-16T12:01',failed=True),event(3,'GPS','2026-09-16T12:02',inconsistent=True)]
        self.assertEqual(ask(dict(events=events,revision=0),'GPS locations')['ids'],[])
    def test_last_call(self):
        events=[event(1,'Incoming call','2026-09-16T13:00'),event(2,'Outgoing call','2026-09-16T14:30')]
        self.assertEqual(ask(dict(events=events,revision=1),'आखिरी कॉल कब आया')['ids'],[1])
    def test_bad_scan(self):
        with self.assertRaises(ValueError):scan(b'no image')
    def test_claim(self):
        d=split_claims('मैं शाम 7 बजे से रात 9 बजे तक जयपुर में था','2026-09-16')[0]
        self.assertEqual((d['place'],d['start'],d['end']),('Jaipur','2026-09-16T19:00','2026-09-16T21:00'))
    def test_hindi_call(self):
        d=split_claims('मैंने किसी को फोन नहीं किया','2026-09-16')[0]
        self.assertEqual(d['kind'],'No outgoing calls')
    def test_many_messages(self):
        a=dict(id=1,place='',kind='No outgoing calls',start='2026-09-01',end='2026-09-02',archived=False)
        events=[event(i,'Message','2026-09-01T16:00',detail='thanks' if i<501 else 'I just called the clerk',source='Ray') for i in range(508)]
        result=leads(dict(subject='Ray',claims=[a],events=events,revision=1))
        self.assertEqual({x['event'] for x in result['items'] if x['label']=='Possible mismatch'},set(range(501,508)))
