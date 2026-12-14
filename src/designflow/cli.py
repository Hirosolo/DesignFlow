"""Command-line interface for `design`."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import agents, knowledge
from .config import ConfigError, load_global, load_runtime
from .executables import ResolveError, Resolver, node_argv, probe_version
from .gitops import Git
from .orchestrator import Orchestrator, claude_capabilities, global_instruction_blocks
from .util import DATA, ROOT, CommandError, load_json, run

EPILOG = """examples:
  design "Improve the hero section"
  design "Audit accessibility and mobile usability" --rounds 1
  design "Fix the authentication bug"
  design "Redesign this landing page" --rounds 3 --approve-plan
  design --doctor            environment + isolation checks (no model usage)
  design --runs              recent runs;  design --show RUN;  design --apply RUN;  design --discard RUN
exit codes: 0 PASS, 2 REVISE (or audit found issues), 3 BLOCKED, 130 cancelled"""


def parser():
    ap = argparse.ArgumentParser(prog='design', description='DesignFlow: Codex plans and reviews, Claude implements, '
                                 'headless browser verifies.', epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('idea', nargs='?', help='what to build, improve, fix or audit')
    ap.add_argument('--rounds', type=int, default=None, help='max implementation rounds (1-3, default 2)')
    ap.add_argument('--approve-plan', action='store_true', help='show the plan and ask before implementing')
    ap.add_argument('--workflow', choices=['FULL', 'LIGHTWEIGHT', 'AUDIT', 'ENGINEERING'], help='force a workflow')
    ap.add_argument('--allow-dirty', action='store_true', help='run against HEAD even with uncommitted changes')
    g = ap.add_argument_group('maintenance')
    g.add_argument('--doctor', action='store_true', help='check executables, auth, isolation and browser (no model usage)')
    g.add_argument('--init', action='store_true', help='create missing .designflow knowledge/runtime files in this project')
    g.add_argument('--dry-run', action='store_true', help='with --init: show what would be created')
    g.add_argument('--selftest', action='store_true', help='run the offline test suite (mocked agents, headless browser)')
    g.add_argument('--measure-baseline', action='store_true', help='measure Codex token overhead with/without isolation (2 tiny calls)')
    g.add_argument('--runs', action='store_true', help='list recent runs')
    g.add_argument('--show', metavar='RUN', help='print a run report and diff summary')
    g.add_argument('--apply', metavar='RUN', help='apply a run\'s worktree changes to the original repo (asks first)')
    g.add_argument('--discard', metavar='RUN', help='remove a run\'s worktree (asks first)')
    return ap


def ok(flag, msg):
    print(('  OK    ' if flag else '  FAIL  ') + msg)
    return flag


def doctor() -> int:
    gcfg = load_global()
    cwd = Path.cwd()
    res = Resolver(gcfg, cwd)
    good = True
    print('Executables')
    for name, minv in (('git', None), ('node', gcfg['minVersions'].get('node')), ('codex', gcfg['minVersions'].get('codex')), ('claude', None)):
        cands = res.candidates(name)
        for c in cands:
            if c.get('argv'):
                code, text = probe_version(c['argv'], cwd)
                c['version'] = text if code == 0 else f'error: {text}'
        try:
            argv = res.resolve(name, minv)
            ok(True, f'{name}: {" ".join(argv)}  [{(res.report[name]["selected"] or {}).get("version") or probe_version(argv, cwd)[1]}]')
        except ResolveError as e:
            good = ok(False, f'{name}: {e}') and good
        for c in cands:
            print(f'          candidate {c["source"]}: {c["path"]} -> {c.get("version") or c.get("error")}')
    try:
        node = node_argv()
        r = run([*node, '-e', "require('playwright');require('axe-core');console.log(require('playwright/package.json').version)"],
                ROOT / 'browser', check=False, quiet=True)
        good = ok(r.returncode == 0, f'browser deps: playwright {r.stdout.strip()} + axe-core') and good
        r = run([*node, str(ROOT / 'browser' / 'capture.cjs'), '--probe'], ROOT / 'browser', check=False, quiet=True, timeout=120)
        good = ok(r.returncode == 0, 'headless Chromium launch: ' + (r.stdout.strip() or r.stderr.strip()[-300:])) and good
    except ResolveError as e:
        good = ok(False, str(e)) and good

    print('\nAuthentication (subscription)')
    if 'codex' in res.cache:
        r = run([*res.cache['codex'], 'login', 'status'], cwd, check=False, quiet=True)
        text = (r.stdout + r.stderr).strip().splitlines()
        good = ok(r.returncode == 0 and 'chatgpt' in ' '.join(text).lower(), 'codex: ' + (text[-1] if text else 'no output')) and good
    if 'claude' in res.cache:
        r = run([*res.cache['claude'], 'auth', 'status'], cwd, check=False, quiet=True)
        line = (r.stdout + r.stderr).strip().splitlines()
        ok(r.returncode == 0, 'claude: ' + (line[0][:160] if line else 'no output') +
           ('' if r.returncode == 0 else ' (status command unsupported or not logged in; run `claude` once interactively)'))
        caps = claude_capabilities(res.cache['claude'], cwd)
        good = ok(caps.get('--strict-mcp-config') and caps.get('--permission-mode'), f'claude isolation flags: {caps}') and good
    for var in ('OPENAI_API_KEY', 'CODEX_API_KEY', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'):
        import os
        if os.environ.get(var):
            print(f'  NOTE  {var} is set in your environment; DesignFlow removes it from agent processes so they use subscription auth.')

    print('\nAgent isolation (Codex plugins/MCP disabled per invocation; your config.toml is not changed)')
    overrides, info = agents.codex_isolation_overrides(gcfg['codex'])
    print(f'  disabling plugins: {", ".join(info["plugins"]) or "none"}')
    print(f'  disabling MCP servers: {", ".join(info["mcp_servers"]) or "none"}')
    if 'codex' in res.cache:
        argv = list(res.cache['codex'])
        for o in overrides:
            argv += ['-c', o]
        r = run([*argv, 'mcp', 'list', '--json'], cwd, check=False, quiet=True)
        try:
            servers = json.loads(r.stdout)
            servers = servers if isinstance(servers, list) else servers.get('servers', [])
            enabled = [s.get('name') for s in servers if s.get('enabled', True)]
            good = ok(not enabled, 'MCP servers still enabled under DesignFlow overrides: ' + (', '.join(enabled) or 'none')) and good
        except Exception:
            ok(False, 'could not read `codex mcp list --json`; runtime log auditing still blocks MCP/browser use. ' + (r.stderr.strip()[-200:]))
        warn = [l for l in (r.stderr or '').splitlines() if 'ignor' in l.lower() or 'unrecognized' in l.lower()]
        if warn:
            print('  NOTE  Codex config warnings:\n        ' + '\n        '.join(warn[:6]))
    blocks = global_instruction_blocks()
    print(f'  global instruction blocks already loaded natively (not re-sent): {blocks}')

    print('\nProject')
    try:
        git = Git(res.resolve('git'))
        top = git.toplevel(cwd)
        rt = load_runtime(top)
        ok(True, f'{top}: runtime.json valid; checks: {", ".join(rt["checks"]) or "none"}')
        if any(a[0] == 'pnpm' for a in [rt.get('installCommand') or ['x'], rt.get('devCommand') or ['x'], *rt['checks'].values()]):
            try:
                ok(True, 'pnpm: ' + ' '.join(res.resolve_pnpm(top)) + f'  (pinned {res.report["pnpm"]["pinned"]})')
            except ResolveError as e:
                good = ok(False, str(e)) and good
        for h in knowledge.stale_hints(top):
            print(f'  NOTE  possibly outdated knowledge: {h}')
        dirty = git.status(top)
        print(f'  {"NOTE  uncommitted changes: " + str(len(dirty)) if dirty else "OK    working tree clean"}')
    except (CommandError, ConfigError, ResolveError) as e:
        print(f'  SKIP  {e}')
    print('\nDoctor ' + ('passed' if good else 'found problems') + ' (no model usage).')
    return 0 if good else 1


def measure_baseline() -> int:
    gcfg = load_global()
    cwd = Path.cwd()
    res = Resolver(gcfg, cwd)
    codex = res.resolve('codex', gcfg['minVersions'].get('codex'))
    overrides, _ = agents.codex_isolation_overrides(gcfg['codex'])
    rows = []
    for label, extra in (('your normal Codex config', []), ('DesignFlow isolation', overrides)):
        argv = list(codex)
        for o in extra:
            argv += ['-c', o]
        argv += ['exec', '--sandbox', 'read-only', '--json', '--skip-git-repo-check', '-']
        r = run(argv, cwd, timeout=600, check=False, stdin='Reply with exactly: OK', label=f'codex ({label})')
        audit = agents.audit_codex_events(r.stdout, [])
        rows.append((label, audit['usage']))
        print(f'{label}: {audit["usage"]}')
    print('These are the token counts the Codex CLI reported for a one-word reply. Your plan limits decide what they cost.')
    return 0


def list_runs():
    runs = sorted((DATA / 'runs').glob('2*'), reverse=True)[:20]
    for r in runs:
        s = r / 'summary.json'
        d = load_json(s) if s.is_file() else {}
        print(f'{r.name}  {d.get("verdict", "?"):9} {d.get("workflow", ""):12} {str(d.get("request", ""))[:70]}')
    return 0


def _run(rid):
    folder = DATA / 'runs' / rid
    if not (folder / 'summary.json').is_file():
        raise SystemExit(f'No such run: {rid}')
    return folder, load_json(folder / 'summary.json')


def show(rid):
    folder, st = _run(rid)
    print((folder / 'REPORT.md').read_text(encoding='utf-8') if (folder / 'REPORT.md').is_file() else json.dumps(st, indent=2))
    patch = folder / 'changes.patch'
    if patch.is_file() and patch.stat().st_size:
        print(f'\nPatch: {patch} ({patch.stat().st_size} bytes). Worktree: {st.get("worktree")}')
    return 0


def apply(rid):
    folder, st = _run(rid)
    patch = folder / 'changes.patch'
    if not patch.is_file() or not patch.stat().st_size:
        print('This run has no changes to apply.')
        return 1
    gcfg = load_global()
    git = Git(Resolver(gcfg, Path.cwd()).resolve('git'))
    orig = Path(st['original'])
    if git.status(orig):
        print('The original repository has uncommitted changes. Commit or stash them first.')
        return 1
    head = git.head(orig)
    print(f'Run verdict: {st["verdict"]}. Files: ' + ', '.join(st.get('changedPaths', [])))
    if head != st.get('base_commit'):
        print(f'NOTE: original HEAD moved from {st.get("base_commit", "")[:10]} to {head[:10]}; applying with 3-way merge.')
    r = run([*git.argv, 'apply', '--check', '--3way', str(patch)], orig, check=False, quiet=True)
    if r.returncode:
        print('Patch does not apply cleanly:\n' + r.stderr)
        return 1
    if st['verdict'] != 'PASS':
        print(f'WARNING: this run did not PASS ({st["verdict"]}).')
    if input(f'Apply these changes to {orig} (working tree only, nothing is committed)? Type APPLY: ').strip() != 'APPLY':
        print('Not applied.')
        return 1
    run([*git.argv, 'apply', '--3way', str(patch)], orig, quiet=True)
    print('Applied to the working tree. Review with `git diff`, then commit yourself.')
    return 0


def discard(rid):
    folder, st = _run(rid)
    work = st.get('worktree')
    if not work or not Path(work).exists():
        print('Worktree already removed.')
        return 0
    if input(f'Remove worktree {work}? Evidence in {folder} is kept. [y/N] ').strip().lower() != 'y':
        return 1
    gcfg = load_global()
    Git(Resolver(gcfg, Path.cwd()).resolve('git')).remove_worktree(Path(st['original']), Path(work))
    print('Removed.')
    return 0


def selftest():
    import subprocess
    tests = ROOT / 'tests'
    r = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(tests), '-v'], cwd=str(ROOT))
    return r.returncode


def init(dry):
    gcfg = load_global()
    top = Git(Resolver(gcfg, Path.cwd()).resolve('git')).toplevel(Path.cwd())
    res = knowledge.init_project(top, write=not dry)
    print(json.dumps(res, indent=2))
    if not dry and res['created']:
        print('Review the created files (especially .designflow/runtime.json commands), then commit them.')
    return 0


def main(argv=None) -> int:
    ap = parser()
    a = ap.parse_args(argv)
    if a.doctor:
        return doctor()
    if a.selftest:
        return selftest()
    if a.measure_baseline:
        return measure_baseline()
    if a.runs:
        return list_runs()
    if a.show:
        return show(a.show)
    if a.apply:
        return apply(a.apply)
    if a.discard:
        return discard(a.discard)
    if a.init:
        return init(a.dry_run)
    if not a.idea:
        ap.error('describe the task, e.g. design "Improve the hero section"')
    a.rounds = 2 if a.rounds is None else a.rounds
    if not 1 <= a.rounds <= 3:
        ap.error('--rounds must be 1-3')
    return Orchestrator(a).main()
