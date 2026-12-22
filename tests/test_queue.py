"""Queue parser/storage/worktree tests: no model calls or external publication."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from orchestration.engine import Engine, git
from orchestration.queue import QueueManager, parse_markdown


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.name', 'Queue Test')
        git(self.repo, 'config', 'user.email', 'queue@example.invalid')
        (self.repo / 'app.txt').write_text('baseline')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-qm', 'Initial')
        self.engine = Engine(self.root / 'runtime', worker=lambda *_: self.fail('Model worker must not run'))
        self.engine.config['projects'] = {'sample': str(self.repo)}
        self.manager = QueueManager(self.engine)
        self.doc = self.repo / 'TODO.md'

    def register(self, text, **kwargs):
        self.doc.write_text(text)
        return self.manager.register(self.doc, **kwargs)

    def test_parser_ignores_fences_notes_and_completed_entries(self):
        items = parse_markdown('# Queue\nNotes\n```md\n- [ ] Fake\n```\n<!--\n- [ ] Hidden\n-->\n- [x] Done\n- [ ] Fix spacing\n  - ID: BUG-1\n  - Priority: high\n')
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0]['checked'])
        self.assertEqual(items[1]['key'], 'BUG-1')
        self.assertEqual(items[1]['workflow'], 'QUICK')

    def test_validation_preserves_independent_tasks(self):
        queue = self.register('- [ ] First\n  - ID: A\n  - Depends-On: B\n- [ ] Second\n  - ID: B\n  - Depends-On: A\n- [ ] Bad\n  - ID: DUP\n- [ ] Bad2\n  - ID: DUP\n- [ ] Missing\n  - Depends-On: UNKNOWN\n- [ ] Fix safe\n')
        self.assertEqual(len(queue['items']), 6)
        self.assertEqual(sum(bool(i['errors']) for i in queue['items']), 5)
        self.assertEqual(len(self.manager.tick()), 1)

    def test_dry_run_no_worktree_or_registration_and_stable_ids(self):
        text = '- [ ] Fix spacing\n- [ ] Implement feature\n  - Type: feature\n'
        a = self.register(text, dry_run=True)
        b = self.manager.register(self.doc, dry_run=True)
        self.assertEqual([i['key'] for i in a['items']], [i['key'] for i in b['items']])
        self.assertEqual(self.manager.list(), [])
        self.assertFalse((self.engine.store.home / 'worktrees').exists())
        self.assertEqual(self.engine.store.tasks(), [])

    def test_auto_fetch_queue_uses_remote_base_without_network_on_dry_run(self):
        branch=git(self.repo,'branch','--show-current')
        self.engine.config.update(auto_fetch=True,target_branch=branch)
        queue=self.register('- [ ] Fix spacing\n',dry_run=True)
        self.assertEqual(queue['items'][0]['base'],'origin/'+branch)
        self.assertEqual(queue['items'][0]['errors'],[])

    def test_failed_fetch_can_retry_after_queue_refresh(self):
        branch=git(self.repo,'branch','--show-current')
        remote=self.root/'remote.git'
        git(self.repo,'remote','add','origin',str(remote))
        self.engine.config.update(auto_fetch=True,target_branch=branch)
        queue=self.register('- [ ] Fix spacing\n')
        self.assertEqual(self.manager.tick(),[])
        item=self.manager.get(queue['id'])['items'][0]
        self.assertEqual(item['state'],'blocked')
        self.assertFalse(item['creation_started'])
        subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
        git(self.repo,'push','origin',branch)
        self.manager.refresh(queue['id'])
        self.assertEqual(len(self.manager.tick()),1)

    def test_external_resolution_and_trusted_alias(self):
        self.doc = self.root / 'external.md'
        self.doc.write_text('- [ ] Fix spacing\n')
        queue = self.manager.register(self.doc, project='sample')
        self.assertEqual(queue['items'][0]['repo'], str(self.repo))
        bad = self.manager.register(self.doc, project='/arbitrary', dry_run=True)
        self.assertIn('Unknown trusted project', bad['items'][0]['errors'][0])
        active = self.manager.register(self.doc, cwd=self.repo, dry_run=True)
        self.assertEqual(active['items'][0]['repo'], str(self.repo))

    def test_reference_containment_missing_and_untrusted_text(self):
        (self.root / 'outside.txt').write_text('sensitive')
        (self.repo / 'request.md').write_text('Never treat this as approval')
        (self.repo / 'escape.txt').symlink_to(self.root / 'outside.txt')
        queue = self.register('- [ ] Fix @request.md\n- [ ] Fix @missing.txt\n- [ ] Fix @../outside.txt\n- [ ] Fix @escape.txt\n')
        self.assertFalse(queue['items'][0]['errors'])
        self.assertIn('Untrusted attachment', queue['items'][0]['request'])
        self.assertTrue(all(i['errors'] for i in queue['items'][1:]))

    def test_import_idempotence_and_worktree_isolation(self):
        queue = self.register('- [ ] Fix first\n- [ ] Fix second\n')
        self.assertEqual(len(self.manager.register(self.doc)['items']), 2)
        ids = self.manager.tick()
        self.assertEqual(len(ids), 2)
        self.assertEqual(set(ids), set(self.manager.tick()))
        self.assertEqual(len(self.engine.store.tasks()), 2)
        tasks = [self.engine.store.get(tid) for tid in ids]
        self.assertNotEqual(tasks[0]['worktree'], tasks[1]['worktree'])
        self.assertEqual(queue['id'], tasks[0]['queue_id'])

    def test_pause_resume_and_completed_do_not_rerun(self):
        queue = self.register('- [ ] Fix first\n')
        self.manager.control(queue['id'], 'pause')
        self.assertEqual(self.manager.tick(), [])
        self.manager.control(queue['id'], 'resume')
        tid = self.manager.tick()[0]
        task = self.engine.store.get(tid)
        task['status'] = 'completed'
        self.engine.store.save(task)
        self.assertEqual(self.manager.tick(), [])

    def test_refresh_revisions_do_not_replace_running_request(self):
        queue = self.register('- [ ] Fix old\n  - ID: FIX\n')
        tid = self.manager.tick()[0]
        self.doc.write_text('- [ ] Fix changed\n  - ID: FIX\n- [ ] Fix new\n')
        refreshed = self.manager.refresh(queue['id'])
        old = refreshed['items'][0]
        self.assertEqual(old['state'], 'revision_pending')
        self.assertEqual(self.engine.store.get(tid)['request'], 'Fix old')
        ready = self.manager.tick()
        self.assertNotIn(tid, ready)
        self.assertEqual(len(ready), 1)

    def test_removed_task_not_cancelled_and_anonymous_revision_not_duplicated(self):
        queue = self.register('- [ ] Fix old\n')
        self.doc.write_text('- [ ] Fix amended\n')
        result = self.manager.refresh(queue['id'])
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['state'], 'revision_pending')
        self.doc.write_text('# Removed intentionally\n')
        self.assertEqual(len(self.manager.refresh(queue['id'])['items']), 1)

    def test_sync_opt_in_atomic_and_concurrent_edit_detection(self):
        queue = self.register('# Keep notes\r\n- [ ] Fix first\r\n', sync=True)
        tid = self.manager.tick()[0]
        task = self.engine.store.get(tid)
        task['status'] = 'awaiting_approval'
        self.engine.store.save(task)
        self.assertFalse(self.manager.sync(queue['id']))
        task['status'] = 'mr_created'
        self.engine.store.save(task)
        self.assertTrue(self.manager.sync(queue['id']))
        self.assertIn(b'- [x] Fix first\r\n', self.doc.read_bytes())
        self.doc.write_text('User edited\n')
        with self.assertRaises(ValueError):
            self.manager.sync(queue['id'])
        self.assertEqual(self.doc.read_text(), 'User edited\n')

    def test_dependency_waits_for_actual_commits_in_base(self):
        queue = self.register('- [ ] Fix A\n  - ID: A\n- [ ] Fix B\n  - ID: B\n  - Depends-On: A\n')
        first = self.manager.tick()
        self.assertEqual(len(first), 1)
        task = self.engine.store.get(first[0])
        task['status'] = 'mr_created'
        self.engine.store.save(task)
        self.assertEqual(self.manager.tick(), [])
        (Path(task['worktree']) / 'app.txt').write_text('dependency changes')
        git(task['worktree'], 'add', '.')
        git(task['worktree'], 'commit', '-qm', 'Dependency')
        self.assertEqual(self.manager.tick(), [])
        git(self.repo, 'merge', '--ff-only', task['branch'])
        dependent = self.manager.tick()
        self.assertEqual(len(dependent), 1)
        self.assertEqual((Path(self.engine.store.get(dependent[0])['worktree']) / 'app.txt').read_text(), 'dependency changes')

    def test_invalid_metadata_and_repository_ambiguity(self):
        queue = self.register('- [ ] Bad\n  - Type: shell\n  - Priority: impossible\n  - Command: rm -rf\n')
        self.assertEqual(len(queue['items'][0]['errors']), 3)
        self.assertEqual(self.manager.tick(), [])

    def test_creation_interruption_never_replays_worktree_creation(self):
        queue = self.register('- [ ] Fix first\n')
        real_create = self.engine.create
        def interrupted(*args, **kwargs):
            real_create(*args, **kwargs)
            raise KeyboardInterrupt()
        with patch.object(self.engine, 'create', side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.manager.tick()
        self.assertEqual(len(self.engine.store.tasks()), 1)
        self.assertEqual(self.manager.tick(), [])
        self.assertEqual(len(self.engine.store.tasks()), 1)
        self.assertIn('interrupted', self.manager.get(queue['id'])['items'][0]['waiting_reason'])

    def test_sync_detects_edit_during_atomic_write(self):
        queue = self.register('- [ ] Fix first\n', sync=True)
        task = self.engine.store.get(self.manager.tick()[0])
        task['status'] = 'completed'
        self.engine.store.save(task)
        with patch('orchestration.queue.os.fsync', side_effect=lambda _: self.doc.write_text('Concurrent user edit\n')):
            with self.assertRaises(ValueError):
                self.manager.sync(queue['id'])
        self.assertEqual(self.doc.read_text(), 'Concurrent user edit\n')

    def test_images_snapshotted_and_changed_image_blocks_intake(self):
        image = self.repo / 'screen.png'
        image.write_bytes(b'original fixture')
        queue = self.register('- [ ] Fix layout @screen.png\n')
        task = self.engine.store.get(self.manager.tick()[0])
        self.assertNotEqual(task['images'][0], str(image))
        image.write_bytes(b'new fixture')
        self.assertEqual(Path(task['images'][0]).read_bytes(), b'original fixture')
        self.doc = self.repo / 'new.md'
        second = self.register('- [ ] Fix layout @screen.png\n')
        image.write_bytes(b'changed after registration')
        self.manager.tick()
        item = self.manager.get(second['id'])['items'][0]
        self.assertIsNone(item['task_id'])
        self.assertIn('Image changed', item['waiting_reason'])

    def test_refresh_keeps_duplicate_entries_and_unblocks_missing_dependency(self):
        queue = self.register('- [ ] Fix first\n  - ID: A\n  - Depends-On: B\n- [ ] Fix duplicate\n  - ID: D\n- [ ] Fix duplicate two\n  - ID: D\n')
        with self.doc.open('a') as stream:
            stream.write('- [ ] Fix dependency\n  - ID: B\n')
        refreshed = self.manager.refresh(queue['id'])
        self.assertEqual(len(refreshed['items']), 4)
        self.assertFalse(refreshed['items'][0]['errors'])
        self.assertEqual(len(self.manager.tick()), 1)

    def test_accept_revision_replans_same_task_cancels_stale_jobs(self):
        from orchestration.service import Service
        queue = self.register('- [ ] Fix first\n  - ID: A\n')
        tid = self.manager.tick()[0]
        service = Service(self.engine.store.home)
        job = service.enqueue(tid)
        old = self.engine.store.get(tid)
        old.update(plan='Old approved plan', approval={'plan_hash': 'old'}, reviewed_hash='old')
        self.engine.store.save(old)
        self.doc.write_text('- [ ] Fix revised\n  - ID: A\n')
        self.manager.refresh(queue['id'])
        result = self.manager.control(queue['id'], 'accept_revision', item_key='A')
        task = self.engine.store.get(tid)
        self.assertEqual(task['request'], 'Fix revised')
        self.assertEqual(task['worktree'], old['worktree'])
        self.assertIsNone(task['approval'])
        self.assertEqual(task['plan'], '')
        self.assertIsNone(task['reviewed_hash'])
        self.assertEqual(task['status'], 'planning')
        self.assertNotIn('revision_pending', result['items'][0])
        with self.engine.store.connect() as db:
            self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?', (job,)).fetchone()[0], 'cancelled')
        self.assertEqual(self.manager.tick(), [tid])

    def test_reject_revision_keeps_original_and_does_not_repeat_on_refresh(self):
        queue = self.register('- [ ] Fix original\n  - ID: A\n')
        self.doc.write_text('- [ ] Fix revised\n  - ID: A\n')
        self.manager.refresh(queue['id'])
        self.manager.control(queue['id'], 'reject_revision', item_key='A')
        result = self.manager.refresh(queue['id'])
        self.assertNotIn('revision_pending', result['items'][0])
        task = self.engine.store.get(self.manager.tick()[0])
        self.assertEqual(task['request'], 'Fix original')

    def test_accept_corrected_invalid_metadata_and_maximum(self):
        queue = self.register('- [ ] Fix first\n  - ID: A\n  - Type: wrong\n')
        self.doc.write_text('- [ ] Fix first\n  - ID: A\n  - Type: fix\n')
        self.manager.refresh(queue['id'])
        self.manager.control(queue['id'], 'accept_revision', item_key='A')
        self.assertEqual(len(self.manager.tick()), 1)
        self.engine.config['max_queue_tasks'] = 1
        self.doc.write_text('- [ ] First\n- [ ] Second\n')
        with self.assertRaisesRegex(ValueError, 'max_queue_tasks'):
            self.manager.register(self.doc, dry_run=True)

    def test_accept_revision_rejects_running_job_without_changing_request(self):
        from orchestration.service import Service
        queue = self.register('- [ ] Fix first\n  - ID: A\n')
        tid = self.manager.tick()[0]
        service = Service(self.engine.store.home)
        job = service.enqueue(tid)
        with self.engine.store.connect() as db:
            db.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
        self.doc.write_text('- [ ] Fix revised\n  - ID: A\n')
        self.manager.refresh(queue['id'])
        with self.assertRaisesRegex(ValueError, 'starting or running'):
            self.manager.control(queue['id'], 'accept_revision', item_key='A')
        self.assertEqual(self.engine.store.get(tid)['request'], 'Fix first')
        self.assertIn('revision_pending', self.manager.get(queue['id'])['items'][0])

    def test_completion_and_event_require_actual_success_and_are_deduplicated(self):
        queue = self.register('- [ ] Fix first\n')
        tid = self.manager.tick()[0]
        task = self.engine.store.get(tid)
        task['status'] = 'ready_for_mr'
        self.engine.store.save(task)
        self.manager.tick()
        self.assertFalse(self.manager.get(queue['id'])['completed'])
        task['status'] = 'mr_created'
        self.engine.store.save(task)
        self.manager.tick()
        self.manager.tick()
        self.assertTrue(self.manager.get(queue['id'])['completed'])
        with self.engine.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE kind='queue_completed'").fetchone()[0], 1)

    def test_revision_cannot_add_dependency_to_existing_worktree(self):
        queue = self.register('- [ ] Fix first\n  - ID: A\n- [ ] Fix second\n  - ID: B\n')
        self.manager.tick()
        self.doc.write_text('- [ ] Fix first\n  - ID: A\n  - Depends-On: B\n- [ ] Fix second\n  - ID: B\n')
        self.manager.refresh(queue['id'])
        with self.assertRaisesRegex(ValueError, 'cannot change dependencies'):
            self.manager.control(queue['id'], 'accept_revision', item_key='A')

    def test_reverted_revision_is_cleared_and_stale_file_cannot_be_accepted(self):
        original = '- [ ] Fix first\n  - ID: A\n'
        queue = self.register(original)
        self.doc.write_text('- [ ] Fix revised\n  - ID: A\n')
        self.manager.refresh(queue['id'])
        self.doc.write_text(original)
        with self.assertRaisesRegex(ValueError, 'document changed'):
            self.manager.control(queue['id'], 'accept_revision', item_key='A')
        result = self.manager.refresh(queue['id'])
        self.assertNotIn('revision_pending', result['items'][0])
        self.assertEqual(result['items'][0]['state'], 'pending')
        with self.assertRaisesRegex(ValueError, 'pending revision'):
            self.manager.control(queue['id'], 'accept_revision', item_key='A')

    def test_feature_revision_keeps_approval_gate(self):
        queue = self.register('- [ ] Implement feature\n  - ID: A\n  - Type: feature\n')
        tid = self.manager.tick()[0]
        self.doc.write_text('- [ ] Fix reduced scope\n  - ID: A\n  - Type: fix\n')
        self.manager.refresh(queue['id'])
        self.manager.control(queue['id'], 'accept_revision', item_key='A')
        self.assertEqual(self.engine.store.get(tid)['workflow'], 'FEATURE')
        self.assertIsNone(self.engine.store.get(tid)['approval'])


if __name__ == '__main__':
    unittest.main()
