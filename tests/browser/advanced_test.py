from pathlib import Path
import sys,os,tempfile,subprocess,threading
sys.path.insert(0,str(Path.cwd()))
Path('work').mkdir(exist_ok=True)
from werkzeug.serving import make_server
with tempfile.TemporaryDirectory() as t:
 os.environ['SATYAKHOJ_DB']=str(Path(t)/'test.db')
 from server import app, extract
 from tests.sample_case import seed
 from records import db
 with app.app_context(), db():
    assert db().execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 0
    seed(extract)
 def local(environ,start):
    environ['HTTP_HOST']='127.0.0.1:8792'
    return app(environ,start)
 http=make_server('127.0.0.1',0,local)
 thread=threading.Thread(target=http.serve_forever,daemon=True)
 thread.start()
 try:
    subprocess.run(['node','tests/browser/advanced.cjs',str(http.server_port)],check=True)
 finally:
    http.shutdown()
    thread.join()
