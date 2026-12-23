"""Shared case store and reproducible comparisons. All writes run under a case revision lock."""
import io, os, json, sqlite3, hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from messages import EvidenceError
from flask import request, g, jsonify, send_file, abort, current_app

# Case lifecycle. Other tables use archived as a binary flag.
ACTIVE, ARCHIVED, DELETED = range(3)

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS account (
 id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL, password_hash TEXT NOT NULL,
 attempts INTEGER NOT NULL DEFAULT 0, retry_after INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS retired_cases (cid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS cases (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, subject TEXT NOT NULL, incident TEXT NOT NULL,
 zone INTEGER, officer TEXT, reference TEXT, sample INTEGER DEFAULT 0, archived INTEGER DEFAULT 0, revision INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS claims (
 id INTEGER PRIMARY KEY, cid INTEGER REFERENCES cases, body TEXT, kind TEXT, place TEXT,
 start TEXT, "end" TEXT, ref TEXT, archived INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS files (
 id INTEGER PRIMARY KEY, cid INTEGER REFERENCES cases, name TEXT, sha TEXT, content BLOB,
 device TEXT, linked INTEGER, correction INTEGER DEFAULT 0, skipped TEXT, archived INTEGER DEFAULT 0,
 classification TEXT DEFAULT 'UNKNOWN', provenance TEXT DEFAULT '',
 UNIQUE(cid,sha));
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, fid INTEGER REFERENCES files, data TEXT);
CREATE TABLE IF NOT EXISTS reviews (
 id INTEGER PRIMARY KEY, cid INTEGER REFERENCES cases, claim INTEGER REFERENCES claims, decision TEXT,
 note TEXT, reviewer TEXT, created TEXT, valid INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS conclusions (
 cid INTEGER PRIMARY KEY REFERENCES cases, outcome TEXT NOT NULL, note TEXT NOT NULL,
 reviewer TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, cid INTEGER REFERENCES cases, created TEXT, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS checks (
 fid INTEGER PRIMARY KEY REFERENCES files, checked TEXT NOT NULL, actual TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS event_file ON events(fid);
"""

def db():
    if 'db' not in g:
        if current_app.config.get("POSTGRES_URL"):
            from cloud import Postgres
            g.db = Postgres(current_app.config["POSTGRES_URL"])
            return g.db
        g.db = sqlite3.connect(current_app.config['DATABASE'],timeout=8)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

def insert_id(sql, args=()):
    return db().execute(sql + " RETURNING id", args).fetchone()["id"]

def rows(sql,*args):
    return [dict(row) for row in db().execute(sql,args)]

def get(table,idx,cid=None):
    item=db().execute(f"SELECT * FROM {table} WHERE id=?",(idx,)).fetchone()
    if not item or (cid and item['cid']!=cid): abort(404)
    return dict(item)

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def log(cid,actor,action,detail):
    actor=g.get("user") or actor
    db().execute("INSERT INTO audit(cid,created,actor,action,detail) VALUES(?,?,?,?,?)",(cid,now(),actor,action,detail))
    db().execute("UPDATE cases SET revision=revision+1 WHERE id=?",(cid,))

def save_file(extract,c,name,data,device,linked):
    try:
        parsed=extract(name,data,c['zone'])
    except EvidenceError as e:
        raise ValueError(f"{name}: {e}") from e
    return store_file(c,name,data,device,linked,parsed)

class DuplicateEvidence(ValueError):
    pass


def prepare_import(case, uploads, form, extract):
    """Parse outside the write lock. Recheck the revision before committing the batch."""
    from media import IMAGES, VIDEOS, suffix
    from investigate import image_record
    if not 1 <= len(uploads) <= 16:
        raise ValueError('Choose 1–16 files per upload.')
    results = []
    seen = {f['sha'] for f in rows('SELECT sha FROM files WHERE cid=?',case['id'])}
    db().commit()
    from audio_evidence import MIME, prepare_drafts
    count = images = videos = size = audio_count = 0
    for index, upload in enumerate(uploads):
        name = upload.filename
        ext = suffix(name)
        audio_count += ext in MIME
        if audio_count>1:
            raise ValueError('Import one recording at a time.')
        images += ext in IMAGES
        videos += ext in VIDEOS
        if images > 6 or videos > 1:
            raise ValueError('Import up to six images and one video at a time.')
        data = upload.read(12*1024**2+1)
        sha = hashlib.sha256(data).hexdigest()
        if sha in seen:
            raise DuplicateEvidence('Duplicate evidence. The entire import was cancelled.')
        seen.add(sha)
        prefix = f'image{index}_'
        try:
            if ext in MIME:
                parsed=extract(name,data,case['zone'],audio_language=form.get('audioLanguage',''))
                prepare_drafts(parsed,case['incident'])
            elif prefix+'digest' in form:
                fields = {k[len(prefix):]:v for k,v in form.items() if k.startswith(prefix)}
                parsed = image_record(name,data,fields)
            else:
                parsed = extract(name,data,case['zone'],interval=form.get('frameInterval','5'),
                                 video_start=form.get('videoStart',''))
        except EvidenceError as exc:
            raise ValueError(f'{name}: {exc}') from exc
        count += len(parsed['events'])
        size += len(json.dumps(parsed,ensure_ascii=False).encode())
        if count > 5000 or size > 10*1024**2:
            raise ValueError('Split the upload. Limit 5,000 records or 10 MB of extracted data per batch.')
        results.append((name,data,parsed,prefix+'digest' in form))
    return results


CLASSIFICATIONS = ('REAL', 'SYNTHETIC', 'UNKNOWN')

def store_file(c,name,data,device,linked,parsed,classification='UNKNOWN',provenance=''):
    cls = classification if classification in CLASSIFICATIONS else 'UNKNOWN'
    fid=insert_id("""INSERT INTO files(cid,name,sha,content,device,linked,skipped,classification,provenance)
        VALUES(?,?,?,?,?,?,?,?,?)""",(c['id'],name,parsed['sha'],data,device,linked,json.dumps([parsed['skip'],parsed['errors']]),cls,provenance[:500]))
    db().executemany("INSERT INTO events(fid,data) VALUES(?,?)",[(fid,json.dumps(e)) for e in parsed['events']])
    stored=db().execute('SELECT content FROM files WHERE id=?',(fid,)).fetchone()
    actual=hashlib.sha256(stored['content']).hexdigest()
    if actual!=parsed['sha']:
        raise ValueError('Stored bytes differ from upload. Import cancelled.')
    db().execute('INSERT INTO checks VALUES(?,?,?)',(fid,now(),actual))
    return fid,len(parsed['events'])

from ingest import assess_coordinates, enrich, aliases,city,distance
from places import annotate,search,regions

def compare(a,e):
    if e.get('failed'):return 'context'
    if not a['start']<=e['stamp']<a['end']:
        return 'outside'
    if not e['linked']:
        return 'unlinked'
    if e.get('inferredFrom'):return 'context'
    typ=e['type'].casefold()
    if a['kind']=='At location':
        if e.get('cdr'):
            from cdr import compare_site
            return compare_site(a,e)
        if typ not in ('location','gps','wifi','wi-fi') or not e['location']:
            return 'context'
        if e.get('inconsistent'):return 'context'
        if e.get('derived'):
            return assess_coordinates(a,e)
        x,y=e['location'].casefold(),a['place'].casefold()
        return 'support' if aliases.get(x,x)==aliases.get(y,y) else 'conflict'
    if typ=='outgoing call':
        return 'conflict' if a['kind']=='No outgoing calls' else 'support'
    return 'context'

def display_type(event):
    if event.get('suggestedType'):
        return 'Possible ' + event['suggestedType']
    if event.get('inferredFrom'):
        return event['type'] + ' (inferred)'
    return event['type']


OUTCOMES = ('Alibi supported', 'Alibi contradicted', 'Inconclusive')

# Derive progress from current reviews in both the register and the case detail.
PROGRESS = """
 SELECT c.id AS case_id, d.outcome,
   count(a.id) AS total_claims, count(r.id) AS reviewed,
   count(CASE WHEN r.decision='Follow up' THEN 1 END) AS pending_followup
 FROM cases c LEFT JOIN conclusions d ON d.cid=c.id
 LEFT JOIN claims a ON a.cid=c.id AND a.archived=0
 LEFT JOIN reviews r ON r.claim=a.id AND r.valid=1
 {where}
 GROUP BY c.id,d.outcome
"""

def progress(row):
    if row['outcome']:return 'final'
    if row['pending_followup']:return 'followup'
    if not row['total_claims']:return 'newCase'
    if row['reviewed']==row['total_claims']:return 'ready'
    return 'open'

def dossier(cid):
    c=get('cases',cid)
    summary=rows(PROGRESS.format(where='WHERE c.id=?'),cid)[0]
    c['stage']=progress(summary)
    c['conclusion']=next(iter(rows('SELECT * FROM conclusions WHERE cid=?',cid)),None)
    c['files']=rows("""SELECT f.id,name,sha,device,linked,correction,skipped,archived,
        coalesce(classification,'UNKNOWN') AS classification, coalesce(provenance,'') AS provenance,
        length(content) AS size,
        (SELECT count(*) FROM events WHERE fid=f.id) AS total FROM files f WHERE cid=? ORDER BY id""",cid)
    checks={row['fid']:row for row in rows('SELECT checks.* FROM checks JOIN files ON files.id=checks.fid WHERE files.cid=?',cid)}
    failed=set()
    for f in c['files']:
        check=checks.get(f['id'])
        if check:
            f['verified']=check['actual']==f['sha']
            f['checked']=check['checked']
            if not f['verified']:failed.add(f['id'])
    claims=c['claims']=rows("SELECT * FROM claims WHERE cid=? ORDER BY id",cid)
    events=c['events']=[]
    undated=c['undated']=[]
    for r in rows("""SELECT events.id,fid,linked,correction,data FROM events JOIN files ON fid=files.id
                     WHERE files.cid=? AND files.archived=0""",cid):
        r.update(json.loads(r.pop('data')))
        if 'source' not in r:
            enrich(r)
            r['source']=r['detail'].split(': ',1)[0] if r['type']=='Message' and ': ' in r['detail'] else ''
        if r['time'] is None:
            r['failed']=r['fid'] in failed
            undated.append(r)
            continue
        r['stamp']=(datetime.fromisoformat(r['time'])+timedelta(seconds=r['correction'])).isoformat(timespec='milliseconds' if '.' in r['time'] else 'seconds')
        if r['fid'] in failed:r['failed']=True
        if r.get('lat') is not None and not r.get('derived') and r['type'].lower() in ('gps','location'):
            named=city(r['location'])
            if named and distance((r['lat'],r['lon']),named[:2])>50+(r.get('accuracy') or 0)/1000:
                r['inconsistent']=True
        events.append(r)
    from cdr import resolve_sites
    resolve_sites(events,undated)
    for r in events:
        r['results']={str(a['id']):compare(a,r) for a in claims if not a['archived']}
    annotate(events)
    from pin_lookup import add_references
    add_references(claims,events)
    events.sort(key=lambda x:x['stamp'])
    from audio_evidence import preview_audio
    preview_audio(events,undated,compare)
    grouped={f['id']:[] for f in c['files']}
    for e in events:grouped[e['fid']].append(e)
    for f in c['files']:
        items=grouped[f['id']]
        if not items:continue
        def unique(key):
            return list(dict.fromkeys(e[key] for e in items if e.get(key)))[:5]
        f['brief']=dict(start=items[0]['stamp'],end=items[-1]['stamp'],sources=unique('source'),
            types=list(dict.fromkeys(display_type(e) for e in items))[:5],
            places=list(dict.fromkeys(e['location'] for e in items if e['location'] and not e.get('mentioned')))[:6],
            mentions=list(dict.fromkeys(v for e in items for v in e.get('entities',{}).get('place',[])))[:6],
            pins=sum(e['lat'] is not None for e in items),
            conflicts=sum('conflict' in e['results'].values() for e in items))
    for f in c['files']:
        f['detected']=[]
    file_by_id={f['id']:f for f in c['files']}
    for e in events+undated:
        kinds=file_by_id[e['fid']]['detected']
        kind='CDR' if e.get('cdr') else 'Wi-Fi / DHCP' if e.get('wifi') else display_type(e)
        if len(kinds)<6 and kind not in kinds:
            kinds.append(kind)
    if any(e.get('wifi') for e in events):
        from wifi import correlate_wifi
        c['wifiSummary'] = correlate_wifi(events)
    else:
        c['wifiSummary'] = None
    c['reviews']=rows("SELECT * FROM reviews WHERE cid=? ORDER BY id DESC",cid)
    for a in claims:
        results=[e['results'].get(str(a['id'])) for e in events]
        a['conflicts']=results.count('conflict')
        a['supports']=results.count('support')
        a['status']='conflict' if a['conflicts'] else 'support' if a['supports'] else 'unknown'
        a['review']=next((r for r in c['reviews'] if r['claim']==a['id'] and r['valid']),None)
    c['audit']=rows("SELECT * FROM audit WHERE cid=? ORDER BY id DESC",cid)
    return c

def remove_case(case):
    cid=case['id']
    expected=f"SK-{case['incident'][:4]}-{cid:03d}"
    if field('confirmation')!=expected:
        raise ValueError('Enter the exact case ID to confirm removal.')
    # Keep only the retired number. The enclosing transaction rolls back on failure.
    db().execute('INSERT INTO retired_cases(cid) VALUES(?)',(cid,))
    for table in ('checks','events'):
        db().execute(f'DELETE FROM {table} WHERE fid IN (SELECT id FROM files WHERE cid=?)',(cid,))
    for table in ('reviews','claims','files','conclusions','audit'):
        db().execute(f'DELETE FROM {table} WHERE cid=?',(cid,))
    db().execute('DELETE FROM cases WHERE id=? AND archived=?',(cid,DELETED))


def field(key,required=True):
    v=request.form.get(key,'').strip()
    if required and not v: raise ValueError(f"Enter {key}.")
    if len(v)>4000: raise ValueError('Field exceeds 4,000 characters.')
    return v

def register(app,extract):
    app.config['DATABASE']=os.environ.get('SATYAKHOJ_DB',str(Path(app.root_path)/'satyakhoj.sqlite3'))
    @app.teardown_appcontext
    def close_db(err):
        conn=g.pop('db',None)
        if conn: conn.close()

    with app.app_context(),db():
        db().executescript(SCHEMA)
        if not app.config.get("POSTGRES_URL"):
            cols={r['name'] for r in db().execute('PRAGMA table_info(files)')}
            if 'classification' not in cols:
                db().execute("ALTER TABLE files ADD COLUMN classification TEXT DEFAULT 'UNKNOWN'")
            if 'provenance' not in cols:
                db().execute("ALTER TABLE files ADD COLUMN provenance TEXT DEFAULT ''")

    @app.errorhandler(ValueError)
    def bad(err):return jsonify(error=str(err)),400

    if app.config.get("POSTGRES_URL"):
        from psycopg.errors import UniqueViolation
        app.register_error_handler(UniqueViolation, lambda err: duplicate(err))

    @app.errorhandler(sqlite3.IntegrityError)
    def duplicate(err):return jsonify(error='Duplicate evidence. The entire import was cancelled.'),409

    @app.get('/api/cases')
    def cases():
        items=rows(f"""SELECT c.*,p.*,p.total_claims AS claims,
          (SELECT count(*) FROM files WHERE cid=c.id AND archived=0) AS files,
          (SELECT max(created) FROM audit WHERE cid=c.id) AS modified
          FROM cases c JOIN ({PROGRESS.format(where='')}) p ON p.case_id=c.id ORDER BY c.id DESC""")
        for item in items:item['stage']=progress(item)
        return items

    @app.post('/api/cases')
    def create():
        zone=int(field('zone'))
        if not -720<=zone<=840: raise ValueError('Invalid time zone')
        with db():
            # Existing SQLite installations can reuse a deleted highest row ID.
            # PostgreSQL already has a sequence, so let it allocate the ID.
            sql="INSERT INTO cases(title,subject,incident,zone,officer,reference) VALUES(?,?,?,?,?,?)"
            if not current_app.config.get('POSTGRES_URL'):
                sql="""INSERT INTO cases(id,title,subject,incident,zone,officer,reference)
                       SELECT COALESCE(MAX(id),0)+1,?,?,?,?,?,?
                       FROM (SELECT id FROM cases UNION ALL SELECT cid AS id FROM retired_cases)"""
            cid=insert_id(sql,
              (field('title'),field('subject'),datetime.strptime(field('incident'),'%Y-%m-%d').date().isoformat(),zone,field('officer'),field('reference',False)))
            log(cid,field('officer'),'Case registered',field('title'))
        return dossier(cid),201

    @app.get('/api/places')
    def lookup():
        return dict(regions=regions,results=search(request.args.get('q',''),request.args.get('region','')))

    @app.before_request
    def protect_deleted():
        cid = (request.view_args or {}).get('cid')
        if cid is not None and request.endpoint != 'change' and get('cases',cid)['archived'] == DELETED:
            abort(404)

    @app.get('/api/cases/<int:cid>')
    def read(cid):
        db().execute('BEGIN')
        return dossier(cid)

    @app.get('/api/cases/<int:cid>/original/<int:fid>')
    def original(cid,fid):
        f=get('files',fid,cid)
        return send_file(io.BytesIO(f['content']),mimetype='application/octet-stream',download_name=f['name'],as_attachment=True)

    @app.get('/api/cases/<int:cid>/audio/<int:fid>')
    def play_audio(cid,fid):
        from audio_evidence import MIME
        f=get('files',fid,cid)
        mime=MIME.get(f['name'].rsplit('.',1)[-1].lower())
        if not mime or f['archived']:
            abort(404)
        if hashlib.sha256(f['content']).hexdigest()!=f['sha']:
            abort(409)
        return send_file(io.BytesIO(f['content']),mimetype=mime,conditional=True)

    @app.post('/api/cases/<int:cid>/extract')
    def extract_claims(cid):
        from intelligence import split_claims
        return split_claims(field('text'),get('cases',cid)['incident'])

    @app.post('/api/cases/<int:cid>/ask')
    def ask_case(cid):
        from investigate import ask
        db().execute("BEGIN")
        case=dossier(cid)
        db().commit()
        return ask(case,field('query'))

    @app.post('/api/cases/<int:cid>/scan')
    def read_image(cid):
        from investigate import scan
        get('cases',cid)
        if 'image' not in request.files:raise ValueError("Choose an image.")
        upload=request.files['image']
        data=upload.read()
        return scan(data,upload.filename,request.form.get('auto')=='1',get('cases',cid)['zone'])

    @app.get('/api/cases/<int:cid>/signals')
    def signals(cid):
        from intelligence import leads
        db().execute('BEGIN')
        case=dossier(cid)
        db().commit()
        return leads(case)

    @app.post('/api/cases/<int:cid>/search')
    def semantic_search(cid):
        from intelligence import search_case
        db().execute('BEGIN')
        case=dossier(cid)
        db().commit()
        return dict(ids=search_case(case,field('query')),revision=case['revision'],limited=len(case['events'])>1000)

    @app.post('/api/cases/<int:cid>/<action>')
    def change(cid,action):
        if action=='import':
            current=get('cases',cid)
            if current['archived'] or rows('SELECT cid FROM conclusions WHERE cid=?',cid):
                raise ValueError('Reopen the case before importing evidence.')
            if int(field('revision'))!=current['revision']:
                return jsonify(error='Case changed. Reload before importing.'),409
            try:
                prepared=prepare_import(current,request.files.getlist('files'),request.form,extract)
            except DuplicateEvidence:
                return duplicate(None)
        if action=='transcribe':
            from investigate import image_record
            if 'image' not in request.files:raise ValueError("Choose an image.")
            upload=request.files['image']
            name=upload.filename
            data=upload.read()
            parsed=image_record(name,data,request.form)
        with db():
            db().execute('BEGIN IMMEDIATE')
            c=get('cases',cid)
            if int(field('revision'))!=c['revision']:
                return jsonify(error='Case changed in another window. Reload before saving.'),409
            if action == 'removeCase':
                if c['archived'] != DELETED:
                    raise ValueError('Only deleted cases can be removed.')
                remove_case(c)
                return jsonify(removed=cid)
            if c['archived'] == DELETED:
                if action != 'restoreCase':
                    raise ValueError('Restore this case from Deleted cases first.')
                db().execute("UPDATE cases SET archived=? WHERE id=?", (ACTIVE, cid))
                log(cid,c['officer'],'Case restored from deleted cases',c['title'])
                return dossier(cid)
            if action == 'restoreCase':
                raise ValueError('This case is not deleted.')
            if c['archived'] and action!='archive':raise ValueError('Restore the archived case before editing.')
            actor=c['officer']
            summary=rows(PROGRESS.format(where='WHERE c.id=?'),cid)[0]
            if summary['outcome'] and action not in ('reopen','verify','verifyAll'):
                raise ValueError('Reopen the case in Review case before making changes.')
            if action=='finalize':
                if progress(summary)!='ready':
                    raise ValueError('Review each statement and resolve follow-ups first.')
                if rows('SELECT f.id FROM files f JOIN checks k ON k.fid=f.id WHERE f.cid=? AND f.archived=0 AND k.actual<>f.sha',cid):
                    raise ValueError('Resolve failed evidence checks before finalizing.')
                outcome=field('outcome')
                if outcome not in OUTCOMES:raise ValueError('Select a conclusion.')
                note=field('note')
                reviewer=field('reviewer')
                if len(note)>2000 or len(reviewer)>100:raise ValueError('Shorten the reviewer name or note.')
                db().execute('INSERT INTO conclusions(cid,outcome,note,reviewer,created) VALUES(?,?,?,?,?)',
                             (cid,outcome,note,reviewer,now()))
                log(cid,actor,'Case finalized',f'{outcome} · {reviewer} · {note}')
            elif action=='reopen':
                if not summary['outcome']:raise ValueError('This case is already open.')
                db().execute('DELETE FROM conclusions WHERE cid=?',(cid,))
                log(cid,actor,'Case reopened',field('reason'))
            elif action=='deleteCase':
                db().execute("UPDATE cases SET archived=? WHERE id=?", (DELETED, cid))
                log(cid,actor,'Case moved to deleted cases',c['title'])
                return jsonify(deleted=cid)
            elif action=='archive':
                db().execute("UPDATE cases SET archived=1-archived WHERE id=?",(cid,))
                log(cid,actor,'Case restored' if c['archived'] else 'Case archived',c['title'])
            elif action=='edit':
                db().execute("UPDATE cases SET title=?,officer=?,reference=? WHERE id=?",(field('title'),field('officer'),field('reference',False),cid))
                log(cid,actor,'Case amended',field('title')+' · '+field('officer'))
            elif action=='batch':
                batch=json.loads(field('count'))
                if type(batch)!=int or not 1<=batch<=10:
                    raise ValueError('Confirm one to ten claims.')
                for i in range(batch):
                    def value(key,required=True):
                        return field(f'{i}_{key}',required)
                    start,end=[datetime.fromisoformat(value(k)) for k in ('start','end')]
                    kind=value('kind')
                    if start.tzinfo or end.tzinfo or start>=end or kind not in ('At location','Outgoing call','No outgoing calls'):
                        raise ValueError(f'Check claim {i+1}. The end must follow the start.')
                    body=value('body')
                    db().execute("INSERT INTO claims(cid,body,kind,place,start,\"end\",ref) VALUES(?,?,?,?,?,?,?)",
                        (cid,body,kind,value('place') if kind=='At location' else '',start.isoformat(),end.isoformat(),field('ref',False)))
                    log(cid,actor,'Statement confirmed',body)
            elif action=='audioNote':
                eid=int(field('id'))
                row=db().execute('''SELECT e.data,f.name,f.sha,f.content FROM events e JOIN files f ON e.fid=f.id
                   WHERE e.id=? AND f.cid=? AND f.archived=0''',(eid,cid)).fetchone()
                if not row:
                    abort(404)
                event=json.loads(row['data'])
                if not event.get('audio') or hashlib.sha256(row['content']).hexdigest()!=row['sha']:
                    raise ValueError('Check the original recording before annotating.')
                note=field('note',False)
                if len(note)>1000:
                    raise ValueError('Use up to 1,000 characters.')
                event['audio'].update(note=note,bookmark=field('bookmark')=='1')
                db().execute('UPDATE events SET data=? WHERE id=?',(json.dumps(event),eid))
                log(cid,actor,'Audio annotation saved',row['name']+' · '+event['ref'])
            elif action=='claim':
                start,end=[datetime.fromisoformat(field(k)) for k in ('start','end')]
                kind=field('kind')
                if start.tzinfo or end.tzinfo or start>=end or kind not in ('At location','Outgoing call','No outgoing calls'):
                    raise ValueError('Select a valid claim and an end after the start.')
                body=field('body')
                reference=field('ref',False)
                if field('audioEvent',False):
                    eid=int(field('audioEvent'))
                    row=db().execute('''SELECT e.data,e.fid,f.name,f.sha,f.content FROM events e JOIN files f ON e.fid=f.id
                        WHERE e.id=? AND f.cid=? AND f.archived=0 AND f.linked=1''',(eid,cid)).fetchone()
                    if not row or hashlib.sha256(row['content']).hexdigest()!=row['sha']:
                        raise ValueError('Check the recording and subject link.')
                    segment=json.loads(row['data'])
                    if not segment.get('audio') or not segment['raw']:
                        raise ValueError('Select a transcript segment.')
                    reference=f"F-{row['fid']:02} · {row['name']} · {segment['ref']} · E-{eid}"
                db().execute("INSERT INTO claims(cid,body,kind,place,start,\"end\",ref) VALUES(?,?,?,?,?,?,?)",
                   (cid,body,kind,field('place',kind=='At location'),start.isoformat(),end.isoformat(),reference))
                log(cid,actor,'Statement recorded',body)
            elif action=='transcribe':
                cls=field('classification',False).upper() or 'UNKNOWN'
                prov=field('provenance',False)
                store_file(c,name,data,field('device',False) or name,int(field('linked')=='1'),parsed,cls,prov)
                log(cid,actor,'Image transcription confirmed',name)
            elif action=='import':
                cls=field('classification',False).upper() or 'UNKNOWN'
                prov=field('provenance',False)
                for name,data,parsed,reviewed in prepared:
                    device=field('device',False) or name
                    fid,total=store_file(c,name,data,device,int(field('linked')=='1'),parsed,cls,prov)
                    if reviewed:
                        log(cid,actor,'Image transcription confirmed',name)
                    log(cid,actor,'Evidence registered',f'{name} · {total} records · {cls} · '+device)
            elif action in ('verifyAll','verify'):
                scope='cid=? AND archived=0' if action=='verifyAll' else 'cid=? AND id=?'
                args=(cid,) if action=='verifyAll' else (cid,int(field('id')))
                results=[]
                for f in db().execute('SELECT id,name,content,sha FROM files WHERE '+scope,args):
                    digest=hashlib.sha256(f['content']).hexdigest()
                    db().execute('INSERT INTO checks VALUES(?,?,?) ON CONFLICT(fid) DO UPDATE SET checked=excluded.checked,actual=excluded.actual',(f['id'],now(),digest))
                    ok=digest==f['sha']
                    results.append(ok)
                    log(cid,actor,'Hash matched' if ok else 'HASH MISMATCH',f"F-{f['id']:02} · {f['name']}")
                if not results:raise ValueError('No files to verify.')
                if not all(results):
                    if summary['outcome']:
                        db().execute('DELETE FROM conclusions WHERE cid=?',(cid,))
                        log(cid,actor,'Case reopened','Evidence integrity check failed')
                    db().execute('UPDATE reviews SET valid=0 WHERE cid=?',(cid,))
                if action=='verifyAll':
                    log(cid,actor,'Integrity check',f'{sum(results)} of {len(results)} files matched')
            elif action in ('clock','attribute','toggleFile'):
                f=get('files',int(field('id')),cid)
                if action=='clock':
                    delta=int(field('correction'))
                    if abs(delta)>86400:raise ValueError('Maximum correction is one day.')
                    db().execute("UPDATE files SET correction=? WHERE id=?",(delta,f['id']))
                    log(cid,actor,'Clock adjusted',f"{f['name']} · {f['correction']} s → {delta} s · "+field('reason'))
                elif action=='attribute':
                    linked=int(field('linked')=='1')
                    db().execute("UPDATE files SET linked=?,device=? WHERE id=?",(linked,field('device'),f['id']))
                    log(cid,actor,'Attribution updated',f['name']+' · '+field('device')+(' linked · ' if linked else ' unlinked · ')+field('reason'))
                else:
                    db().execute("UPDATE files SET archived=1-archived WHERE id=?",(f['id'],))
                    log(cid,actor,'Evidence restored' if f['archived'] else 'Evidence archived',f['name'])
            elif action in ('toggleClaim','review'):
                a=get('claims',int(field('id')),cid)
                db().execute("UPDATE reviews SET valid=0 WHERE claim=?",(a['id'],))
                if action=='review':
                    decision=field('decision')
                    if decision not in ('Reviewed','Follow up','Disputed') or a['archived']:raise ValueError('Invalid review')
                    actor=g.user
                    note=field('note',required=False)
                    db().execute("INSERT INTO reviews(cid,claim,decision,note,reviewer,created) VALUES(?,?,?,?,?,?)",
                      (cid,a['id'],decision,note,actor,now()))
                    log(cid,actor,'Review · '+decision,f"S-{a['id']:02}" + (" · "+note if note else ""))
                else:
                    db().execute("UPDATE claims SET archived=1-archived WHERE id=?",(a['id'],))
                    log(cid,actor,'Statement restored' if a['archived'] else 'Statement archived',a['body'])
            else:abort(404)
            if action in ('clock','import','transcribe','toggleFile','attribute'):
                db().execute("UPDATE reviews SET valid=0 WHERE cid=?",(cid,))
            result=dossier(cid)
        return result
