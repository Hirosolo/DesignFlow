"""Agent invocation with enforced isolation, structured-output validation, policy auditing and usage capture."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import jsonschema

from .util import CommandError, dump, read, run, redact

HOME = Path(os.path.expanduser('~'))
CODEX_HOME = Path(os.environ.get('CODEX_HOME') or HOME / '.codex')


class PolicyViolation(RuntimeError):
    pass


class AgentOutputError(RuntimeError):
    pass


# ---------------------------------------------------------------- Codex isolation
_MCP_HDR = re.compile(r'^\s*\[mcp_servers\.("?)([^\]"]+)\1\]\s*$', re.M)
_PLUGIN_HDR = re.compile(r'^\s*\[plugins\."([^"]+)"\]\s*$', re.M)


def codex_isolation_overrides(cfg: dict, config_toml: Path | None = None) -> tuple[list[str], dict]:
    """-c overrides that switch off every user plugin and MCP server for this invocation only.
    Your config.toml is not modified; interactive Codex sessions keep all plugins."""
    path = config_toml or CODEX_HOME / 'config.toml'
    text = read(path) if path.is_file() else ''
    overrides, info = [], {'mcp_servers': [], 'plugins': [], 'skipped': []}
    if cfg.get('disableUserMcpServers', True):
        for _, name in _MCP_HDR.findall(text):
            if '.' in name:
                continue  # sub-tables such as [mcp_servers.x.env]
            info['mcp_servers'].append(name)
            overrides.append(f'mcp_servers.{name}.enabled=false')
    if cfg.get('disableUserPlugins', True):
        for name in _PLUGIN_HDR.findall(text):
            if '.' in name:
                info['skipped'].append(name)
                continue
            info['plugins'].append(name)
            overrides.append(f'plugins.{name}.enabled=false')
    overrides += list(cfg.get('extraOverrides') or [])
    return overrides, info


BROWSER_LAUNCH = re.compile(r'(?i)(msedge|\bchrome\.exe|firefox\.exe|start-process\s+["\']?(https?:|msedge|chrome)|'
                            r'\bstart\s+(""\s+)?https?:|explorer(\.exe)?\s+["\']?https?:|xdg-open|\bopen\s+https?:|'
                            r'rundll32\s+url\.dll|headless\s*:\s*false|--headed)')
BROWSER_TOOLING = re.compile(r'(?i)\b(playwright|puppeteer|chromium\.launch|lighthouse|selenium)\b')


def audit_codex_events(stdout: str, forbidden: list[str]) -> dict:
    """Parse `codex exec --json` events: usage, tool calls, and policy violations."""
    usage = {'input_tokens': 0, 'cached_input_tokens': 0, 'output_tokens': 0, 'reasoning_output_tokens': 0}
    counts, violations, warnings, commands = {}, [], [], []
    parsed = 0
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith('{'):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        parsed += 1
        t = ev.get('type', '')
        if t == 'turn.completed':
            for k, v in (ev.get('usage') or {}).items():
                if isinstance(v, int):
                    usage[k] = usage.get(k, 0) + v
        item = ev.get('item') or {}
        it = item.get('type')
        if it and t in ('item.started', 'item.completed'):
            if t == 'item.completed':
                counts[it] = counts.get(it, 0) + 1
            if it in forbidden and not any(v.get('id') == item.get('id') and v['type'] == it for v in violations):
                desc = item.get('server', '') + '/' + item.get('tool', '') if it == 'mcp_tool_call' else item.get('query', '') or it
                violations.append({'id': item.get('id'), 'type': it, 'detail': str(desc)[:200]})
            if it == 'file_change' and t == 'item.completed':
                violations.append({'id': item.get('id'), 'type': 'file_change', 'detail': 'file change in read-only stage'})
            if it == 'command_execution' and t == 'item.started':
                cmd = str(item.get('command', ''))
                commands.append(cmd[:300])
                if BROWSER_LAUNCH.search(cmd):
                    violations.append({'id': item.get('id'), 'type': 'browser_launch', 'detail': cmd[:300]})
                elif BROWSER_TOOLING.search(cmd):
                    warnings.append('agent command mentions browser tooling: ' + cmd[:200])
    if parsed == 0:
        # Plain-text fallback (older CLI or --json unavailable).
        for m in re.finditer(r'^mcp: (\S+)', stdout, re.M):
            violations.append({'id': None, 'type': 'mcp_tool_call', 'detail': m.group(1)})
        m = re.search(r'tokens used\s*\n\s*([\d,]+)', stdout)
        if m:
            usage = {'total_tokens': int(m.group(1).replace(',', ''))}
    else:
        usage['total_tokens'] = usage.get('input_tokens', 0) + usage.get('output_tokens', 0)
    return {'usage': usage, 'items': counts, 'violations': violations, 'warnings': warnings,
            'commands': commands, 'events_parsed': parsed}


def codex(ctx, text: str, schema: dict, cwd: Path, folder: Path, name: str, effort: str, images=()) -> dict:
    """Read-only Codex call with schema-constrained output. ctx: RunContext."""
    ctx.count_agent_call('codex', name)
    folder.mkdir(parents=True, exist_ok=True)
    sp, out = folder / f'{name}.schema.json', folder / f'{name}.json'
    dump(sp, schema)
    if out.exists():
        out.unlink()
    ccfg = ctx.gcfg['codex']
    overrides, iso = codex_isolation_overrides(ccfg)
    argv = list(ctx.codex_argv)
    for o in overrides + [f'model_reasoning_effort="{effort}"']:
        argv += ['-c', o]
    if ccfg.get('model'):
        argv += ['-m', ccfg['model']]
    argv += ['exec', '--sandbox', 'read-only', '--json', '--color', 'never', '--output-schema', str(sp), '-o', str(out)]
    for im in images:
        argv += ['--image', str(im)]
    argv += ['-']
    (folder / f'{name}.prompt.md').write_text(text, encoding='utf-8')
    log = folder / f'{name}.log'
    try:
        r = run(argv, cwd, log, text, timeout=ccfg.get('timeoutSec', 1800), label=f'codex {name}')
    except CommandError as e:
        audit = audit_codex_events(e.result.stdout if e.result else '', ccfg.get('forbiddenEvents', []))
        ctx.record_usage('codex', name, audit, e.result)
        err = (e.result.stderr if e.result else '')[-2000:]
        hint = ''
        if 'model_not_found' in err or 'not supported' in err:
            hint = ' (model unavailable for this account/CLI version: run `design --doctor`)'
        raise CommandError(f'{e}{hint}', e.result)
    audit = audit_codex_events(r.stdout, ccfg.get('forbiddenEvents', []))
    audit['isolation'] = iso
    dump(folder / f'{name}.audit.json', audit)
    ctx.record_usage('codex', name, audit, r)
    if audit['violations']:
        raise PolicyViolation(f'Codex {name} used forbidden capabilities: ' +
                              '; '.join(f"{v['type']}: {v['detail']}" for v in audit['violations'][:5]) +
                              f' (see {folder / (name + ".audit.json")})')
    if not out.is_file():
        raise AgentOutputError(f'Codex {name} produced no structured output; log: {log}')
    try:
        result = json.loads(read(out))
        jsonschema.validate(result, schema)
    except (json.JSONDecodeError, jsonschema.ValidationError) as e:
        raise AgentOutputError(f'Codex {name} output failed schema validation: {str(e)[:400]}')
    return result


# ---------------------------------------------------------------- Claude
_FENCE = re.compile(r'```json\s*(\{.*?\})\s*```', re.S)


def extract_json_block(text: str):
    blocks = _FENCE.findall(text or '')
    for b in reversed(blocks):
        try:
            return json.loads(b)
        except json.JSONDecodeError:
            continue
    return None


def claude_argv(ctx, folder: Path) -> list[str]:
    ccfg = ctx.gcfg['claude']
    mcp = folder / 'claude-mcp.json'
    settings = folder / 'claude-settings.json'
    dump(mcp, {'mcpServers': {}})
    dump(settings, ccfg.get('settings') or {})
    caps = ctx.claude_caps
    argv = list(ctx.claude_argv) + ['-p', '--output-format', 'json', '--permission-mode', 'acceptEdits']
    if caps.get('--tools'):
        argv += ['--tools', ccfg['tools']]
    else:
        argv += ['--allowedTools', ccfg['tools'], '--disallowedTools', 'Bash,WebFetch,WebSearch,Task,NotebookEdit']
    argv += ['--strict-mcp-config', '--mcp-config', str(mcp)]
    if caps.get('--settings', True):
        argv += ['--settings', str(settings)]
    if caps.get('--max-turns', True):
        argv += ['--max-turns', str(ccfg.get('maxTurns', 120))]
    return argv


def claude(ctx, text: str, cwd: Path, folder: Path, name: str) -> dict:
    ctx.count_agent_call('claude', name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f'{name}.prompt.md').write_text(text, encoding='utf-8')
    log = folder / f'{name}.log'
    r = run(claude_argv(ctx, folder), cwd, log, text, timeout=ctx.gcfg['claude'].get('timeoutSec', 2700),
            check=False, label=f'claude {name}')
    try:
        result = json.loads(r.stdout)
    except json.JSONDecodeError:
        ctx.record_usage('claude', name, {'usage': {}}, r)
        raise AgentOutputError(f'Claude {name} did not return JSON (exit {r.returncode}); log: {log}')
    dump(folder / f'{name}.json', result)
    ctx.record_usage('claude', name, {'usage': result.get('usage') or {}, 'cost_estimate_usd': result.get('total_cost_usd'),
                                      'num_turns': result.get('num_turns')}, r)
    if r.returncode or result.get('is_error'):
        raise AgentOutputError(f'Claude {name} reported an error ({result.get("subtype")}): '
                               f'{redact(str(result.get("result", ""))[:400])}; log: {log}')
    report = extract_json_block(result.get('result', ''))
    return {'raw': result, 'report': report, 'permission_denials': result.get('permission_denials') or []}
