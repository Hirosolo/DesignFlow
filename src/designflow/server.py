"""Development server lifecycle bound to the run's worktree, on a port DesignFlow verified was free."""
from __future__ import annotations

import socket
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import urlopen

from .util import base_env, kill_tree, popen_kwargs, register, unregister


class ServerError(RuntimeError):
    pass


def port_in_use(port: int) -> bool:
    for host in ('127.0.0.1', '::1'):
        fam = socket.AF_INET6 if ':' in host else socket.AF_INET
        try:
            with socket.socket(fam, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            pass
    return False


def free_port(preferred: int) -> int:
    if not port_in_use(preferred):
        return preferred
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def rebind(dev_args: list[str], url: str, port: int) -> tuple[list[str], str]:
    """Substitute {port} placeholders, or the literal port that follows --port/-p/PORT=."""
    old = str(urlparse(url).port)
    out, prev = [], ''
    for a in dev_args:
        if '{port}' in a:
            a = a.replace('{port}', str(port))
        elif a == old and prev in ('--port', '-p', '--listen'):
            a = str(port)
        elif a.startswith('--port='):
            a = f'--port={port}'
        out.append(a)
        prev = a
    u = urlparse(url.replace('{port}', str(port)))
    return out, u._replace(netloc=f'{u.hostname}:{port}').geturl()


def _responds(url: str, timeout=5) -> bool:
    try:
        with urlopen(url, timeout=timeout):
            return True
    except HTTPError as e:
        return e.code < 500
    except Exception:
        return False


class DevServer:
    def __init__(self, argv: list[str], cwd: Path, url: str, log: Path, ready_timeout=240):
        self.argv, self.cwd, self.url, self.log, self.ready_timeout = argv, cwd, url, log, ready_timeout
        self.proc: subprocess.Popen | None = None
        self.started_at = None

    def __enter__(self):
        port = urlparse(self.url).port
        if port_in_use(port):
            raise ServerError(f'Port {port} already in use; refusing to test a server DesignFlow did not start.')
        env = base_env()
        env['PORT'] = str(port)
        self._fh = self.log.open('w', encoding='utf-8')
        self.proc = subprocess.Popen(self.argv, cwd=str(self.cwd), env=env, stdout=self._fh, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, **popen_kwargs())
        register(self.proc)
        self.started_at = time.time()
        deadline = time.time() + self.ready_timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                self.__exit__(None, None, None)
                raise ServerError(f'Dev server exited with {self.proc.returncode}; log: {self.log}')
            if _responds(self.url, timeout=60 if port_in_use(port) else 2):
                return self
            time.sleep(1)
        self.__exit__(None, None, None)
        raise ServerError(f'Dev server not ready after {self.ready_timeout}s; log: {self.log}')

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def __exit__(self, *exc):
        if self.proc is not None:
            kill_tree(self.proc)
            unregister(self.proc)
        if getattr(self, '_fh', None):
            self._fh.close()
            self._fh = None
