"""Start the loopback workspace, or reopen it if already running."""
import os
import sys
import json
from http.client import HTTPConnection
from pathlib import Path
import webbrowser

URL = "http://127.0.0.1:8792/"
os.chdir(Path(__file__).resolve().parent)
os.environ["HF_HUB_OFFLINE"]="1"

def running():
    conn=HTTPConnection("127.0.0.1",8792,timeout=3)
    try:
        conn.request("GET","/auth/session")
        response=conn.getresponse()
        rows=json.loads(response.read())
        return response.status==200 and isinstance(rows,dict) and rows.get("app")=="SatyaKhoj"
    except (OSError,ValueError):
        return False
    finally:
        conn.close()

if __name__=="__main__":
    if running():
        print("SatyaKhoj is running at", URL)
        if "--no-browser" not in sys.argv: webbrowser.open(URL)
    else:
        from server import app
        from werkzeug.serving import make_server
        with make_server("127.0.0.1",8792,app,threaded=True) as server:
            print("SatyaKhoj is ready at",URL,"\nKeep this window open. Press Ctrl+C to stop.")
            if "--no-browser" not in sys.argv:webbrowser.open(URL)
            server.serve_forever()
