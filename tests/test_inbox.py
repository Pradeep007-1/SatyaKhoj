import unittest
from intelligence import leads, TYPES

class InboxTests(unittest.TestCase):
    def labels(self,k,texts,place='Kochi'):
        a=dict(id=1,kind=TYPES[k],place=place,start='2026-12-21T14:00',end='2026-12-21T15:00',archived=False)
        es=[dict(id=j,type='Message',detail=t,linked=True,stamp='2026-12-21T14:15') for j,t in enumerate(texts)]
        return {x['event']:x['label'] for x in leads(dict(subject='Mira Sen',claims=[a],events=es,revision=1))['items']}

    def test_checkin_after_distractors(self):
        texts=['Joe: I am in Kochi','Mira: I will stay in Kochi','Mira: She said "I am in Kochi"']*4
        result=self.labels(0,texts+['Mira: Just checked into my room in Mysuru.'])
        self.assertEqual(result.get(12),'Possible mismatch')
        self.assertEqual(len(result),3)

    def test_incoming(self):
        for t in ['I picked up an incoming call','I am still waiting for a call','I answered a call','I was on a call','I did not call Raj']:
            self.assertNotIn('Possible mismatch',self.labels(1,['Mira: '+t]).values())

    def test_outgoing(self):
        self.assertEqual(self.labels(1,['Mira: I just rang the office']).get(0),'Possible mismatch')

    def test_alias(self):
        self.assertEqual(self.labels(0,['Mira: I am in Bombay'],'Mumbai').get(0),'Possible agreement')

    def test_not_attributed(self):
        for t in ['Mira: I was in Mysuru yesterday','Dev: Currently in Mysuru','Mira: He said "I am in Mysuru"','Mira: I am going to Mysuru']:
            self.assertNotIn('Possible mismatch',self.labels(0,[t]).values())
