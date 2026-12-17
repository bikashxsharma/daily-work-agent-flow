#!/usr/bin/env python3.11
"""One small live Codex planning turn in a disposable repository; no external publishing."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestration.engine import Engine

if __name__ == '__main__':
    root = Path(tempfile.mkdtemp(prefix='daily-work-smoke-', dir='/private/tmp'))
    print('Disposable evidence directory:', root, flush=True)
    repo = root / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    (repo / 'README.md').write_text('# Disposable smoke fixture\n')
    subprocess.run(['git', '-C', str(repo), 'add', 'README.md'], check=True)
    subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Smoke', '-c', 'user.email=smoke@example.invalid', 'commit', '-qm', 'Fixture'], check=True)
    engine = Engine(root / 'runtime')
    task = engine.create(repo, 'plan', 'Read README.md and plan to append exactly this paragraph: Usage: this is a disposable smoke-test repository. Acceptance: existing title is unchanged and the paragraph appears once. Do not edit files. Keep output brief.')
    engine.execute(task)
    print(json.dumps({key: task.get(key) for key in ('status', 'plan', 'checkpoint', 'findings', 'metrics')}, indent=2))
    if task['status'] != 'completed':
        raise SystemExit('Smoke did not complete')
