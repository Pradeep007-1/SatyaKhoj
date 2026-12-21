"""Start this local workspace, even if another copy is already open."""
import hashlib
import os
import socket
import sys
import webbrowser
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
WORKSPACE = hashlib.sha256(str(ROOT).encode()).hexdigest()[:20]


def choose_port():
    free = None
    for port in range(8792, 8800):
        with socket.socket() as probe:
            try:
                probe.bind((HOST, port))
                free = free or port
                continue
            except OSError:
                pass
        conn = HTTPConnection(HOST, port, timeout=1)
        try:
            conn.request("HEAD", "/")
            if conn.getresponse().getheader("X-SatyaKhoj-Workspace") == WORKSPACE:
                return port, True
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
    if free is None:
        raise RuntimeError("Local ports 8792–8799 are in use.")
    return free, False


if __name__ == "__main__":
    os.chdir(ROOT)
    os.environ["HF_HUB_OFFLINE"] = "1"
    port, running = choose_port()
    url = f"http://{HOST}:{port}/"
    if running:
        print("SatyaKhoj is running at", url)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
    else:
        from server import app
        from werkzeug.serving import make_server

        app.config["LOCAL_PORT"] = port

        @app.after_request
        def identify_workspace(response):
            response.headers["X-SatyaKhoj-Workspace"] = WORKSPACE
            return response

        with make_server(HOST, port, app, threaded=True) as server:
            print("SatyaKhoj is ready at", url, "\nPress Ctrl+C to stop.", flush=True)
            if "--no-browser" not in sys.argv:
                webbrowser.open(url)
            server.serve_forever()
