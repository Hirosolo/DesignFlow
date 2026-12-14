"""Shared helpers: file IO, subprocess execution with process-tree cleanup, redaction."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WIN = os.name == 'nt'
ROOT = Path(__file__).resolve().parents[2]
# Runs, worktrees and config.json live here (overridable for tests).
DATA = Path(os.environ.get('DESIGNFLOW_DATA') or ROOT)

# Variables that would switch either CLI from subscription auth to paid API billing.
API_ENV_VARS = {
    'OPENAI_API_KEY', 'CODEX_API_KEY', 'OPENAI_BASE_URL', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN',
    'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX', 'CLAUDE_CODE_USE_FOUNDRY',
}


def base_env() -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() not in API_ENV_VARS}
    # Never let a dev server or tool open the user's personal browser.
    env['BROWSER'] = 'none'
    env['NEXT_TELEMETRY_DISABLED'] = '1'
    env['COREPACK_ENABLE_DOWNLOAD_PROMPT'] = '0'
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def read(p: Path) -> str:
    return Path(p).read_text(encoding='utf-8-sig')


def dump(p: Path, obj) -> None:
    Path(p).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf-8')


def load_json(p: Path):
    return json.loads(read(p))


_SECRET_PATTERNS = [
    re.compile(r'(?i)(api[_-]?key|token|secret|password|authorization|bearer)(["\'\s:=]+)([^\s"\']{8,})'),
    re.compile(r'sk-[A-Za-z0-9_-]{16,}'),
    re.compile(r'eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}'),
]


def redact(text: str) -> str:
    if not text:
        return text
    out = text
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 3:
            out = pat.sub(lambda m: m.group(1) + m.group(2) + '<redacted>', out)
        else:
            out = pat.sub('<redacted>', out)
    return out


class CommandError(RuntimeError):
    def __init__(self, message, result=None):
        super().__init__(message)
        self.result = result


class Result:
    def __init__(self, args, returncode, stdout, stderr, duration, timed_out=False, cancelled=False):
        self.args, self.returncode, self.stdout, self.stderr = args, returncode, stdout, stderr
        self.duration, self.timed_out, self.cancelled = duration, timed_out, cancelled


# Processes started by DesignFlow that are still alive; cleaned up on cancellation.
_LIVE: dict[int, subprocess.Popen] = {}
_LOCK = threading.Lock()


def popen_kwargs() -> dict:
    if IS_WIN:
        flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        return {'creationflags': flags}
    return {'start_new_session': True}


def kill_tree(proc: subprocess.Popen) -> None:
    """Terminate a process we started and all of its children. Never touches other processes."""
    if proc.poll() is not None:
        return
    try:
        if IS_WIN:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, timeout=30,
                           **popen_kwargs())
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                return
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(10)
    except Exception:
        pass


def register(proc):
    with _LOCK:
        _LIVE[proc.pid] = proc


def unregister(proc):
    with _LOCK:
        _LIVE.pop(proc.pid, None)


def kill_all_started() -> list[int]:
    with _LOCK:
        procs = list(_LIVE.values())
    killed = []
    for p in procs:
        if p.poll() is None:
            kill_tree(p)
            killed.append(p.pid)
        unregister(p)
    return killed


def run(argv, cwd, log: Path | None = None, stdin: str | None = None, timeout: float = 1200,
        check: bool = True, env: dict | None = None, label: str | None = None, quiet: bool = False) -> Result:
    """Run a resolved argv (no shell). argv[0] must already be an absolute executable path."""
    argv = [str(a) for a in argv]
    name = label or Path(argv[0]).name
    if not quiet:
        print(f'  running {name}', flush=True)
    start = time.time()
    proc = subprocess.Popen(argv, cwd=str(cwd), env=env or base_env(), stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', errors='replace',
                            **popen_kwargs())
    register(proc)
    timed_out = False
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except Exception:
            out, err = '', ''
    except KeyboardInterrupt:
        kill_tree(proc)
        raise
    finally:
        unregister(proc)
    res = Result(argv, proc.returncode if not timed_out else -1, out or '', err or '', time.time() - start, timed_out)
    if log:
        Path(log).write_text(redact(f'$ {name} (cwd={cwd}, {res.duration:.1f}s, exit={res.returncode})\n'
                                    + res.stdout + '\n--- STDERR ---\n' + res.stderr), encoding='utf-8')
    if timed_out:
        raise CommandError(f'{name} timed out after {timeout:.0f}s' + (f'; log: {log}' if log else ''), res)
    if check and res.returncode:
        raise CommandError(f'{name} exited {res.returncode}' + (f'; log: {log}' if log else ''), res)
    return res


def version_tuple(text: str):
    m = re.search(r'(\d+)\.(\d+)\.(\d+)', text or '')
    return tuple(int(x) for x in m.groups()) if m else None


def eprint(*a):
    print(*a, file=sys.stderr, flush=True)
