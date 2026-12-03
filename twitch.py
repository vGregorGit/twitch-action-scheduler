import requests,time
from core import *
ID='https://id.twitch.tv/oauth2'; API='https://api.twitch.tv/helix'
class TwitchError(Exception):
    def __init__(self,msg,status=None,retry=False,ambiguous=False,delay=0): super().__init__(msg); self.status=status; self.retry=retry; self.ambiguous=ambiguous; self.delay=delay

def request(method,url,**kw):
    try: r=requests.request(method,url,timeout=(3,8),allow_redirects=False,**kw)
    except requests.ConnectTimeout: raise TwitchError('Connection timeout',retry=True)
    except requests.RequestException: raise TwitchError('Network failure; delivery may be unknown',retry=True,ambiguous=True)
    if not 200<=r.status_code<300:
        delay=0
        if r.status_code==429:
            try: delay=max(0,float(r.headers.get('Ratelimit-Reset',0))-time.time())
            except ValueError: pass
        raise TwitchError('Twitch HTTP '+str(r.status_code),r.status_code,r.status_code==429 or r.status_code>=500,r.status_code>=500,delay)
    try: return r.json() if r.content else {},r.status_code
    except ValueError: raise TwitchError('Invalid Twitch response',r.status_code,True,True)
def validate(token): return request('GET',ID+'/validate',headers={'Authorization':'OAuth '+token})[0]
def check_identity(info,client,account=None):
    if info.get('client_id')!=client or not info.get('user_id') or not SCOPES.issubset(info.get('scopes',[])) or (account and info['user_id']!=account): raise TwitchError('Account or required scopes invalid')
def exchange(code,client,secret):
    t=request('POST',ID+'/token',data=dict(client_id=client,client_secret=secret,code=code,grant_type='authorization_code',redirect_uri=REDIRECT))[0]
    info=validate(t['access_token']); check_identity(info,client); return dict(access=t['access_token'],refresh=t['refresh_token'],user=info['user_id'],login=info['login'],validated=time.time())
def refresh(old):
    # SQLite serializes refresh across processes; no simultaneous refresh rotation.
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); a=unseal(get(c,'auth')); cfg=unseal(get(c,'credentials'))
        if not a or not cfg or a['user']!=old['user']: raise TwitchError('Reconnect Twitch')
        if a['access']!=old['access']: return a
        try:
            t=request('POST',ID+'/token',data=dict(client_id=cfg['id'],client_secret=cfg['secret'],grant_type='refresh_token',refresh_token=a['refresh']))[0]
            info=validate(t['access_token']); check_identity(info,cfg['id'],a['user'])
        except TwitchError as e:
            if not e.retry: put(c,'auth',None); log(c,None,'Disconnected','Reconnect required',e.status); c.commit()
            raise
        a.update(access=t['access_token'],refresh=t['refresh_token'],validated=time.time()); put(c,'auth',seal(a)); return a
def account():
    with db() as c: a=unseal(get(c,'auth')); cfg=unseal(get(c,'credentials'))
    if not a or not cfg: raise TwitchError('Connect Twitch first')
    return a,cfg
def helix(method,path,expected=None,**kw):
    a,cfg=account()
    if expected and a['user']!=expected: raise TwitchError('Scheduled account differs from connected account')
    def call(a): return request(method,API+path,headers={'Authorization':'Bearer '+a['access'],'Client-Id':cfg['id']},**kw)
    try: return call(a)
    except TwitchError as e:
        if e.status!=401: raise
        return call(refresh(a))
def periodic_validate(force=False):
    a,cfg=account()
    if not force and time.time()-a['validated']<3600: return
    try:
        info=validate(a['access']); check_identity(info,cfg['id'],a['user'])
    except TwitchError as e:
        if e.status==401: refresh(a); return
        raise
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); current=unseal(get(c,'auth'))
        if current and current['access']==a['access']: current['validated']=time.time(); put(c,'auth',seal(current))
def execute(e):
    u=e['account']; k=e['kind']
    if k=='message':
        data,status=helix('POST','/chat/messages',expected=u,json={'broadcaster_id':u,'sender_id':u,'message':e['value']})
        results=data.get('data',[])
        if not results: raise TwitchError('Missing chat delivery confirmation',status,ambiguous=True)
        if not results[0].get('is_sent'): raise TwitchError('Twitch declined chat message',status)
        return status
    return helix('PATCH','/channels',expected=u,params={'broadcaster_id':u},json={('title' if k=='title' else 'game_id'):e['value']})[1]
