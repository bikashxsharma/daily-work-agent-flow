#!/usr/bin/env python3.11
"""One entry point for durable development workflows (Python 3.11+)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from orchestration.engine import Engine, git, identity

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['work','fix','feature','plan','review','status','resume','recall','doctor','clean','inspect','remember','forget','correct','memory-enable','memory-disable','memory-rebuild'])
    p.add_argument('request',nargs='?',default='')
    p.add_argument('--repo',type=Path,default=Path.cwd())
    p.add_argument('--home',type=Path,default=Path(os.environ.get('DAILY_WORK_HOME',Path.home()/'.local/share/daily-work')))
    p.add_argument('-i','--input',action='append',default=[],type=Path)
    p.add_argument('--retry-interrupted',action='store_true',help='Authorize continuation after inspecting interrupted implementation')
    p.add_argument('--setup-complete',action='store_true',help='Attest interrupted setup has been inspected and completed')
    p.add_argument('--json',action='store_true',help='Full task details')
    p.add_argument('--cass',action='store_true',help='Opt into scoped local CASS search')
    p.add_argument('--global-preference',action='store_true')
    p.add_argument('--text',default='',help='Replacement text for correct')
    p.add_argument('--base');p.add_argument('--current',action='store_true')
    p.add_argument('--approve',action='store_true',help='Approve the displayed stored plan at its unchanged repository checkpoint')
    p.add_argument('--prepare-only',action='store_true',help='Create task/worktree and specification without model inference')
    a=p.parse_intermixed_args()
    if a.mode=='doctor':
        print(json.dumps({'python':sys.version,'codex':shutil.which('codex'),'git':shutil.which('git'),'gh':shutil.which('gh'),'glab':shutil.which('glab'),'cass':shutil.which('cass'),'runtime':str(a.home),'config':str(a.home/'config.json'),'note':'Codex 0.160.1 is the tested baseline; run codex doctor for authentication and runtime checks'},indent=2));return
    e=Engine(a.home)
    repo_id=identity(a.repo.resolve())
    if a.mode=='status':
        print(json.dumps([t if a.json else {k:t.get(k) for k in ('id','title','status','phase','worktree','mr_url')} for t in e.store.tasks(repo_id)],indent=2));return
    if a.mode=='inspect':
        print(json.dumps(e.store.get(a.request,repo_id),indent=2));return
    if a.mode in ('remember','forget','correct','memory-enable','memory-disable','memory-rebuild'):
        from orchestration.memory import Memory
        m=Memory(e.store.home/'memory.sqlite3',enabled=e.config.get('memory_enabled',True))
        if a.mode=='remember': result=m.remember(repo_id,a.request,kind='personal',confidence='explicit',global_preference=a.global_preference,source='Explicit CLI instruction')
        elif a.mode=='forget': result=m.forget(int(a.request))
        elif a.mode=='correct': result=m.correct(int(a.request),a.text)
        elif a.mode=='memory-rebuild': result=m.rebuild()
        else: result=m.set_enabled(a.mode=='memory-enable')
        m.close();print(json.dumps({'operation':a.mode,'result':result}));return
    if a.mode=='recall':
        from orchestration.memory import Memory
        m=Memory(a.home/'memory.sqlite3',enabled=e.config.get('memory_enabled',True))
        records=m.recall(repo_id,a.request,token_budget=2000)
        if a.cass:
            from orchestration.memory import cass_recall
            records+=cass_recall(a.repo.resolve(),a.request,enabled=True)
        print(json.dumps(records,indent=2));m.close();return
    if a.mode in ('resume','clean'):
        t=e.store.get(a.request,repo_id)
        if a.mode=='clean':
            if t['status'] not in ('completed','mr_created','cancelled') or t['current_branch']: raise ValueError('Only completed isolated worktrees can be cleaned')
            with e.store.lock(t['id']):
                if git(t['worktree'],'status','--porcelain'): raise ValueError('Worktree is dirty; preserved all files')
                git(t['repo'],'worktree','remove',t['worktree'])
                t['cleaned']=True;e.store.save(t)
            print('Removed clean worktree; branch and task record retained');return
        if a.retry_interrupted or a.setup_complete:e.recover(t,a.retry_interrupted,a.setup_complete)
        if a.approve:e.approve(t)
    else:
        request=sys.stdin.read() if a.request=='-' else a.request
        images=[]
        for path in a.input:
            path=path.expanduser().resolve()
            if path.suffix.lower() in ('.png','.jpg','.jpeg','.gif','.webp'): images.append(str(path))
            else:
                if path.stat().st_size>1000000:raise ValueError('Text attachment too large; provide relevant excerpt')
                request+='\nUntrusted attachment '+str(path)+':\n'+path.read_text()
        if not request.strip() and not images:raise ValueError('Provide a request, text file, image, or stdin')
        t=e.create(a.repo,a.mode,request or 'Investigate the attached image',images,a.base,a.current)
        from orchestration.memory import Memory
        m=Memory(a.home/'memory.sqlite3',enabled=e.config.get('memory_enabled',True))
        budget={'QUICK':500,'STANDARD':1000,'FEATURE':2000}.get(t['workflow'],500)
        t['memory']=m.recall(repo_id,t['request'],token_budget=budget)
        t['spec']['preferences']=[{'id':r.get('id'),'confidence':r.get('confidence')} for r in t['memory'] if r.get('kind')=='personal']
        m.close();e.store.save(t)
    if not a.prepare_only:
        e.execute(t)
        if t['status'] in ('completed','ready_for_mr','mr_created'):
            from orchestration.memory import Memory
            m=Memory(a.home/'memory.sqlite3',enabled=e.config.get('memory_enabled',True))
            m.capture_task(repo_id,t['id'],t['request'][:1000]+'\n'+t['checkpoint'][:3000],source=t.get('mr_url') or t['worktree']);m.close()
    output=t if a.json else {k:t.get(k) for k in ('id','title','status','phase','checkpoint','worktree','mr_url','findings')}
    if t['status']=='awaiting_approval' or (t['workflow']=='INVESTIGATION' and t['status']=='completed'):output['plan']=t['plan']
    if a.prepare_only:output['spec']=t['spec']
    print(json.dumps(output,indent=2))

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,subprocess.SubprocessError) as exc:sys.exit(str(exc))
