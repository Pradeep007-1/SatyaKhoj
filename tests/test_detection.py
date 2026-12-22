import unittest
from ingest import extract, suggest_types
from records import compare

class DetectionTests(unittest.TestCase):
    def parse(self, columns, row):
        data=f'timestamp,{columns}\n2026-12-18 20:31,{row}'
        return extract('unknown.csv', data.encode(),330)['events'][0]

    def test_intent_is_not_presence(self):
        from language import presence
        for note in ('i am searching for a hostel in jaipur','i am looking for a hotel in chennai'):
            self.assertEqual(presence(note,'Hyderabad'),'skip')

    def test_fields(self):
        for columns,row,expected in [
            ('SSID,city','Guest,Delhi','Wi-Fi'),
            ('merchant,amount','Cafe,100','Receipt'),
            ('call direction,phone number','incoming,123','Incoming call'),
            ('author,message text','Rani,Hello','Message'),
            ('city','Agra','Location'),
            ('latitude,longitude,city','28.61,77.21,Delhi','GPS'),
            ('amount,city','300,Pune','Record'),
            ('direction,number','outgoing,3','Record'),
            ('type,ssid,city','Record,Guest,Delhi','Record')]:
            with self.subTest(columns=columns):
                e=self.parse(columns,row)
                self.assertEqual(e['type'],expected)
                self.assertEqual(e['ref'],'Line 2')

    def test_weak_signals(self):
        a=dict(kind='At location',place='Mumbai',start='2026-12-18T20',end='2026-12-18T22')
        for cols,row in [('ssid,city','Free,Delhi'),('city','Delhi'),('source,city','WiFi,Delhi')]:
            e=self.parse(cols,row)
            self.assertEqual(compare(a,dict(e,stamp=e['time'],linked=True)),'context')
        e=self.parse('type,city','WiFi,Delhi')
        self.assertEqual(compare(a,dict(e,stamp=e['time'],linked=True)),'conflict')

    def test_notes(self):
        rows=[dict(type='Record',detail=s) for s in [
            'WiFi disconnected from access point',
            'Payment receipt for groceries, total amount paid INR 599',
            'Send me the GPS location','I never connected to the WiFi network',
            'Did you get the payment receipt?', 'I will call you tomorrow']]
        suggest_types(rows)
        self.assertEqual([r.get('suggestedType') for r in rows],['Wi-Fi','Receipt',None,None,None,None])
        self.assertTrue(all(r['type']=='Record' for r in rows))


    def test_speaker_intent_and_time(self):
        from intelligence import _classify
        claim=dict(start='2026-03-09T19:00',end='2026-03-09T20:00',kind='At location',place='Mumbai')
        for body,label in [
            ('I reached Pune at 5:10 PM','Check event time'),
            ('I reached Pune 2 hours ago','Check event time'),
            ('I reached Pune at 19:05','Possible mismatch'),
            ('I reached Pune 5 mins ago','Possible mismatch'),
            ('I am in Pune. Correction, wrong chat','Check full message'),
            ('I am in Pune. He said it yesterday','Check authorship'),
            ('Agar main pune mein hu toh kya','Intent or question'),
            ('मैं शायद दिल्ली में हूँ','Intent or question'),
            ('मैं नाशिक में हूं','Possible mismatch'),
            ('I am looking for a hotel in Delhi','Related wording')]:
            e=dict(type='Message',source='Nisha',detail=body,stamp='2026-03-09T19:15')
            with self.subTest(body=body):
                self.assertEqual(_classify(e,body,claim,{'nisha'}),label)
                self.assertEqual(_classify(e,body,claim,{'seema'}),'Other speaker')

    def test_claim_subject_and_type(self):
        from intelligence import split_claims
        for body,kind in [
            ('I charged my phone at noon.', ''),
            ('I never phone anybody at night.', 'No outgoing calls'),
            ('My colleague was in Bhopal between noon and 3 pm.', ''),
            ('I called nobody from 2 pm to 3 pm.', 'No outgoing calls'),
            ('I did not call Anil from 2 pm to 3 pm.', ''),
            ('I made no phone calls from noon to 1 pm.', 'No outgoing calls'),
            ('I rang my sister between noon and 2 pm.', 'Outgoing call'),
            ('I will be in Jaipur tomorrow.', '')]:
            with self.subTest(body=body):
                self.assertEqual(split_claims(body,'2026-03-14')[0]['kind'],kind)
        claim=split_claims('I stayed at 21 Park Street between 5 pm and 6 pm.','2026-03-14')[0]
        self.assertEqual(claim['place'],'21 Park Street')
