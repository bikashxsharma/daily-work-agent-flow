"""Authenticated loopback dashboard; the scheduler is a separate process.

The public static shell contains no runtime data. The fragment token never enters
HTTP access logs; JavaScript sends it as a bearer header on every data request.
"""
import argparse
import fcntl
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError, HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from orchestration.engine import Engine, identity
from orchestration.memory import sanitize

ASSETS = Path(__file__).with_name('dashboard_assets')
TASK_FIELDS = ('id','title','repo','repo_id','workflow','request','base_commit','base_ref','created','updated',
               'status','phase','retry_count','findings','verification','plan','spec','approval','mr_url',
               'checkpoint','current_branch','worktree','branch','queue_id','queue_item_id','queue_source',
               'priority','approval_history','pending_decisions','memory','metrics','started','worker_id','cleaned','pushed_head')
PUBLIC_EVENTS = {'intake','created','task_created','state','status','phase','checkpoint','plan','approval',
                 'awaiting_approval','implement','implementation','validation','review','findings',
                 'correction','completed','blocked','failed','cancelled','paused','resumed','queued',
                 'started','worker_started','worker_finished','worker_exited','interrupted','control',
                 'instructions','published','mr_created','memory','queue','notification','execution_started','execution_finished','control_requested','control_applied','execution_error','scheduler_error','state_changed','tool_activity','files_changed','worker_error','memory_retrieved','validation_finished','git_committed','git_pushed'}


def clean(value):
    if isinstance(value,str): return sanitize(value)
    if isinstance(value,list): return [clean(v) for v in value]
    if isinstance(value,dict): return {str(k):clean(v) for k,v in value.items()}
    return value


def _state(home):
    path=Path(home)/'dashboard.json'
    try:
        data=json.loads(path.read_text())
        if data.get('host')!='127.0.0.1' or type(data.get('port')) is not int or not isinstance(data.get('token'),str): return None
        return data
    except (OSError,ValueError): return None


def _request(state,path,method='GET',body=None):
    origin=f"http://127.0.0.1:{state['port']}"
    headers={'Authorization':'Bearer '+state['token'],'Origin':origin,'X-Daily-Work-Token':state['token'],'Content-Type':'application/json'}
    data=None if body is None else json.dumps(body).encode()
    with urlopen(Request(origin+path,data=data,headers=headers,method=method),timeout=2) as response:
        return json.load(response)


def dashboard_status(home):
    state=_state(home)
    if state:
        try:
            result=_request(state,'/api/health')
            if result.get('instance')==state.get('instance'):
                return {'running':True,'pid':state['pid'],'port':state['port'],'url':f"http://127.0.0.1:{state['port']}/#token={state['token']}"}
        except (OSError,ValueError,URLError): pass
    return {'running':False}


def dashboard_start(home,port=47831):
    engine=Engine(home);home=engine.store.home
    if type(port) is not int or not 1<=port<=65535: raise ValueError('Dashboard port must be between 1 and 65535')
    with (home/'dashboard-start.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        status=dashboard_status(home)
        if status['running']:
            if status['port']!=port: raise ValueError(f"Dashboard already uses port {status['port']}; restart to change it")
            return status
        with (home/'dashboard.log').open('a') as log:
            process=subprocess.Popen([sys.executable,'-m','orchestration.dashboard','--serve','--home',str(home),'--port',str(port)],cwd=Path(__file__).resolve().parents[1],stdout=log,stderr=log,start_new_session=True)
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            status=dashboard_status(home)
            if status['running']: return status
            if process.poll() is not None: raise ValueError('Dashboard could not start; port may be occupied. Inspect '+str(home/'dashboard.log')+'. No unrelated process was stopped.')
            time.sleep(.1)
        raise ValueError('Dashboard startup timed out; inspect '+str(home/'dashboard.log'))


def dashboard_stop(home):
    state=_state(home)
    if not dashboard_status(home)['running']: return {'running':False}
    _request(state,'/api/shutdown','POST',{})
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        if not dashboard_status(home)['running']: return {'running':False}
        time.sleep(.1)
    raise ValueError('Dashboard is still shutting down; scheduler workers are unaffected')


def dashboard_restart(home,port=47831):
    dashboard_stop(home)
    return dashboard_start(home,port)


class Dashboard:
    def __init__(self,home,port=47831,service=None,queues=None):
        self.engine=Engine(home);self.home=self.engine.store.home
        if service is None:
            from orchestration.service import Service
            service=Service(self.home)
        if queues is None:
            from orchestration.queue import QueueManager
            queues=QueueManager(self.engine)
        self.service,self.queues=service,queues
        self.token=secrets.token_urlsafe(32);self.instance=secrets.token_hex(16)
        self.lock=(self.home/'dashboard.lock').open('a')
        try: fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close();raise ValueError('Dashboard already running for this installation') from None
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def reply(self,status,payload,content_type='application/json'):
                data=json.dumps(payload).encode() if content_type=='application/json' else payload
                self.send_response(status)
                self.send_header('Content-Type',content_type)
                self.send_header('Content-Length',str(len(data)))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                self.end_headers();self.wfile.write(data)
            def guard(self,mutation=False):
                expected=f'127.0.0.1:{owner.port}'
                if self.headers.get('Host')!=expected: self.reply(403,{'error':'Invalid Host'});return False
                origin=self.headers.get('Origin')
                if origin is not None and origin!='http://'+expected: self.reply(403,{'error':'Cross-origin request rejected'});return False
                token=self.headers.get('Authorization','')
                if not hmac.compare_digest(token,'Bearer '+owner.token): self.reply(401,{'error':'Dashboard authentication required. Open the URL returned by work dashboard.'});return False
                if mutation and (origin!='http://'+expected or not hmac.compare_digest(self.headers.get('X-Daily-Work-Token',''),owner.token)):
                    self.reply(403,{'error':'CSRF protection rejected request'});return False
                return True
            def do_GET(self):
                path=urlsplit(self.path).path
                if path in ('/','/app.js','/style.css'):
                    if self.headers.get('Host')!=f'127.0.0.1:{owner.port}': self.reply(403,{'error':'Invalid Host'});return
                    file,kind={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}[path]
                    self.reply(200,(ASSETS/file).read_bytes(),kind);return
                if not self.guard():return
                try:
                    if path=='/api/health':result={'instance':owner.instance}
                    elif path=='/api/overview':result=owner.overview()
                    elif path.startswith('/api/tasks/'):
                        bits=path.split('/');tid=bits[3]
                        result=owner.changes(tid) if len(bits)==5 and bits[4]=='changes' else owner.task(tid) if len(bits)==4 else None
                        if result is None:raise ValueError('Unknown task endpoint')
                    else:self.reply(404,{'error':'Not found'});return
                    self.reply(200,clean(result))
                except (ValueError,OSError,subprocess.SubprocessError) as exc:self.reply(400,{'error':sanitize(str(exc))})
            def do_POST(self):
                if not self.guard(True):return
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=65536:raise ValueError('Request body must be 1–65536 bytes')
                    if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('JSON required')
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict):raise ValueError('JSON object required')
                    path=urlsplit(self.path).path
                    if path=='/api/shutdown':
                        self.reply(200,{'stopping':True});threading.Thread(target=owner.http.shutdown,daemon=True).start();return
                    if path=='/api/queues':
                        if not isinstance(data.get('path'),str):raise ValueError('Markdown path required')
                        owner.validate_queue_path(data['path'])
                        result=owner.queues.register(data['path'],project=data.get('project'),sync=False,watch=False)
                        owner.service.start()
                    elif path.startswith('/api/queues/'):
                        qid=path.split('/')[3];action=data.get('action')
                        if action=='refresh':result=owner.queues.refresh(qid)
                        elif action in ('pause','resume','stop','retry'):result=owner.queues.control(qid,action)
                        elif action in ('priority','accept_revision','reject_revision'):result=owner.queues.control(qid,action,item_key=data.get('item_key'),priority=data.get('priority'))
                        else:raise ValueError('Unsupported queue action')
                        if action=='retry':
                            for task_id in result.get('retry_task_ids',[]):owner.service.action(task_id,'retry')
                        if action in ('resume','retry','refresh','accept_revision'):owner.service.start()
                    elif path.startswith('/api/tasks/') and path.endswith('/actions'):
                        tid=path.split('/')[3];task=owner.engine.store.get(tid)
                        if task['id']!=tid:raise ValueError('Exact task ID required')
                        action=data.get('action')
                        if action not in owner.service.task_actions(task):raise ValueError('Action is not valid for this task state; refresh the dashboard')
                        text=data.get('text','');phase=data.get('phase')
                        if not isinstance(text,str) or len(text)>16000 or (phase is not None and not isinstance(phase,str)):raise ValueError('Invalid instructions or phase')
                        owner.service.action(tid,action,text=text,phase=phase)
                        result=owner.task(tid)
                        owner.service.start()
                    else:self.reply(404,{'error':'Not found'});return
                    self.reply(200,clean(result))
                except (ValueError,OSError,subprocess.SubprocessError) as exc:self.reply(400,{'error':sanitize(str(exc))})
            def do_OPTIONS(self):self.reply(403,{'error':'Cross-origin requests are disabled'})
        try:self.http=ThreadingHTTPServer(('127.0.0.1',port),Handler)
        except OSError as exc:
            self.lock.close();raise ValueError(f'Cannot bind dashboard port {port}: {sanitize(str(exc))}. No process was stopped.') from None
        self.port=self.http.server_address[1]
        state={'host':'127.0.0.1','port':self.port,'pid':os.getpid(),'token':self.token,'instance':self.instance}
        temp=self.home/('dashboard-'+self.instance+'.tmp')
        with temp.open('x') as stream:json.dump(state,stream)
        temp.chmod(0o600);temp.replace(self.home/'dashboard.json')
    def validate_queue_path(self,value):
        raw=Path(value).expanduser().absolute()
        if any(p.is_symlink() for p in (raw,*raw.parents)):raise ValueError('Queue path must not use symlinks')
        path=raw.resolve()
        config=self.engine.config
        roots=[Path(p).expanduser().resolve() for p in config.get('queue_roots',[])]
        for entry in config.get('projects',{}).values():
            value=(entry.get('path') or entry.get('repo')) if isinstance(entry,dict) else entry
            if isinstance(value,str):roots.append(Path(value).expanduser().resolve())
        if not any(path.is_relative_to(root) for root in roots):
            raise ValueError('Dashboard registration requires a configured queue_roots location or trusted project path')
        return path
    def overview(self):
        tasks=self.engine.store.tasks()
        return {'tasks':[{k:t.get(k) for k in TASK_FIELDS if k not in ('request','spec','plan','memory','metrics','verification','findings')} for t in tasks],
                'scheduler':self.service.status(),'queues':self.queues.list(),'updated':time.time()}
    def task(self,tid):
        task=self.engine.store.get(tid)
        if task['id']!=tid:raise ValueError('Exact task ID required')
        with self.engine.store.connect() as db:
            kinds=sorted(PUBLIC_EVENTS)
            rows=db.execute('SELECT id,task_id,created,kind,message FROM events WHERE task_id=? AND kind IN ('+','.join('?' for _ in kinds)+') ORDER BY id DESC LIMIT 200',(tid,*kinds)).fetchall()
        events=[dict(zip(('id','task_id','created','kind','message'),row)) for row in reversed(rows)]
        metrics=[{k:m.get(k) for k in ('role','seconds','usage','session_id','model') if k in m} for m in task.get('metrics',[])]
        return {'task':{**{k:task.get(k) for k in TASK_FIELDS if k!='metrics'},'metrics':metrics},'events':events,'actions':self.service.task_actions(task)}
    def changes(self,tid):
        task=self.engine.store.get(tid)
        if task['id']!=tid:raise ValueError('Exact task ID required')
        root=Path(task['worktree'])
        if not root.is_dir() or identity(root)!=task['repo_id']:raise ValueError('Task worktree is missing or repository identity changed')
        prefix=['git','-c','core.hooksPath=/dev/null','-C',str(root)]
        def git_read(*args):return subprocess.check_output(prefix+list(args),timeout=10).decode('utf-8','replace')
        base=task['base_commit']
        if not isinstance(base,str) or not __import__('re').fullmatch('[0-9a-f]{40,64}',base):raise ValueError('Invalid base commit')
        diff=git_read('diff','--no-ext-diff','--no-textconv','--binary',base,'--')
        stats=git_read('diff','--no-ext-diff','--no-textconv','--numstat',base,'--')
        untracked=git_read('ls-files','--others','--exclude-standard','-z').split('\0')
        files=[]
        for name in untracked:
            if not name:continue
            p=root/name
            if p.is_symlink():text='[Symlink content is not followed]'
            elif not p.is_file() or p.stat().st_size>100000:text='[Binary or large file; inspect in worktree]'
            else:
                raw=p.read_bytes();text=raw.decode('utf-8','replace') if b'\0' not in raw else '[Binary file]'
            files.append({'path':name,'content':sanitize(text)})
            if len(files)>=100:break
        return {'diff':sanitize(diff[:300000]),'statistics':sanitize(stats[:50000]),'untracked':files,'truncated':len(diff)>300000,'worktree':str(root)}
    def serve(self):
        try:self.http.serve_forever(poll_interval=.2)
        finally:self.close()
    def close(self):
        self.http.server_close()
        state=_state(self.home)
        if state and state.get('instance')==self.instance:(self.home/'dashboard.json').unlink(missing_ok=True)
        self.lock.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--serve',action='store_true');parser.add_argument('--home',type=Path,required=True);parser.add_argument('--port',type=int,default=47831)
    args=parser.parse_args()
    try:Dashboard(args.home,args.port).serve()
    except (ValueError,OSError) as exc:sys.exit(str(exc))
