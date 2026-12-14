"""Deterministic stand-in for the Codex CLI used by the offline test suite.

Responses come from the JSON file named by DF_FAKE (keys: plan, review -> lists consumed in order).
Each call is also recorded in DF_FAKE_LOG for assertions."""
import json
import os
import sys
from pathlib import Path


def main(argv):
    if '--version' in argv:
        print('codex-cli 0.177.4')
        return 0
    if argv[:2] == ['login', 'status'] or 'login' in argv:
        print('Logged in using ChatGPT')
        return 0
    if 'mcp' in argv:
        print('[]')
        return 0
    if 'exec' not in argv:
        print('unsupported', file=sys.stderr)
        return 2
    spec = json.loads(Path(os.environ['DF_FAKE']).read_text(encoding='utf-8'))
    state = Path(os.environ['DF_FAKE_LOG'])
    calls = json.loads(state.read_text()) if state.exists() else []
    prompt = sys.stdin.read()
    stage = 'review' if 'independent evidence-based review' in prompt else 'plan'
    out = argv[argv.index('-o') + 1]
    n = sum(1 for c in calls if c['stage'] == stage)
    items = spec.get(stage, [])
    resp = items[min(n, len(items) - 1)] if items else None
    overrides = [argv[i + 1] for i, a in enumerate(argv) if a == '-c']
    images = [argv[i + 1] for i, a in enumerate(argv) if a == '--image']
    calls.append({'stage': stage, 'cwd': os.getcwd(), 'overrides': overrides, 'images': len(images),
                  'prompt_chars': len(prompt), 'prompt_head': prompt[:200]})
    state.write_text(json.dumps(calls))
    print(json.dumps({'type': 'thread.started', 'thread_id': 't'}))
    for ev in spec.get(f'{stage}_events', []):
        print(json.dumps(ev))
    if resp == '__CRASH__':
        print('ERROR: model_not_found: not supported', file=sys.stderr)
        return 1
    if resp is not None:
        Path(out).write_text(resp if isinstance(resp, str) else json.dumps(resp), encoding='utf-8')
    print(json.dumps({'type': 'item.completed', 'item': {'id': 'm1', 'type': 'agent_message', 'text': 'done'}}))
    print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 1000 + len(prompt) // 4, 'cached_input_tokens': 500, 'output_tokens': 200}}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
