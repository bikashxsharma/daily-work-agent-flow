import concurrent.futures
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from orchestration.memory import Memory, cass_recall, sanitize


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.memory = Memory(self.root / 'private' / 'memory.sqlite')

    def test_scope_and_explicit_global_preference(self):
        self.memory.remember('repo-a', 'payroll date parser')
        self.memory.remember('repo-b', 'payroll confidential formula')
        self.memory.remember('repo-a', 'Prefer existing utilities', kind='personal',
                             confidence='explicit', global_preference=True)
        rows = self.memory.recall('repo-a', 'payroll', token_budget=1000)
        self.assertEqual(len(rows), 2)
        self.assertFalse(any('confidential' in r['text'] for r in rows))
        with self.assertRaises(ValueError):
            self.memory.remember('repo-a', 'Inferred habit', global_preference=True)

    def test_dedup_correction_forgetting_rebuild(self):
        first = self.memory.remember('a', 'Use old utility', kind='personal')
        second = self.memory.remember('a', 'use  old utility', kind='personal')
        self.assertEqual(first, second)
        self.memory.correct(first, 'Use existing formatter')
        self.assertEqual(self.memory.recall('a', 'old'), [])
        self.memory.rebuild()
        row = self.memory.recall('a', 'formatter')[0]
        self.assertEqual(row['version'], 2)
        self.assertTrue(self.memory.forget(first))
        self.assertEqual(self.memory.recall('a'), [])
        self.assertNotIn(b'Use old utility', self.memory.path.read_bytes())

    def test_disabled_persists_and_can_be_reenabled(self):
        self.memory.set_enabled(False)
        other = Memory(self.memory.path)
        self.assertIsNone(other.remember('a', 'Do not retain'))
        self.assertEqual(other.recall('a'), [])
        other.set_enabled(True)
        self.assertIsNotNone(other.capture_task('a', 'DW-1', 'Fixed formatting'))

    def test_concurrent_updates_and_dedup(self):
        def capture(n):
            store = Memory(self.memory.path)
            store.remember('a', 'shared recurring fix')
            store.capture_task('a', n, f'Unique task {n}')
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(capture, range(30)))
        self.assertEqual(len(self.memory.recall('a', '', token_budget=10000, limit=100)), 31)

    def test_ranking_and_budget(self):
        self.memory.remember('a', 'date formatting fix')
        self.memory.remember('a', 'unrelated newer task')
        rows = self.memory.recall('a', 'date formatting', token_budget=500)
        self.assertEqual(rows[0]['text'], 'date formatting fix')
        self.assertLessEqual(len(json.dumps(rows).encode()), 2000)
        self.assertEqual(self.memory.recall('a', '', token_budget=1), [])

    def test_secrets_and_permissions(self):
        original = 'password=hunter2 token is sk-abcdefghijklmnopqrst https://user:pass@example.com'
        result = sanitize(original)
        for value in ('hunter2', 'sk-abcdefghijklmnopqrst', 'user:pass'):
            self.assertNotIn(value, result)
        self.memory.remember('a', original, source='api_key=private')
        self.assertNotIn(b'hunter2', self.memory.path.read_bytes())
        self.assertEqual(self.memory.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.memory.path.parent.stat().st_mode & 0o777, 0o700)
        link = self.root / 'link'
        link.symlink_to(self.memory.path)
        with self.assertRaises(ValueError):
            Memory(link)

    def test_cass_is_opt_in_filtered_and_read_only(self):
        payload = {'hits': [{'workspace': '/repo', 'snippet': 'Relevant history'},
                            {'workspace': '/other', 'snippet': 'Private history'}]}
        with patch('orchestration.memory.subprocess.run', return_value=SimpleNamespace(stdout=json.dumps(payload))) as run:
            self.assertEqual(cass_recall('/repo', 'query'), [])
            run.assert_not_called()
            result = cass_recall('/repo', 'query', enabled=True)
            self.assertEqual(len(result), 1)
            self.assertIn('--no-maintenance', run.call_args.args[0])
            self.assertIn('--workspace', run.call_args.args[0])
        with patch('orchestration.memory.subprocess.run', return_value=SimpleNamespace(stdout='{"hits":[],"budget":{"timed_out":true}}')):
            with self.assertRaises(ValueError):
                cass_recall('/repo', 'query', enabled=True)


if __name__ == '__main__':
    unittest.main()
