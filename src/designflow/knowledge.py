"""Project knowledge discovery, task-dependent context selection, staleness hints and initialization."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .util import ROOT, read

# Logical topics -> candidate locations (first existing wins). project.json "documentation" can override.
TOPICS = {
    'index': ['.designflow/PROJECT.md'],
    'product': ['PRODUCT.md', '.designflow/PRODUCT.md'],
    'design': ['DESIGN.md', '.designflow/DESIGN.md'],
    'architecture': ['.designflow/ARCHITECTURE.md', 'ARCHITECTURE.md'],
    'ux': ['.designflow/UX.md'],
    'motion': ['.designflow/MOTION.md'],
    'references': ['.designflow/REFERENCES.md'],
    'designQa': ['.designflow/DESIGN-QA.md'],
    'decisions': ['.designflow/DECISIONS.md'],
    'setup': ['README.md'],
}
# Agent instruction files are loaded natively by each CLI from the working directory
# (Codex: AGENTS.md, Claude: CLAUDE.md), so DesignFlow does not paste them again.
NATIVE = ['AGENTS.md', 'CLAUDE.md']

SELECTION = {
    'FULL': ['index', 'product', 'design', 'ux', 'architecture', 'references', 'decisions', 'designQa', 'motion?'],
    'LIGHTWEIGHT': ['index', 'design', 'decisions', 'designQa', 'ux?', 'motion?'],
    'AUDIT': ['index', 'product', 'design', 'ux', 'decisions', 'designQa', 'motion?'],
    'ENGINEERING': ['index', 'architecture', 'decisions', 'setup', 'ux?'],
}

MOTION_WORDS = re.compile(r'\b(animat\w*|motion|scroll\w*|transition\w*|3d|webgl|parallax|cinematic|easing|gsap|lenis|timing)\b', re.I)
UX_WORDS = re.compile(r'\b(ux|navigation|flow|journey|form|interaction|keyboard|accessib\w*|mobile|responsive|layout)\b', re.I)


def discover(project: Path) -> dict:
    mapping = {}
    pj = project / '.designflow' / 'project.json'
    doc_map = {}
    if pj.is_file():
        try:
            doc_map = (json.loads(read(pj)).get('documentation') or {})
        except Exception:
            doc_map = {}
    for topic, cands in TOPICS.items():
        explicit = doc_map.get(topic)
        for rel in ([explicit] if isinstance(explicit, str) else []) + cands:
            if rel and (project / rel).is_file():
                mapping[topic] = rel
                break
    native = [n for n in NATIVE if (project / n).is_file()]
    return {'topics': mapping, 'native': native,
            'all': sorted(set(mapping.values()) | set(native))}


def select(project: Path, workflow: str, request: str, motion: bool, budget: dict) -> dict:
    found = discover(project)
    wanted = []
    for t in SELECTION.get(workflow, SELECTION['FULL']):
        cond = t.endswith('?')
        t = t.rstrip('?')
        if cond:
            if t == 'motion' and not (motion or MOTION_WORDS.search(request)):
                continue
            if t == 'ux' and not UX_WORDS.search(request):
                continue
        if t in found['topics']:
            wanted.append(found['topics'][t])
    per, total = budget.get('perFileChars', 12000), budget.get('totalChars', 40000)
    parts, used, truncated, included = [], 0, [], []
    for rel in dict.fromkeys(wanted):
        text = read(project / rel)
        if len(text) > per:
            text = text[:per] + f'\n[... truncated; read {rel} with your file tools for the rest]'
            truncated.append(rel)
        if used + len(text) > total:
            truncated.append(rel)
            continue
        used += len(text)
        included.append(rel)
        parts.append(f'### {rel}\n{text.strip()}')
    available = [f for f in found['all'] if f not in included]
    return {'text': '\n\n'.join(parts), 'included': included, 'truncated': truncated,
            'available': available, 'native': found['native'], 'chars': used}


STALE_RULES = [
    (re.compile(r'not a git repository|git has not been initiali[sz]ed|no git history|initiali[sz]e git', re.I),
     lambda p: (p / '.git').exists(),
     'States Git is not initialized, but the project is a Git repository.'),
    (re.compile(r'"git"\s*:\s*false'), lambda p: (p / '.git').exists(),
     'project.json says "git": false, but the project is a Git repository.'),
]


def stale_hints(project: Path) -> list[str]:
    hints = []
    for rel in discover(project)['all'] + ['.designflow/project.json']:
        f = project / rel
        if not f.is_file():
            continue
        text = read(f)
        for pat, cond, msg in STALE_RULES:
            if pat.search(text) and cond(project):
                hints.append(f'{rel}: {msg}')
    return sorted(set(hints))


def detect_stack(project: Path) -> dict:
    info = {'packageManager': None, 'scripts': {}, 'framework': None, 'pinned': None}
    pkg = project / 'package.json'
    if pkg.is_file():
        data = json.loads(read(pkg))
        info['scripts'] = data.get('scripts') or {}
        pm = data.get('packageManager') or ''
        info['pinned'] = pm or None
        deps = {**(data.get('dependencies') or {}), **(data.get('devDependencies') or {})}
        for fw in ('next', 'vite', 'astro', '@remix-run/dev', 'react-scripts', 'nuxt', '@sveltejs/kit'):
            if fw in deps:
                info['framework'] = f'{fw}@{deps[fw]}'
                break
        if pm.startswith('pnpm') or (project / 'pnpm-lock.yaml').exists():
            info['packageManager'] = 'pnpm'
        elif pm.startswith('yarn') or (project / 'yarn.lock').exists():
            info['packageManager'] = 'yarn'
        else:
            info['packageManager'] = 'npm'
    elif (project / 'pyproject.toml').exists() or (project / 'requirements.txt').exists():
        info['packageManager'] = 'python'
    return info


def draft_runtime(project: Path, port: int = 4173) -> dict:
    st = detect_stack(project)
    pm, scripts = st['packageManager'], st['scripts']
    rt = {'installCommand': None, 'devCommand': None, 'previewUrl': None, 'checks': {},
          'protectedPaths': ['.designflow/runtime.json', '.designflow/tests.json'], 'approvedSkills': []}
    if pm in ('pnpm', 'npm', 'yarn'):
        lock = {'pnpm': ['pnpm', 'install', '--frozen-lockfile'], 'npm': ['npm', 'ci'],
                'yarn': ['yarn', 'install', '--frozen-lockfile']}[pm]
        rt['installCommand'] = lock
        run_ = [pm, 'run']
        if 'dev' in scripts:
            port_flag = ['--', '--port', str(port)] if pm == 'npm' else ['--port', str(port)]
            rt['devCommand'] = [pm, 'run', 'dev', *port_flag] if pm != 'pnpm' else ['pnpm', 'dev', '--port', str(port)]
            rt['previewUrl'] = f'http://localhost:{port}'
        for name in ('typecheck', 'lint', 'test', 'build'):
            if name in scripts:
                rt['checks'][name] = [*run_, name]
    return rt


def init_project(project: Path, write: bool) -> dict:
    """Create only missing, relevant knowledge files. Never overwrites existing files."""
    created, skipped = [], []
    found = discover(project)
    dfdir = project / '.designflow'
    plan = {}
    if 'index' not in found['topics']:
        st = detect_stack(project)
        lines = ['# Project knowledge index', '',
                 'Initialized by `design --init`. Statements are labelled **Confirmed**, **Observed**, '
                 '**Proposed** or **Unknown**.', '', '## Where the knowledge lives', '']
        for topic, rel in found['topics'].items():
            lines.append(f'- {topic}: [{rel}](../{rel})')
        for rel in found['native']:
            lines.append(f'- agent instructions: [{rel}](../{rel})')
        lines += ['', '## Stack (observed)', '', f"- Package manager: {st['packageManager'] or 'unknown'}",
                  f"- Framework: {st['framework'] or 'unknown'}", '', '## Unknown', '',
                  '- Product purpose, audience and approved design direction have not been recorded yet.']
        plan['.designflow/PROJECT.md'] = '\n'.join(lines) + '\n'
    if not (dfdir / 'runtime.json').is_file():
        plan['.designflow/runtime.json'] = json.dumps(draft_runtime(project), indent=2) + '\n'
    if not (dfdir / 'project.json').is_file():
        st = detect_stack(project)
        plan['.designflow/project.json'] = json.dumps({
            'name': project.name, 'packageManager': st['pinned'] or st['packageManager'], 'framework': st['framework'],
            'git': (project / '.git').exists(),
            'documentation': {**found['topics'], **({'agents': 'AGENTS.md'} if 'AGENTS.md' in found['native'] else {})},
        }, indent=2) + '\n'
    if not (dfdir / 'DECISIONS.md').is_file() and 'decisions' not in found['topics']:
        src = ROOT / 'templates' / 'DECISIONS.md'
        plan['.designflow/DECISIONS.md'] = read(src) if src.is_file() else '# Decisions\n\n## Approved\n\n## Proposed (not approved)\n'
    for rel, text in plan.items():
        if write:
            (project / rel).parent.mkdir(parents=True, exist_ok=True)
            (project / rel).write_text(text, encoding='utf-8')
            created.append(rel)
        else:
            skipped.append(rel)
    return {'created': created, 'would_create': skipped, 'existing': found['all']}
