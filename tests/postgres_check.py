"""Run with python -m tests.postgres_check on an isolated local PostgreSQL server."""
import os
import atexit
import secrets
import unittest
import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

url = os.environ["TEST_POSTGRES_URL"]
if conninfo_to_dict(url).get("host") != "127.0.0.1":
    raise RuntimeError("Use a disposable loopback database")
bootstrap = "startup_" + secrets.token_hex(10)
admin = psycopg.connect(url, autocommit=True)
admin.execute("CREATE SCHEMA " + bootstrap)
atexit.register(admin.close)
atexit.register(admin.execute, "DROP SCHEMA " + bootstrap + " CASCADE")
os.environ.update(DATABASE_URL=make_conninfo(url, options="-c search_path=" + bootstrap), RENDER="true", RENDER_EXTERNAL_HOSTNAME="demo.onrender.com",
                  SATYAKHOJ_PASSWORD=secrets.token_urlsafe(24))
from tests import test_records
from server import app, extract
from records import db, SCHEMA
from tests.sample_case import seed

class HostedCases(test_records.CaseTests):
    def setUp(self):
        schema = "test_" + secrets.token_hex(10)
        conn = psycopg.connect(url, autocommit=True)
        self.addCleanup(conn.close)
        conn.execute("CREATE SCHEMA " + schema)
        self.addCleanup(conn.execute, "DROP SCHEMA " + schema + " CASCADE")
        app.config.update(POSTGRES_URL=make_conninfo(url, options="-c search_path=" + schema))
        with app.app_context(), db():
            db().executescript(SCHEMA)
            seed(extract)
        self.client = app.test_client()
        self.base = 'https://demo.onrender.com'
        self.assertEqual(self.client.get('/api/cases', base_url=self.base).status_code, 401)
        self.assertEqual(self.client.get('/', base_url="https://wrong.example").status_code, 403)
        r = self.client.post('/auth/login',base_url=self.base,headers={'X-SatyaKhoj':'1'},
                             data={'username':'Investigator','password':os.environ['SATYAKHOJ_PASSWORD']})
        self.assertEqual(r.status_code,200)
        self.assertIn('Secure',r.headers['Set-Cookie'])
        self.case = self.read()

    def test_media_original_and_relative_frames(self):
        import io
        from tests.media_inputs import clip
        data=clip('avi')
        res=self.post('import',files=(io.BytesIO(data),'test.avi'),linked='0',frameInterval='1')
        self.assertEqual(res.status_code,200,str(res.json)[:120])
        f=self.case['files'][-1]
        self.assertEqual(len(self.case['undated']),3)
        self.assertEqual(self.client.get('/api/cases/1/original/'+str(f['id']),base_url=self.base).data,data)
        self.assertEqual(self.post('verifyAll').status_code,200)
        self.assertTrue(self.case['files'][-1]['verified'])

    def test_hosted_workspace(self):
        self.assertEqual(self.client.get('/api/cases/1/signals',base_url=self.base).status_code,200)
        response = self.client.post('/api/cases', base_url=self.base,headers={'X-SatyaKhoj':'1'},
                                    data=dict(zone=330, title='Sample', subject='Test', officer='Test', incident='2026-12-18'))
        self.assertEqual(response.status_code,201)
        self.assertEqual(len(self.client.get('/api/cases',base_url=self.base).json),2)

if __name__ == "__main__":
    unittest.main()
