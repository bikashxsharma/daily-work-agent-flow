"""Actual process lifecycle and simulated model workers; no model/network calls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from orchestration.engine import Engine,Store,git,SPEC_FIELDS
from orchestration.service import Service,execution_lease,active_runs,CapacityError


def answer():
    return {'summary':'Observable result','plan':'Modify file; run checks','risk':'low','passed':True,'findings':[],'specification':{field:'Verified '+field for field in SPEC_FIELDS}}


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.home=self.root/'runtime'
        self.repo=self.root/'repo';self.repo.mkdir()
        git(self.repo,'init','-q');git(self.repo,'config','user.name','Test');git(self.repo,'config','user.email','test@invalid')
        (self.repo/'file').write_text('baseline');git(self.repo,'add','.');git(self.repo,'commit','-qm','Initial')
        self.engine=Engine(self.home,self.worker);self.engine.config={'checks':[['git','status','--porcelain']]}
        self.service=Service(self.home);self.service.engine=self.engine
    def worker(self,role,task):
        if role=='implement':(Path(task['worktree'])/'file').write_text('fixed')
        return answer()
    def task(self,mode='fix'):return self.engine.create(self.repo,mode,'Example change')
    def test_global_three_slots_and_dynamic_reduction(self):
        processes=[]
        code="""from orchestration.engine import Store
from orchestration.service import execution_lease
import sys
store=Store(sys.argv[1])
with execution_lease(store,{'id':sys.argv[2],'worktree':sys.argv[2]}):
 print('READY',flush=True)
 sys.stdin.readline()
"""
        try:
            for i in range(3):
                process=subprocess.Popen([sys.executable,'-c',code,str(self.home),'task-'+str(i)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
                processes.append(process);self.assertEqual(process.stdout.readline().strip(),'READY')
            self.assertEqual(len(active_runs(self.engine.store)),3)
            with self.assertRaises(CapacityError):
                with execution_lease(self.engine.store,{'id':'fourth','worktree':'fourth'}):pass
            (self.home/'config.json').write_text('{"max_workers":1}')
            self.assertEqual(len(active_runs(self.engine.store)),3)
        finally:
            for process in processes:process.communicate('\n',timeout=10)
        self.assertEqual(active_runs(self.engine.store),[])
    def test_shared_resource_serialized(self):
        with execution_lease(self.engine.store,{'id':'first','worktree':'a'},['database']):
            with self.assertRaises(CapacityError):
                with execution_lease(self.engine.store,{'id':'second','worktree':'b'},['database']):pass
    def test_real_daemon_start_idempotent_stop(self):
        try:
            first=self.service.start();second=self.service.start()
            self.assertTrue(first['running']);self.assertEqual(first['pid'],second['pid'])
        finally:
            self.service.stop()
            for _ in range(50):
                if not self.service.status()['running']:break
                time.sleep(.1)
        self.assertFalse(self.service.status()['running'])
    def test_queue_job_dedup_and_actual_engine(self):
        t=self.task();job=self.service.enqueue(t['id']);self.assertEqual(job,self.service.enqueue(t['id']))
        with self.engine.store.connect() as db:db.execute("UPDATE jobs SET state='running' WHERE id=?",(job,))
        self.service.run_job(job)
        self.assertEqual(self.engine.store.get(t['id'])['status'],'ready_for_mr')
        self.assertTrue(self.service.events(t['id']))
    def test_pause_between_plan_and_implementation(self):
        t=self.task();calls=[]
        def worker(role,task):
            calls.append(role)
            if role=='plan':self.service.action(task['id'],'pause')
            return answer()
        self.engine.worker=worker;self.engine.execute(t)
        self.assertEqual(t['status'],'paused');self.assertEqual(calls,['plan'])
        self.assertEqual((Path(t['worktree'])/'file').read_text(),'baseline')
    def test_instructions_invalidate_approval_and_replan(self):
        t=self.task('feature');self.engine.execute(t);self.engine.approve(t)
        self.service.action(t['id'],'instructions',text='Use the existing utility')
        updated=self.engine.store.get(t['id'])
        self.assertIsNone(updated['approval']);self.assertEqual(updated['phase'],'plan')
        self.assertIn('existing utility',updated['request'])
    def test_cancel_preserves_work(self):
        t=self.task();(Path(t['worktree'])/'file').write_text('valuable')
        self.service.action(t['id'],'cancel')
        self.assertEqual((Path(t['worktree'])/'file').read_text(),'valuable')
        self.assertEqual(self.engine.store.get(t['id'])['status'],'cancelled')
    def test_validation_and_independent_review_actions(self):
        t=self.task();self.engine.execute(t)
        self.engine.operate(t,'validate');self.assertEqual(t['status'],'review_pending')
        self.engine.operate(t,'review');self.assertEqual(t['status'],'ready_for_mr')
        self.assertTrue(t['validated_hash'])
    def test_public_events_redact_secret(self):
        self.engine.store.event(None,'test','Authorization: Bearer private-token')
        self.assertNotIn('private-token',json.dumps(self.service.events()))
    def test_stale_running_job_blocks_without_replay(self):
        task=self.task();job=self.service.enqueue(task['id'])
        with self.engine.store.connect() as db:
            db.execute("UPDATE jobs SET state='running',data=? WHERE id=?",(json.dumps({'started':time.time()-30}),job))
        self.service.tick()
        self.assertEqual(self.engine.store.get(task['id'])['status'],'blocked')
        with self.engine.store.connect() as db:self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0],'interrupted')
    def test_cancelled_task_cannot_execute(self):
        task=self.task();self.service.action(task['id'],'cancel')
        self.engine.worker=lambda *args: (_ for _ in ()).throw(AssertionError('cancelled worker started'))
        self.engine.execute(task);self.assertEqual(task['status'],'cancelled')
    def test_public_event_stream_excludes_reasoning(self):
        from orchestration.engine import CodexWorker
        task=self.task('plan');worker=CodexWorker(self.engine.store,{})
        def fake(argv,**kwargs):
            target=Path(argv[argv.index('--output-last-message')+1]);target.write_text(json.dumps(answer()))
            stream=kwargs['stdout']
            stream.write(json.dumps({'type':'item.completed','item':{'type':'reasoning','text':'PRIVATE_INTERNAL_CONTENT'}})+'\n')
            stream.write(json.dumps({'type':'item.completed','item':{'type':'command_execution','command':'python -m tests','exit_code':0}})+'\n');stream.flush()
            time.sleep(.15)
            return subprocess.CompletedProcess(argv,0,stderr='')
        with patch('orchestration.engine.subprocess.run',side_effect=fake):worker('plan',task)
        public=json.dumps(self.service.events(task['id']))
        self.assertNotIn('PRIVATE_INTERNAL_CONTENT',public);self.assertIn('python -m tests',public)
    def test_named_plan_files_reserve_shared_resource(self):
        from orchestration.service import claim_plan_resources
        (self.repo/'src').mkdir();(self.repo/'src/file.py').write_text('pass')
        git(self.repo,'add','.');git(self.repo,'commit','-qm','Source')
        one=self.task();two=self.task();one['plan']=two['plan']='Modify src/file.py'
        with execution_lease(self.engine.store,one):
            claim_plan_resources(self.engine.store,one)
            with execution_lease(self.engine.store,two):
                with self.assertRaises(CapacityError):claim_plan_resources(self.engine.store,two)
    def test_stopping_service_preserves_active_execution(self):
        task=self.task()
        try:
            self.service.start()
            with execution_lease(self.engine.store,task):
                self.service.stop()
                for _ in range(50):
                    if not self.service.status()['running']:break
                    time.sleep(.1)
                self.assertEqual(len(active_runs(self.engine.store)),1)
        finally:self.service.stop()
    def test_scheduler_drains_more_than_three_real_engine_tasks(self):
        tasks=[self.task() for _ in range(4)]
        for task in tasks:self.service.enqueue(task['id'])
        class ThreadProcess:
            def __init__(self,jid):
                self.thread=threading.Thread(target=self.service.run_job,args=(jid,));self.thread.start()
            def poll(self):return None if self.thread.is_alive() else 0
        ThreadProcess.service=self.service
        maximum=[0]
        def launch(jid,log):
            maximum[0]=max(maximum[0],len(active_runs(self.engine.store)))
            return ThreadProcess(jid)
        with patch.object(self.service,'_launch_worker',side_effect=launch):
            for _ in range(100):
                self.service.tick()
                maximum[0]=max(maximum[0],len(active_runs(self.engine.store)))
                if all(self.engine.store.get(t['id'])['status']=='ready_for_mr' for t in tasks):break
                time.sleep(.1)
            for child in self.service.children:child.thread.join(timeout=10)
        self.assertTrue(all(self.engine.store.get(t['id'])['status']=='ready_for_mr' for t in tasks))
        self.assertLessEqual(maximum[0],3)
    def test_final_readonly_control_is_consumed(self):
        for mode,action in (('plan','cancel'),('review','pause')):
            with self.subTest(mode=mode):
                task=self.task(mode)
                def worker(role,t):
                    self.service.action(t['id'],action)
                    return answer()
                self.engine.worker=worker;self.engine.execute(task)
                self.assertEqual(task['status'],'cancelled' if action=='cancel' else 'paused')
    def test_operate_validation_failure_consumes_instructions(self):
        task=self.task();self.engine.execute(task)
        def validate(t):
            self.service.action(t['id'],'instructions',text='Reconsider requested scope')
            raise RuntimeError('Check interrupted')
        with patch.object(self.engine,'validate',side_effect=validate):
            with self.assertRaises(RuntimeError):self.engine.operate(task,'validate')
        self.assertEqual(task['status'],'replanning');self.assertIsNone(task['approval'])
    def test_select_phase_is_not_approval(self):
        task=self.task('feature');self.engine.execute(task)
        self.assertNotIn('approve_phase',self.service.task_actions(task))
        self.service.action(task['id'],'select_phase',phase='1')
        updated=self.engine.store.get(task['id'])
        self.assertIsNone(updated['approval']);self.assertEqual(updated['status'],'replanning')
    def test_notification_literal_args_and_dedup(self):
        task=self.task();task['title']='$(literal)';task['status']='blocked'
        self.engine.config['notification_command']=['notify-local']
        with patch('orchestration.service.subprocess.run') as called:
            self.service.notify(task);self.service.notify(task)
        self.assertEqual(called.call_count,1)
        self.assertEqual(called.call_args.args[0],['notify-local',task['id'],'$(literal)','blocked'])
        self.assertNotIn('shell',called.call_args.kwargs)
    def test_retention_preserves_task_state(self):
        task=self.task();self.engine.store.event(task['id'],'old','Old event')
        with self.engine.store.connect() as db:db.execute('UPDATE events SET created=?',(time.time()-40*86400,))
        path=self.home/'runs'/task['id']/'old';path.mkdir(parents=True)
        log=path/'events.jsonl';log.write_text('old raw log');os.utime(log,(time.time()-40*86400,)*2)
        self.service.maintain()
        self.assertFalse(log.exists());self.assertEqual(self.service.events(),[])
        self.assertEqual(self.engine.store.get(task['id'])['id'],task['id'])
    def test_observed_budget_blocks_next_model(self):
        task=self.task('plan');task['metrics']=[{'usage':{'input_tokens':100,'output_tokens':20}}]
        self.engine.config['max_task_tokens']=100
        self.engine.store.save(task)
        with self.assertRaisesRegex(ValueError,'token budget'):self.engine.execute(task)
    def test_existing_open_mr_is_updated_and_closed_mr_refused(self):
        from orchestration.engine import run as original
        task=self.task();self.engine.execute(task)
        git(self.repo,'remote','add','origin','https://github.com/example/repo.git')
        task.update(mr_url='https://github.com/example/repo/pull/1',publication_dirty=True)
        self.engine.config.update(auto_publish=True,target_branch='main')
        calls=[]
        def fake(argv,cwd=None):
            if argv[0]=='gh':
                calls.append(argv);return json.dumps([{'url':task['mr_url'],'state':'OPEN'}])
            return original(argv,cwd)
        def push(repo,*args):calls.append(['git',*args]);return ''
        with patch('orchestration.engine.run',side_effect=fake),patch('orchestration.engine.git_network',side_effect=push):self.engine.publish(task)
        self.assertEqual(task['status'],'mr_created');self.assertFalse(task['publication_dirty'])
        self.assertTrue(any('push' in c for c in calls));self.assertFalse(any('create' in c for c in calls))
        task.update(status='ready_for_mr',publication_dirty=True)
        def closed(argv,cwd=None):
            if argv[0]=='gh':return json.dumps([{'url':task['mr_url'],'state':'MERGED'}])
            return original(argv,cwd)
        with patch('orchestration.engine.run',side_effect=closed):
            with self.assertRaisesRegex(ValueError,'closed, merged'):self.engine.publish(task)
    def test_pending_revision_prevents_previously_queued_job(self):
        from orchestration.queue import QueueManager
        task=self.task();task['queue_id']='queue-test';self.engine.store.save(task)
        self.service.enqueue(task['id'])
        queue={'state':'running','items':[{'task_id':task['id'],'revision_pending':True}]}
        with patch.object(QueueManager,'get',return_value=queue),patch.object(self.service,'_launch_worker') as launch:
            self.service.tick()
        launch.assert_not_called()
    def test_revision_refresh_between_snapshot_and_claim_is_blocked(self):
        from orchestration.queue import QueueManager
        manager=QueueManager(self.engine)
        task=self.task();task['queue_id']='Q-race';task['queue_item']='item';self.engine.store.save(task)
        queue={'id':'Q-race','state':'running','name':'race','items':[]}
        item={'key':'item','order':0,'task_id':task['id'],'revision_pending':False}
        manager._save(queue,[item]);job=self.service.enqueue(task['id'])
        original=self.service._claim_job
        def refresh_then_claim(jid,tid):
            item['revision_pending']=True;manager._save(queue,[item])
            return original(jid,tid)
        with patch.object(QueueManager,'tick',return_value=[]),patch.object(self.service,'_claim_job',side_effect=refresh_then_claim),patch.object(self.service,'_launch_worker') as launch:
            self.service.tick()
        launch.assert_not_called()
        with self.engine.store.connect() as db:self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0],'pending')
    def test_queue_completion_notification_uses_global_config_once(self):
        from orchestration.queue import QueueManager
        self.engine.config={'notification_command':['notify-global']}
        queue={'id':'Q-complete','name':'My queue','completed':True}
        with patch.object(QueueManager,'tick',return_value=[]),patch.object(QueueManager,'list',return_value=[queue]),patch('orchestration.service.subprocess.run') as notify:
            self.service.tick();self.service.tick()
        self.assertEqual(notify.call_count,1)
        self.assertEqual(notify.call_args.args[0],['notify-global','Q-complete','My queue','queue_completed'])
    def test_invalid_action_refused(self):
        t=self.task()
        with self.assertRaises(ValueError):self.service.action(t['id'],'publish')

if __name__=='__main__':unittest.main()
