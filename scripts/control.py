"""CLI adapters for the shared service, dashboard and Markdown queue."""
import argparse
import json
import os
from pathlib import Path
import webbrowser

from orchestration.engine import Engine
from orchestration.queue import QueueManager
from orchestration.service import Service


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['dashboard', 'queue', 'service', 'task'])
    parser.add_argument('request', nargs='?', default='')
    parser.add_argument('selector', nargs='?', default='')
    parser.add_argument('--home', type=Path, default=Path(os.environ.get('DAILY_WORK_HOME', Path.home()/'.local/share/daily-work')))
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--project')
    parser.add_argument('--port', type=int, default=47831)
    parser.add_argument('--no-open', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--sync', action='store_true', help='Explicitly enable checkbox writes to the selected document')
    parser.add_argument('--max-workers', type=int)
    parser.add_argument('--text', default='')
    parser.add_argument('--phase')
    parser.add_argument('--item', help='Explicit queue item ID for revision resolution')
    args = parser.parse_args(argv)
    if args.mode == 'dashboard':
        from orchestration.dashboard import dashboard_start, dashboard_stop, dashboard_status, dashboard_restart
        action = args.request or 'start'
        if action not in ('start', 'stop', 'status', 'restart'):
            parser.error('Choose dashboard start, stop, status or restart')
        function = {'start':dashboard_start, 'stop':dashboard_stop, 'status':dashboard_status, 'restart':dashboard_restart}[action]
        result = function(args.home, args.port) if action in ('start', 'restart') else function(args.home)
        if action in ('start', 'restart') and not args.no_open:
            result['browser_opened'] = bool(webbrowser.open(result['url']))
        print(json.dumps(result, indent=2)); return
    service = Service(args.home)
    if args.mode == 'service':
        if args.request not in ('start', 'stop', 'status'):
            parser.error('Choose service start, stop or status')
        print(json.dumps(getattr(service, args.request)(), indent=2)); return
    if args.mode == 'task':
        if not args.request or not args.selector:
            parser.error('Use work task TASK_ID ACTION [--text INSTRUCTIONS]')
        result = service.action(args.request, args.selector, text=args.text, phase=args.phase)
        service.start()
        print(json.dumps(result, indent=2)); return
    manager = QueueManager(service.engine)
    controls = ('status', 'pause', 'resume', 'refresh', 'retry', 'stop', 'start', 'accept_revision', 'reject_revision')
    if args.request in controls:
        queues = [manager.get(args.selector)] if args.selector else manager.list()
        results = []
        for queue in queues:
            result = queue if args.request == 'status' else manager.control(queue['id'], args.request, item_key=args.item)
            if args.request == 'retry':
                result['retry_errors'] = []
                for tid in result.get('retry_task_ids', []):
                    try: service.action(tid, 'retry')
                    except ValueError as exc: result['retry_errors'].append({'task_id': tid, 'error': str(exc)})
            results.append(result)
        if args.request in ('resume', 'start', 'refresh', 'retry', 'accept_revision'): service.start()
        print(json.dumps(results, indent=2)); return
    if not args.request: parser.error('Provide a Markdown queue path or queue command')
    if args.max_workers is not None:
        if not 1 <= args.max_workers <= 16: parser.error('--max-workers must be from 1 to 16')
        if not args.dry_run:
            # This explicit CLI control is trusted; Markdown metadata cannot set it.
            with service.store.lock('config-update'):
                path = service.store.home/'config.json'
                config = json.loads(path.read_text()) if path.exists() else {}
                config['max_workers'] = args.max_workers
                temporary = path.with_suffix('.json.tmp')
                temporary.write_text(json.dumps(config, indent=2)+'\n')
                temporary.chmod(0o600); os.replace(temporary, path)
                service.engine.config = config
    result = manager.register(args.request, project=args.project, cwd=args.repo, sync=args.sync, watch=args.watch, dry_run=args.dry_run)
    if not args.dry_run:
        service.start()
        result['scheduler'] = service.status()
    else:
        result['max_workers'] = args.max_workers or service.status()['max_workers']
    print(json.dumps(result, indent=2))
