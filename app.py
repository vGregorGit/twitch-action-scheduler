import hmac, mimetypes
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs,urlencode
from core import *
from twitch import exchange,helix,TwitchError
BASE=Path(__file__).parent
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass # OAuth codes never logged
    def reply(self,status,data,ctype='application/json',headers=None):
        if ctype=='application/json': data=json.dumps(data).encode()
        elif isinstance(data,str): data=data.encode()
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def redirect(self,path='/'): self.reply(303,b'','text/plain',{'Location':path})
    def do_GET(self): self.handle_request(False)
    def do_POST(self): self.handle_request(True)
    def handle_request(self,post):
        if self.headers.get('Host') not in ('localhost:5000','127.0.0.1:5000'): return self.reply(403,{'error':'Invalid host'})
        path=urlparse(self.path).path; q=parse_qs(urlparse(self.path).query)
        try:
            if post:
                with db() as c: csrf=get(c,'csrf')
                if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),csrf): return self.reply(403,{'error':'CSRF check failed'})
                n=int(self.headers.get('Content-Length',0));
                if not 0<n<=16384: raise ValueError('Invalid request size')
                p=json.loads(self.rfile.read(n))
                return self.mutate(path,p)
            if path in ('/','/static/style.css','/static/app.js'):
                f=BASE/('templates/index.html' if path=='/' else path[1:]); return self.reply(200,f.read_bytes(),mimetypes.guess_type(f)[0] or 'text/plain')
            if path=='/api/state':
                with db() as c:
                    a=unseal(get(c,'auth')); cfg=unseal(get(c,'credentials')); events=[dict(r) for r in c.execute('SELECT * FROM events ORDER BY due,id')]; logs=[dict(r) for r in c.execute('SELECT * FROM logs ORDER BY id DESC LIMIT 300')]
                    for e in events: e['when']=format_local(e['due'])
                    return self.reply(200,dict(csrf=get(c,'csrf'),account=a['login'] if a else None,account_id=a['user'] if a else None,client_id=cfg['id'] if cfg else '',grace=get(c,'grace',30),worker=time.time()-get(c,'heartbeat',0)<15,events=events,logs=logs))
            if path=='/api/categories':
                query=q.get('q',[''])[0].strip()[:100]
                if not query: return self.reply(200,[])
                data,_=helix('GET','/search/categories',params={'query':query,'first':20}); return self.reply(200,[{'id':x['id'],'name':x['name']} for x in data.get('data',[])])
            if path=='/oauth/callback':
                with db() as c:
                    c.execute('BEGIN IMMEDIATE'); state=get(c,'oauth_state'); cfg=unseal(get(c,'credentials')); put(c,'oauth_state',None)
                if not state or time.time()-state['at']>600 or not hmac.compare_digest(q.get('state',[''])[0],state['value']): raise ValueError('Invalid or expired OAuth state')
                if 'error' in q: raise ValueError('Authorization denied')
                a=exchange(q['code'][0],cfg['id'],cfg['secret'])
                with db() as c:
                    c.execute('BEGIN IMMEDIATE')
                    if unseal(get(c,'credentials'))!=cfg: raise ValueError('Credentials changed during authorization')
                    put(c,'auth',seal(a)); log(c,None,'Connected','Twitch account authorized')
                return self.redirect()
            self.reply(404,{'error':'Not found'})
        except (ValueError,KeyError,TypeError) as e: self.reply(400,{'error':str(e)[:200]})
        except TwitchError as e: self.reply(502,{'error':str(e)})
        except Exception: self.reply(500,{'error':'Internal error; check local configuration'})
    def mutate(self,path,p):
        with db() as c:
            c.execute('BEGIN IMMEDIATE'); a=unseal(get(c,'auth'))
            if path=='/api/settings':
                grace=int(p['grace']); client=str(p.get('client_id','')).strip(); secret=str(p.get('secret','')).strip(); old=unseal(get(c,'credentials')) or {}
                if not 1<=grace<=3600: raise ValueError('Grace must be 1–3600 seconds')
                if client!=old.get('id') or secret:
                    if not client or not (secret or (client==old.get('id') and old.get('secret'))): raise ValueError('Client ID and Secret required')
                    put(c,'credentials',seal({'id':client,'secret':secret or old['secret']})); put(c,'auth',None); put(c,'oauth_state',None)
                put(c,'grace',grace)
            elif path=='/api/connect':
                cfg=unseal(get(c,'credentials'))
                if not cfg: raise ValueError('Save credentials first')
                state=secrets.token_urlsafe(32); put(c,'oauth_state',{'value':state,'at':time.time()}); c.commit(); return self.reply(200,{'url':'https://id.twitch.tv/oauth2/authorize?'+urlencode({'client_id':cfg['id'],'redirect_uri':REDIRECT,'response_type':'code','scope':' '.join(sorted(SCOPES)),'state':state,'force_verify':'true'})})
            elif path=='/api/disconnect': put(c,'auth',None); put(c,'oauth_state',None); log(c,None,'Disconnected','Local session removed')
            elif path=='/api/event':
                if not a: raise ValueError('Connect Twitch first')
                k,v,l,d=event_input(p)
                if p.get('id'):
                    r=c.execute("UPDATE events SET kind=?,value=?,label=?,due=?,next=?,attempts=0,detail='' WHERE id=? AND status='Scheduled' AND account=?",(k,v,l,d,d,int(p['id']),a['user']))
                    if not r.rowcount: raise ValueError('Event is no longer editable')
                else: c.execute('INSERT INTO events(kind,value,label,account,due,next,created) VALUES (?,?,?,?,?,?,?)',(k,v,l,a['user'],d,d,time.time()))
            elif path=='/api/cancel':
                r=c.execute("UPDATE events SET status='Cancelled',detail='Cancelled by user' WHERE id=? AND status='Scheduled'",(int(p['id']),))
                if not r.rowcount: raise ValueError('Event is no longer scheduled')
                log(c,int(p['id']),'Cancelled')
            elif path=='/api/delete':
                r=c.execute("DELETE FROM events WHERE id=? AND status NOT IN ('Running','Scheduled')",(int(p['id']),))
                if not r.rowcount: raise ValueError('Cancel scheduled events before deleting')
            else: return self.reply(404,{'error':'Not found'})
        self.reply(200,{'ok':True})
if __name__=='__main__':
    import signal
    def quit_server(*_): raise KeyboardInterrupt
    if hasattr(signal,'SIGBREAK'): signal.signal(signal.SIGBREAK,quit_server)
    with ThreadingHTTPServer(('127.0.0.1',5000),Handler) as server:
        init()
        try: server.serve_forever()
        except KeyboardInterrupt: pass
