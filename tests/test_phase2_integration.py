"""Seven-task integration: real queue/engine/SQLite/Git/checks/dashboard HTTP.

Model responses and provider responses are controlled simulations. Scheduler
launches run_job in threads so no paid inference or external MR is created.
Daemon process ownership is tested separately in test_service.py.
"""
import collections
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from orchestration.dashboard import Dashboard
from orchestration.engine import Engine, SPEC_FIELDS, git, run
from orchestration.queue import QueueManager
from orchestration.service import Service, active_runs


class PhaseTwoIntegrationTests(unittest.TestCase):
    def test_seven_tasks_approval_failure_dependency_restart_and_dashboard(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            repo = root / 'application'
            repo.mkdir()
            git(repo, 'init', '-q')
            git(repo, 'config', 'user.name', 'Integration')
            git(repo, 'config', 'user.email', 'integration@example.invalid')
            (repo / 'baseline.txt').write_text('original\n')
            git(repo, 'add', '.')
            git(repo, 'commit', '-qm', 'Initial')
            target = git(repo, 'branch', '--show-current')
            git(repo, 'remote', 'add', 'origin', 'https://github.com/test-only/example.git')
            home = root / 'runtime'
            home.mkdir(mode=0o700)
            config = {'max_workers': 3, 'auto_publish': True, 'target_branch': target,
                      'checks': [[sys.executable, '-c', 'from pathlib import Path; import sys; sys.exit(1 if Path("failure.bad").exists() else 0)']]}
            (home / 'config.json').write_text(json.dumps(config))
            calls = collections.Counter()
            counter_lock = threading.Lock()
            observed_maximum = [0]
            publications, create_counts = {}, collections.Counter()
            interrupted_publication = set()

            def worker(role, task):
                key = task['queue_item']
                with counter_lock:
                    calls[key, role] += 1
                    attempt = calls[key, role]
                    observed_maximum[0] = max(observed_maximum[0], len(active_runs(service.store)))
                time.sleep(.12)  # Make concurrent leases observable, not simulated progress.
                if role == 'implement':
                    location = Path(task['worktree'])
                    (location / (key + '.txt')).write_text('Verified implementation\n')
                    bad = location / 'failure.bad'
                    if key == 'BLOCKED' or (key == 'CORRECT' and attempt == 1):
                        bad.write_text('Regression fixture\n')
                    else:
                        bad.unlink(missing_ok=True)
                return {'summary': 'Controlled worker completed ' + role,
                        'plan': 'Implement the requested task in its own file; run configured regression checks.',
                        'risk': 'high' if key == 'FEATURE' else 'low', 'passed': True, 'findings': [],
                        'specification': {field: 'Verified task contract: ' + field for field in SPEC_FIELDS}}

            def provider(argv, cwd=None):
                if argv[:3] == ['gh', 'pr', 'list']:
                    branch = argv[argv.index('--head') + 1]
                    return json.dumps([{'url': publications[branch]}] if branch in publications else [])
                if argv[:3] == ['gh', 'pr', 'create']:
                    branch = argv[argv.index('--head') + 1]
                    create_counts[branch] += 1
                    publications[branch] = 'https://github.com/test-only/example/pull/' + str(len(publications) + 1)
                    if argv[argv.index('--title') + 1].startswith('Fix publication') and branch not in interrupted_publication:
                        interrupted_publication.add(branch)
                        raise RuntimeError('Simulated client interruption after provider created draft')
                    return publications[branch]
                if argv[0] == 'git' and 'push' in argv:
                    return ''  # Never contact a remote. Commits and ancestry remain real.
                return run(argv, cwd=cwd)

            engine = Engine(home, worker)
            service = Service(home)
            service.engine = engine
            queues = QueueManager(engine)
            document = repo / 'TODO.md'
            document.write_text('''# Integration queue
- [ ] Fix foundational utility
  - ID: BASE
- [ ] Fix regression requiring correction
  - ID: CORRECT
- [ ] Implement approval delegation
  - ID: FEATURE
  - Type: feature
- [ ] Fix persistent failing scenario
  - ID: BLOCKED
- [ ] Investigate date formatting
  - ID: INVESTIGATE
- [ ] Fix dependent interface
  - ID: DEPENDENT
  - Depends-On: BASE
- [ ] Fix publication retry
  - ID: PUBLISH
''')
            queue = queues.register(document, sync=True)
            children = []

            class ThreadProcess:
                def __init__(self, owner, job):
                    self.thread = threading.Thread(target=owner.run_job, args=(job,))
                    children.append(self.thread)
                    self.thread.start()
                def poll(self):
                    return None if self.thread.is_alive() else 0

            def launch(owner, job, log):
                return ThreadProcess(owner, job)

            def tasks_by_key():
                return {t['queue_item']: t for t in service.store.tasks()}

            def drive_until(predicate, seconds=45):
                deadline = time.monotonic() + seconds
                while time.monotonic() < deadline:
                    service.tick()
                    observed_maximum[0] = max(observed_maximum[0], len(active_runs(service.store)))
                    if predicate():
                        return
                    time.sleep(.04)
                self.fail('Scheduler did not settle: ' + json.dumps({k: (v['status'], v.get('checkpoint')) for k, v in tasks_by_key().items()}))

            try:
                with patch('orchestration.engine.run', side_effect=provider), patch.object(Service, '_launch_worker', new=launch):
                    initial_expected = {'BASE': 'mr_created', 'CORRECT': 'mr_created', 'FEATURE': 'awaiting_approval',
                                        'BLOCKED': 'blocked', 'INVESTIGATE': 'completed', 'PUBLISH': 'ready_for_mr'}
                    drive_until(lambda: all(tasks_by_key().get(key, {}).get('status') == state for key, state in initial_expected.items()))
                    for child in children:
                        child.join(10)
                    self.assertEqual(observed_maximum[0], 3)
                    self.assertEqual(active_runs(service.store), [])
                    self.assertNotIn('DEPENDENT', tasks_by_key())
                    self.assertEqual(calls['CORRECT', 'implement'], 2)
                    self.assertEqual(calls['CORRECT', 'review'], 1)
                    self.assertEqual(calls['BLOCKED', 'implement'], 3)
                    self.assertEqual(calls['BLOCKED', 'review'], 0)
                    self.assertEqual(calls['FEATURE', 'implement'], 0)
                    before = tasks_by_key()
                    isolated = [t['worktree'] for t in before.values() if not t['current_branch']]
                    self.assertEqual(len(isolated), len(set(isolated)))
                    self.assertEqual((repo / 'baseline.txt').read_text(), 'original\n')
                    self.assertTrue(any(event['kind'] == 'validation_finished' and 'failed' in event['message']
                                        for event in service.events(before['CORRECT']['id'])))

                    # Reconstruct the scheduler from persisted state, without
                    # reimporting tasks or duplicating completed operations.
                    original_ids = {t['id'] for t in before.values()}
                    service = Service(home)
                    service.engine = Engine(home, worker)
                    queues = QueueManager(service.engine)
                    service.action(before['FEATURE']['id'], 'approve')
                    service.action(before['PUBLISH']['id'], 'publish')
                    # Explicit human merge simulation: the queue itself never merges.
                    git(repo, 'merge', '--ff-only', before['BASE']['branch'])
                    final_expected = {**initial_expected, 'FEATURE': 'mr_created', 'PUBLISH': 'mr_created', 'DEPENDENT': 'mr_created'}
                    drive_until(lambda: all(tasks_by_key().get(key, {}).get('status') == state for key, state in final_expected.items()))
                    for child in children:
                        child.join(10)
                    service.tick()  # Synchronize final checkboxes from durable results.
                    tasks = tasks_by_key()
                    self.assertTrue(original_ids <= {t['id'] for t in tasks.values()})
                    self.assertEqual(len(tasks), 7)
                    self.assertEqual(set(create_counts.values()), {1})
                    self.assertEqual(len(publications), 5)
                    self.assertEqual(calls['PUBLISH', 'implement'], 1)
                    self.assertEqual(calls['FEATURE', 'plan'], 1)
                    self.assertTrue((Path(tasks['DEPENDENT']['worktree']) / 'BASE.txt').is_file())
                    self.assertEqual(document.read_text().count('- [x]'), 6)
                    self.assertIn('- [ ] Fix persistent failing scenario', document.read_text())
                    self.assertLessEqual(observed_maximum[0], 3)

                    # Real authenticated loopback HTTP; production view uses the
                    # same persisted state, not seeded dashboard examples.
                    dashboard = Dashboard(home, 0, service=service, queues=queues)
                    thread = threading.Thread(target=dashboard.serve)
                    thread.start()
                    try:
                        connection = http.client.HTTPConnection('127.0.0.1', dashboard.port, timeout=5)
                        connection.request('GET', '/api/overview', headers={'Authorization': 'Bearer ' + dashboard.token})
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        overview = json.loads(response.read())
                        connection.close()
                        self.assertEqual({t['id']: t['status'] for t in overview['tasks']},
                                         {t['id']: t['status'] for t in tasks.values()})
                        self.assertEqual(overview['scheduler']['available_slots'], 3)
                        self.assertEqual(overview['queues'][0]['summary']['blocked'], 1)
                    finally:
                        dashboard.http.shutdown()
                        thread.join(5)
            finally:
                for child in children:
                    child.join(10)


if __name__ == '__main__':
    unittest.main()
