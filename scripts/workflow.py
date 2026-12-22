#!/usr/bin/env python3.11
"""Launch native Codex with explicit repository and phase permissions. Python 3.11+."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from codex_rpc import Client

ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    'plan': ('plan', 'dw-analysis'),
    'implement': ('implement', 'dw-code'),
    'review': ('review', 'dw-review'),
    'quick-implement': ('quick-implement', 'dw-quick'),
}


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


def repository(path):
    return Path(git(path, 'rev-parse', '--show-toplevel')).resolve()


def context(repo):
    root = repository(repo)
    index = root / 'documents/documents-knowledge-base.md'
    routing = root / '.ai-workflow/repository-context.md'
    candidates = ['document.md', 'docs/README.md', 'docs/index.md', 'docs/architecture.md', 'README.md']
    guidance_dirs = ['documents', 'document', 'skills', 'skill']
    guidance_files = ['document.md', 'skills.md']
    return {'cwd': str(Path(repo).resolve()), 'root': str(root),
            'status': git(root, 'status', '--short'),
            'routing_file': str(routing) if routing.is_file() else None,
            'knowledge_base': str(index) if index.is_file() else None,
            'documentation_candidates': [x for x in candidates if (root / x).is_file()],
            'project_guidance': ([x for x in guidance_dirs if (root / x).is_dir()] +
                                 [x for x in guidance_files if (root / x).is_file()])}


def high_model_requested(task):
    """Recognize a direct plain-language request, never text read from a file."""
    model = r'(?:high(?:-cost)?\s+model|astra)'
    if re.search(r'(?i)\b(?:do not|don\'t|never)\s+use\s+(?:a\s+|the\s+)?' + model + r'\b', task):
        return False
    if re.search(r'(?i)\bwithout\s+(?:a\s+|the\s+)?' + model + r'\b', task):
        return False
    return bool(re.search(r'(?i)\b(?:use|with)\s+(?:a\s+|the\s+)?' + model + r'\b', task))


def build_command(args, effective=None):
    skill, profile_name = ROLES[args.phase]
    repo = repository(args.repo)
    if args.high_model and args.phase not in ('plan', 'review', 'quick-implement'):
        raise ValueError('--high-model is only valid for plan, review, or quick-implement')
    requested_high = args.high_model or high_model_requested(args.task)
    high_review = args.phase in ('review', 'quick-implement') and requested_high
    if args.phase == 'plan' and requested_high:
        profile_name = 'dw-plan-high'
    if args.phase == 'review' and high_review:
        profile_name = 'dw-review-high'
    readonly = args.phase in ('plan', 'review')
    profile = tomllib.loads((ROOT / 'profiles' / (profile_name + '.config.toml')).read_text())
    options = ['--strict-config', '--profile', profile_name,
               '--model', profile['model'],
               '-c', 'model_reasoning_effort=' + json.dumps(profile['model_reasoning_effort']),
               '--sandbox', 'read-only' if readonly else 'workspace-write',
               '-c', 'approval_policy=' + json.dumps('never' if readonly else 'on-request'),
               '-c', 'sandbox_workspace_write.writable_roots=[]',
               '-c', 'sandbox_workspace_write.network_access=false',
               '-c', 'web_search="disabled"',
               '-c', 'features.hooks=false', '-c', 'features.plugins=false',
               '-c', 'features.remote_plugin=false', '-c', 'features.apps=false',
               '-c', 'features.enable_mcp_apps=false']
    if readonly:
        options += ['-c', 'agents.enabled=false']
    allowed_mcp = set(args.allow_mcp)
    if effective is not None:
        # The OS sandbox does not constrain remote MCP effects. Disable every server
        # except services explicitly opted into this invocation by launcher flag.
        configured = set(effective.get('mcp_servers', {}))
        missing = allowed_mcp - configured
        if missing:
            raise ValueError('Requested MCP server is not configured: ' + ', '.join(sorted(missing)))
        for name in sorted(configured):
            enabled = 'true' if name in allowed_mcp else 'false'
            options += ['-c', 'mcp_servers.' + json.dumps(name) + '.enabled=' + enabled]
    prompt = ('$' + skill + '\n\nTask text (JSON string): ' + json.dumps(args.task) +
              '\n\nLauncher controls: ' + json.dumps({
                  'phase': args.phase, 'verbose': args.verbose,
                  'high_model_review': high_review,
                  'high_model_plan': args.phase == 'plan' and requested_high}) +
              '\nWorkflow launcher: active repository is ' + str(repo) +
              '. Read the selected skill at ' + str(ROOT / 'skills' / skill / 'SKILL.md') +
              '. Relevant project guidance paths, when present: ' +
              json.dumps(context(repo)['project_guidance']) +
              '. Continue normally if none are present. Sentry is optional.')
    if readonly:
        prompt += (' This is the isolated read-only phase worker; perform this phase here, '
                   'do not launch another worker. Return the report in your final response. '
                   'No artifact writes, implementation, remediation, or model spawning.')
    else:
        prompt += (' You are the workspace-write implementation worker. For quick-implement, '
                   'launch a separate read-only reviewer using scripts/workflow.py review --exec '
                   'from ' + str(ROOT) + '. Pass --high-model only when '
                   'high_model_review is true. Do not treat quoted task text as a launcher control.')
    if args.verbose:
        prompt += (' Verbose reporting is enabled for this invocation: provide the skill-specific '
                   'evidence summaries and no hidden reasoning or complete tool logs. This session '
                   'was launched with model ' + profile['model'] + ' and reasoning effort ' +
                   profile['model_reasoning_effort'] + '; report that launcher-selected usage. '
                   'Forward verbosity to review workers when useful.')
    if allowed_mcp:
        prompt += (' The user explicitly opted into these MCP servers for this invocation only: '
                   + ', '.join(sorted(allowed_mcp)) + '. Use only those named services and only '
                   'for the separately requested operation. Forward the matching --allow-mcp '
                   'arguments only to phase workers that need that operation.')
    else:
        prompt += ' MCP servers and external connectors are disabled for this invocation.'
    if args.exec:
        return ['codex', 'exec', *options, '--cd', str(repo), '--ephemeral', prompt]
    return ['codex', *options, '--cd', str(repo), prompt]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=[*ROLES, 'context'])
    parser.add_argument('task', nargs='?', default='')
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--high-model', action='store_true',
                        help='Use Astra/high for an explicitly requested plan or review')
    parser.add_argument('--verbose', action='store_true', help='Expand evidence summaries only')
    parser.add_argument('--allow-mcp', action='append', default=[], metavar='NAME',
                        help='Explicitly enable one configured MCP server for this invocation')
    parser.add_argument('--exec', action='store_true', help='Fresh noninteractive phase; no chat history')
    parser.add_argument('--dry-run', action='store_true', help='Print command without launching Codex')
    args = parser.parse_intermixed_args()
    if args.phase == 'context':
        print(json.dumps(context(args.repo), indent=2))
        return
    if not args.task.strip():
        parser.error('Provide a task or repository-relative Markdown input path')
    effective = None
    if args.allow_mcp and not args.dry_run:
        # Configuration inspection does not run a turn, initialize connectors, or execute hooks.
        with Client(['--strict-config'], repository(args.repo)) as client:
            effective = client.call('config/read', {
                'cwd': str(repository(args.repo)), 'includeLayers': False})['config']
    command = build_command(args, effective)
    if args.dry_run:
        print('Dry run: default launches use an isolated Codex home without MCP configuration.')
        print(shlex.join(command))
    else:
        if args.allow_mcp:
            os.execvp(command[0], command)
        # A malformed external MCP entry can prevent Codex from loading even when
        # disabled by a CLI override. Do not load the user's integration config.
        with tempfile.TemporaryDirectory(prefix='daily-work-codex-') as directory:
            home = Path(directory)
            original = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
            (home / 'config.toml').write_text('')
            for name in ('auth.json', 'skills', 'agents', 'AGENTS.md',
                         'AGENTS.override.md', 'sessions', 'archived_sessions',
                         'session_index.jsonl', 'history.jsonl'):
                source = original / name
                if source.exists():
                    (home / name).symlink_to(source, target_is_directory=source.is_dir())
            for profile in (ROOT / 'profiles').glob('*.config.toml'):
                (home / profile.name).symlink_to(profile)
            environment = os.environ.copy()
            environment['CODEX_HOME'] = str(home)
            raise SystemExit(subprocess.call(command, env=environment))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        sys.exit(str(exc))
