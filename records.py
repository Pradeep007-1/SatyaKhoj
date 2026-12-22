"""Shared case store and reproducible comparisons. All writes run under a case revision lock."""
import io, os, json, sqlite3, hashlib, csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
    except Exception as e:
        raise ValueError(f"{name} has no readable dated records, uses an unsupported format or exceeds 5,000 records.") from e
    return store_file(c,name,data,device,linked,parsed)

def store_file(c,name,data,device,linked,parsed):
    fid=insert_id("""INSERT INTO files(cid,name,sha,content,device,linked,skipped)
        VALUES(?,?,?,?,?,?,?)""",(c['id'],name,parsed['sha'],data,device,linked,json.dumps([parsed['skip'],parsed['errors']])))
    db().executemany("INSERT INTO events(fid,data) VALUES(?,?)",[(fid,json.dumps(e)) for e in parsed['events']])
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
    c['files']=rows("""SELECT f.id,name,sha,device,linked,correction,skipped,archived,length(content) AS size,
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
    for r in rows("""SELECT events.id,fid,linked,correction,data FROM events JOIN files ON fid=files.id
                     WHERE files.cid=? AND files.archived=0""",cid):
        r.update(json.loads(r.pop('data')))
        if 'source' not in r:
            enrich(r)
            r['source']=r['detail'].split(': ',1)[0] if r['type']=='Message' and ': ' in r['detail'] else ''
        r['stamp']=(datetime.fromisoformat(r['time'])+timedelta(seconds=r['correction'])).isoformat(timespec='seconds')
        if r['fid'] in failed:r['failed']=True
        if r.get('lat') is not None and not r.get('derived') and r['type'].lower() in ('gps','location'):
            named=city(r['location'])
            if named and distance((r['lat'],r['lon']),named[:2])>50+(r.get('accuracy') or 0)/1000:
                r['inconsistent']=True
        r['results']={str(a['id']):compare(a,r) for a in claims if not a['archived']}
        events.append(r)
    annotate(events)
    from pin_lookup import add_references
    add_references(claims,events)
    events.sort(key=lambda x:x['stamp'])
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


def seed(extract):
    cid=insert_id("""INSERT INTO cases(title,subject,incident,zone,officer,reference,sample)
    VALUES('Harbour Road warehouse theft','Rohan Mehra','2026-12-18',330,'Ananya Rao','FIR 248/2026',1)""")
    c=get('cases',cid)
    log(cid,c['officer'],'Sample case registered',c['title'])
    for n,(body,kind,place,start,end) in enumerate([
        ('I was at Lakeview Apartments from 8 pm until 10 pm.','At location','Lakeview Apartments','20:00','22:00'),
        ('I did not make any calls between 9 pm and 10 pm.','No outgoing calls','','21:00','22:00'),
        ('I was at Lakeview Apartments from 7 pm to 8 pm.','At location','Lakeview Apartments','19:00','20:00'),
        ('I stayed at home from 11 pm to midnight.','At location','Lakeview Apartments','23:00','00:00')]):
        db().execute("INSERT INTO claims(cid,body,kind,place,start,\"end\",ref) VALUES(?,?,?,?,?,?,?)",
          (cid,body,kind,place,'2026-12-18T'+start+':00',('2026-12-18T' if n<3 else '2026-12-19T')+end+':00',f'Interview A · p. {n+1}'))
    log(cid,c['officer'],'Statements recorded','4 claims from Interview A')
    data={
     'location_history.csv':[
     '19:34:00,GPS,Lakeview Apartments,Device position',
     '20:05:00,GPS,Lakeview Apartments,Device position',
     '20:23:18,GPS,Civic Square,Device position',
     '20:42:16,GPS,Harbour Road,Device position',
     '21:08:41,GPS,East Wharf,Device position',
     '21:37:05,GPS,Central Market,Device position',
     '21:54:00,GPS,Lakeview Apartments,Device position'],
     'network_log.csv':['19:05:03,Wi-Fi,Lakeview Apartments,Connected to LV-4B','19:55:00,Wi-Fi,Lakeview Apartments,Session active','21:56:18,Wi-Fi,Lakeview Apartments,Reconnected to LV-4B'],
     'call_detail.csv':['20:12:04,Incoming call,,Received · 3 min 11 s','21:14:07,Outgoing call,,Dialled · 2 min 34 s','21:32:11,Incoming call,,Missed call'],
     'messages.txt':['18/12/2026, 19:31 - Rohan: Just got home','18/12/2026, 20:31 - Neel: Are you coming?','18/12/2026, 21:02 - Rohan: Will call you','18/12/2026, 21:55 - Neel: Okay'],
     'card_payments.csv':['20:40:00,Receipt,Harbour Road,Parking fee · INR 60','21:34:00,Receipt,Central Market,Card payment · INR 340']}
    for name,lines in data.items():
        text='\n'.join(lines) if name.endswith('txt') else 'timestamp,type,location,detail\n'+'\n'.join('2026-12-18 '+v for v in lines)
        card=name.startswith('card')
        save_file(extract,c,name,text.encode(),'Card •• 4082' if card else 'Handset 01',int(not card))
        log(cid,c['officer'],'Evidence registered',name)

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
        db().execute("BEGIN IMMEDIATE")
        if not rows("SELECT id FROM cases UNION ALL SELECT cid FROM retired_cases LIMIT 1"):seed(extract)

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
        if request.form.get('auto')=='1' and upload.filename.lower().endswith(('.jpg','.jpeg')):
            try:
                parsed=extract(upload.filename,data,get('cases',cid)['zone'])
                return dict(photo=True,stamp=parsed['events'][0]['time'])
            except (ValueError,OSError,SyntaxError):
                pass
        return scan(data)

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
        if action=='transcribe':
            from investigate import image_record
            if 'image' not in request.files:raise ValueError("Choose an image.")
            upload=request.files['image']
            name=upload.filename.replace(chr(92),'/').split('/')[-1]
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
            elif action=='claim':
                start,end=[datetime.fromisoformat(field(k)) for k in ('start','end')]
                kind=field('kind')
                if start.tzinfo or end.tzinfo or start>=end or kind not in ('At location','Outgoing call','No outgoing calls'):
                    raise ValueError('Select a valid claim and an end after the start.')
                body=field('body')
                db().execute("INSERT INTO claims(cid,body,kind,place,start,\"end\",ref) VALUES(?,?,?,?,?,?,?)",
                   (cid,body,kind,field('place',kind=='At location'),start.isoformat(),end.isoformat(),field('ref',False)))
                log(cid,actor,'Statement recorded',body)
            elif action=='transcribe':
                store_file(c,name,data,field('device',False) or name,int(field('linked')=='1'),parsed)
                log(cid,actor,'Image transcription confirmed',name)
            elif action=='import':
                uploads=request.files.getlist('files')
                if not uploads:raise ValueError('Select a file.')
                for index,upload in enumerate(uploads):
                    name=upload.filename.replace('\\','/').split('/')[-1]
                    device=field('device',False) or name
                    prefix=f'image{index}_'
                    linked=int(field('linked')=='1')
                    if prefix+'digest' in request.form:
                        from investigate import image_record
                        form={key[len(prefix):]:value for key,value in request.form.items() if key.startswith(prefix)}
                        data=upload.read()
                        parsed=image_record(name,data,form)
                        fid,total=store_file(c,name,data,device,linked,parsed)
                        log(cid,actor,'Image transcription confirmed',name)
                    else:
                        fid,total=save_file(extract,c,name,upload.read(),device,linked)
                    log(cid,actor,'Evidence registered',f'{name} · {total} events · '+device)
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
            if action in ('clock','import','toggleFile','attribute'):
                db().execute("UPDATE reviews SET valid=0 WHERE cid=?",(cid,))
            result=dossier(cid)
        return result
