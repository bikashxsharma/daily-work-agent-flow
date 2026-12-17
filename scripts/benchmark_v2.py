#!/usr/bin/env python3
"""Repeatable local preparation benchmark; no model, network or publication calls.

V1 prepares argv; V2 additionally creates durable state and isolated worktrees.
Their times measure different work and are not an inference-speed comparison.
"""
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from workflow import build_command
from orchestration.engine import Engine, git
from orchestration.memory import Memory


def benchmark(iterations=5):
    cases = [('fix', 'quick-implement', 'Fix employee pagination reset', 500),
             ('work', 'implement', 'Improve date formatting across employee views', 1000),
             ('feature', 'plan', 'Implement approval delegation', 2000),
             ('plan', 'plan', 'Investigate payroll date handling', 1000),
             ('review', 'review', 'Review the current changes', 1000)]
    results = []
    with tempfile.TemporaryDirectory(prefix='daily-work-benchmark-') as tmp:
        root = Path(tmp).resolve()
        repo = root / 'application'
        repo.mkdir()
        git(repo, 'init', '-q')
        git(repo, 'config', 'user.name', 'Benchmark')
        git(repo, 'config', 'user.email', 'benchmark@example.invalid')
        (repo / 'example.txt').write_text('baseline\n')
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Benchmark fixture')
        engine = Engine(root / 'runtime', worker=lambda *_: (_ for _ in ()).throw(AssertionError('No workers allowed')))
        memory = Memory(root / 'runtime' / 'benchmark-memory.sqlite')
        for index in range(100):
            memory.remember(str(repo), f'Employee pagination date formatting example {index}', source=f'task:fixture-{index}')
        for mode, phase, request, budget in cases:
            old_times, new_times, retrieval_times = [], [], []
            for _ in range(iterations):
                args = argparse.Namespace(phase=phase, repo=repo, high_model=False,
                                          verbose=False, allow_mcp=[], task=request, exec=True)
                started = time.perf_counter()
                command = build_command(args, {})
                old_times.append((time.perf_counter() - started) * 1000)
                started = time.perf_counter()
                task = engine.create(repo, mode, request)
                new_times.append((time.perf_counter() - started) * 1000)
                started = time.perf_counter()
                recalled = memory.recall(str(repo), request, token_budget=budget)
                retrieval_times.append((time.perf_counter() - started) * 1000)
            results.append({
                'mode': mode, 'route': task['workflow'], 'iterations': iterations,
                'v1_argv_preparation_median_ms': round(statistics.median(old_times), 3),
                'v2_durable_intake_median_ms': round(statistics.median(new_times), 3),
                'v1_initial_prompt_bytes': len(command[-1].encode()),
                'v2_specification_bytes': len(json.dumps(task['spec']).encode()),
                'memory_retrieval_median_ms': round(statistics.median(retrieval_times), 3),
                'memory_records': len(recalled), 'memory_serialized_bytes': len(json.dumps(recalled).encode()),
                'memory_target_approx_tokens': budget,
            })
    return {'verification': 'local deterministic fixture; no model turns',
            'model_calls': 0, 'actual_tokens': None,
            'limitations': ['Preparation durations measure different work: v2 persists state and creates worktrees.',
                            'V1 prompt bytes and v2 specification bytes are different payload components, not comparable total model inputs.',
                            'Memory token targets use an approximate byte budget; actual tokenizer usage is unmeasured.',
                            'No inference latency, cached-token, end-to-end success-rate or token-savings claim.'],
            'results': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iterations', type=int, default=5)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 100:
        parser.error('--iterations must be between 1 and 100')
    result = json.dumps(benchmark(args.iterations), indent=2) + '\n'
    if args.output:
        args.output.write_text(result)
    else:
        print(result, end='')
