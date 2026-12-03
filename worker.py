import signal, threading
from core import *
from twitch import execute,periodic_validate,TwitchError
stop=threading.Event()
def recover():
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        for e in c.execute("SELECT id,kind FROM events WHERE status='Running'").fetchall():
            if e['kind']=='message':
                c.execute("UPDATE events SET status='Failed',detail='Interrupted; delivery unknown; not resent' WHERE id=?",(e['id'],)); log(c,e['id'],'Failed','Interrupted; delivery unknown')
            else: c.execute("UPDATE events SET status='Scheduled',next=? WHERE id=?",(time.time(),e['id']))
def tick():
    now=time.time()
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); grace=get(c,'grace',30)
        for e in c.execute("SELECT id FROM events WHERE status='Scheduled' AND due<?",(now-grace,)).fetchall():
            c.execute("UPDATE events SET status='Failed',detail='Missed execution window' WHERE id=?",(e['id'],)); log(c,e['id'],'Failed','Missed execution window')
        e=c.execute("SELECT * FROM events WHERE status='Scheduled' AND next<=? ORDER BY due,id LIMIT 1",(now,)).fetchone()
        if not e: return False
        c.execute("UPDATE events SET status='Running',attempts=attempts+1 WHERE id=?",(e['id'],)); log(c,e['id'],'Running')
    try: status=execute(e); result='Completed'; detail='Confirmed by Twitch'; delay=0
    except TwitchError as x:
        status=x.status; detail=str(x); delay=max(x.delay,2**(e['attempts']+1)); result='Scheduled' if x.retry and not (e['kind']=='message' and x.ambiguous) and e['attempts']<3 and time.time()+delay<=e['due']+grace else 'Failed'
    except Exception: status=None; result='Failed'; detail='Unexpected failure; delivery unknown'; delay=0
    with db() as c:
        c.execute('UPDATE events SET status=?,detail=?,next=? WHERE id=?',(result,detail,time.time()+delay,e['id'])); log(c,e['id'],result,detail,status)
    return True
def main():
    init(); lock=open(ROOT/'worker.lock','a+b'); lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
    try:
        if os.name=='nt': import msvcrt; msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else: import fcntl; fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError: raise SystemExit('Worker already running')
    recover()
    for s in (signal.SIGINT,signal.SIGTERM,*([signal.SIGBREAK] if hasattr(signal,"SIGBREAK") else [])): signal.signal(s,lambda *_:stop.set())
    # Validate immediately; subsequent checks only when due.
    def maintain():
        first=True
        while not stop.is_set():
            try: periodic_validate(force=first)
            except Exception: pass
            first=False; stop.wait(30)
    threading.Thread(target=maintain,daemon=True).start()
    last=0
    while not stop.is_set():
        if time.time()-last>=1:
            with db() as c: put(c,'heartbeat',time.time())
            last=time.time()
        if not tick(): stop.wait(.15)
    lock.close()
if __name__=='__main__': main()
