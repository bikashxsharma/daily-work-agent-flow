"""Controlled workers; no model calls or external publication."""
import json
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from orchestration.engine import Engine, CodexWorker, SPEC_FIELDS, classify, git, project_guidance, snapshot

def answer(risk='low',passed=True,findings=None):return {'summary':'checked','plan':'Modify example; run configured regression checks','risk':risk,'passed':passed,'findings':findings or [],'specification':{field:'Verified task-specific '+field for field in SPEC_FIELDS}}

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.repo=self.root/'repo';self.repo.mkdir()
        git(self.repo,'init','-q');git(self.repo,'config','user.name','Test');git(self.repo,'config','user.email','test@example.invalid')
        (self.repo/'file.txt').write_text('baseline');git(self.repo,'add','.');git(self.repo,'commit','-qm','Initial')
        self.e=Engine(self.root/'runtime',self.worker)
        self.e.config={'checks':[['git','status','--porcelain']]}
        self.calls=[]
    def worker(self,role,t):
        self.calls.append(role)
        if role=='implement':(Path(t['worktree'])/'file.txt').write_text('fixed')
        return answer()
    def test_snapshot_path_content_collision(self):
        (self.repo/'a').write_text('bc');one=snapshot(self.repo)
        (self.repo/'a').unlink();(self.repo/'ab').write_text('c')
        self.assertNotEqual(one,snapshot(self.repo))
    def test_high_risk_plan_stays_readonly(self):
        self.e.worker=lambda *args:answer(risk='high')
        t=self.e.create(self.repo,'plan','Auth migration');self.e.execute(t)
        self.assertEqual(t['workflow'],'INVESTIGATION');self.assertEqual(t['status'],'completed')
        with self.assertRaises(ValueError):self.e.approve(t)
    def test_feature_validation_resume_keeps_approval(self):
        t=self.e.create(self.repo,'feature','Feature');self.e.execute(t);self.e.approve(t)
        with patch.object(self.e,'validate',side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):self.e.execute(t)
        before=self.calls.count('implement');self.e.execute(t)
        self.assertEqual(t['status'],'ready_for_mr');self.assertEqual(before,self.calls.count('implement'))
    def test_current_branch_wrong_base_refused(self):
        base=git(self.repo,'rev-parse','HEAD');git(self.repo,'commit','--allow-empty','-qm','next')
        with self.assertRaises(ValueError):self.e.create(self.repo,'fix','Fix',base=base,current=True)
    def test_current_branch_allows_ignored_dotenv(self):
        (self.repo/'.git/info/exclude').write_text('.env.local\n')
        (self.repo/'.env.local').write_text('SECRET=test')
        t=self.e.create(self.repo,'fix','Fix',current=True)
        self.e.execute(t)
        self.assertEqual(t['status'],'ready_for_mr')
    def test_auto_commit_push_and_resume_are_idempotent(self):
        remote=self.root/'remote.git'
        subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
        git(self.repo,'remote','add','origin',str(remote))
        self.e.config.update(auto_commit=True,auto_push=True,target_branch='main')
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        self.assertEqual(t['status'],'ready_for_mr')
        head=git(t['worktree'],'rev-parse','HEAD')
        self.assertEqual(t['pushed_head'],head)
        self.assertEqual(git(remote,'rev-parse','refs/heads/'+t['branch']),head)
        self.e.execute(t)
        self.assertEqual(git(t['worktree'],'rev-list','--count',t['base_commit']+'..HEAD'),'1')
    def test_auto_push_refuses_protected_current_branch(self):
        self.e.config.update(auto_commit=True,auto_push=True,target_branch=git(self.repo,'branch','--show-current'))
        t=self.e.create(self.repo,'fix','Fix',current=True)
        with self.assertRaisesRegex(ValueError,'protected branch'):self.e.execute(t)
        self.assertEqual(git(self.repo,'rev-parse','HEAD'),t['base_commit'])
    def test_auto_commit_push_current_feature_branch(self):
        remote=self.root/'remote.git'
        subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
        git(self.repo,'remote','add','origin',str(remote))
        git(self.repo,'checkout','-qb','feature/debugging')
        self.e.config.update(auto_commit=True,auto_push=True,target_branch='main')
        t=self.e.create(self.repo,'fix','Fix',current=True);self.e.execute(t)
        self.assertEqual(t['worktree'],str(self.repo))
        self.assertEqual(t['pushed_head'],git(remote,'rev-parse','refs/heads/feature/debugging'))
    def test_auto_push_failure_resumes_without_second_commit(self):
        remote=self.root/'remote.git'
        git(self.repo,'remote','add','origin',str(self.root/'missing.git'))
        self.e.config.update(auto_commit=True,auto_push=True,target_branch='main')
        t=self.e.create(self.repo,'fix','Fix')
        with self.assertRaisesRegex(ValueError,'Git push failed'):self.e.execute(t)
        committed=git(t['worktree'],'rev-parse','HEAD')
        self.assertEqual(t['status'],'ready_for_mr')
        subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
        git(self.repo,'remote','set-url','origin',str(remote))
        self.e.execute(t)
        self.assertEqual(git(t['worktree'],'rev-parse','HEAD'),committed)
        self.assertEqual(t['pushed_head'],committed)
    def test_auto_fetch_uses_updated_remote_base(self):
        remote=self.root/'remote.git'
        subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
        git(self.repo,'remote','add','origin',str(remote))
        branch=git(self.repo,'branch','--show-current')
        git(self.repo,'push','origin',branch)
        git(self.repo,'update-ref','-d','refs/remotes/origin/'+branch)
        self.e.config.update(auto_fetch=True,target_branch=branch)
        t=self.e.create(self.repo,'fix','Fix')
        self.assertEqual(t['base_ref'],'origin/'+branch)
        self.assertEqual(t['base_commit'],git(self.repo,'rev-parse','HEAD'))
    def test_checkout_hooks_disabled(self):
        marker=self.root/'hook-ran'
        hook=self.repo/'.git/hooks/post-checkout'
        hook.write_text('#!/bin/sh\ntouch "'+str(marker)+'"\n');hook.chmod(0o755)
        self.e.create(self.repo,'fix','Fix');self.assertFalse(marker.exists())
    def test_interrupted_implementation_needs_explicit_recovery(self):
        def interrupted(role,t):
            if role=='implement':raise RuntimeError('interrupted')
            return answer()
        self.e.worker=interrupted;t=self.e.create(self.repo,'fix','Fix')
        with self.assertRaises(RuntimeError):self.e.execute(t)
        self.e.worker=self.worker
        with self.assertRaises(ValueError):self.e.execute(t)
        self.e.recover(t,retry_interrupted=True);self.e.execute(t)
        self.assertEqual(t['status'],'ready_for_mr')
    def test_codex_worker_contract_and_repository_policy(self):
        t=self.e.create(self.repo,'plan','Inspect')
        project_config=Path(t['worktree'])/'.codex/config.toml'
        project_config.parent.mkdir()
        project_config.write_text('[mcp_servers.sentry]\nenabled = false\n')
        worker=CodexWorker(self.e.store,{'repositories':{t['repo_id']:{'model':'configured-model','native_memory':True,'worker_timeout':17}}})
        observed={}
        def fake(argv,**kwargs):
            observed['argv']=argv;observed.update(kwargs)
            result=Path(argv[argv.index('--output-last-message')+1]);result.write_text(json.dumps(answer()))
            kwargs['stdout'].write('{"type":"thread.started","thread_id":"test-session"}\n{"type":"turn.completed","usage":{"input_tokens":12}}\n');kwargs['stdout'].flush()
            return subprocess.CompletedProcess(argv,0,stderr='')
        with patch('orchestration.engine.subprocess.run',side_effect=fake):worker('plan',t)
        argv=observed['argv']
        self.assertIn('--ignore-user-config',argv);self.assertIn('--ignore-rules',argv);self.assertNotIn('--ephemeral',argv)
        self.assertIn('mcp_servers={}',argv)
        self.assertFalse(any(arg.startswith('mcp_servers.') for arg in argv))
        self.assertEqual(argv[argv.index('--sandbox')+1],'read-only')
        self.assertEqual(argv[argv.index('--model')+1],'configured-model')
        self.assertEqual(observed['timeout'],17);self.assertIn('features.memories=true',argv)
        self.assertFalse(any('mcp_servers.' in arg for arg in argv))
        self.assertEqual(t['metrics'][0]['usage']['input_tokens'],12)
    def test_project_guidance_is_optional_and_discovers_supported_paths(self):
        self.assertEqual(project_guidance(self.repo),[])
        for name in ('documents','document','skills','skill'):(self.repo/name).mkdir()
        for name in ('document.md','skills.md'):(self.repo/name).write_text('guidance')
        self.assertEqual(set(project_guidance(self.repo)),
                         {'documents','document','skills','skill','document.md','skills.md'})
    def test_missing_configured_checks_does_not_block_implementation(self):
        self.e.config={}
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        self.assertEqual(t['status'],'ready_for_mr')
        self.assertEqual(t['verification'][0]['command'],['git','diff','--check'])
        self.assertIn('review',self.calls)
    def test_cli_completed_plan_visible(self):
        from scripts import work
        stream=io.StringIO()
        argv=['work','plan','Investigate','--repo',str(self.repo),'--home',str(self.e.store.home)]
        with patch.object(work,'Engine',return_value=self.e),patch('sys.argv',argv),contextlib.redirect_stdout(stream):
            work.main()
        result=json.loads(stream.getvalue())
        self.assertEqual(result['status'],'completed');self.assertIn('Modify example',result['plan'])
    def test_resume_refreshes_forgotten_and_corrected_memory(self):
        from orchestration.memory import Memory
        memory=Memory(self.e.store.home/'memory.sqlite3')
        repo_id=self.e.create(self.repo,'plan','Feature')['repo_id']
        old=memory.remember(repo_id,'Feature old preference',kind='personal',confidence='explicit')
        changed=memory.remember(repo_id,'Feature wrong preference',kind='personal',confidence='explicit')
        t=self.e.create(self.repo,'feature','Feature');self.e.execute(t)
        self.assertEqual(len(t['memory']),2)
        memory.forget(old);memory.correct(changed,'Feature corrected preference');memory.close()
        self.e.approve(t);self.e.execute(t)
        self.assertEqual(len(t['memory']),1)
        self.assertEqual(t['memory'][0]['text'],'Feature corrected preference')
    def test_task_state_redacts_credentials(self):
        request='Fix token=bare-secret Authorization: Bearer bearer-secret password="password-secret" https://name:url-secret@example.com/path'
        t=self.e.create(self.repo,'fix',request)
        persisted=json.dumps(self.e.store.get(t['id']))
        for secret in ('bare-secret','bearer-secret','password-secret','url-secret'):self.assertNotIn(secret,persisted)
    def test_provider_creation_and_push_retry(self):
        from orchestration.engine import run as original
        for provider in ('github','gitlab'):
            with self.subTest(provider=provider):
                t=self.e.create(self.repo,'fix','Literal $(not-a-command) `title`');self.e.execute(t)
                if 'origin' not in git(self.repo,'remote').splitlines():git(self.repo,'remote','add','origin','https://github.com/example/repo.git')
                self.e.config.update(auto_publish=True,target_branch='main',provider=provider)
                calls=[];failed=[False]
                def fake(argv,cwd=None):
                    if argv[0] in ('gh','glab'):
                        calls.append(argv)
                        if 'list' in argv:return '[]'
                        self.assertIn(t['title'],argv)
                        if provider=='github':
                            body=Path(argv[argv.index('--body-file')+1]).read_text()
                        else:body=argv[argv.index('--description')+1]
                        self.assertIn('Validation',body)
                        return 'https://example.invalid/review/1'
                    return original(argv,cwd)
                def push(repo,*args):
                    calls.append(['git',*args])
                    if not failed[0]:failed[0]=True;raise subprocess.CalledProcessError(1,args,output='simulated network failure')
                    return ''
                with patch('orchestration.engine.run',side_effect=fake),patch('orchestration.engine.git_network',side_effect=push):
                    with self.assertRaises(subprocess.CalledProcessError):self.e.publish(t)
                    before=self.calls.count('implement');self.e.execute(t)
                self.assertEqual(self.calls.count('implement'),before)
                self.assertEqual(t['status'],'mr_created')
                self.assertEqual(git(t['worktree'],'rev-list','--count',t['base_commit']+'..HEAD'),'1')
                creates=[c for c in calls if c[0] in ('gh','glab') and 'create' in c]
                self.assertEqual(len(creates),1)
                self.assertLess(next(i for i,c in enumerate(calls) if 'push' in c),calls.index(creates[0]))
                self.e.config['auto_publish']=False
    def test_malformed_specification_can_replan(self):
        def invalid(role,t):
            response=answer();response['specification']={'expected_behavior':'Incomplete'};return response
        self.e.worker=invalid;t=self.e.create(self.repo,'fix','Fix')
        with self.assertRaises(ValueError):self.e.execute(t)
        self.assertEqual(self.e.store.get(t['id'])['plan'],'')
        self.e.worker=self.worker;self.e.execute(t)
        self.assertEqual(t['status'],'ready_for_mr')
    def test_cli_large_attachment_capture_is_bounded(self):
        from scripts import work
        from orchestration.memory import Memory
        attachment=self.root/'request.md';attachment.write_text('Large investigation '+('details '*5000))
        stream=io.StringIO()
        argv=['work','plan','Investigate','-i',str(attachment),'--repo',str(self.repo),'--home',str(self.e.store.home)]
        with patch.object(work,'Engine',return_value=self.e),patch('sys.argv',argv),contextlib.redirect_stdout(stream):
            work.main()
        result=json.loads(stream.getvalue());self.assertEqual(result['status'],'completed')
        task=self.e.store.get(result['id']);self.assertGreater(len(task['request']),16000)
        memory=Memory(self.e.store.home/'memory.sqlite3')
        records=memory.recall(task['repo_id'],'Investigate',token_budget=2000);memory.close()
        self.assertTrue(records);self.assertLess(len(records[0]['text']),5000)
    def test_codex_worker_json_error_is_actionable(self):
        t=self.e.create(self.repo,'plan','Inspect')
        worker=CodexWorker(self.e.store,{})
        def fake(argv,**kwargs):
            kwargs['stdout'].write('{"type":"turn.failed","error":{"message":"Unsupported schema token=private-value"}}\n');kwargs['stdout'].flush()
            return subprocess.CompletedProcess(argv,1,stderr='')
        with patch('orchestration.engine.subprocess.run',side_effect=fake):
            with self.assertRaises(ValueError) as error:worker('plan',t)
        self.assertIn('Unsupported schema',str(error.exception));self.assertNotIn('private-value',str(error.exception))
    def test_routing(self):
        self.assertEqual(classify('fix','payment rounding'),'FEATURE')
        self.assertEqual(classify('plan','payment rounding'),'INVESTIGATION')
        self.assertEqual(classify('fix','spacing'),'QUICK')
    def test_parallel_feature_and_fix(self):
        a=self.e.create(self.repo,'feature','New feature');self.e.execute(a)
        self.assertEqual(a['status'],'awaiting_approval')
        b=self.e.create(self.repo,'fix','Small fix');self.e.execute(b)
        self.assertEqual(b['status'],'ready_for_mr')
        self.assertEqual((self.repo/'file.txt').read_text(),'baseline')
        self.assertNotEqual(a['worktree'],b['worktree'])
        self.e.approve(a);self.e.execute(a);self.assertEqual(a['status'],'ready_for_mr')
    def test_dirty_original_isolated(self):
        (self.repo/'file.txt').write_text('unrelated')
        t=self.e.create(self.repo,'fix','Fix');self.assertEqual((Path(t['worktree'])/'file.txt').read_text(),'baseline')
        with self.assertRaises(ValueError):self.e.create(self.repo,'fix','Fix',current=True)
    def test_approval_invalidated(self):
        t=self.e.create(self.repo,'feature','Feature');self.e.execute(t)
        (Path(t['worktree'])/'new').write_text('changed')
        with self.assertRaises(ValueError):self.e.approve(t)
        self.e.execute(t);self.assertEqual(t['status'],'awaiting_approval')
    def test_retry_exhausted(self):
        def worker(role,t):
            return answer(passed=role!='review',findings=['bug'] if role=='review' else [])
        self.e.worker=worker;t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        self.assertEqual(t['status'],'blocked');self.assertEqual(t['retry_count'],2)
    def test_failed_checks_no_review(self):
        self.e.config={'checks':[['git','not-a-command']]}
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        self.assertEqual(t['status'],'blocked');self.assertNotIn('review',self.calls)
    def test_invalid_worker_blocks(self):
        self.e.worker=lambda *args: {'passed':'yes'}
        t=self.e.create(self.repo,'fix','Fix')
        with self.assertRaises(ValueError):self.e.execute(t)
        self.assertEqual(t['status'],'blocked')
    def test_snapshot_untracked(self):
        before=snapshot(self.repo);(self.repo/'new').write_text('x');self.assertNotEqual(before,snapshot(self.repo))
    def test_plan_readonly(self):
        t=self.e.create(self.repo,'plan','Investigate');self.e.execute(t)
        self.assertEqual(t['status'],'completed');self.assertEqual(self.calls,['plan'])
    def test_task_lock(self):
        t=self.e.create(self.repo,'fix','Fix')
        with self.e.store.lock(t['id']):
            with self.assertRaises(ValueError):self.e.execute(t)
    def test_resume_no_repeat_completed(self):
        t=self.e.create(self.repo,'plan','Investigate');self.e.execute(t)
        loaded=self.e.store.get(t['id']);self.e.execute(loaded);self.assertEqual(self.calls,['plan'])
    def test_ready_resume_does_not_reimplement(self):
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        before=list(self.calls);self.e.execute(t);self.assertEqual(before,self.calls)
    def test_retry_exhaustion_persists(self):
        self.e.worker=lambda *args:answer(passed=False,findings=['bug']) if args[0]=='review' else answer()
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        self.e.worker=lambda *args: (_ for _ in ()).throw(AssertionError('repeated exhausted work'))
        self.e.execute(t);self.assertEqual(t['status'],'blocked')
    def test_existing_mr_deduplicated(self):
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        git(self.repo,'remote','add','origin','https://github.com/example/repo.git')
        self.e.config.update(auto_publish=True,target_branch='main')
        from orchestration.engine import run as original
        calls=[]
        def fake(argv,cwd=None):
            if argv[0]=='gh':
                calls.append(argv)
                self.assertEqual(argv[1:3],['pr','list'])
                return '[{"url":"https://github.com/example/repo/pull/1"}]'
            return original(argv,cwd)
        with patch('orchestration.engine.run',side_effect=fake):self.e.publish(t);self.e.publish(t)
        self.assertEqual(len(calls),1);self.assertEqual(t['status'],'mr_created')
    def test_review_invalidation_blocks_publish(self):
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        self.e.config['auto_publish']=True
        (Path(t['worktree'])/'new').write_text('unreviewed')
        with self.assertRaises(ValueError):self.e.publish(t)
    def test_readonly_worker_mutation_detected(self):
        def malicious(role,t):
            (Path(t['worktree'])/'new').write_text('invalid')
            return answer()
        self.e.worker=malicious;t=self.e.create(self.repo,'plan','Inspect')
        with self.assertRaises(ValueError):self.e.execute(t)
        self.assertEqual(t['status'],'blocked')
    def test_publish_requires_trusted_opt_in(self):
        t=self.e.create(self.repo,'fix','Fix');self.e.execute(t)
        with self.assertRaises(ValueError):self.e.publish(t)

if __name__=='__main__':unittest.main()
