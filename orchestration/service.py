"""One local scheduler; all managed execution shares durable jobs and process leases."""
from contextlib import contextmanager
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from orchestration.engine import Engine, Store, snapshot
from orchestration.memory import sanitize

class CapacityError(ValueError):
    pass

class CheckpointStop(Exception):
    pass


def _locked(path):
    with Path(path).open('a') as stream:
        try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return True
        return False


def max_workers(store):
    path=store.home/'config.json'
    config=json.loads(path.read_text()) if path.exists() else {}
    limit=config.get('max_workers',3)
    if type(limit) is not int or not 1<=limit<=16:raise ValueError('max_workers must be an integer from 1 to 16')
    return limit


def active_runs(store):
    with store.connect() as db:
        rows=db.execute("SELECT id,data FROM runs WHERE state='active'").fetchall()
        active=[]
        for rid,raw in rows:
            record=json.loads(raw)
            if _locked(store.home/('run-'+rid+'.lock')):active.append(record)
            else:
                db.execute("UPDATE runs SET state='interrupted' WHERE id=?",(rid,))
        return active


@contextmanager
def execution_lease(store, task, resources=()):
    """Lock inheritance keeps orphaned model children counted after parent death."""
    with (store.home/'allocation.lock').open('a') as allocation:
        fcntl.flock(allocation,fcntl.LOCK_EX)
        active=active_runs(store)
        required=set(resources)|{'worktree:'+task['worktree']}
        if len(active)>=max_workers(store):raise CapacityError('All global execution slots are occupied; enqueue or retry later')
        if any(required.intersection(r.get('resources',[])) for r in active):raise CapacityError('Task conflicts with an active workspace or exclusive resource')
        rid=uuid.uuid4().hex
        stream=(store.home/('run-'+rid+'.lock')).open('a')
        fcntl.flock(stream,fcntl.LOCK_EX)
        os.set_inheritable(stream.fileno(),True)
        record={'id':rid,'task_id':task['id'],'pid':os.getpid(),'started':time.time(),'resources':sorted(required)}
        with store.connect() as db:db.execute('INSERT INTO runs(id,state,data) VALUES(?,?,?)',(rid,'active',json.dumps(record)))
    store.event(task['id'],'execution_started','Execution slot acquired',record)
    try:yield record
    finally:
        stream.close()
        # Inherited locks may still be held by a subprocess after interruption.
        retained=_locked(store.home/('run-'+rid+'.lock'))
        if not retained:
            with store.connect() as db:db.execute("UPDATE runs SET state='finished' WHERE id=?",(rid,))
        store.event(task['id'],'execution_finished','Subprocess still holds execution slot' if retained else 'Execution slot released at checkpoint')


def claim_plan_resources(store,task):
    """Conservatively serialize explicit source paths named by investigated plans."""
    import re
    candidates=re.findall(r'(?<![A-Za-z0-9_])(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+',task.get('plan',''))
    resources=set()
    root=Path(task['worktree']).resolve()
    for value in candidates[:128]:
        path=(root/value).resolve()
        if path.is_relative_to(root) and path.exists():resources.add('file:'+task['repo_id']+':'+str(path.relative_to(root)))
    if not resources:return
    with (store.home/'allocation.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        active=active_runs(store)
        own=next((r for r in active if r['task_id']==task['id']),None)
        if own is None:raise ValueError('Execution lease missing')
        if any(resources.intersection(r.get('resources',[])) for r in active if r['id']!=own['id']):
            raise CapacityError('Investigated plan overlaps files in an active task')
        own['resources']=sorted(set(own['resources'])|resources)
        with store.connect() as db:db.execute('UPDATE runs SET data=? WHERE id=?',(json.dumps(own),own['id']))


def checkpoint(engine,task):
    """Consume operator controls only between complete engine operations."""
    with engine.store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute('SELECT id,action,text FROM controls WHERE task_id=? AND consumed=0 ORDER BY id',(task['id'],)).fetchall()
        if rows:db.executemany('UPDATE controls SET consumed=1 WHERE id=?',[(r[0],) for r in rows])
    stop=None
    for _,action,text in rows:
        if action in ('instructions','request_changes','select_phase'):
            task.setdefault('instructions',[]).append({'text':sanitize(text),'created':time.time(),'action':action})
            if task.get('mr_url'):task['publication_dirty']=True
            task['request']+='\nAdditional user instruction: '+sanitize(text)
            task['approval']=None;task['plan']='';task['phase']='plan';task['retries_exhausted']=False;task['retry_count']=0
            task['reviewed_hash']=None;task['validated_hash']=None
            if task['workflow'] not in ('INVESTIGATION','REVIEW'):task['workflow']='FEATURE'
            task['checkpoint']='Instructions received; scope must be replanned before continuing'
            if stop!='cancelled':stop='replanning'
        elif action=='pause' and stop!='cancelled':stop='paused'
        elif action=='cancel':stop='cancelled'
    if stop:
        engine.save(task,stop)
        engine.store.event(task['id'],'control_applied',task['checkpoint'] if stop=='replanning' else 'Task '+stop+' at a safe checkpoint')
        raise CheckpointStop(stop)


class Service:
    def __init__(self,home):
        self.engine=Engine(home);self.store=self.engine.store;self.children=[];self.daemon=None;self.last_maintenance=0
    def events(self,task_id=None,after=0,limit=200):return self.store.events(task_id,after,limit)
    def status(self):
        if self.daemon is not None:self.daemon.poll()
        running=_locked(self.store.home/'scheduler.lock')
        state_path=self.store.home/'scheduler.json'
        state=json.loads(state_path.read_text()) if state_path.exists() else {}
        with self.store.connect() as db:
            pending=db.execute("SELECT count(*) FROM jobs WHERE state='pending'").fetchone()[0]
        active=active_runs(self.store)
        return {'running':running,'pid':state.get('pid') if running else None,'max_workers':max_workers(self.store),'active':active,'available_slots':max(0,max_workers(self.store)-len(active)),'queued_jobs':pending}
    def start(self):
        with (self.store.home/'scheduler-start.lock').open('a') as startup_lock:
            fcntl.flock(startup_lock,fcntl.LOCK_EX)
            if self.status()['running']:return self.status()
            with self.store.connect() as db:db.execute("INSERT OR REPLACE INTO service_settings VALUES('stop','false')")
            log=(self.store.home/'scheduler.log').open('a')
            try:
                self.daemon=subprocess.Popen([sys.executable,'-m','orchestration.service','serve','--home',str(self.store.home)],cwd=Path(__file__).resolve().parents[1],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,close_fds=True)
            finally:log.close()
            for _ in range(50):
                if self.status()['running']:return self.status()
                time.sleep(.1)
            raise ValueError('Scheduler did not start; inspect private scheduler.log')
    def stop(self):
        # No PID-directed signals: an unrelated process can never be killed.
        with self.store.connect() as db:db.execute("INSERT OR REPLACE INTO service_settings VALUES('stop','true')")
        return {'stopping':True,'workers_preserved':True}
    def enqueue(self,task_id,action='execute'):
        if action not in ('execute','validate','review','publish'):raise ValueError('Unknown execution action')
        task=self.store.get(task_id)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            pending=db.execute("SELECT id FROM jobs WHERE task_id=? AND state IN ('pending','running')",(task['id'],)).fetchone()
            if pending:return pending[0]
            jid=uuid.uuid4().hex
            db.execute('INSERT INTO jobs(id,task_id,action,state,created,data) VALUES(?,?,?,?,?,?)',(jid,task['id'],action,'pending',time.time(),'{}'))
        self.store.event(task['id'],'queued','Task queued for '+action)
        return jid
    def task_actions(self,task):
        active=any(r['task_id']==task['id'] for r in active_runs(self.store))
        if active:return ['pause','cancel','instructions']
        state=task['status']
        if state=='cancelled':return []
        actions=['instructions','request_changes']
        if state=='awaiting_approval':actions+=['approve','select_phase','cancel']
        elif state in ('paused','replanning'):actions+=['resume','cancel']
        elif state in ('blocked','failed'):actions+=['retry','cancel']
        elif state in ('planning','queued','waiting_resources'):actions+=['resume','pause','cancel']
        if state in ('ready_for_mr','completed','mr_created','review_pending'):
            actions+=['review'] if task['workflow'] in ('INVESTIGATION','REVIEW') else ['validate','review']
            if state=='ready_for_mr' and self.engine.policy(task).get('auto_publish'):actions+=['publish']
        return actions
    def action(self,task_id,action,text='',phase=None):
        task=self.store.get(task_id)
        aliases={'approve_plan':'approve','add_instructions':'instructions','retry_validation':'validate','request_review':'review','create_mr':'publish'}
        action=aliases.get(action,action)
        if action not in self.task_actions(task):raise ValueError('Action is not valid for current task state')
        if action in ('instructions','request_changes','select_phase'):
            if phase: text='Implement only phase '+str(phase)+'. '+text
            if not isinstance(text,str) or not text.strip() or len(text)>16000:raise ValueError('Provide nonempty instructions up to 16000 characters')
        if action in ('pause','cancel','instructions','request_changes','select_phase'):
            with self.store.connect() as db:db.execute('INSERT INTO controls(task_id,action,text,created,consumed) VALUES(?,?,?,?,0)',(task['id'],action,sanitize(text),time.time()))
            self.store.event(task['id'],'control_requested','Operator requested '+action)
            if not any(r['task_id']==task['id'] for r in active_runs(self.store)):
                with self.store.lock(task['id']):
                    task=self.store.get(task['id'])
                    try:checkpoint(self.engine,task)
                    except CheckpointStop:pass
                if action in ('instructions','request_changes','select_phase'):self.enqueue(task['id'])
            if action=='cancel':
                with self.store.connect() as db:db.execute("UPDATE jobs SET state='cancelled' WHERE task_id=? AND state='pending'",(task['id'],))
            return self.store.get(task['id'])
        if action=='approve':
            self.engine.approve(task)
        elif action in ('resume','retry'):
            with self.store.lock(task['id']):
                task=self.store.get(task['id'])
                if task.get('worker_inflight'):raise ValueError('Interrupted writer requires inspection and explicit work resume --retry-interrupted')
                if action=='retry':
                    task['retries_exhausted']=False;task['retry_count']=0
                    if task['phase']=='correct':task['phase']='implement'
                task['status']='queued';self.store.save(task)
        self.enqueue(task['id'],action if action in ('validate','review','publish') else 'execute')
        return self.store.get(task['id'])
    def run_job(self,jid):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT task_id,action,state,data FROM jobs WHERE id=?',(jid,)).fetchone()
            if not row or row[2]!='running':return
            record=json.loads(row[3])
            if record.get('claimed'):return
            record.update(claimed=True,pid=os.getpid(),started=record.get('started',time.time()))
            db.execute('UPDATE jobs SET data=? WHERE id=?',(json.dumps(record),jid))
        task=self.store.get(row[0])
        try:
            if row[1]=='execute':self.engine.execute(task)
            else:self.engine.operate(task,row[1])
        except CapacityError:
            with self.store.connect() as db:db.execute("UPDATE jobs SET state='pending',data=? WHERE id=?",(json.dumps({'not_before':time.time()+2}),jid))
            return
        except Exception as exc:
            self.store.event(task['id'],'execution_error',sanitize(str(exc))[:2000])
        latest=self.store.get(task['id'])
        if latest['status'] in ('completed','ready_for_mr','mr_created','awaiting_approval','blocked','failed'):self.notify(latest)
        if latest['status'] in ('completed','ready_for_mr','mr_created'):
            from orchestration.memory import Memory
            memory=Memory(self.store.home/'memory.sqlite3',enabled=self.engine.policy(latest).get('memory_enabled',True))
            try:
                memory.capture_task(latest['repo_id'],latest['id'],latest['request'][:1000]+'\n'+latest['checkpoint'][:3000],source=latest.get('mr_url') or latest['worktree'])
                self.store.event(latest['id'],'memory_captured','Task outcome consolidated into scoped memory')
            finally:memory.close()
        with self.store.connect() as db:db.execute("UPDATE jobs SET state='finished' WHERE id=?",(jid,))
        if self.store.get(task['id'])['status']=='replanning':self.enqueue(task['id'])
    def notify(self,task,global_config=False):
        command=(self.engine.config if global_config else self.engine.policy(task)).get('notification_command')
        if not command:return
        if not isinstance(command,list) or not command or not all(isinstance(arg,str) for arg in command):
            self.store.event(task['id'],'notification_error','notification_command must be an argv array');return
        from orchestration.engine import digest
        key='notified:'+task['id']+':'+digest(task['status']+task.get('checkpoint',''))
        with self.store.connect() as db:
            if db.execute('SELECT value FROM service_settings WHERE key=?',(key,)).fetchone():return
            db.execute('INSERT INTO service_settings VALUES(?,?)',(key,'true'))
        try:subprocess.run(command+[task['id'],task['title'],task['status']],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=5)
        except (OSError,subprocess.SubprocessError) as exc:self.store.event(task['id'],'notification_error',sanitize(str(exc))[:500])
    def maintain(self):
        config_path=self.store.home/'config.json'
        config=json.loads(config_path.read_text()) if config_path.exists() else {}
        days=config.get('retention_days',30)
        if type(days) is not int or days<1:raise ValueError('retention_days must be a positive integer')
        cutoff=time.time()-days*86400
        with self.store.connect() as db:db.execute('DELETE FROM events WHERE created<?',(cutoff,))
        active={run['task_id'] for run in active_runs(self.store)}
        root=self.store.home/'runs'
        if root.exists() and not root.is_symlink():
            for taskdir in root.iterdir():
                if taskdir.is_symlink() or not taskdir.is_dir() or taskdir.name in active:continue
                for rundir in taskdir.iterdir():
                    if rundir.is_symlink() or not rundir.is_dir():continue
                    for name in ('events.jsonl','result.json','schema.json'):
                        path=rundir/name
                        if path.is_file() and not path.is_symlink() and path.stat().st_mtime<cutoff:path.unlink()
        maximum=config.get('scheduler_log_bytes',2_000_000)
        if type(maximum) is not int or maximum<4096:raise ValueError('scheduler_log_bytes must be at least 4096')
        log=self.store.home/'scheduler.log'
        if log.is_file() and not log.is_symlink() and log.stat().st_size>maximum:
            with log.open('r+b') as stream:
                stream.seek(-maximum,2);tail=stream.read();stream.seek(0);stream.write(tail);stream.truncate()
        self.last_maintenance=time.time()
    def _claim_job(self,jid,tid):
        # Refresh and revision decisions commit to these same tables. Admission
        # reads their authoritative rows under the same SQLite write lock.
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT data FROM tasks WHERE id=?',(tid,)).fetchone()
            if not row:return False
            task=json.loads(row[0])
            if task['status'] in ('paused','cancelled') or (task['status']=='awaiting_approval' and not task.get('approval')):return False
            qid=task.get('queue_id')
            if qid:
                queue_row=db.execute('SELECT data FROM queues WHERE id=?',(qid,)).fetchone()
                if not queue_row or json.loads(queue_row[0]).get('state')!='running':return False
                items=[json.loads(row[0]) for row in db.execute('SELECT data FROM queue_items WHERE queue_id=?',(qid,))]
                linked=[item for item in items if item.get('task_id')==tid]
                if not linked or any(item.get('revision_pending') for item in linked):return False
            changed=db.execute("UPDATE jobs SET state='running',data=? WHERE id=? AND task_id=? AND state='pending'",(json.dumps({'started':time.time()}),jid,tid))
            return changed.rowcount==1
    def _launch_worker(self,jid,log):
        return subprocess.Popen([sys.executable,'-m','orchestration.service','worker',jid,'--home',str(self.store.home)],cwd=Path(__file__).resolve().parents[1],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,close_fds=True)
    def tick(self):
        if time.time()-self.last_maintenance>3600:self.maintain()
        self.children=[child for child in self.children if child.poll() is None]
        # Queue planning uses the same Engine and job registry, never another worker pool.
        from orchestration.queue import QueueManager
        queues=QueueManager(self.engine)
        for tid in queues.tick():self.enqueue(tid)
        for queue in queues.list():
            if queue.get('completed'):
                self.notify({'id':queue['id'],'title':queue['name'],'status':'queue_completed','checkpoint':'Queue completed'},global_config=True)
        active=active_runs(self.store)
        with self.store.connect() as db:pending_controls=db.execute('SELECT DISTINCT task_id FROM controls WHERE consumed=0').fetchall()
        for (tid,) in pending_controls:
            if any(run['task_id']==tid for run in active):continue
            try:
                with self.store.lock(tid):
                    controlled=self.store.get(tid)
                    try:checkpoint(self.engine,controlled)
                    except CheckpointStop:pass
                if controlled['status']=='replanning':self.enqueue(tid)
            except ValueError:pass
        with self.store.connect() as db:
            running=db.execute("SELECT id,task_id,data FROM jobs WHERE state='running'").fetchall()
            for jid,tid,data in running:
                record=json.loads(data)
                if not any(r['task_id']==tid for r in active) and time.time()-record.get('started',0)>10:
                    # No blind replay after a scheduler/worker crash; operator can inspect/retry.
                    db.execute("UPDATE jobs SET state='interrupted' WHERE id=?",(jid,))
            pending=db.execute("SELECT id,task_id,data,created FROM jobs WHERE state='pending' ORDER BY created").fetchall()
        for jid,tid,raw in running:
            record=json.loads(raw)
            if any(r['task_id']==tid for r in active) or time.time()-record.get('started',0)<=10:continue
            try:
                with self.store.lock(tid):
                    task=self.store.get(tid)
                    if task['status'] not in ('completed','ready_for_mr','mr_created','paused','cancelled','awaiting_approval'):
                        task['checkpoint']='Background worker interrupted; inspect saved state before retrying'
                        task['status']='blocked';self.store.save(task)
                        self.store.event(tid,'execution_interrupted',task['checkpoint'])
            except ValueError:pass
        available=max_workers(self.store)-max(len(active),len(running))
        tasks={task['id']:task for task in self.store.tasks()}
        priorities={'urgent':0,'high':1,'normal':2,'low':3}
        pending.sort(key=lambda job:(priorities.get(tasks[job[1]].get('priority','normal'),2)-int((time.time()-job[3])/300),job[3]))
        launched=0
        for jid,tid,job_data,created in pending:
            if json.loads(job_data).get('not_before',0)>time.time():continue
            if launched>=max(0,available):break
            task=self.store.get(tid)
            if task.get('queue_id'):
                queue=QueueManager(self.engine).get(task['queue_id'])
                if queue['state']!='running' or any(item.get('task_id')==tid and item.get('revision_pending') for item in queue['items']):continue
            if task['status'] in ('paused','cancelled','awaiting_approval'):
                # Approve leaves awaiting_approval but with a bound approval token.
                if task['status']!='awaiting_approval' or not task.get('approval'):continue
            if not self._claim_job(jid,tid):continue
            launched+=1
            log=(self.store.home/'scheduler.log').open('a')
            try:self.children.append(self._launch_worker(jid,log))
            except OSError:
                with self.store.connect() as db:db.execute("UPDATE jobs SET state='pending' WHERE id=?",(jid,))
                raise
            finally:log.close()
    def serve(self):
        try:
            with self.store.lock('scheduler-instance'):
                # Dedicated lock has a stable filename for cross-process status probing.
                with (self.store.home/'scheduler.lock').open('a') as stream:
                    try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:return
                    path=self.store.home/'scheduler.json';temporary=self.store.home/'scheduler.json.tmp'
                    temporary.write_text(json.dumps({'pid':os.getpid(),'started':time.time()}));os.replace(temporary,path)
                    while True:
                        with self.store.connect() as db:row=db.execute("SELECT value FROM service_settings WHERE key='stop'").fetchone()
                        if row and row[0]=='true':break
                        try:self.tick()
                        except Exception as exc:self.store.event(None,'scheduler_error',sanitize(str(exc))[:2000])
                        time.sleep(.5)
        except ValueError as exc:
            if 'already running' not in str(exc):raise


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['serve','worker']);parser.add_argument('job',nargs='?');parser.add_argument('--home',required=True,type=Path)
    args=parser.parse_args();service=Service(args.home)
    if args.command=='serve':service.serve()
    else:service.run_job(args.job)

if __name__=='__main__':main()
