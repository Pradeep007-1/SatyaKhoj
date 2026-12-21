from flask import Flask, request, abort, jsonify, g
from datetime import datetime, timezone, timedelta
from dateutil.parser import parse
from PIL import Image
from sklearn.feature_extraction.text import TfidfVectorizer
from email import policy
from email.parser import BytesParser
import os, re, io, csv, json, hashlib

app = Flask(__name__,static_folder="public")
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024

app.config["POSTGRES_URL"] = os.environ.get("DATABASE_URL")
host = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if (os.getenv("RENDER") or host) and not (host and app.config["POSTGRES_URL"]):
    raise RuntimeError("Missing Render host or DATABASE_URL")
if app.config["POSTGRES_URL"] and not host:
    raise RuntimeError("Missing RENDER_EXTERNAL_HOSTNAME")

@app.before_request
def local():
    if host:
        if request.host != host:
            abort(403)
    else:
        ports = (app.config["LOCAL_PORT"],) if "LOCAL_PORT" in app.config else (8791, 8792)
        if request.host not in {f"{name}:{port}" for name in ("127.0.0.1", "localhost") for port in ports}:
            abort(403)
    if request.method == "POST" and request.headers.get("X-SatyaKhoj") != "1":
        abort(403)

@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response

@app.get("/")
def index():
    return app.send_static_file("index.html" if g.user else "login.html")

# Small local retrieval model. All proposed claims require manual confirmation.
examples = {
    "No outgoing calls": ["I did not make any calls", "I never called anyone", "no outgoing calls", "I made no phone calls", "I didn't call anybody"],
    "Outgoing call": ["I made a call", "I called someone", "I placed an outgoing call", "I phoned my friend"],
    "At location": ["I was at home", "I stayed in town", "I was at the office", "I remained at", "I spent the evening at"],
    "No records expected": ["I did not send messages", "I received no calls", "I did not go there"]
}
labels, samples = zip(*[(k,s) for k,v in examples.items() for s in v])
model = TfidfVectorizer(analyzer="char_wb", ngram_range=(3,5))
vectors = model.fit_transform(samples)

@app.post("/suggest")
def suggest():
    s = request.form["text"][:2000].lower()
    scores = (vectors @ model.transform([s]).T).toarray().ravel()
    kind = labels[scores.argmax()] if scores.max() > .29 else ""
    if kind == "No records expected":
        kind = ""
    place = re.search(r"\b(?:at|in) (.+?)(?= from | between | on | until | at |[.,\n]|$)",s)
    date = re.search(r"\b(?:\d{4}-\d\d-\d\d|\d{1,2} [a-z]{3,9} \d{4})\b",s)
    times = re.findall(r"\b(?:\d{1,2}:\d{2}(?:\s?[ap]m)?|\d{1,2}\s?[ap]m)\b",s)
    result = dict(kind=kind, place=place[1].title() if place else "")
    try:
        if date:
            result["date"] = parse(date[0]).date().isoformat()
        if len(times)==2:
            result["start"], result["end"] = [parse(t).strftime("%H:%M") for t in times]
    except ValueError:
        pass
    return result

from ingest import extract

@app.post("/parse")
def upload():
    try:
        f=request.files["file"]
        return jsonify(extract(f.filename,f.read(),int(request.form["zone"])))
    except Exception:
        return jsonify(error="Cannot read file. Check the format, dates and limit of 5,000 events per file."),400

from records import register
from access import register_access
register_access(app)
register(app,extract)

if __name__=="__main__":
    app.run(host="127.0.0.1",port=8792,debug=False)
