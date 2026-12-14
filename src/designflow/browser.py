"""Builds the headless browser test request and runs browser/capture.cjs (and optional Lighthouse)."""
from __future__ import annotations

import json
from pathlib import Path

from .schemas import ACTIONS
from .util import ROOT, CommandError, dump, load_json, run
from .verdict import normalize_route

VIEWPORTS = {'desktop': [1440, 900], 'tablet': [768, 1024], 'mobile': [390, 844]}

DEFAULT_MODULES = {
    'FULL': {'viewports': ['desktop', 'tablet', 'mobile'], 'keyboard': True, 'axe': True, 'lighthouse': True},
    'AUDIT': {'viewports': ['desktop', 'tablet', 'mobile'], 'keyboard': True, 'axe': True, 'lighthouse': True},
    'LIGHTWEIGHT': {'viewports': ['desktop', 'mobile'], 'keyboard': True, 'axe': True, 'lighthouse': False},
    'ENGINEERING': {'viewports': ['desktop', 'mobile'], 'keyboard': False, 'axe': True, 'lighthouse': False},
}


class ScenarioError(ValueError):
    pass


def validate_scenarios(items, source: str) -> list[dict]:
    out = []
    if not isinstance(items, list):
        raise ScenarioError(f'{source}: scenarios must be a list')
    for s in items:
        if not isinstance(s, dict) or not isinstance(s.get('steps'), list) or not s.get('id'):
            raise ScenarioError(f'{source}: each scenario needs id and steps')
        route = normalize_route(s.get('route') or '/')
        if not route:
            raise ScenarioError(f'{source}: scenario {s["id"]} has a non-local route')
        steps = []
        for st in s['steps']:
            a = st.get('action')
            if a not in ACTIONS:
                raise ScenarioError(f'{source}: scenario {s["id"]} unknown action {a!r}')
            if a == 'goto' and not normalize_route(st.get('value') or ''):
                raise ScenarioError(f'{source}: scenario {s["id"]} goto must be a local path')
            steps.append({'action': a, 'selector': st.get('selector') or '', 'value': str(st.get('value') or '')})
        out.append({'id': str(s['id']), 'source': source, 'route': route, 'viewport': s.get('viewport') or 'desktop',
                    'reduced_motion': bool(s.get('reduced_motion')), 'description': s.get('description', ''),
                    'steps': steps})
    return out


def project_scenarios(project: Path, workflow: str) -> list[dict]:
    """Optional, protected `.designflow/tests.json`: {"scenarios": [...]} with optional "workflows" filter."""
    p = project / '.designflow' / 'tests.json'
    if not p.is_file():
        return []
    data = load_json(p)
    items = [s for s in data.get('scenarios', []) if workflow in (s.get('workflows') or [workflow])]
    return validate_scenarios(items, '.designflow/tests.json')


def build_request(workflow: str, plan: dict, url: str, project: Path, out: Path, gcfg: dict, lighthouse_ok: bool) -> dict:
    vp = plan['validation_plan']
    base = DEFAULT_MODULES.get(workflow, DEFAULT_MODULES['LIGHTWEIGHT'])
    names = list(dict.fromkeys(base['viewports'] + [v for v in vp['viewports'] if v in VIEWPORTS]))
    motion = bool(plan['motion_required'] or vp['motion_trace'])
    routes = [r for r in (normalize_route(x) for x in vp['routes']) if r] or ['/']
    scenarios = project_scenarios(project, workflow) + validate_scenarios(vp['scenarios'], 'plan')
    lh_cfg = gcfg['browser'].get('lighthouse', 'auto')
    return {
        'baseUrl': url,
        'routes': list(dict.fromkeys(routes))[:8],
        'viewports': [{'name': n, 'width': VIEWPORTS[n][0], 'height': VIEWPORTS[n][1]} for n in names],
        'keyboard': bool(base['keyboard'] or vp['keyboard']),
        'axe': True,
        'reducedMotion': bool(vp['reduced_motion'] or motion),
        'webglFallback': 'on' if vp['webgl_fallback'] else 'auto',
        'motionTrace': motion,
        'scenarios': scenarios,
        'maxReviewImages': gcfg['browser'].get('maxReviewImages', 20),
        'executablePath': gcfg['browser'].get('executablePath'),
        'lighthouse': lighthouse_ok and lh_cfg != 'off' and (base['lighthouse'] or vp['lighthouse'] or lh_cfg == 'on'),
        'outDir': str(out),
    }


def capture(node: list[str], request: dict, out: Path, cwd: Path, timeout: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    dump(out / 'browser-input.json', request)
    try:
        run([*node, ROOT / 'browser' / 'capture.cjs', out / 'browser-input.json', out], cwd, out / 'browser.log',
            timeout=timeout, label='headless browser tests')
    except CommandError as e:
        ev = load_json(out / 'browser.json') if (out / 'browser.json').is_file() else {}
        ev['fatal'] = str(e)
        ev.setdefault('screenshots', [])
        dump(out / 'browser.json', ev)
        return ev
    ev = load_json(out / 'browser.json')
    if request.get('lighthouse'):
        try:
            run([*node, ROOT / 'browser' / 'lighthouse.mjs', request['baseUrl'] + request['routes'][0], out / 'lighthouse.json',
                 request.get('executablePath') or ''], cwd, out / 'lighthouse.log', timeout=300, label='lighthouse (headless)')
            ev['lighthouse'] = load_json(out / 'lighthouse.json')
        except CommandError as e:
            ev['lighthouse'] = {'error': str(e)}
        dump(out / 'browser.json', ev)
    return ev


def review_images(ev: dict, out: Path, limit: int) -> tuple[list[Path], int]:
    names = ev.get('reviewImages') or [s['file'] for s in ev.get('screenshots', [])]
    files = [out / n for n in names if (out / n).is_file()]
    total = len(ev.get('screenshots', []))
    return files[:limit], max(0, total - min(limit, len(files)))


def compact_evidence(ev: dict) -> dict:
    """Evidence summary for the reviewer prompt: structured results, not raw dumps."""
    if not ev:
        return {}
    keep = {k: ev.get(k) for k in ('environment', 'pages', 'keyboard', 'anchors', 'disclosures', 'reducedMotion',
                                   'webglFallback', 'motion', 'scenarios', 'lighthouse', 'failures', 'limitations',
                                   'fatal')}
    keep['screenshots'] = [{k: s.get(k) for k in ('file', 'kind', 'route', 'viewport', 'note')} for s in ev.get('screenshots', [])]
    text = json.dumps(keep, ensure_ascii=False)
    if len(text) > 60000:
        for p in keep.get('pages') or []:
            for v in p.get('axe', {}).get('violations', []):
                v['targets'] = v.get('targets', [])[:2]
            p['console'] = (p.get('console') or [])[:5]
            p['network'] = (p.get('network') or [])[:5]
    return keep
