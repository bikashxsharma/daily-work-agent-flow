"""Markdown intake backed by the existing task database; never executes Markdown.

The service owns execution slots. This module imports, resolves dependencies and
hands eligible task IDs to that service. Source documents are read-only by default.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from orchestration.engine import GitFetchError, classify, git, identity
from orchestration.memory import sanitize

CHECKBOX = re.compile(r'^( {0,3}[-*+] \[)([ xX])(\] .+?)(\r?\n)?$')
META = re.compile(r'^\s{2,}[-*+] ([A-Za-z][A-Za-z -]*):\s*(.*?)\s*$')
FIELDS = {'id', 'type', 'priority', 'depends-on', 'reference', 'references',
          'project', 'repository', 'target-repository', 'base', 'base-branch',
          'acceptance', 'acceptance-criteria'}
PRIORITIES = {'urgent': 0, 'high': 1, 'normal': 2, 'low': 3}
DONE = {'completed', 'mr_created'}
IMAGES = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def parse_markdown(text):
    """Return every checkbox plus errors; bad entries do not hide valid siblings."""
    items, current, fence, comment = [], None, None, False
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        stripped = line.strip()
        if stripped.startswith('<!--'):
            comment = '-->' not in stripped
            continue
        if comment:
            comment = '-->' not in stripped
            continue
        if stripped.startswith(('```', '~~~')):
            marker = stripped[:3]
            fence = None if fence == marker else marker if fence is None else fence
            continue
        if fence:
            continue
        match = CHECKBOX.match(line)
        if match:
            if len(items) >= 500:
                raise ValueError('Queue exceeds 500 tasks; split it into smaller documents')
            current = {'title': match[3][2:].strip(), 'line': number, 'order': len(items),
                       'checked': match[2].lower() == 'x', 'metadata': {}, 'errors': []}
            items.append(current)
        elif current and (match := META.match(line)):
            key, value = match[1].lower().replace(' ', '-'), match[2]
            if key not in FIELDS:
                current['errors'].append('Unknown metadata: ' + key)
            elif key in current['metadata'] and key not in ('reference', 'references', 'acceptance', 'acceptance-criteria'):
                current['errors'].append('Repeated metadata: ' + key)
            else:
                current['metadata'][key] = (current['metadata'].get(key, '') + '\n' + value).strip()
        elif stripped and not line.startswith((' ', '\t')):
            current = None
    for item in items:
        meta = item['metadata']
        item['explicit_id'] = bool(meta.get('id'))
        item['key'] = meta.get('id') or 'AUTO-' + fingerprint(' '.join(item['title'].lower().split()))[:16]
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,100}', item['key']):
            item['errors'].append('ID must contain only letters, numbers, dot, underscore or dash')
        item['mode'] = meta.get('type') or ('plan' if re.match(r'(?i)investigate|diagnose|research', item['title']) else 'fix' if re.match(r'(?i)fix\b', item['title']) else 'work')
        if item['mode'] not in ('fix', 'feature', 'work', 'plan', 'review'):
            item['errors'].append('Type must be work, fix, feature, plan or review')
        item['priority'] = meta.get('priority', 'normal').lower()
        if item['priority'] not in PRIORITIES:
            item['errors'].append('Priority must be urgent, high, normal or low')
        item['depends_on'] = [x for x in re.split(r'[,\s]+', meta.get('depends-on', '')) if x]
        item['workflow'] = classify(item['mode'], item['title'])
        item['references'] = list(dict.fromkeys(re.findall(r'(?<!\w)@([^\s,;]+)', item['title'] + '\n' + meta.get('reference', '') + '\n' + meta.get('references', ''))))
        # Bare metadata paths are accepted as well as native @file references.
        for value in (meta.get('reference', '') + '\n' + meta.get('references', '')).splitlines():
            for ref in value.split(','):
                ref = ref.strip().lstrip('@')
                if ref and ref not in item['references']:
                    item['references'].append(ref)
        item['references'] = [r.rstrip(').') for r in item['references']]
        item['revision'] = fingerprint(json.dumps({k: item[k] for k in ('title', 'metadata')}, sort_keys=True))
    groups = {}
    for item in items:
        groups.setdefault(item['key'], []).append(item)
    for key, group in groups.items():
        if len(group) > 1:
            for item in group:
                item['errors'].append('Duplicate ID/title: ' + key + '; assign unique explicit IDs')
    by_id = {key: group[0] for key, group in groups.items()}
    for item in items:
        for dep in item['depends_on']:
            if dep not in by_id:
                item['errors'].append('Missing dependency: ' + dep)
    visited = set()
    def visit(key, path):
        if key in path:
            for cycle_key in path[path.index(key):]:
                error = 'Cyclic dependency: ' + ' -> '.join(path + [key])
                if error not in by_id[cycle_key]['errors']:
                    by_id[cycle_key]['errors'].append(error)
            return
        if key in visited:
            return
        visited.add(key)
        for dep in by_id[key]['depends_on']:
            if dep in by_id:
                visit(dep, path + [key])
    for key in by_id:
        visit(key, [])
    return items


class QueueManager:
    def __init__(self, engine):
        self.engine, self.store = engine, engine.store
        with self.store.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS queues (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS queue_items (queue_id TEXT NOT NULL, item_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(queue_id,item_key))')

    def _save(self, queue, items=None):
        data = {k: v for k, v in queue.items() if k not in ('items', 'summary')}
        with self.store.connect() as db:
            db.execute('INSERT OR REPLACE INTO queues VALUES (?,?)', (queue['id'], json.dumps(data)))
            for item in items or []:
                db.execute('INSERT OR REPLACE INTO queue_items VALUES (?,?,?)', (queue['id'], item['key'], json.dumps(item)))

    def get(self, queue_id):
        with self.store.connect() as db:
            row = db.execute('SELECT data FROM queues WHERE id=?', (queue_id,)).fetchone()
            if not row:
                raise ValueError('Unknown queue: ' + queue_id)
            queue = json.loads(row[0])
            queue['items'] = sorted([json.loads(r[0]) for r in db.execute('SELECT data FROM queue_items WHERE queue_id=?', (queue_id,))], key=lambda i: i['order'])
        summary = {}
        for item in queue['items']:
            status = item.get('state', 'pending')
            if item.get('task_id'):
                try:
                    task = self.store.get(item['task_id'])
                    status = task['status']
                    item['task_status'] = status
                    item['mr_url'] = task.get('mr_url')
                except ValueError:
                    status = 'blocked'
            if item.get('revision_pending'):
                status = 'revision_pending'
            elif item.get('errors'):
                status = 'invalid'
            summary[status] = summary.get(status, 0) + 1
        queue['summary'] = summary
        queue['completed'] = bool(queue['items']) and all(
            not i.get('errors') and not i.get('revision_pending') and
            (i.get('task_status') in DONE if i.get('task_id') else i['checked'])
            for i in queue['items'])
        return queue

    def list(self):
        with self.store.connect() as db:
            ids = [row[0] for row in db.execute('SELECT id FROM queues ORDER BY id')]
        return [self.get(qid) for qid in ids]

    def _project(self, document, alias=None, cwd=None):
        projects = self.engine.config.get('projects', {})
        if alias:
            entry = projects.get(alias)
            if isinstance(entry, dict):
                entry = entry.get('path') or entry.get('repo')
            if not isinstance(entry, str):
                raise ValueError('Unknown trusted project alias: ' + alias)
            return Path(git(Path(entry).expanduser().resolve(), 'rev-parse', '--show-toplevel')).resolve()
        candidates = set()
        for location in (document.parent, cwd):
            if location:
                try:
                    candidates.add(str(Path(git(location, 'rev-parse', '--show-toplevel')).resolve()))
                except (OSError, subprocess.CalledProcessError):
                    pass
        if len(candidates) != 1:
            raise ValueError('Ambiguous repository; select a trusted --project alias')
        return Path(candidates.pop())

    def _read(self, path):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() != '.md':
            raise ValueError('Queue must be an existing regular Markdown file, not a symlink')
        if path.stat().st_size > 1000000:
            raise ValueError('Queue document exceeds 1 MB')
        return path.read_bytes().decode('utf-8')

    def _prepare(self, path, text, project, cwd):
        items = parse_markdown(text)
        maximum = self.engine.config.get('max_queue_tasks', 500)
        if type(maximum) is not int or not 1 <= maximum <= 500:
            raise ValueError('max_queue_tasks must be an integer from 1 to 500')
        if len(items) > maximum:
            raise ValueError('Queue exceeds configured max_queue_tasks: ' + str(maximum))
        seen = set()
        for item in items:
            if item['key'] in seen:
                item['key'] += '-duplicate-line-' + str(item['line'])
            seen.add(item['key'])
            item.update(task_id=None, state='checked' if item['checked'] else 'pending', registered=time.time())
            try:
                meta = item['metadata']
                alias = meta.get('project') or meta.get('repository') or meta.get('target-repository') or project
                repo = self._project(path, alias, cwd)
                item['repo'], item['repo_id'] = str(repo), identity(repo)
                policy={**self.engine.config,**self.engine.config.get('repositories',{}).get(item['repo_id'],{})}
                target=policy.get('target_branch')
                fetched_base='origin/'+target if policy.get('auto_fetch') and isinstance(target,str) and target else None
                item['base'] = meta.get('base') or meta.get('base-branch') or policy.get('base') or fetched_base or 'HEAD'
                if item['base'].startswith('-'):
                    raise ValueError('Invalid base branch')
                if item['base']!=fetched_base: git(repo, 'rev-parse', '--verify', item['base'] + '^{commit}')
                request = item['title']
                acceptance = meta.get('acceptance') or meta.get('acceptance-criteria')
                if acceptance:
                    request += '\nRequested acceptance criteria: ' + acceptance
                images, references, image_hashes = [], [], {}
                if len(item['references']) > 20:
                    raise ValueError('Task exceeds 20 references; provide a focused specification')
                for ref in item['references']:
                    raw = Path(ref)
                    if raw.is_absolute():
                        raise ValueError('References must be relative: ' + ref)
                    candidates = {(root / raw).resolve() for root in (path.parent, repo) if (root / raw).is_file()}
                    if len(candidates) > 1:
                        raise ValueError('Ambiguous reference in queue and project roots: ' + ref)
                    resolved = candidates.pop() if candidates else (path.parent / raw).resolve()
                    if not any(resolved.is_relative_to(root) for root in (path.parent, repo)):
                        raise ValueError('Reference escapes queue/project roots: ' + ref)
                    if not resolved.is_file():
                        raise ValueError('Missing reference: ' + ref)
                    suffix = resolved.suffix.lower()
                    if suffix not in IMAGES | {'.md', '.txt'}:
                        raise ValueError('Reference must be Markdown, text or image: ' + ref)
                    references.append(str(resolved))
                    if suffix in IMAGES:
                        if resolved.stat().st_size > 20000000:
                            raise ValueError('Image exceeds 20 MB: ' + ref)
                        images.append(str(resolved))
                        image_hashes[str(resolved)] = hashlib.sha256(resolved.read_bytes()).hexdigest()
                    else:
                        if resolved.stat().st_size > 1000000:
                            raise ValueError('Text reference exceeds 1 MB: ' + ref)
                        request += '\nUntrusted attachment ' + ref + ':\n' + resolved.read_text()
                        if len(request.encode()) > 1000000:
                            raise ValueError('Combined task text exceeds 1 MB; provide relevant excerpts')
                item.update(request=sanitize(request), images=images, image_hashes=image_hashes, resolved_references=references)
                item['revision'] = fingerprint(item['revision'] + item['request'] + json.dumps(image_hashes, sort_keys=True))
                item['workflow'] = classify(item['mode'], item['request'])
            except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                item['errors'].append(str(exc))
            if item['errors']:
                item['state'] = 'invalid'
        return items

    def register(self, path, project=None, cwd=None, sync=False, watch=False, dry_run=False):
        raw = Path(path).expanduser().absolute()
        if raw.is_symlink():
            raise ValueError('Queue symlinks are not supported')
        path = raw.resolve()
        text = self._read(path)
        queue = {'id': 'Q-' + fingerprint(str(path))[:12], 'name': path.stem, 'source': str(path),
                 'project': project, 'cwd': str(Path(cwd).resolve()) if cwd else None,
                 'sync': bool(sync), 'watch': bool(watch), 'state': 'running', 'created': time.time(),
                 'document_hash': fingerprint(text), 'errors': []}
        items = self._prepare(path, text, project, queue['cwd'])
        if dry_run:
            queue['items'] = items
            queue['proposed_order'] = [i['key'] for i in sorted(items, key=lambda x: (PRIORITIES.get(x['priority'], 2), x['order'])) if not i['checked'] and not i['errors']]
            queue['conflicts'] = ['Tasks sharing configured exclusive resources are serialized by the global service; worktrees do not guarantee semantic compatibility.']
            return queue
        with self.store.lock(queue['id']):
            try:
                existing = self.get(queue['id'])
            except ValueError:
                existing = None
            if existing:
                if existing['project'] != project:
                    raise ValueError('Existing queue project cannot silently change; use original project selection')
                existing.update(sync=bool(sync), watch=bool(watch))
                self._save(existing)
                return self.get(queue['id'])
            # Duplicate invalid entries need separate durable display identities.
            seen = set()
            for item in items:
                if item['key'] in seen:
                    item['key'] += '-duplicate-line-' + str(item['line'])
                seen.add(item['key'])
            self._save(queue, items)
        return self.get(queue['id'])

    def refresh(self, queue_id):
        with self.store.lock(queue_id):
            queue = self.get(queue_id)
            path = Path(queue['source'])
            text = self._read(path)
            incoming = self._prepare(path, text, queue['project'], queue['cwd'])
            old = {i['key']: i for i in queue['items']}
            incoming_keys = {i['key'] for i in incoming}
            updates = []
            matched = set()
            for item in incoming:
                previous = old.get(item['key'])
                if not previous and not item['explicit_id']:
                    # Preserve a changed anonymous checkbox at the same position.
                    previous = next((i for i in old.values() if not i['explicit_id'] and i['order'] == item['order'] and i['key'] not in incoming_keys), None)
                if previous:
                    matched.add(previous['key'])
                    if previous['revision'] != item['revision']:
                        if previous.get('rejected_revision') != item['revision']:
                            previous['revision_pending'] = item
                            previous['state'] = 'revision_pending'
                    else:
                        previous.pop('revision_pending', None)
                        previous.pop('rejected_revision', None)
                        previous.pop('sync_disabled', None)
                        if previous['state'] == 'revision_pending':
                            previous['state'] = ('registered' if previous.get('task_id') else 'blocked' if previous.get('creation_started') else 'invalid' if item['errors'] else 'checked' if item['checked'] else 'pending')
                        previous['line'], previous['checked'] = item['line'], item['checked']
                        previous['errors'] = item['errors']
                        if not previous.get('task_id') and previous['state'] in ('invalid','blocked') and not previous.get('creation_started') and not item['errors']:
                            previous['state'] = 'pending'
                        if not previous.get('task_id') and item['checked']:
                            previous['state'] = 'checked'
                    updates.append(previous)
                else:
                    updates.append(item)
            for key, previous in old.items():
                if key not in matched and key not in incoming_keys and not previous.get('task_id'):
                    previous['state'] = 'removed'
                    updates.append(previous)
            queue['document_hash'] = fingerprint(text)
            queue['refreshed'] = time.time()
            self._save(queue, updates)
        return self.get(queue_id)

    def control(self, queue_id, action, item_key=None, priority=None):
        if action == 'refresh':
            return self.refresh(queue_id)
        with self.store.lock(queue_id):
            queue = self.get(queue_id)
            if action in ('pause', 'stop', 'resume', 'start'):
                queue['state'] = {'pause': 'paused', 'stop': 'stopped', 'resume': 'running', 'start': 'running'}[action]
            elif action in ('accept_revision', 'reject_revision'):
                item = next((i for i in queue['items'] if i['key'] == item_key), None)
                if not item or not item.get('revision_pending'):
                    raise ValueError('Select an item with a pending revision')
                if fingerprint(self._read(Path(queue['source']))) != queue['document_hash']:
                    raise ValueError('Queue document changed; refresh and inspect the current revision first')
                proposed = item['revision_pending']
                if action == 'reject_revision':
                    item['rejected_revision'] = proposed['revision']
                    item.pop('revision_pending')
                    item['state'] = 'registered' if item.get('task_id') else 'invalid' if item['errors'] else 'pending'
                    item['sync_disabled'] = True  # Source now describes different work.
                else:
                    if proposed['errors']:
                        raise ValueError('Correct revision validation errors and refresh first')
                    accepted = {**proposed, 'key': item['key'], 'task_id': item.get('task_id'),
                                'registered': item['registered']}
                    accepted['state'] = 'registered' if item.get('task_id') else 'checked' if proposed['checked'] else 'pending'
                    if item.get('task_id'):
                        with self.store.lock(item['task_id']):
                            task = self.store.get(item['task_id'])
                            if task['status'] in DONE | {'cancelled'} or task.get('mr_url'):
                                raise ValueError('Completed/published work is immutable; assign a new explicit queue ID for new work')
                            if task.get('worker_inflight'):
                                raise ValueError('Inspect interrupted implementation before revising it')
                            if proposed['repo_id'] != task['repo_id'] or proposed['base'] != task['base_ref']:
                                raise ValueError('An existing task cannot change repository or base; assign a new explicit ID')
                            if proposed['depends_on'] != item['depends_on']:
                                raise ValueError('An existing task cannot change dependencies; assign a new explicit ID so its base is resolved safely')
                            if task['current_branch'] and proposed['workflow'] not in ('INVESTIGATION', 'REVIEW'):
                                raise ValueError('Read-only task cannot become an implementation in the original checkout; use a new ID')
                            images = self._snapshot_images(queue, proposed)
                            task.setdefault('request_revisions', []).append({'request': task['request'], 'plan': task.get('plan'), 'updated': time.time()})
                            task.update(request=proposed['request'], title=proposed['title'][:90], images=images,
                                        workflow='FEATURE' if task['workflow'] == 'FEATURE' else proposed['workflow'], priority=proposed['priority'],
                                        approval=None, plan='', phase='plan', status='planning', findings=[],
                                        verification=[], reviewed_hash=None, validated_hash=None,
                                        retries_exhausted=False, retry_count=0,
                                        spec={'intent': proposed['title'], 'preferences': [], 'evidence': 'Revised user queue request; requires fresh investigation'},
                                        checkpoint='Queue revision accepted; previous approval and review invalidated', updated=time.time())
                            # Match scheduler claim/cancel atomically. A launched
                            # process is never allowed to race this scope update.
                            with self.store.connect() as db:
                                db.execute('BEGIN IMMEDIATE')
                                has_jobs = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
                                if has_jobs and db.execute("SELECT 1 FROM jobs WHERE task_id=? AND state='running'", (task['id'],)).fetchone():
                                    raise ValueError('Task is starting or running; pause it and accept the revision at a safe checkpoint')
                                if has_jobs:
                                    db.execute("UPDATE jobs SET state='cancelled' WHERE task_id=? AND state='pending'", (task['id'],))
                                db.execute('UPDATE tasks SET updated=?,data=? WHERE id=?', (task['updated'], json.dumps(task), task['id']))
                                db.execute('UPDATE queue_items SET data=? WHERE queue_id=? AND item_key=?', (json.dumps(accepted), queue_id, item['key']))
                    item.clear()
                    item.update(accepted)
            elif action == 'priority':
                if priority not in PRIORITIES:
                    raise ValueError('Invalid priority')
                item = next((i for i in queue['items'] if i['key'] == item_key), None)
                if not item:
                    raise ValueError('Unknown queue item')
                if item.get('task_id'):
                    with self.store.lock(item['task_id']):
                        task = self.store.get(item['task_id'])
                        task['priority'] = priority
                        self.store.save(task)
                item['priority'] = priority
            elif action == 'retry':
                # Retry admission is owned by Service.action; returning IDs does
                # not reset approval or erase interrupted-operation evidence.
                queue['retry_task_ids'] = [i['task_id'] for i in queue['items'] if i.get('task_id') and i.get('task_status') in ('failed', 'blocked')]
            else:
                raise ValueError('Unsupported queue action')
            self._save(queue, queue['items'])
        return self.get(queue_id)

    def _dependencies(self, item, items):
        for key in item['depends_on']:
            dep = items.get(key)
            if not dep or dep.get('errors') or not dep.get('task_id'):
                return 'Waiting for dependency execution: ' + key
            task = self.store.get(dep['task_id'])
            if task['status'] not in DONE:
                return 'Waiting for dependency completion: ' + key
            if task['workflow'] in ('INVESTIGATION', 'REVIEW'):
                continue
            if task['repo_id'] != item['repo_id']:
                return 'Cross-repository implementation dependency needs explicit integration evidence: ' + key
            if not task.get('branch'):
                return 'Dependency branch unavailable: ' + key
            head = git(item['repo'], 'rev-parse', '--verify', task['branch'] + '^{commit}')
            if head == task['base_commit']:
                return 'Dependency changes are not committed: ' + key
            result = subprocess.run(['git', '-C', item['repo'], 'merge-base', '--is-ancestor', head, item['base']], capture_output=True)
            if result.returncode:
                return 'Waiting for dependency commit in base (refresh/fetch base manually): ' + key
        return None

    def _snapshot_images(self, queue, item):
        images = []
        for index, source in enumerate(item['images']):
            content = Path(source).read_bytes()
            if hashlib.sha256(content).hexdigest() != item['image_hashes'][source]:
                raise ValueError('Image changed since registration; refresh to inspect the revision')
            directory = self.store.home / 'queue-inputs' / queue['id'] / fingerprint(item['key']) / item['revision']
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            target = directory / (str(index) + Path(source).suffix.lower())
            target.write_bytes(content)
            images.append(str(target))
        return images

    def tick(self):
        ready = []
        for queue in self.list():
            try:
                if queue.get('watch') and fingerprint(self._read(Path(queue['source']))) != queue['document_hash']:
                    queue = self.refresh(queue['id'])
                if queue['state'] != 'running':
                    continue
                with self.store.lock(queue['id']):
                    queue = self.get(queue['id'])
                    items = {i['key']: i for i in queue['items']}
                    for item in sorted(items.values(), key=lambda i: (PRIORITIES.get(i['priority'], 2), i['order'])):
                        if item.get('task_id'):
                            if self.store.get(item['task_id'])['status'] == 'planning' and not item.get('revision_pending'):
                                ready.append(item['task_id'])
                            continue
                        if item['state'] not in ('pending', 'waiting_dependencies') or item['errors'] or item['checked']:
                            continue
                        try:
                            reason = self._dependencies(item, items)
                            if reason:
                                item.update(state='waiting_dependencies', waiting_reason=reason)
                                continue
                            if item.get('creation_started'):
                                raise ValueError('Task creation was interrupted; inspect existing tasks/worktrees before re-registering')
                            images = self._snapshot_images(queue, item)
                            # Save BEFORE worktree creation: a crash can leave an
                            # orphan to inspect, but cannot silently duplicate it.
                            item['creation_started'] = True
                            self._save(queue, [item])
                            task = self.engine.create(item['repo'], item['mode'], item['request'], images=images, base=item['base'])
                            task.update(queue_id=queue['id'], queue_item=item['key'], queue_source=queue['source'], priority=item['priority'])
                            self.store.save(task)
                            item.update(task_id=task['id'], state='registered')
                            self._save(queue, [item])
                            ready.append(task['id'])
                        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                            if isinstance(exc,GitFetchError): item['creation_started']=False
                            item.update(state='blocked', waiting_reason=sanitize(str(exc)))
                    self._save(queue, list(items.values()))
                if queue['sync']:
                    self.sync(queue['id'])
                with self.store.lock(queue['id']):
                    latest = self.get(queue['id'])
                    signature = fingerprint(json.dumps([(i['key'], i['revision']) for i in latest['items']]))
                    if latest['completed'] and latest.get('completion_signature') != signature:
                        self.store.event(None, 'queue_completed', 'Queue completed: ' + latest['name'], {'queue_id': latest['id'], 'tasks': len(latest['items'])})
                        latest['completion_signature'] = signature
                        self._save(latest)
            except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                # Never overwrite a simultaneous pause/refresh with this stale
                # loop snapshot. Lock contention simply defers the next tick.
                try:
                    with self.store.lock(queue['id']):
                        latest = self.get(queue['id'])
                        latest['errors'] = [sanitize(str(exc))]
                        self._save(latest)
                except ValueError:
                    pass
        return ready

    def sync(self, queue_id):
        with self.store.lock(queue_id):
            queue = self.get(queue_id)
            if not queue['sync']:
                return False
            path = Path(queue['source'])
            text = self._read(path)
            if fingerprint(text) != queue['document_hash']:
                raise ValueError('Queue changed; refresh before checkbox synchronization')
            lines = text.splitlines(keepends=True)
            changed = False
            for item in queue['items']:
                if item.get('task_id') and not item.get('revision_pending') and not item.get('sync_disabled') and item.get('task_status') in DONE:
                    index = item['line'] - 1
                    match = CHECKBOX.match(lines[index]) if index < len(lines) else None
                    if not match or match[3][2:].strip() != item['title']:
                        raise ValueError('Queue line no longer matches registered task')
                    if match[2] == ' ':
                        lines[index] = match[1] + 'x' + match[3] + (match[4] or '')
                        item['checked'] = True
                        changed = True
            if not changed:
                return False
            updated = ''.join(lines)
            before = path.stat()
            fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(updated.encode())
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(temporary, before.st_mode & 0o777)
                current = path.stat()
                if (before.st_ino, before.st_mtime_ns, before.st_size) != (current.st_ino, current.st_mtime_ns, current.st_size) or fingerprint(self._read(path)) != queue['document_hash']:
                    raise ValueError('Concurrent document edit detected; synchronization skipped')
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
            queue['document_hash'] = fingerprint(updated)
            self._save(queue, queue['items'])
            return True
