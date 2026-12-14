"""Deterministic executable resolution.

Rules:
- Never execute .cmd/.bat/.ps1 shims directly: cmd.exe re-parses arguments (breaking JSON and quoted
  config overrides) and hides the real binary/version. Shims are resolved to the .exe or JS entry they wrap.
- An explicit path in config.json wins over PATH.
- pnpm must match the project's pinned `packageManager` version; otherwise Corepack runs the pinned version.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from .util import IS_WIN, CommandError, run, version_tuple

SHIM_EXT = {'.cmd', '.bat', '.ps1'}
_SHIM_TARGET = re.compile(r'%~?dp0%?\\?([^"%\r\n]+?\.(?:exe|js|cjs|mjs))', re.I)
_POSIX_SHIM_TARGET = re.compile(r'\$basedir/([^"\s]+?\.(?:js|cjs|mjs|exe))')


class ResolveError(RuntimeError):
    pass


def _which_all(name: str) -> list[Path]:
    """All PATH matches for name in PATH order (Windows: PATHEXT order inside each directory)."""
    exts = [''] if not IS_WIN else [e.lower() for e in os.environ.get('PATHEXT', '.EXE;.CMD;.BAT').split(';') if e]
    found, seen = [], set()
    for d in os.environ.get('PATH', '').split(os.pathsep):
        if not d:
            continue
        for ext in exts:
            p = Path(d) / (name + ext)
            try:
                if p.is_file():
                    key = str(p.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        found.append(p)
            except OSError:
                pass
    return found


def node_argv() -> list[str]:
    p = shutil.which('node')
    if not p:
        raise ResolveError('Missing executable: node (Node.js 22+ required)')
    return [str(Path(p).resolve())] if Path(p).suffix.lower() not in SHIM_EXT else [p]


def unwrap(path: Path) -> list[str]:
    """Turn a PATH hit into an argv prefix that does not go through cmd.exe/PowerShell."""
    suffix = path.suffix.lower()
    if suffix in SHIM_EXT:
        text = path.read_text(encoding='utf-8', errors='replace')
        for m in _SHIM_TARGET.finditer(text):
            target = (path.parent / m.group(1).replace('\\', os.sep)).resolve()
            if target.name.lower() == 'node.exe':
                continue  # npm shims probe for a bundled node.exe; that is the interpreter, not the tool
            if target.is_file():
                if target.suffix.lower() == '.exe':
                    return [str(target)]
                return node_argv() + [str(target)]
        raise ResolveError(f'Cannot unwrap launcher {path}; set an explicit path in config.json "executables"')
    if not IS_WIN and suffix == '':
        # npm POSIX shims are shell scripts; prefer their JS target when present.
        try:
            head = path.read_bytes()[:4096].decode('utf-8', 'replace')
        except OSError:
            head = ''
        if head.startswith('#!/bin/sh'):
            m = _POSIX_SHIM_TARGET.search(head)
            if m:
                target = (path.parent / m.group(1)).resolve()
                if target.is_file():
                    return node_argv() + [str(target)]
    return [str(path.resolve())]


def probe_version(argv: list[str], cwd: Path, args=('--version',), timeout=60):
    try:
        r = run([*argv, *args], cwd, timeout=timeout, check=False, quiet=True)
        text = (r.stdout + ' ' + r.stderr).strip()
        return r.returncode, text.splitlines()[0] if text else ''
    except (CommandError, OSError) as e:
        return -1, str(e)


class Resolver:
    def __init__(self, config: dict, cwd: Path):
        self.config = config or {}
        self.cwd = Path(cwd)
        self.cache: dict[str, list[str]] = {}
        self.report: dict[str, dict] = {}

    def candidates(self, name: str) -> list[dict]:
        out = []
        explicit = (self.config.get('executables') or {}).get(name)
        if explicit:
            argv = explicit if isinstance(explicit, list) else [explicit]
            out.append({'source': 'config.json', 'path': argv[0], 'argv': [str(x) for x in argv]})
        for p in _which_all(name):
            try:
                out.append({'source': 'PATH', 'path': str(p), 'argv': unwrap(p)})
            except ResolveError as e:
                out.append({'source': 'PATH', 'path': str(p), 'argv': None, 'error': str(e)})
        return out

    def resolve(self, name: str, min_version: str | None = None) -> list[str]:
        if name in self.cache:
            return self.cache[name]
        if name == 'pnpm':
            raise ResolveError('Use resolve_pnpm(project) for pnpm')
        cands = self.candidates(name)
        rejected = []
        for c in cands:
            if not c.get('argv'):
                rejected.append(c)
                continue
            if not Path(c['argv'][0]).exists():
                c['error'] = 'not found'
                rejected.append(c)
                continue
            if min_version:
                code, text = probe_version(c['argv'], self.cwd)
                c['version'] = text
                v = version_tuple(text)
                if code != 0 or not v or v < version_tuple(min_version):
                    c['error'] = f'version {text or "unknown"} < required {min_version}'
                    rejected.append(c)
                    continue
            self.cache[name] = c['argv']
            self.report[name] = {'selected': c, 'rejected': rejected}
            return c['argv']
        self.report[name] = {'selected': None, 'rejected': rejected}
        detail = '; '.join(f"{r['path']}: {r.get('error')}" for r in rejected) or 'not on PATH'
        raise ResolveError(f'No usable {name} executable ({detail})')

    def resolve_pnpm(self, project: Path) -> list[str]:
        key = f'pnpm::{project}'
        if key in self.cache:
            return self.cache[key]
        pinned = None
        pkg = Path(project) / 'package.json'
        if pkg.is_file():
            pm = json.loads(pkg.read_text(encoding='utf-8-sig')).get('packageManager', '')
            m = re.match(r'pnpm@(\d+\.\d+\.\d+)', pm or '')
            pinned = m.group(1) if m else None
        tried = []
        for c in self.candidates('pnpm'):
            if not c.get('argv'):
                tried.append(c)
                continue
            code, text = probe_version(c['argv'], project)
            c['version'] = text
            if code == 0 and (pinned is None or text.strip() == pinned):
                self.cache[key] = c['argv']
                self.report['pnpm'] = {'selected': c, 'pinned': pinned, 'rejected': tried}
                return c['argv']
            c['error'] = f'exit {code}, version {text!r}, pinned {pinned}'
            tried.append(c)
        for c in self.candidates('corepack'):
            if not c.get('argv'):
                continue
            argv = c['argv'] + ['pnpm']
            code, text = probe_version(argv, project, timeout=180)
            if code == 0 and (pinned is None or text.strip() == pinned):
                sel = {**c, 'argv': argv, 'version': text}
                self.cache[key] = argv
                self.report['pnpm'] = {'selected': sel, 'pinned': pinned, 'rejected': tried}
                return argv
            tried.append({**c, 'error': f'corepack pnpm exit {code}: {text!r}'})
        self.report['pnpm'] = {'selected': None, 'pinned': pinned, 'rejected': tried}
        raise ResolveError('No working pnpm matching the pinned version ' + str(pinned) + ': ' +
                           '; '.join(f"{t.get('path')}: {t.get('error')}" for t in tried))

    def command(self, args: list[str], project: Path) -> list[str]:
        """Resolve a trusted runtime.json command (array form) to a directly executable argv."""
        head, rest = args[0], list(args[1:])
        if head == 'pnpm':
            return self.resolve_pnpm(project) + rest
        if os.path.isabs(head):
            return unwrap(Path(head)) + rest
        return self.resolve(head) + rest
