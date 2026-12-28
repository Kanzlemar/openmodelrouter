"""Buffer counters and switch for the Hermes dashboard."""
import logging
import re
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, StrictBool


class PanelRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def wrapped(request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, detail={'code': 'invalid', 'message': 'La demande est invalide.'}) from None
        return wrapped


router = APIRouter(route_class=PanelRoute)


class BufferBody(BaseModel):
    enabled: StrictBool


def _open(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=0.2)


def _rate(model, cache):
    if model not in cache:
        rate = None
        try:
            if model:
                from agent.usage_pricing import get_pricing_entry
                name = re.sub(r'\[1m\]$', '', model)
                provider = 'anthropic' if name.startswith('claude') else 'openai' if name.startswith('gpt') else None
                entry = get_pricing_entry(name, provider=provider)
                if entry is not None and entry.source != 'none':
                    rate = getattr(entry, 'cache_write_cost_per_million', None)
                    if rate is None:
                        rate = getattr(entry, 'input_cost_per_million', None)
                    if rate is not None:
                        rate = float(rate)
        except Exception:
            pass
        cache[model] = rate
    return cache[model]


def _state():
    from hermes_constants import get_hermes_home
    from hermes_cli.config import load_config_readonly
    config = load_config_readonly()
    enabled = config.get('plugins', {}).get('entries', {}).get('omr-v2', {}).get('settings', {}).get('buffer_enabled') is not False
    home = Path(get_hermes_home())
    empty = dict.fromkeys(('buffered', 'queries', 'tokens_avoided', 'cost_avoided_usd', 'unpriced'))
    result = {'enabled': enabled, 'since': None, 'periods': {'day': empty.copy(), 'week': empty.copy()}}
    try:
        with closing(_open(home / 'plugin-data/omr-v2/buffers.sqlite3')) as db:
            first = db.execute('SELECT MIN(ts) FROM journal').fetchone()[0]
            now = time.time()
            rows = db.execute('SELECT ts,kind,session_id,before_chars,after_chars FROM journal WHERE ts >= ? AND ts <= ?', (now - 7 * 86400, now)).fetchall()
    except sqlite3.Error:
        return result
    if first is not None:
        result['since'] = datetime.fromtimestamp(first, timezone.utc).isoformat()
    models = {}
    try:
        with closing(_open(home / 'state.db')) as db:
            for session in {row[2] for row in rows}:
                found = db.execute('SELECT model FROM sessions WHERE id=?', (session,)).fetchone()
                if found:
                    models[session] = found[0]
    except sqlite3.Error:
        models = {}
    prices = {}
    for key, seconds in (('day', 86400), ('week', 7 * 86400)):
        period = [r for r in rows if r[0] >= now - seconds]
        if not period:
            continue
        sessions = defaultdict(lambda: [0, 0])
        for _, kind, session, before, after in period:
            if kind == 'buffered':
                sessions[session][0] += before - after
                sessions[session][1] += 1
            elif kind == 'query':
                sessions[session][0] -= after
        costs, unpriced = [], 0
        for session, (chars, count) in sessions.items():
            rate = _rate(models.get(session), prices)
            if rate is None:
                unpriced += count
            else:
                costs.append(chars / 4 * rate / 1000000)
        result['periods'][key] = {'buffered': sum(r[1] == 'buffered' for r in period),
                                  'queries': sum(r[1] == 'query' for r in period),
                                  'tokens_avoided': round(sum(v[0] for v in sessions.values()) / 4),
                                  'cost_avoided_usd': sum(costs) if costs else None, 'unpriced': unpriced}
    return result


def _call(fn):
    try:
        return fn()
    except Exception as exc:
        logging.getLogger(__name__).warning('OMR buffer dashboard failed: %s', type(exc).__name__)
        raise HTTPException(502, detail={'code': 'internal', 'message': 'La demande a échoué.'}) from None


@router.get('/buffer')
def get_buffer():
    return _call(_state)


@router.post('/buffer')
def set_buffer(body: BufferBody):
    def save():
        from hermes_cli.plugins_state import save_plugin_setting
        save_plugin_setting('omr-v2', ('buffer_enabled',), body.enabled)
        return _state()
    return _call(save)
