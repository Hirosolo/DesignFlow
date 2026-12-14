"""Global DesignFlow configuration and per-project runtime configuration validation."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from .util import DATA, read

DEFAULTS = {
    'executables': {},
    'minVersions': {'codex': '0.177.0', 'node': '22.0.0'},
    'codex': {
        'model': None,                       # None = use the model from your own Codex config
        'disableUserPlugins': True,          # computer-use/browser/chrome plugins must never load in DesignFlow
        'disableUserMcpServers': True,
        # notify/hooks would launch desktop helpers (computer-use notifier, PowerShell toasts) on every turn.
        'extraOverrides': ['notify=[]', 'approval_policy="never"', 'web_search="disabled"', 'features.codex_hooks=false'],
        'reasoning': {
            'plan': {'FULL': 'high', 'LIGHTWEIGHT': 'low', 'AUDIT': 'medium', 'ENGINEERING': 'medium'},
            'review': {'FULL': 'high', 'LIGHTWEIGHT': 'medium', 'AUDIT': 'medium', 'ENGINEERING': 'medium'},
        },
        'timeoutSec': 1800,
        'forbiddenEvents': ['mcp_tool_call', 'web_search', 'collab_tool_call'],
    },
    'claude': {
        'tools': 'Read,Glob,Grep,Edit,Write',
        'maxTurns': 120,
        'timeoutSec': 2700,
        'settings': {
            'disableAllHooks': True,
            'permissions': {'deny': [
                'Read(**/.env)', 'Read(**/.env.*)', 'Read(**/*.pem)', 'Read(**/*.key)', 'Read(**/id_rsa*)',
                'Read(**/.npmrc)', 'Read(**/auth.json)', 'Read(**/.git/config)', 'WebFetch', 'WebSearch', 'Bash',
            ]},
        },
    },
    'browser': {'timeoutSec': 1200, 'executablePath': None, 'maxReviewImages': 20, 'lighthouse': 'auto'},
    'server': {'readyTimeoutSec': 240},
    'limits': {'maxRounds': 3, 'maxReplans': 1, 'maxAgentCalls': 9, 'installTimeoutSec': 1200, 'checkTimeoutSec': 1200},
    'context': {'perFileChars': 12000, 'totalChars': 40000},
    'generatedPaths': ['next-env.d.ts', 'tsconfig.tsbuildinfo'],
}


def _merge(a, b):
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_global(root: Path = DATA) -> dict:
    p = root / 'config.json'
    user = json.loads(read(p)) if p.is_file() else {}
    return _merge(DEFAULTS, user)


class ConfigError(RuntimeError):
    pass


_NAME = re.compile(r'^[A-Za-z0-9_-]{1,40}$')


def _cmd(value, key):
    if value is None:
        return None
    if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
        raise ConfigError(f'runtime.json: {key} must be a non-empty array of strings')
    return value


def load_runtime(project: Path) -> dict:
    p = project / '.designflow' / 'runtime.json'
    if not p.is_file():
        raise ConfigError(f'Missing {p}. Run `design --init` in the project to create it.')
    try:
        cfg = json.loads(read(p))
    except json.JSONDecodeError as e:
        raise ConfigError(f'runtime.json is not valid JSON: {e}')
    if not isinstance(cfg, dict):
        raise ConfigError('runtime.json must be an object')
    checks = cfg.get('checks') or {}
    if not isinstance(checks, dict):
        raise ConfigError('runtime.json: checks must be an object of name -> command array')
    for name, args in checks.items():
        if not _NAME.match(name):
            raise ConfigError(f'runtime.json: invalid check name {name!r}')
        _cmd(args, f'checks.{name}')
    _cmd(cfg.get('installCommand'), 'installCommand')
    _cmd(cfg.get('devCommand'), 'devCommand')
    url = cfg.get('previewUrl')
    if cfg.get('devCommand'):
        u = urlparse(url or '')
        if u.scheme != 'http' or u.hostname not in ('localhost', '127.0.0.1') or not u.port:
            raise ConfigError('runtime.json: previewUrl must be http://localhost:<port> or http://127.0.0.1:<port>')
    for key in ('protectedPaths', 'approvedSkills', 'generatedPaths'):
        v = cfg.get(key, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise ConfigError(f'runtime.json: {key} must be an array of strings')
        for x in v:
            if key == 'protectedPaths' and ('..' in Path(x).parts or Path(x).is_absolute()):
                raise ConfigError(f'runtime.json: protected path must be repository-relative: {x}')
    cfg.setdefault('checks', {})
    cfg.setdefault('protectedPaths', [])
    cfg.setdefault('approvedSkills', [])
    return cfg
