"""Real loopback HTTP tests; scheduler and model execution use controlled doubles."""
import http.client
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from orchestration.dashboard import Dashboard, dashboard_status, dashboard_stop
from orchestration.engine import Engine, git


class ServiceDouble:
    def __init__(self):self.actions=[];self.started=False;self.history=[]
    def status(self):return {'running':True,'max_workers':3,'active':[],'queued_jobs':0}
    def start(self):self.started=True
    def events(self,*args,**kwargs):return self.history
    def task_actions(self,task):return ['pause','instructions'] if task['status']=='planning' else []
    def action(self,tid,action,text='',phase=None):self.actions.append((tid,action,text,phase));return {}


class QueueDouble:
    def __init__(self):self.registered=[]
    def list(self):return []
    def register(self,path,**kwargs):self.registered.append(path);return {'id':'Q-test'}


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.home=self.root/'runtime'
        self.service=ServiceDouble();self.queues=QueueDouble()
        self.app=Dashboard(self.home,0,self.service,self.queues)
        self.thread=threading.Thread(target=self.app.serve,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
    def stop(self):
        if self.thread.is_alive():self.app.http.shutdown();self.thread.join(3)
    def request(self,path='/api/overview',method='GET',body=None,auth=True,origin=True,csrf=True,host=None):
        headers={}
        if auth:headers['Authorization']='Bearer '+self.app.token
        if origin:headers['Origin']=f'http://127.0.0.1:{self.app.port}' if origin is True else origin
        if csrf:headers['X-Daily-Work-Token']=self.app.token
        if host:headers['Host']=host
        if body is not None:headers['Content-Type']='application/json'
        conn=http.client.HTTPConnection('127.0.0.1',self.app.port,timeout=3)
        conn.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
        response=conn.getresponse();data=response.read();status=response.status;headers=dict(response.getheaders());conn.close()
        return status,data,headers
    def task(self):
        repo=self.root/'repo';repo.mkdir()
        git(repo,'init','-q');git(repo,'config','user.name','Test');git(repo,'config','user.email','test@example.invalid')
        (repo/'file.txt').write_text('baseline');git(repo,'add','.');git(repo,'commit','-qm','Initial')
        return self.app.engine.create(repo,'plan','Inspect existing source')
    def test_authentication_and_origin(self):
        self.assertEqual(self.request(auth=False)[0],401)
        self.assertEqual(self.request(origin='https://evil.example')[0],403)
        self.assertEqual(self.request(host='evil.example')[0],403)
        status,body,headers=self.request();self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['scheduler']['max_workers'],3)
        self.assertNotIn('Access-Control-Allow-Origin',headers)
    def test_csrf_and_invalid_action(self):
        task=self.task();path='/api/tasks/'+task['id']+'/actions'
        self.assertEqual(self.request(path,'POST',{'action':'pause'},csrf=False)[0],403)
        self.assertEqual(self.request(path,'POST',{'action':'pause'},origin=False)[0],403)
        self.assertEqual(self.request(path,'POST',{'action':'publish'})[0],400)
        self.assertEqual(self.request(path,'POST',{'action':'pause'})[0],200)
        self.assertEqual(self.service.actions[0][1],'pause')
    def test_actual_state_changes_appear_on_poll(self):
        task=self.task()
        first=json.loads(self.request()[1]);self.assertEqual(first['tasks'][0]['status'],'planning')
        task['status']='blocked';self.app.engine.store.save(task)
        second=json.loads(self.request()[1]);self.assertEqual(second['tasks'][0]['status'],'blocked')
    def test_event_allowlist_no_reasoning_or_raw_logs(self):
        task=self.task();self.app.engine.store.event(task['id'],'state_changed','Review started',{'secret':'never return'});self.app.engine.store.event(task['id'],'reasoning','private hidden content')
        task['metrics']=[{'role':'plan','events':'/private/raw.jsonl','usage':{'input_tokens':12}}];self.app.engine.store.save(task)
        data=json.loads(self.request('/api/tasks/'+task['id'])[1])
        self.assertTrue(data['events']);self.assertNotIn('reasoning',[e['kind'] for e in data['events']]);self.assertNotIn('data',data['events'][0]);self.assertNotIn('events',data['task']['metrics'][0])
    def test_event_window_includes_latest_after_200_events(self):
        task=self.task()
        for index in range(220):self.app.engine.store.event(task['id'],'state_changed','Checkpoint '+str(index))
        data=json.loads(self.request('/api/tasks/'+task['id'])[1])
        self.assertEqual(len(data['events']),200)
        self.assertEqual(data['events'][-1]['message'],'Checkpoint 219')
        self.assertEqual(data['events'][0]['message'],'Checkpoint 20')
    def test_diff_includes_untracked_without_following_symlinks(self):
        task=self.task();root=Path(task['worktree']);(root/'file.txt').write_text('changed')
        (root/'new.txt').write_text('<script>alert(1)</script>')
        secret=self.root/'secret';secret.write_text('never follow');(root/'link').symlink_to(secret)
        data=json.loads(self.request('/api/tasks/'+task['id']+'/changes')[1])
        self.assertIn('+changed',data['diff']);self.assertEqual(len(data['untracked']),2)
        self.assertNotIn('never follow',json.dumps(data))
    def test_single_instance_and_port_conflicts(self):
        with self.assertRaisesRegex(ValueError,'already running'):Dashboard(self.home,0,self.service,self.queues)
        with self.assertRaisesRegex(ValueError,'Cannot bind'):Dashboard(self.root/'other',self.app.port,self.service,self.queues)
        self.assertEqual(self.request()[0],200)
    def test_shutdown_leaves_scheduler_alone(self):
        self.assertTrue(dashboard_status(self.home)['running'])
        dashboard_stop(self.home);self.thread.join(3)
        self.assertFalse(dashboard_status(self.home)['running'])
        self.assertEqual(self.service.actions,[])
    def test_static_shell_has_no_task_data_and_csp(self):
        task=self.task();status,body,headers=self.request('/',auth=False)
        self.assertEqual(status,200);self.assertNotIn(task['id'].encode(),body)
        self.assertIn("frame-ancestors 'none'",headers['Content-Security-Policy'])
        self.assertEqual(self.request('/../../etc/passwd')[0],404)
    def test_queue_registration_requires_trusted_location(self):
        path=self.root/'TODO.md';path.write_text('- [ ] Example')
        self.assertEqual(self.request('/api/queues','POST',{'path':str(path)})[0],400)
        self.app.engine.config['queue_roots']=[str(self.root)]
        self.assertEqual(self.request('/api/queues','POST',{'path':str(path)})[0],200)
        self.assertEqual(self.queues.registered,[str(path)])


if __name__=='__main__':unittest.main()
