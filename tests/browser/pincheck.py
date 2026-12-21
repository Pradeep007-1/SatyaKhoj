from pathlib import Path
import sys,os,tempfile,subprocess,threading
sys.path.insert(0,str(Path.cwd()))
Path('work').mkdir(exist_ok=True)
from werkzeug.serving import make_server
with tempfile.TemporaryDirectory() as t:
 os.environ['SATYAKHOJ_DB']=str(Path(t)/'test.db')
 from server import app
 def local(environ,start):
    environ['HTTP_HOST']='127.0.0.1:8792'
    return app(environ,start)
 http=make_server('127.0.0.1',0,local)
 thread=threading.Thread(target=http.serve_forever,daemon=True)
 thread.start()
 try:
    subprocess.run(['node','tests/browser/pincheck.cjs',str(http.server_port)],check=True)
 finally:
    http.shutdown()
    thread.join()
