import tempfile,unittest
from pathlib import Path
from server import app
from records import db,SCHEMA

class LoginTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(app.config.update,DATABASE=app.config['DATABASE'])
        app.config['DATABASE']=str(Path(tmp.name)/'access.db')
        with app.app_context(), db():db().executescript(SCHEMA)
        self.client=app.test_client()
        self.base='http://127.0.0.1:8792'
        self.creds={'username':'Tester','password':'temporary test only'}

    def post(self,route,**data):
        return self.client.post(route,base_url=self.base,headers={'X-SatyaKhoj':'1'},data=data or self.creds)

    def test_direct_access(self):
        for _ in range(2):
            response=self.client.get('/',base_url=self.base)
            self.assertIn(b'account.js',response.get_data())
            self.assertNotIn(b'id="login"',response.get_data())
            response.close()
            self.assertEqual(self.client.get('/api/cases',base_url=self.base).status_code,200)
        self.assertEqual(self.post('/auth/password').status_code,401)

    def test_profile(self):
        self.assertEqual(self.post('/auth/profile',name='  ').status_code,400)
        self.assertEqual(self.post('/auth/profile',name='Test User').status_code,200)
        self.assertEqual(self.client.get('/auth/session',base_url=self.base).json['user'],'Test User')
        self.post('/auth/setup')
        self.assertEqual(self.post('/auth/profile',name='Other').status_code,409)

    def test_block(self):
        self.post('/auth/setup')
        self.post('/auth/logout')
        for path in ['/api/cases','/api/cases/1','/api/cases/1/original/1','/api/places','/api/cases/1/signals']:
            self.assertEqual(self.client.get(path,base_url=self.base).status_code,401)
        for path in ['/parse','/suggest','/api/cases','/api/cases/1/import','/auth/password']:
            self.assertEqual(self.post(path).status_code,401)
        self.assertEqual(self.client.post('/auth/setup',base_url=self.base,data=self.creds).status_code,403)

    def test_session(self):
        self.assertEqual(self.post('/auth/setup',username='test',password='tiny').status_code,400)
        resp=self.post('/auth/setup')
        self.assertIn('HttpOnly',resp.headers['Set-Cookie'])
        self.assertEqual(self.post('/auth/setup').status_code,409)
        self.assertEqual(self.client.get('/api/cases',base_url=self.base).status_code,200)
        self.post('/auth/logout')
        self.assertEqual(self.client.get('/api/cases',base_url=self.base).status_code,401)
        self.assertEqual(self.post('/auth/login',username='Tester',password='wrong').status_code,401)
        self.assertEqual(self.post('/auth/login').status_code,200)
        self.assertEqual(self.post('/auth/password',password=self.creds['password'],newPassword='different test password').status_code,200)
        self.post('/auth/logout')
        self.assertEqual(self.post('/auth/login').status_code,401)
        self.assertEqual(self.post('/auth/login',username='Tester',password='different test password').status_code,200)
        with app.app_context(),db():
            self.assertNotEqual(db().execute('select password_hash from account').fetchone()[0],'different test password')
            db().execute('update sessions set expires=0')
        self.assertEqual(self.client.get('/api/cases',base_url=self.base).status_code,401)
