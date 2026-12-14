"""Git worktree isolation, locking, change detection, protected paths and patch export."""
from __future__ import annotations

import fnmatch
import json
import os
import time
from pathlib import Path

from .util import CommandError, run


class Git:
    def __init__(self, argv: list[str]):
        self.argv = argv

    def __call__(self, repo: Path, *args, check=True, timeout=300) -> str:
        r = run([*self.argv, '-c', 'core.quotepath=off', *args], repo, timeout=timeout, check=check, quiet=True)
        return r.stdout

    def toplevel(self, path: Path) -> Path:
        return Path(self(path, 'rev-parse', '--show-toplevel').strip()).resolve()

    def head(self, repo: Path) -> str:
        return self(repo, 'rev-parse', 'HEAD').strip()

    def status(self, repo: Path) -> list[str]:
        out = self(repo, 'status', '--porcelain=v1', '-z', '--untracked-files=all')
        entries, parts, i = [], out.split('\0'), 0
        while i < len(parts):
            e = parts[i]
            if not e:
                i += 1
                continue
            code, path = e[:2], e[3:]
            entries.append(path)
            if code[0] in 'RC':
                i += 1  # skip rename source
            i += 1
        return entries

    def snapshot(self, repo: Path) -> dict:
        return {'head': self.head(repo), 'status': sorted(self.status(repo))}

    def add_worktree(self, repo: Path, work: Path, rev='HEAD'):
        self(repo, 'worktree', 'add', '--detach', str(work), rev, timeout=600)

    def remove_worktree(self, repo: Path, work: Path):
        self(repo, 'worktree', 'remove', '--force', str(work), timeout=600)
        self(repo, 'worktree', 'prune', check=False)

    def export_patch(self, work: Path, out: Path, exclude: list[str]) -> list[str]:
        changed = [p for p in self.status(work) if not matches(p, exclude)]
        if not changed:
            out.write_text('', encoding='utf-8')
            return []
        self(work, 'add', '-A', '--', *changed)
        try:
            patch = self(work, 'diff', '--cached', '--binary', 'HEAD', '--', *changed)
        finally:
            self(work, 'reset', '-q', check=False)
        out.write_text(patch, encoding='utf-8', newline='\n')
        return changed


def matches(path: str, patterns: list[str]) -> bool:
    path = path.replace('\\', '/')
    for p in patterns:
        p = p.replace('\\', '/').rstrip('/')
        if path == p or path.startswith(p + '/') or fnmatch.fnmatch(path, p):
            return True
    return False


class WorktreeLock:
    """Exclusive lock so two agents/runs can never edit the same worktree."""

    def __init__(self, path: Path):
        self.path = path
        self.fd = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise CommandError(f'Worktree is locked by another DesignFlow process: {self.path}')
        os.write(self.fd, json.dumps({'pid': os.getpid(), 'started': time.time()}).encode())
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            try:
                os.unlink(self.path)
            except OSError:
                pass
