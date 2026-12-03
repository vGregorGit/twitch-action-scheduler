import subprocess,sys,time,signal,os,webbrowser
from core import *
def main():
    init(); lock=open(ROOT/'launcher.lock','a+b'); lock.write(b'0'); lock.flush(); lock.seek(0)
    try:
        if os.name=='nt': import msvcrt; msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else: import fcntl; fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError: raise SystemExit('Already running')
    flag=ROOT/'stop.request'; flag.unlink(missing_ok=True); children=[]
    try:
        for name in ('app.py','worker.py'):
            children.append(subprocess.Popen([sys.executable,str(Path(__file__).parent/name)],creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0))
        time.sleep(1)
        if all(p.poll() is None for p in children): webbrowser.open('http://localhost:5000')
        while not flag.exists() and all(p.poll() is None for p in children): time.sleep(.25)
    except KeyboardInterrupt: pass
    finally:
        for p in children:
            if p.poll() is None:
                if os.name=='nt': p.send_signal(signal.CTRL_BREAK_EVENT)
                else: p.terminate()
        for p in children:
            try: p.wait(timeout=30)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        flag.unlink(missing_ok=True); lock.close()
if __name__=='__main__': main()
