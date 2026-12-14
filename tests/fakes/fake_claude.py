"""Deterministic stand-in for the Claude Code CLI. DF_FAKE key "claude": list of {edits: {path: text}, report: {...}}."""
import json
import os
import sys
from pathlib import Path

HELP = 'Usage: claude [options]\n  -p --print\n  --output-format\n  --permission-mode\n  --tools\n  --strict-mcp-config\n  --mcp-config\n  --settings\n  --max-turns\n'


def main(argv):
    if '--version' in argv:
        print('2.9.0 (Claude Code)')
        return 0
    if '--help' in argv:
        print(HELP)
        return 0
    if argv[:2] == ['auth', 'status']:
        print('Logged in (subscription)')
        return 0
    spec = json.loads(Path(os.environ['DF_FAKE']).read_text(encoding='utf-8'))
    state = Path(os.environ['DF_FAKE_LOG'])
    calls = json.loads(state.read_text()) if state.exists() else []
    prompt = sys.stdin.read()
    n = sum(1 for c in calls if c['stage'] == 'claude')
    items = spec.get('claude', [{}])
    resp = items[min(n, len(items) - 1)]
    calls.append({'stage': 'claude', 'cwd': os.getcwd(), 'argv': argv, 'prompt_chars': len(prompt),
                  'has_feedback': '# Previous review' in prompt})
    state.write_text(json.dumps(calls))
    for rel, text in (resp.get('edits') or {}).items():
        p = Path(os.getcwd()) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    report = resp.get('report', {'status': 'IMPLEMENTED', 'changed_files': list((resp.get('edits') or {}).keys())})
    result = {'type': 'result', 'subtype': 'success', 'is_error': bool(resp.get('is_error')),
              'result': 'Done.\n```json\n' + json.dumps(report) + '\n```', 'num_turns': 3,
              'total_cost_usd': 0.0123, 'usage': {'input_tokens': 4000, 'output_tokens': 900},
              'permission_denials': resp.get('denials', [])}
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
