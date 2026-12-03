import os, sqlite3, time, json, secrets
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from cryptography.fernet import Fernet
ROOT=Path(os.environ.get('SCHEDULER_DATA',Path(__file__).parent/'data'))
SCOPES={'user:write:chat','channel:manage:broadcast'}
REDIRECT='http://localhost:5000/oauth/callback'
@contextmanager
def db():
    ROOT.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(ROOT/'scheduler.sqlite',timeout=15); c.row_factory=sqlite3.Row
    try:
        c.execute('PRAGMA busy_timeout=15000'); yield c; c.commit()
    except BaseException: c.rollback(); raise
    finally: c.close()
def init():
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT NOT NULL); CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,value TEXT NOT NULL,label TEXT NOT NULL,account TEXT NOT NULL,due REAL NOT NULL,next REAL NOT NULL,status TEXT NOT NULL DEFAULT 'Scheduled',attempts INTEGER NOT NULL DEFAULT 0,detail TEXT DEFAULT '',created REAL NOT NULL); CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,event_id INTEGER,at REAL NOT NULL,result TEXT NOT NULL,http INTEGER,detail TEXT NOT NULL); CREATE INDEX IF NOT EXISTS event_due ON events(status,next);''')
    key=ROOT/'key';
    try:
        fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as f: f.write(Fernet.generate_key())
    except FileExistsError: pass
    with db() as c:
        c.execute('INSERT OR IGNORE INTO settings VALUES (?,?)',('csrf',secrets.token_urlsafe(32)))
def get(c,k,default=None):
    r=c.execute('SELECT v FROM settings WHERE k=?',(k,)).fetchone(); return json.loads(r[0]) if r and k!='csrf' else (r[0] if r else default)
def put(c,k,v): c.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(k,json.dumps(v)))
def seal(v): return Fernet((ROOT/'key').read_bytes()).encrypt(json.dumps(v).encode()).decode()
def unseal(v): return json.loads(Fernet((ROOT/'key').read_bytes()).decrypt(v.encode())) if v else None
def log(c,e,result,detail='',http=None): c.execute('INSERT INTO logs(event_id,at,result,http,detail) VALUES (?,?,?,?,?)',(e,time.time(),result,http,detail))
def parse_local(s,fold=None):
    d=datetime.fromisoformat(s)
    if d.tzinfo or 'T' not in s: raise ValueError('Local date and time required')
    z=ZoneInfo('Europe/Berlin'); valid=[]
    for f in (0,1):
        t=d.replace(tzinfo=z,fold=f).timestamp()
        if datetime.fromtimestamp(t,z).replace(tzinfo=None)==d and t not in valid: valid.append(t)
    if not valid: raise ValueError('This local time does not exist (DST).')
    if len(valid)==2 and fold not in (0,1): raise ValueError('Ambiguous DST time: choose first or second occurrence.')
    return valid[fold or 0] if len(valid)==2 else valid[0]
def format_local(t): return datetime.fromtimestamp(t,ZoneInfo('Europe/Berlin')).strftime('%Y-%m-%dT%H:%M:%S')
def event_input(p):
    kind=p.get('kind'); value=str(p.get('value','')).strip(); label=value
    if kind not in ('message','title','game'): raise ValueError('Invalid event type')
    if not value or len(value)>{'message':500,'title':140,'game':30}[kind]: raise ValueError('Invalid text length')
    if kind=='game':
        if not value.isascii() or not value.isdigit(): raise ValueError('Select a category')
        label=str(p.get('label','')).strip()[:200] or value
    due=parse_local(p['when'],p.get('fold'))
    if due<=time.time(): raise ValueError('Choose a future time')
    return kind,value,label,due
