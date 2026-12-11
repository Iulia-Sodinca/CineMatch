"""Server-only feedback. Public release counters are isolated from development data."""
import hashlib
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
import requests


def visitor_key(value):
    try:
        ident=uuid.UUID(str(value))
        if ident.version!=4: return None
        return hashlib.sha256(('cinematch-browser:'+str(ident)).encode()).hexdigest()
    except (ValueError,TypeError,AttributeError): return None


def now(): return datetime.now(timezone.utc).isoformat()


def valid_rating(value):
    if type(value) is not int or not 1<=value<=5: raise ValueError('Choose a rating from 1 to 5.')
    return value


SCHEMA='''
CREATE TABLE IF NOT EXISTS visitors (visitor_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, app_rating INTEGER CHECK(app_rating BETWEEN 1 AND 5));
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, visitor_id TEXT NOT NULL REFERENCES visitors(visitor_id), created_at TEXT NOT NULL, UNIQUE(id,visitor_id));
CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, visitor_id TEXT NOT NULL, created_at TEXT NOT NULL, rating INTEGER CHECK(rating BETWEEN 1 AND 5), FOREIGN KEY(session_id,visitor_id) REFERENCES sessions(id,visitor_id));
CREATE INDEX IF NOT EXISTS requests_visitor ON requests(visitor_id);
'''

class Store:
    def __init__(self,path='data/public_feedback.sqlite3',url='',key=''):
        self.path=str(path); self.url=url.rstrip('/'); self.key=key
        if bool(url)!=bool(key): raise ValueError('Configure both Supabase URL and key.')
        if self.url and not self.url.startswith('https://'): raise ValueError('Supabase must use HTTPS.')
        if not self.url:
            Path(path).parent.mkdir(parents=True,exist_ok=True)
            with self.connect() as c: c.executescript(SCHEMA)
    def connect(self):
        c=sqlite3.connect(self.path,timeout=15); c.execute('PRAGMA foreign_keys=ON'); return c
    def api(self,method,table,params=None,payload=None,prefer='return=representation'):
        headers={'apikey':self.key,'Prefer':prefer}
        if not self.key.startswith('sb_secret_'): headers['Authorization']='Bearer '+self.key
        r=requests.request(method,self.url+'/rest/v1/'+table,params=params,json=payload,headers=headers,timeout=15)
        r.raise_for_status(); return r.json() if r.content else None
    def register(self,visitor,session):
        t=now()
        if self.url:
            self.api('POST','rpc/cm_register',payload={'p_visitor':visitor,'p_session':session})
        else:
            with self.connect() as c:
                c.execute('INSERT OR IGNORE INTO visitors(visitor_id,created_at) VALUES(?,?)',(visitor,t))
                c.execute('INSERT OR IGNORE INTO sessions(id,visitor_id,created_at) VALUES(?,?,?)',(session,visitor,t))
                if not c.execute('SELECT 1 FROM sessions WHERE id=? AND visitor_id=?',(session,visitor)).fetchone(): raise ValueError('Invalid session')
    def record(self,event,visitor,session):
        if self.url:
            self.api('POST','cm_public_requests',payload={'id':event,'visitor_id':visitor,'session_id':session},prefer='resolution=ignore-duplicates,return=minimal')
        else:
            with self.connect() as c: c.execute('INSERT OR IGNORE INTO requests(id,visitor_id,session_id,created_at) VALUES(?,?,?,?)',(event,visitor,session,now()))
    def profile(self,visitor):
        if self.url:
            rows=self.api('GET','cm_public_visitors',{'select':'app_rating','visitor_id':'eq.'+visitor}) or []
            used=self.api('GET','cm_public_requests',{'select':'id','visitor_id':'eq.'+visitor,'limit':1}) or []
            return {'rating':rows[0]['app_rating'] if rows else None,'used':bool(used)}
        with self.connect() as c:
            row=c.execute('SELECT app_rating FROM visitors WHERE visitor_id=?',(visitor,)).fetchone()
            used=c.execute('SELECT 1 FROM requests WHERE visitor_id=? LIMIT 1',(visitor,)).fetchone()
            return {'rating':row[0] if row else None,'used':bool(used)}
    def rate_request(self,event,visitor,rating):
        valid_rating(rating)
        if self.url:
            rows=self.api('PATCH','cm_public_requests',{'id':'eq.'+event,'visitor_id':'eq.'+visitor},{'rating':rating})
            if not rows or len(rows)!=1: raise ValueError('Request not found')
        else:
            with self.connect() as c:
                if c.execute('UPDATE requests SET rating=? WHERE id=? AND visitor_id=?',(rating,event,visitor)).rowcount!=1: raise ValueError('Request not found')
    def rate_app(self,visitor,rating):
        valid_rating(rating)
        if self.url:
            self.api('POST','rpc/cm_rate_app',payload={'p_visitor':visitor,'p_rating':rating})
        else:
            with self.connect() as c:
                if c.execute('UPDATE visitors SET app_rating=? WHERE visitor_id=? AND EXISTS(SELECT 1 FROM requests WHERE visitor_id=?)',(rating,visitor,visitor)).rowcount!=1: raise ValueError('Try a recommendation before rating the app.')
    def stats(self):
        if self.url: return self.api('POST','rpc/cm_public_stats',payload={})
        with self.connect() as c:
            a=c.execute('SELECT COUNT(*),COUNT(app_rating),AVG(app_rating) FROM visitors').fetchone()
            b=c.execute('SELECT COUNT(*),COUNT(DISTINCT visitor_id),COUNT(rating),AVG(rating),COUNT(DISTINCT CASE WHEN rating IS NOT NULL THEN visitor_id END) FROM requests').fetchone()
            sessions=c.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
            distribution=lambda table,col: {str(k):v for k,v in c.execute(f'SELECT {col},COUNT(*) FROM {table} WHERE {col} IS NOT NULL GROUP BY {col}')}
            daily=[dict(day=day,requests=n,active_users=u) for day,n,u in c.execute('SELECT substr(created_at,1,10),COUNT(*),COUNT(DISTINCT visitor_id) FROM requests GROUP BY 1 ORDER BY 1')]
            return dict(visitors=a[0],app_ratings=a[1],app_average=a[2],sessions=sessions,requests=b[0],active_users=b[1],request_ratings=b[2],request_average=b[3],request_raters=b[4],app_distribution=distribution('visitors','app_rating'),request_distribution=distribution('requests','rating'),daily=daily)
