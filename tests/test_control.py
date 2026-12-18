import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts.control import main
from orchestration.engine import git

class ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.repo=self.root/'project';self.repo.mkdir()
        git(self.repo,'init','-q');git(self.repo,'-c','user.name=Test','-c','user.email=test@example.invalid','commit','--allow-empty','-qm','Initial')
        self.home=self.root/'runtime';self.queue=self.repo/'TODO.md'
        self.queue.write_text('- [ ] Fix spacing\n- [x] Already done\n')
    def invoke(self,*args):
        out=io.StringIO()
        with contextlib.redirect_stdout(out):main([*args,'--home',str(self.home),'--repo',str(self.repo)])
        return json.loads(out.getvalue())
    def test_dryrun_has_no_task_or_process(self):
        with patch('scripts.control.Service.start',side_effect=AssertionError('started')):
            result=self.invoke('queue',str(self.queue),'--dry-run','--max-workers','2')
        self.assertEqual(len(result['items']),2)
        self.assertFalse((self.home/'worktrees').exists())
        self.assertFalse((self.home/'config.json').exists())
    def test_queue_repeat_registration_preserves_identity(self):
        with patch('scripts.control.Service.start'):
            first=self.invoke('queue',str(self.queue))
            second=self.invoke('queue',str(self.queue))
        self.assertEqual(first['id'],second['id'])
        self.assertEqual(len(self.invoke('queue','status')),1)
    def test_global_limit_is_explicit_cli_config(self):
        with patch('scripts.control.Service.start'):
            self.invoke('queue',str(self.queue),'--max-workers','2')
        self.assertEqual(json.loads((self.home/'config.json').read_text())['max_workers'],2)
    def test_pause_resume_stop(self):
        with patch('scripts.control.Service.start'):
            queue=self.invoke('queue',str(self.queue))
            self.assertEqual(self.invoke('queue','pause',queue['id'])[0]['state'],'paused')
            self.assertEqual(self.invoke('queue','resume',queue['id'])[0]['state'],'running')
            self.assertEqual(self.invoke('queue','stop',queue['id'])[0]['state'],'stopped')
