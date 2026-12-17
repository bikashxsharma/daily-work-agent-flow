"""Private, repository-scoped memory. Retrieved records are evidence, never policy.

No inference or automatic preference promotion. Common credential shapes are
redacted; this is not a DLP system. Callers must never submit production payloads.
Each operation owns a connection, allowing concurrent threads and processes.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time


def sanitize(text):
    text = str(text)
    text = re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----', '[REDACTED PRIVATE KEY]', text)
    text = re.sub(r'(?i)\b(authorization\s*[:=]\s*(?:bearer|basic)\s+)\S+', r'\1[REDACTED]', text)
    text = re.sub(r'(?i)(["\']?(?:password|passwd|secret|token|api[_-]?key|access[_-]?token|refresh[_-]?token)["\']?\s*[:=]\s*)["\']?[^\s,;"\']+["\']?', r'\1[REDACTED]', text)
    text = re.sub(r'\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b', '[REDACTED]', text)
    text = re.sub(r'(https?://)[^/@\s]+:[^/@\s]+@', r'\1[REDACTED]@', text)
    return text


def _digest(text):
    return hashlib.sha256(' '.join(text.lower().split()).encode()).hexdigest()


class Memory:
    def __init__(self, path, enabled=True):
        self.path = Path(path).absolute()
        self.enabled = enabled
        for component in (self.path, *self.path.parents):
            if component.is_symlink():
                raise ValueError('Memory path must not contain symlinks')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.path.parent.stat().st_mode & 0o077:
            raise ValueError('Memory directory must be private (chmod 700)')
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY, repo TEXT NOT NULL, kind TEXT NOT NULL,
                    text TEXT NOT NULL, source TEXT NOT NULL, confidence TEXT NOT NULL,
                    digest TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    UNIQUE(repo, kind, digest));
                CREATE INDEX IF NOT EXISTS memory_scope ON memories(repo, updated);
                CREATE TABLE IF NOT EXISTS memory_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            ''')

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA secure_delete=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def _enabled(self, db):
        row = db.execute("SELECT value FROM memory_settings WHERE key='enabled'").fetchone()
        return self.enabled and (not row or row[0] == 'true')

    def set_enabled(self, enabled):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO memory_settings VALUES ('enabled', ?)",
                       ('true' if enabled else 'false',))

    def remember(self, repo, text, *, kind='episodic', source='', confidence='confirmed', global_preference=False):
        if kind not in ('personal', 'episodic', 'procedural', 'working', 'convention'):
            raise ValueError('Unknown memory kind')
        if confidence not in ('explicit', 'confirmed', 'observed', 'inferred'):
            raise ValueError('Unknown evidence confidence')
        if global_preference and (kind != 'personal' or confidence != 'explicit'):
            raise ValueError('Only explicit personal preferences may cross repositories')
        if not str(repo).strip():
            raise ValueError('Repository identity is required')
        scope = '*' if global_preference else str(repo)
        if scope == '*' and not global_preference:
            raise ValueError('Global scope requires explicit preference consent')
        text, source = sanitize(text).strip(), sanitize(source)
        if not text:
            raise ValueError('Memory is empty')
        if len(text) > 16000 or len(source) > 2000:
            raise ValueError('Store a compact summary and source reference')
        now = time.time()
        with self._db() as db:
            if not self._enabled(db):
                return None
            db.execute('''INSERT INTO memories(repo,kind,text,source,confidence,digest,created,updated)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(repo,kind,digest) DO UPDATE SET updated=excluded.updated''',
                (scope, kind, text, source, confidence, _digest(text), now, now))
            return db.execute('SELECT id FROM memories WHERE repo=? AND kind=? AND digest=?',
                              (scope, kind, _digest(text))).fetchone()[0]

    def capture_task(self, repo, task_id, summary, source=''):
        return self.remember(repo, summary, source=source or 'task:' + str(task_id))

    def recall(self, repo, query='', token_budget=500, limit=8):
        """Lexical relevance, explicit evidence, then recency; approximate UTF-8 budget.

        Empty query inspects latest scoped records. Global preferences are always
        eligible; unrelated repository records never enter the candidate set.
        """
        if not repo or repo == '*':
            raise ValueError('A concrete repository identity is required')
        words = set(re.findall(r'\w+', query.lower()))
        with self._db() as db:
            if not self._enabled(db):
                return []
            rows = db.execute('SELECT * FROM memories WHERE repo IN (?,?) ORDER BY updated DESC', (str(repo), '*'))
            candidates = []
            for row in rows:
                row = dict(row)
                overlap = len(words & set(re.findall(r'\w+', row['text'].lower())))
                if words and not overlap and row['repo'] != '*':
                    continue
                row['score'] = overlap * 10 + (row['confidence'] == 'explicit') * 2
                candidates.append(row)
        candidates.sort(key=lambda r: (r['score'], r['updated']), reverse=True)
        result, remaining = [], max(0, token_budget) * 4
        for row in candidates:
            # Include metadata in the budget; never return a misleading partial record.
            cost = len(json.dumps(row, ensure_ascii=False).encode())
            if cost > remaining:
                continue
            result.append(row)
            remaining -= cost
            if len(result) >= max(0, limit):
                break
        return result if limit > 0 else []

    def correct(self, memory_id, text):
        text = sanitize(text).strip()
        if not text or len(text) > 16000:
            raise ValueError('Correction must be a nonempty compact summary')
        with self._db() as db:
            # Erase obsolete text instead of retaining a hidden historical copy.
            result = db.execute('UPDATE memories SET text=?,digest=?,updated=?,version=version+1 WHERE id=?',
                                (text, _digest(text), time.time(), memory_id))
            if not result.rowcount:
                raise ValueError('Unknown memory ID')

    def forget(self, memory_id):
        with self._db() as db:
            return bool(db.execute('DELETE FROM memories WHERE id=?', (memory_id,)).rowcount)

    def rebuild(self):
        with self._db() as db:
            db.execute('REINDEX memory_scope')
            db.execute('ANALYZE memories')

    def close(self):
        pass  # Connections are scoped to each operation.


def cass_recall(repo, query, *, enabled=False, limit=5, token_budget=1000):
    """Optional already-installed CASS. Never index/repair or expand raw transcripts.

    Fail closed if its JSON schema cannot establish the exact workspace. No
    auto-installation and no assumption that an empty result proves no history.
    """
    if not enabled:
        return []
    workspace = str(Path(repo).resolve())
    result = subprocess.run(['cass', 'search', query, '--robot', '--workspace', workspace,
                             '--mode', 'lexical', '--no-maintenance',
                             '--limit', str(min(max(limit, 1), 20)), '--max-tokens', str(token_budget),
                             '--timeout', '5000', '--max-content-length', '1000'],
                            capture_output=True, text=True, timeout=10, check=True)
    if len(result.stdout) > 100000:
        raise ValueError('CASS response exceeded safety limit')
    data = json.loads(result.stdout)
    if not isinstance(data, dict) or not isinstance(data.get('hits'), list):
        raise ValueError('Unsupported CASS response; check cass capabilities --json')
    if data.get('budget', {}).get('timed_out'):
        raise ValueError('CASS search timed out; history may be incomplete')
    output, remaining = [], token_budget * 4
    for hit in data['hits']:
        if not isinstance(hit, dict) or hit.get('workspace') != workspace:
            continue
        safe = {k: sanitize(hit[k]) for k in ('title', 'snippet', 'source_path', 'line_number', 'source_id', 'conversation_id') if k in hit}
        size = len(json.dumps(safe).encode())
        if size <= remaining:
            output.append(safe)
            remaining -= size
        if len(output) >= limit:
            break
    return output
