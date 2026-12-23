import io
import tempfile
import unittest
from pathlib import Path
from server import app, extract
from records import db, SCHEMA
from tests.sample_case import seed

class CaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        original = app.config["DATABASE"]
        self.addCleanup(app.config.update, DATABASE=original)
        app.config.update(DATABASE=str(Path(temp.name)/'test.sqlite3'))
        with app.app_context(), db():
            db().executescript(SCHEMA)
            seed(extract)
        self.client = app.test_client()
        self.base = 'http://127.0.0.1:8792'
        self.client.post('/auth/setup',base_url=self.base,headers={'X-SatyaKhoj':'1'},data={'username':'Test officer','password':'Test-only-passphrase'})
        self.case = self.read()

    def read(self):
        return self.client.get('/api/cases/1',base_url=self.base).get_json()

    def post(self, action, **data):
        data.setdefault('revision', str(self.case['revision']))
        r=self.client.post('/api/cases/1/'+action,base_url=self.base,data=data,headers={'X-SatyaKhoj':'1'})
        if r.status_code == 200 and action != 'deleteCase':
            self.case = r.json
        return r

    def test_delete_and_restore(self):
        self.post('edit', title='Edited', officer='Officer', reference='123')
        self.assertEqual(self.case['title'], 'Edited')
        self.post('review', id=1, decision='Reviewed', reviewer='Officer')
        before = self.case
        result = self.post('deleteCase')
        self.assertEqual(result.json, {'deleted':1})
        self.assertEqual(self.client.get('/api/cases/1', base_url=self.base).status_code,404)
        self.assertEqual(self.client.get('/api/cases/1/original/1', base_url=self.base).status_code,404)
        revision = before['revision'] + 1
        self.assertEqual(self.post('archive', revision=revision).status_code,400)
        self.assertEqual(self.post('restoreCase', revision=revision-1).status_code,409)
        self.assertEqual(self.post('restoreCase', revision=revision).status_code,200)
        for key in ('files','events','reviews','claims'):
            self.assertEqual(self.case[key],before[key])
        self.assertEqual(self.case['archived'],0)
        self.assertEqual(self.case['revision'],revision+1)

    def test_case_progress_and_final_review(self):
        def stage():
            return self.client.get('/api/cases',base_url=self.base).json[0]['stage']
        form=dict(outcome='Inconclusive',reviewer='A. Rao',note='Location data missing')
        self.assertEqual(stage(),'open')
        self.assertEqual(self.post('finalize',**form).status_code,400)
        for a in self.case['claims']:
            self.post('review',id=a['id'],decision='Reviewed')
        self.assertEqual(stage(),'ready')
        self.post('review',id=1,decision='Follow up')
        self.assertEqual(stage(),'followup')
        self.assertEqual(self.post('finalize',**form).status_code,400)
        self.post('review',id=1,decision='Disputed')
        self.assertEqual(self.post('finalize',**(form|dict(note=' '))).status_code,400)
        self.assertEqual(self.post('finalize',**(form|dict(outcome='Other'))).status_code,400)
        self.assertEqual(self.post('finalize',**form).status_code,200)
        self.assertEqual(stage(),'final')
        self.assertEqual(self.read()['conclusion']['reviewer'],'A. Rao')
        self.assertEqual(self.post('review',id=2,decision='Reviewed').status_code,400)
        self.assertEqual(self.post('reopen',reason='New records').status_code,200)
        self.assertEqual(stage(),'ready')
        self.assertIsNone(self.read()['conclusion'])
        self.assertTrue(any(x['action']=='Case finalized' and form['note'] in x['detail'] for x in self.case['audit']))
        self.post('clock',id=3,correction='60',reason='Sync')
        self.assertEqual(stage(),'open')

    def test_permanent_removal(self):
        url='/api/cases/1/'
        def send(action,revision,confirmation='SK-2026-001'):
            return self.client.post(url+action,base_url=self.base,headers={'X-SatyaKhoj':'1'},
                                    data=dict(revision=revision,confirmation=confirmation))
        self.post('review',id=1,decision='Reviewed')
        self.post('verifyAll')
        rev=self.case['revision']
        self.assertEqual(send('removeCase',rev).status_code,400)
        self.assertEqual(send('deleteCase',rev).status_code,200)
        self.assertEqual(send('removeCase',rev).status_code,409)
        self.assertEqual(send('removeCase',rev+1,'wrong').status_code,400)
        self.assertEqual(send('removeCase',rev+1).status_code,200)
        self.assertEqual(send('restoreCase',rev+1).status_code,404)
        with app.app_context(),db():
            for table in ('checks','events','claims','files','reviews','conclusions','audit','cases'):
                self.assertIsNone(db().execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone())
        new=self.client.post('/api/cases',base_url=self.base,headers={'X-SatyaKhoj':'1'},
            data=dict(title='Next',zone=330,subject='Test',officer='Test',incident='2026-12-01'))
        self.assertGreater(new.json['id'],1)

    def test_demo(self):
        self.assertEqual([a['status'] for a in self.case['claims']],['conflict','conflict','support','unknown'])
        self.assertEqual(self.case['events'][0]['stamp'],'2026-12-18T19:05:03')
        self.assertTrue(any(e['results']['1']=='unlinked' for e in self.case['events']))

    def test_stale_and_archive(self):
        old = self.case['revision']
        self.assertEqual(self.post('archive').status_code,200)
        self.assertEqual(self.post('archive',revision=old).status_code,409)
        self.assertEqual(self.post('toggleClaim',id=1).status_code,400)
        self.assertEqual(self.post('archive').status_code,200)

    def test_rollback(self):
        data=b'timestamp,type,location\n2026-12-18 20:00,GPS,Home'
        r=self.post('import',files=[(io.BytesIO(data),'first.csv'),(io.BytesIO(data),'second.csv')],linked='1',device='test')
        self.assertEqual(r.status_code,409)
        self.assertEqual(self.read(),self.case)

    def test_revision_and_original(self):
        self.post('review',id=2,reviewer='Test',note='Check phone',decision='Follow up')
        self.assertEqual(self.read()['claims'][1]['review']['decision'],'Follow up')
        self.post('clock',id=3,correction=-900,reason='verified ref')
        self.assertEqual(self.read()['claims'][1]['status'],'unknown')
        self.assertIsNone(self.case['claims'][1]['review'])
        self.assertEqual(self.case['reviews'][0]['valid'],0)
        f=self.client.get('/api/cases/1/original/3',base_url=self.base)
        self.assertIn(b'21:14:07',f.data)
        self.post('verify',id=3)
        self.assertEqual(self.case['audit'][0]['action'],'Hash matched')

    def test_boundaries(self):
        self.post('claim',body='No calls',kind='No outgoing calls',start='2026-12-18T20:00',end='2026-12-18T21:14:07')
        self.assertEqual(self.case['claims'][-1]['status'],'unknown')
        self.post('claim',body='No calls',kind='No outgoing calls',start='2026-12-18T21:14:07',end='2026-12-19T01:00')
        self.assertEqual(self.case['claims'][-1]['status'],'conflict')

    def test_linking(self):
        self.post('attribute',id=1,device='Phone',linked='0',reason='Unknown ownership')
        self.assertEqual(self.case['claims'][0]['conflicts'],0)
        self.post('toggleFile',id=1)
        self.assertFalse(any(e['fid']==1 for e in self.case['events']))

    def test_live_packet(self):
        body='I stayed at Home from 8 PM to 10 PM on 18 December 2026.'
        suggestion=self.client.post('/suggest',base_url=self.base,headers={'X-SatyaKhoj':'1'},data={'text':body}).json
        self.assertEqual(suggestion,dict(start='20:00',end='22:00',place='Home',kind='At location',date='2026-12-18'))
        self.post('claim',body=body,kind='At location',place='Home',start='2026-12-18T20:00',end='2026-12-18T22:00')
        samples={
            'phone': b'timestamp,type,location,detail,latitude,longitude\n2026-12-18 19:50:00,GPS,Home,Initial reading,18.51,73.88\n2026-12-18 20:01:00,GPS,Market,Device location,18.515,73.884\n2026-12-18 20:28:00,GPS,Home,Device location,18.51,73.88\n2026-12-18 21:32:00,GPS,Home,Device location,18.51,73.88\n',
            'router': b'timestamp,type,location,detail\n2026-12-18 20:13:00,Wi-Fi,Home,Router session\n2026-12-18 21:41:22,Wi-Fi,Home,Router session\n',
        }
        for name,raw in samples.items():
            self.post('import',files=(io.BytesIO(raw),name+'.csv'),linked='1',device=name)
        a=self.case['claims'][-1]
        self.assertEqual(a['status'],'conflict')
        phone=self.case['files'][-2]
        for f in self.case['files'][:5]:
            self.post('toggleFile',id=f['id'])
        self.assertEqual(self.case['claims'][-1]['conflicts'],1)
        self.post('clock',id=phone['id'],correction=-120,reason='Calibration')
        self.assertEqual(self.case['claims'][-1]['status'],'support')

    def test_integrity_batch(self):
        self.assertEqual(self.post('verifyAll').status_code,200)
        self.assertTrue(all(f['verified'] for f in self.case['files']))
        with app.app_context(),db():
            db().execute("UPDATE files SET content=? WHERE id=1",(b'test mismatch',))
        self.post('verifyAll')
        self.assertFalse(self.case['files'][0]['verified'])
        self.assertEqual(self.case['claims'][0]['conflicts'],0)
        self.assertEqual(self.case['audit'][0]['detail'],'4 of 5 files matched')

    def test_location_label_guard(self):
        data=b'timestamp,type,location,latitude,longitude\n2026-12-18 20:15,GPS,Delhi,18.51,73.85'
        self.post('import',files=(io.BytesIO(data),'gps.csv'),linked='1',device='Test')
        e=next(x for x in self.case['events'] if x['fid']==6)
        self.assertTrue(e['inconsistent'])
        self.assertEqual(e['results']['1'],'context')

if __name__=='__main__':
    unittest.main()
