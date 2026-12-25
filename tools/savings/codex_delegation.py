#!/usr/bin/env python3
"""Run one direct Codex pilot in a disposable, pre-isolated task workspace.

Raw prompts, streams and rollouts remain in the private output directory. This is
not a SWE-bench harness: prepare the task and judge its patch separately.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOL, LUNA = 'gpt-6.1-sol', 'gpt-6-luna'


def rollout_usage(paths, arm, provider='openai'):
    sessions = []
    for path in paths:
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        meta = [r['payload'] for r in rows if r.get('type') == 'session_meta']
        if not meta or meta[0].get('model_provider') != provider:
            raise ValueError('Missing direct session, context or usage')
        # Child rollouts can include copied parent metadata and contexts.
        records = [r['payload'] for r in rows if r.get('type') == 'token_usage_record'
                   and r['payload'].get('thread_id') == meta[0].get('id')]
        turns = {r.get('turn_id') for r in records}
        contexts = [r['payload'] for r in rows if r.get('type') == 'turn_context' and r['payload'].get('turn_id') in turns]
        if not records or not contexts or {c.get('turn_id') for c in contexts} != turns:
            raise ValueError('Missing direct session, context or usage')
        models = {c.get('model') for c in contexts}
        if len(models) != 1:
            raise ValueError('Model changed within a session')
        if any('model' in r and r['model'] not in models for r in records):
            raise ValueError('Usage model disagrees with turn context')
        usage = records[-1]['thread_token_usage']
        values = [usage.get(k) for k in ('input_tokens', 'cached_input_tokens', 'cache_write_input_tokens', 'output_tokens', 'total_tokens')]
        if any(type(n) is not int or n < 0 for n in values) or values[1] > values[0] or values[2] or values[4] != values[0] + values[3]:
            raise ValueError('Ambiguous session usage')
        sessions.append((meta[0], models.pop(), values))
    parents = [s for s in sessions if s[0].get('source') == 'exec']
    if len(parents) != 1 or parents[0][1] != SOL:
        raise ValueError('Missing Sol parent')
    parent_id = parents[0][0]['id']
    children = [s for s in sessions if s is not parents[0]]
    for meta, model, _ in children:
        source = meta.get('source')
        spawn = source.get('subagent', {}).get('thread_spawn', {}) if isinstance(source, dict) else {}
        if spawn.get('parent_thread_id') != parent_id or spawn.get('agent_role') != 'reader' or model != LUNA:
            raise ValueError('Unexpected child session or model')
    if (arm == 'sol' and children) or (arm == 'sol-luna' and not children):
        raise ValueError('Unexpected delegation count')
    prices = {p['modelName']: p['prices'] for p in json.loads((HERE / 'codex-prices.json').read_text())['models']}
    totals = {}
    for _, model, (inp, cached, _, out, _) in sessions:
        rate = prices[model]
        row = totals.setdefault(model, {'sessions': 0, 'input_tokens': 0, 'cached_input_tokens': 0, 'output_tokens': 0, 'api_equivalent_usd': 0})
        row['sessions'] += 1
        row['input_tokens'] += inp
        row['cached_input_tokens'] += cached
        row['output_tokens'] += out
        row['api_equivalent_usd'] += ((inp - cached) * rate['input']['price'] + cached * rate['input_cache_read']['price'] + out * rate['output']['price'])
    return {'configured_models': totals, 'child_sessions': len(children),
            'model_evidence': 'rollout turn_context, not upstream response model'}


def run_pilot(arm, work, prompt, output, timeout):
    output.mkdir(mode=0o700)  # Never reuse or overwrite another run.
    home = output / 'codex-home'
    home.mkdir(mode=0o700)
    auth = Path.home() / '.codex' / 'auth.json'
    if not auth.is_file():
        raise ValueError('Codex CLI auth.json missing')
    (home / 'auth.json').symlink_to(auth)
    (home / 'config.toml').write_text('model_provider = "openai"\n[features]\nmulti_agent = ' + ('true' if arm == 'sol-luna' else 'false') + '\n')
    if arm == 'sol-luna':
        (home / 'agents').mkdir()
        (home / 'agents' / 'reader.toml').write_text('name = "reader"\ndescription = "Investigate code and tests for the main agent."\nmodel = "gpt-6-luna"\nmodel_reasoning_effort = "low"\ndeveloper_instructions = "Investigate and report concise evidence. Do not edit files."\n')
        prompt = ('Spawn the reader agent to investigate the relevant code and tests. Wait for its report; '
                  'implement the fix yourself. The reader must not edit files.\n\n' + prompt)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('OPENAI_', 'CODEX_')) and k.lower() not in ('http_proxy', 'https_proxy', 'all_proxy')}
    env['CODEX_HOME'] = str(home)
    cmd = ['codex', 'exec', '--skip-git-repo-check', '--sandbox', 'workspace-write', '--json',
           '-c', 'model_provider="openai"', '-m', SOL, '-']
    proc = subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout, stderr = proc.communicate(prompt.encode(), timeout=timeout)
        status = f'exit {proc.returncode}'
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        stdout, stderr = proc.communicate()
        status = 'timeout'
    (output / 'stdout.jsonl').write_bytes(stdout)
    (output / 'stderr.log').write_bytes(stderr)
    if status != 'exit 0':
        raise RuntimeError(f'Codex {status}; private logs retained')
    result = rollout_usage(list(home.rglob('rollout-*.jsonl')), arm)
    (output / 'usage.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', choices=('sol', 'sol-luna'))
    parser.add_argument('--work', type=Path, required=True, help='disposable task workspace, isolated by the caller')
    parser.add_argument('--prompt-file', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='new private directory')
    parser.add_argument('--timeout', type=int, default=900)
    args = parser.parse_args()
    if args.timeout < 1 or not args.work.is_dir():
        parser.error('Invalid timeout or workspace')
    print(json.dumps(run_pilot(args.arm, args.work.resolve(), args.prompt_file.read_text(), args.output.resolve(), args.timeout), indent=2))


if __name__ == '__main__':
    sys.exit(main())


def tasks():
    published = json.loads((HERE / 'results-claude-hard-2026-12-22.json').read_text())['tasks']
    lines = [line.split('\t') for line in (HERE / 'swebench-chat-tasks.txt').read_text().splitlines()
             if line.split('\t')[0] in published]
    if len(lines) != 15 or any(len(line) != 2 for line in lines) or {line[0] for line in lines} != set(published):
        raise ValueError('Published task set is inconsistent')
    return dict(lines)


def select_tasks(names):
    published = tasks()
    if not names or len(set(names)) != len(names) or any(name not in published for name in names):
        raise ValueError('Invalid task selection')
    return {name: published[name] for name in names}


def response_usage(event, expected_model):
    """Price one observed direct Responses completion, not a Codex session."""
    try:
        response = event['response']
        usage = response['usage']
        details = usage['input_tokens_details']
        inp, cached, write, out, total = (usage['input_tokens'], details['cached_tokens'],
                                          details['cache_write_tokens'], usage['output_tokens'], usage['total_tokens'])
        prices = json.loads((HERE / 'codex-prices.json').read_text())['models']
        rates = next(x['prices'] for x in prices if x['modelName'] == expected_model)
    except (KeyError, TypeError, StopIteration) as exc:
        raise ValueError('Missing usage or pricing evidence') from exc
    if (event.get('type') != 'response.completed' or response.get('model') != expected_model or
            any(type(n) is not int or n < 0 for n in (inp, cached, write, out, total)) or
            cached > inp or total != inp + out or write):
        # shortcut: cache-write billing is unverified, upgrade after provider evidence.
        raise ValueError('Ambiguous or invalid usage evidence')
    cost = ((inp - cached) * rates['input']['price'] + cached * rates['input_cache_read']['price'] +
            out * rates['output']['price'])
    return {'model': expected_model, 'input_tokens': inp, 'cached_input_tokens': cached,
            'output_tokens': out, 'api_equivalent_usd': cost}
