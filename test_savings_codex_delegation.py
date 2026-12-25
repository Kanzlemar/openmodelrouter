import json
import http.server
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from tools.savings import codex_delegation as bench


class DirectUsageTests(unittest.TestCase):
    def test_custom_provider_is_explicit(self):
        rows = [
            {'type': 'session_meta', 'payload': {'id': 'p', 'source': 'exec', 'model_provider': 'probe'}},
            {'type': 'turn_context', 'payload': {'turn_id': 't', 'model': bench.SOL}},
            {'type': 'token_usage_record', 'payload': {'thread_id': 'p', 'turn_id': 't', 'thread_token_usage': {
                'input_tokens': 100, 'cached_input_tokens': 0, 'cache_write_input_tokens': 0,
                'output_tokens': 10, 'total_tokens': 110}}},
        ]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'rollout.jsonl'
            path.write_text('\n'.join(map(json.dumps, rows)))
            with self.assertRaises(ValueError):
                bench.rollout_usage([path], 'sol')
            self.assertEqual(bench.rollout_usage([path], 'sol', provider='probe')['child_sessions'], 0)

    @unittest.skipUnless(shutil.which('codex'), 'Codex CLI not installed')
    def test_codex_custom_provider_uses_only_dummy_local_auth(self):
        requests = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length', 0)))
                requests.append((self.path, self.headers.get('Authorization')))
                self.send_response(401)
                self.send_header('Content-Length', '0')
                self.end_headers()
            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as d:
                Path(d, 'config.toml').write_text(
                    'model_provider="probe"\n[model_providers.probe]\nname="probe"\n'
                    f'base_url="http://127.0.0.1:{server.server_port}/v1"\n'
                    'wire_api="responses"\nenv_key="PROBE_KEY"\nrequest_max_retries=0\nstream_max_retries=0\n')
                env = {'PATH': os.environ['PATH'], 'HOME': d, 'CODEX_HOME': d,
                       'PROBE_KEY': 'offline-dummy', 'NO_PROXY': '*'}
                proc = subprocess.run([shutil.which('codex'), 'exec', '--skip-git-repo-check', '--json',
                                       '-m', bench.SOL, 'offline probe'], cwd=d, env=env,
                                      stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(requests, [('/v1/responses', 'Bearer offline-dummy')])
            self.assertIn(b'401 Unauthorized', proc.stdout)
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_rollout_child_usage_and_unexpected_child(self):
        def session(ident, source, model):
            return [{'type': 'session_meta', 'payload': {'id': ident, 'source': source, 'model_provider': 'openai'}},
                    {'type': 'turn_context', 'payload': {'turn_id': ident + '-turn', 'model': model}},
                    {'type': 'token_usage_record', 'payload': {'thread_id': ident, 'turn_id': ident + '-turn', 'thread_token_usage': {
                        'input_tokens': 100, 'cached_input_tokens': 40, 'cache_write_input_tokens': 0,
                        'output_tokens': 10, 'total_tokens': 110}}}]
        with tempfile.TemporaryDirectory() as d:
            parent, child = Path(d) / 'parent', Path(d) / 'child'
            parent.write_text('\n'.join(map(json.dumps, session('p', 'exec', bench.SOL))))
            source = {'subagent': {'thread_spawn': {'parent_thread_id': 'p', 'agent_role': 'reader'}}}
            child_rows = session('c', source, bench.LUNA)
            child_rows[1:1] = session('p', 'exec', bench.SOL)[:2]
            child.write_text('\n'.join(map(json.dumps, child_rows)))
            result = bench.rollout_usage([parent, child], 'sol-luna')
            self.assertEqual(result['child_sessions'], 1)
            self.assertEqual(result['configured_models'][bench.LUNA]['input_tokens'], 100)
            with self.assertRaises(ValueError):
                bench.rollout_usage([parent, child], 'sol')
            source['subagent']['thread_spawn']['parent_thread_id'] = 'other'
            child.write_text('\n'.join(map(json.dumps, session('c', source, bench.LUNA))))
            with self.assertRaises(ValueError):
                bench.rollout_usage([parent, child], 'sol-luna')

    def test_rollout_rejects_usage_model_disagreement(self):
        rows = [
            {'type': 'session_meta', 'payload': {'id': 'p', 'source': 'exec', 'model_provider': 'openai'}},
            {'type': 'turn_context', 'payload': {'turn_id': 't', 'model': bench.SOL}},
            {'type': 'token_usage_record', 'payload': {'thread_id': 'p', 'turn_id': 't', 'model': bench.LUNA,
                'thread_token_usage': {'input_tokens': 100, 'cached_input_tokens': 0, 'cache_write_input_tokens': 0,
                                       'output_tokens': 10, 'total_tokens': 110}}},
        ]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'rollout.jsonl'
            path.write_text('\n'.join(map(json.dumps, rows)))
            with self.assertRaisesRegex(ValueError, 'model'):
                bench.rollout_usage([path], 'sol')

    def response(self, model='gpt-6-luna'):
        return {'type': 'response.completed', 'response': {'model': model, 'usage': {
            'input_tokens': 100, 'input_tokens_details': {'cached_tokens': 40, 'cache_write_tokens': 0},
            'output_tokens': 10, 'total_tokens': 110}}}

    def test_prices_observed_model_and_non_cached_input(self):
        usage = bench.response_usage(self.response(), 'gpt-6-luna')
        self.assertEqual(usage['input_tokens'], 100)
        self.assertAlmostEqual(usage['api_equivalent_usd'], 60 * 1e-7 + 40 * 1e-8 + 10 * 5e-7)

    def test_refuses_missing_or_ambiguous_evidence(self):
        for mutate in ('model', 'total', 'cache', 'write'):
            event = self.response()
            u = event['response']['usage']
            if mutate == 'model': event['response']['model'] = 'gpt-6.1-sol'
            if mutate == 'total': u['total_tokens'] = 1
            if mutate == 'cache': u['input_tokens_details']['cached_tokens'] = 101
            if mutate == 'write': u['input_tokens_details']['cache_write_tokens'] = 1
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                bench.response_usage(event, 'gpt-6-luna')

    def test_select_tasks_refuses_unpublished_or_duplicate_names(self):
        names = list(bench.tasks())
        self.assertEqual(bench.select_tasks([names[0]]), {names[0]: bench.tasks()[names[0]]})
        for selection in ([names[0], names[0]], ['not-a-published-task'], []):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                bench.select_tasks(selection)

    def test_published_task_set(self):
        self.assertEqual(len(bench.tasks()), 15)


if __name__ == '__main__':
    unittest.main()
