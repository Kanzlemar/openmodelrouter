import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from contextlib import closing
from unittest.mock import patch

try:
    import fastapi
except ImportError:
    fastapi = None

ROOT = Path(__file__).resolve().parent


def load_api():
    modules = {}
    if not fastapi:
        f = types.ModuleType('fastapi')
        class Router:
            def __init__(self, **kw): pass
            def get(self, *a): return lambda fn: fn
            post = get
        class HTTPException(Exception):
            def __init__(self, status, detail): self.status_code, self.detail = status, detail
        f.APIRouter, f.HTTPException = Router, HTTPException
        exceptions = types.ModuleType('fastapi.exceptions'); exceptions.RequestValidationError = type('RequestValidationError', (Exception,), {})
        routing = types.ModuleType('fastapi.routing'); routing.APIRoute = type('APIRoute', (), {})
        pydantic = types.ModuleType('pydantic')
        class BaseModel:
            def __init__(self, enabled):
                if type(enabled) is not bool: raise ValueError('invalid')
                self.enabled = enabled
        pydantic.BaseModel, pydantic.StrictBool = BaseModel, bool
        modules = {'fastapi': f, 'fastapi.exceptions': exceptions, 'fastapi.routing': routing, 'pydantic': pydantic}
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location('v2_panel_test', ROOT / 'integrations/hermes-omr-v2/dashboard/plugin_api.py')
        api = importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
    return api


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.config = {'plugins': {'entries': {'omr-v2': {'settings': {}}}}}
        parent = types.ModuleType('hermes_cli'); parent.__path__ = []
        config = types.ModuleType('hermes_cli.config'); config.load_config_readonly = lambda: self.config
        state = types.ModuleType('hermes_cli.plugins_state')
        def save(plugin, key, value): self.config['plugins']['entries'][plugin]['settings'][key[0]] = value
        state.save_plugin_setting = save
        constants = types.ModuleType('hermes_constants'); constants.get_hermes_home = lambda: self.home
        agent = types.ModuleType('agent'); agent.__path__ = []
        pricing = types.ModuleType('agent.usage_pricing')
        pricing.get_pricing_entry = lambda name, provider: types.SimpleNamespace(source='none' if name == 'unknown' else 'known', cache_write_cost_per_million=4, input_cost_per_million=2)
        self.modules = patch.dict(sys.modules, {'hermes_cli': parent, 'hermes_cli.config': config, 'hermes_cli.plugins_state': state, 'hermes_constants': constants, 'agent': agent, 'agent.usage_pricing': pricing})
        self.modules.start(); self.addCleanup(self.modules.stop)
        self.api = load_api()

    def test_empty_and_switch(self):
        value = self.api.get_buffer()
        self.assertTrue(value['enabled']); self.assertIsNone(value['since'])
        self.assertTrue(all(v is None for v in value['periods']['day'].values()))
        self.assertFalse(self.api.set_buffer(self.api.BufferBody(enabled=False))['enabled'])
        with self.assertRaises(Exception): self.api.BufferBody(enabled='false')

    def test_sums_negative_and_unpriced(self):
        path = self.home / 'plugin-data/omr-v2/buffers.sqlite3'; path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE journal(ts REAL, kind TEXT, session_id TEXT, tool TEXT, before_chars INTEGER, after_chars INTEGER)')
            db.executemany('INSERT INTO journal VALUES(?,?,?,?,?,?)', [(time.time(), 'buffered', 's', 'terminal', 200, 100), (time.time(), 'query', 's', 'terminal', 0, 500), (time.time(), 'buffered', 'u', 'terminal', 200, 100)])
        with closing(sqlite3.connect(self.home / 'state.db')) as db, db:
            db.execute('CREATE TABLE sessions(id TEXT, model TEXT)')
            db.executemany('INSERT INTO sessions VALUES(?,?)', [('s', 'claude-test[1m]'), ('u', 'unknown')])
        value = self.api.get_buffer(); day = value['periods']['day']
        self.assertEqual((day['buffered'], day['queries'], day['tokens_avoided'], day['unpriced']), (2, 1, -75, 1))
        self.assertAlmostEqual(day['cost_avoided_usd'], -0.0004)
        self.assertNotIn('terminal', json.dumps(value)); self.assertNotIn(str(self.home), json.dumps(value))
        (self.home / 'state.db').unlink()
        self.assertIsNone(self.api.get_buffer()['periods']['day']['cost_avoided_usd'])


if __name__ == '__main__': unittest.main()
