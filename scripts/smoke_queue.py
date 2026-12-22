#!/usr/bin/env python3.11
"""Opt-in single live planning task through the detached queue service. No MR."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from orchestration.engine import Engine,git
from orchestration.queue import QueueManager
from orchestration.service import Service

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--live',action='store_true');a=p.parse_args()
    if not a.live:p.error('--live is required: this makes one paid Codex planning turn')
    root=Path(tempfile.mkdtemp(prefix='daily-work-queue-smoke-',dir='/private/tmp'))
    repo=root/'repo';repo.mkdir()
    git(repo,'init','-q');(repo/'README.md').write_text('# Disposable queue smoke\n')
    git(repo,'add','.');git(repo,'-c','user.name=Smoke','-c','user.email=smoke@example.invalid','commit','-qm','Fixture')
    todo=repo/'TODO.md';todo.write_text('- [ ] Investigate README.md and plan to append exactly: Usage: disposable fixture. Preserve the title. Do not edit any files.\n  - Type: plan\n')
    engine=Engine(root/'runtime');queue=QueueManager(engine).register(todo)
    service=Service(root/'runtime')
    print('Evidence:',root,flush=True)
    try:
        service.start();deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            tasks=engine.store.tasks()
            if tasks and tasks[0]['status'] in ('completed','blocked','failed','awaiting_approval'):
                task=tasks[0]
                result={k:task.get(k) for k in ('id','status','phase','checkpoint','plan','metrics')}
                result['queue_id']=queue['id'];result['worker_mode']='real detached service / live Codex read-only planning'
                (root/'result.json').write_text(json.dumps(result,indent=2))
                print(json.dumps(result,indent=2))
                if task['status']!='completed':raise SystemExit('Live queue did not complete')
                break
            time.sleep(.5)
        else:raise SystemExit('Live queue timed out; inspect preserved evidence before retrying')
    finally:service.stop()
