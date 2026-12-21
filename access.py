"""One local account per installation. Sessions can be revoked independently."""
import os
import hashlib
import secrets
import time
from flask import request, g, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from records import db

COOKIE = 'satyakhoj_session'
LIFETIME = 8 * 3600

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def valid_password(p):
    return 12 <= len(p) <= 256 and bool(p.strip())

def issue(name, now):
    token = secrets.token_urlsafe(32)
    db().execute('DELETE FROM sessions WHERE expires<=? OR id=?',(now,g.token))
    db().execute('INSERT INTO sessions VALUES(?,?)',(digest(token),now+LIFETIME))
    reply=jsonify(user=name,expires=now+LIFETIME)
    reply.set_cookie(COOKIE,token,max_age=LIFETIME,secure=bool(os.environ.get('DATABASE_URL')),httponly=True,samesite='Strict',path='/')
    return reply

def register_access(app):
    @app.before_request
    def require_account():
        if request.endpoint=='static':
            return
        g.user=None
        g.expires=0
        g.token=digest(request.cookies.get(COOKIE,''))
        row=db().execute('SELECT username,expires FROM sessions,account WHERE sessions.id=? AND expires>?',
                         (g.token,time.time())).fetchone()
        if row:
            g.user,g.expires=row['username'],row['expires']
        elif not db().execute("SELECT 1 FROM account").fetchone():
            if app.config.get("POSTGRES_URL"):
                return jsonify(error="Workspace unavailable."),503
            row=db().execute("SELECT name FROM profile WHERE id=1").fetchone()
            name=os.environ.get("USERNAME","").strip()
            g.user=row['name'] if row else (name.title() if name.isupper() else name) or "Investigator"
        if not g.user and request.endpoint not in ('index','session_status','account_setup','sign_in','sign_out'):
            return jsonify(error='Please sign in.'),401

    @app.post('/auth/profile')
    def profile():
        name=" ".join(request.form.get("name","").split())
        if not 1<=len(name)<=60 or not name.isprintable():
            return jsonify(error="Enter a name of up to 60 characters."),400
        with db():
            db().execute("BEGIN IMMEDIATE")
            if db().execute("SELECT 1 FROM account").fetchone():
                return jsonify(error="This workspace uses a sign-in account."),409
            db().execute("INSERT INTO profile VALUES(1,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name",(name,))
        return jsonify(user=name,expires=0)

    @app.get('/auth/session')
    def session_status():
        return jsonify(app='SatyaKhoj',setup=db().execute('SELECT 1 FROM account').fetchone() is None,
                       user=g.user,expires=g.expires)

    @app.post('/auth/setup')
    def account_setup():
        username=request.form.get('username','').strip()
        password=request.form.get('password','')
        if not 2<=len(username)<=60 or not username.isprintable():
            return jsonify(error='Use 2–60 characters for your username.'),400
        if not valid_password(password):
            return jsonify(error='Choose a password of 12–256 characters.'),400
        with db():
            db().execute('BEGIN IMMEDIATE')
            if db().execute('SELECT 1 FROM account').fetchone():
                return jsonify(error='An account already exists. Reload to sign in.'),409
            db().execute('INSERT INTO account(id,username,password_hash) VALUES(1,?,?)',
                         (username,generate_password_hash(password,method='scrypt')))
            return issue(username,int(time.time()))

    @app.post('/auth/login')
    @app.post('/auth/password')
    def sign_in():
        change=request.path=='/auth/password'
        if change and not g.expires:
            return jsonify(error='Please sign in.'),401
        with db():
            db().execute('BEGIN IMMEDIATE')
            account=db().execute('SELECT * FROM account').fetchone()
            if not account:
                return jsonify(error='Create your account first.'),400
            now=int(time.time())
            if account['retry_after']>now:
                return jsonify(error='Too many attempts. Try again in a minute.'),429
            name=g.user if change else request.form.get('username','').strip()
            pwd=request.form.get('password','')
            ok=len(pwd)<=256 and check_password_hash(account['password_hash'],pwd)
            if not ok or name.casefold()!=account['username'].casefold():
                attempts=account['attempts']+1
                db().execute('UPDATE account SET attempts=?,retry_after=?',
                    (attempts%5, now+60 if attempts>=5 else 0))
                return jsonify(error='Incorrect username or password.'),401
            if change:
                new=request.form.get('newPassword','')
                if not valid_password(new) or new==pwd:
                    return jsonify(error='Choose a different password of 12–256 characters.'),400
                db().execute('UPDATE account SET password_hash=?',(generate_password_hash(new,method='scrypt'),))
                db().execute('DELETE FROM sessions')
            db().execute('UPDATE account SET attempts=0,retry_after=0')
            return issue(account['username'],now)

    @app.post('/auth/logout')
    def sign_out():
        with db():
            db().execute('DELETE FROM sessions WHERE id=?',(g.token,))
        reply=jsonify(user=None)
        reply.delete_cookie(COOKIE,path='/',secure=bool(os.environ.get('DATABASE_URL')),httponly=True,samesite='Strict')
        return reply
