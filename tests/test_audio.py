"""Run with the optional local audio model pack installed."""
import io
import os
import unittest
import wave
from pathlib import Path

from audio_evidence import ROOT
from audio_worker import decode
from ingest import extract
from messages import EvidenceError


def silent(seconds):
    out=io.BytesIO()
    with wave.open(out,'wb') as wav:
        wav.setparams((1,2,8000,0,'NONE',''))
        wav.writeframes(bytes(seconds*16000))
    return out.getvalue()


class TestAudio(unittest.TestCase):
    def test_invalid(self):
        for ext in ('mp3','m4a','wav'):
            with self.assertRaises(ValueError):
                decode(b'not audio',ext)
        with self.assertRaises(ValueError):
            decode(silent(1),'mp3')
        with self.assertRaises(EvidenceError):
            extract('../call.wav',silent(1),330)

    def test_limits(self):
        self.assertEqual(len(decode(silent(1),'wav')),16000)
        with self.assertRaisesRegex(ValueError,'5 minutes'):
            decode(silent(301),'wav')
        with self.assertRaises(EvidenceError):
            extract('large.wav',bytes(12*1024**2+1),330)

    @unittest.skipUnless((ROOT/'models/whisper-small/model.bin').is_file(),'Local Whisper missing')
    def test_silence(self):
        self.assertEqual(extract('silence.wav',silent(2),330)['events'][0]['raw'],'')

    @unittest.skipUnless(os.getenv('SK_AUDIO_FIXTURES'),'Provide synthetic test recordings')
    def test_recordings(self):
        from tests.test_formats import Integration
        folder=Path(os.environ['SK_AUDIO_FIXTURES'])
        for ext in ('wav','mp3','m4a'):
            with self.subTest(ext=ext):
                api=Integration()
                api.setUp()
                self.addCleanup(api.doCleanups)
                p=folder/('interview.'+ext)
                data=p.read_bytes()
                calls=b'timestamp,calltype,cellid,latitude,longitude\n2026-12-18 20:17:12,MOC,J01,26.912,75.818'
                gps=b'timestamp,type,location\n2026-12-18 20:18:00,GPS,Jaipur'
                files=[(io.BytesIO(data),p.name),(io.BytesIO(calls),'calls.csv'),(io.BytesIO(gps),'gps.csv')]
                fields=dict(revision=str(api.rev),linked='1',audioLanguage='en',files=files)
                with api.client.post(api.url+'/import',headers={'X-SatyaKhoj':'1'},data=fields) as response:
                    response.request.environ['wsgi.input'].close()
                    self.assertEqual(response.status_code,200)
                    c=response.json
                    api.rev=c['revision']
                self.assertIn('Audio',c['files'][0]['detected'])
                self.assertTrue(all(f['verified'] for f in c['files']))
                first,second,last=c['undated']
                self.assertEqual(first['audio']['claim']['count'],2)
                self.assertEqual(last['audio']['claim']['count'],1)
                self.assertNotEqual(first['audio']['speaker'],second['audio']['speaker'])
                self.assertEqual(c['claims'],[])
                path=api.url+'/audio/'+str(first['fid'])
                self.assertEqual(api.client.get(path,headers={'Range':'bytes=5-20'}).data,data[5:21])
                api.post('/audioNote',id=first['id'],note='Compare GPS',bookmark='1')
                c=api.client.get(api.url).json
                self.assertEqual(c['undated'][0]['audio']['note'],'Compare GPS')
                self.assertTrue(c['undated'][0]['audio']['bookmark'])
                self.assertEqual(api.client.get(path).data,data)
                c=api.post('/claim',audioEvent=first['id'],kind='At location',body=first['raw'],
                           place='Delhi',start='2026-12-18T20:00',end='2026-12-18T21:00')
                self.assertEqual(c['claims'][0]['status'],'conflict')
                self.assertIn(p.name,c['claims'][0]['ref'])
