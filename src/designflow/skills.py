"""Task-dependent skill selection. Only selected skills are injected, each once, without frontmatter."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .util import ROOT, read

# role: codex_plan | codex_review | claude
BUILTIN = [
    {'name': 'professional-ui-design', 'roles': ['codex_plan'], 'required': {'FULL': True, 'LIGHTWEIGHT': False},
     'triggers': r'\b(design|layout|typograph\w*|visual|art direction|hierarchy|hero|section|redesign|style|brand)\b'},
    {'name': 'design-validation', 'roles': ['codex_review'], 'required': {'FULL': True, 'LIGHTWEIGHT': True, 'AUDIT': True},
     'triggers': r'\b(ui|visual|layout|design|page|screen|responsive)\b'},
    {'name': 'motion-design', 'roles': ['codex_plan', 'codex_review', 'claude'], 'required': {},
     'triggers': r'\b(animat\w*|motion|scroll\w*|transition\w*|3d|webgl|parallax|cinematic|easing|gsap|lenis|timing)\b',
     'flag': 'motion_required'},
    {'name': 'accessibility-review', 'roles': ['codex_plan', 'codex_review', 'claude'], 'required': {'AUDIT': True, 'FULL': True},
     'triggers': r'\b(accessib\w*|a11y|wcag|keyboard|focus|contrast|screen reader|aria)\b'},
    {'name': 'project-knowledge-management', 'roles': ['claude'], 'required': {'FULL': True},
     'triggers': r'\b(document\w*|knowledge|decision|readme|initiali[sz]e)\b'},
]


def _strip_frontmatter(text: str) -> str:
    if text.startswith('---'):
        end = text.find('\n---', 3)
        if end != -1:
            return text[end + 4:].lstrip()
    return text


def _registry() -> list[dict]:
    p = ROOT / 'skills' / 'registry.json'
    if not p.is_file():
        return []
    try:
        data = json.loads(read(p))
        return data if isinstance(data, list) else data.get('optional', [])
    except Exception:
        return []


def select(workflow: str, role: str, request: str, plan: dict | None, approved: list[str]) -> list[dict]:
    chosen = []
    for s in BUILTIN:
        if role not in s['roles']:
            continue
        hit = s['required'].get(workflow, False)
        if not hit and (workflow != 'ENGINEERING' or s['name'] in ('accessibility-review', 'motion-design')):
            hit = bool(re.search(s['triggers'], request, re.I))
        if s.get('flag') and plan and plan.get(s['flag']):
            hit = True
        if workflow == 'ENGINEERING' and s['name'] in ('professional-ui-design', 'design-validation') and not (plan or {}).get('visual_required'):
            hit = False
        if hit:
            path = ROOT / 'skills' / s['name'] / 'SKILL.md'
            if path.is_file():
                chosen.append({'name': s['name'], 'path': str(path), 'source': 'designflow'})
    # Optional third-party skills: only when explicitly approved for the project AND relevant to this task.
    for entry in _registry():
        name = entry.get('name')
        if name not in approved or entry.get('status') != 'available' or not entry.get('path'):
            continue
        if workflow == 'ENGINEERING' or role == 'codex_review' and workflow != 'AUDIT':
            continue
        trig = entry.get('triggers') or r'\b(design|visual|redesign|polish|style|look|slop|generic)\b'
        if re.search(trig, request, re.I) and Path(entry['path']).is_file():
            chosen.append({'name': name, 'path': entry['path'], 'source': 'approved-optional'})
    return chosen


def render(chosen: list[dict]) -> tuple[str, int]:
    parts = []
    for s in chosen:
        parts.append(f'## Skill: {s["name"]}\n' + _strip_frontmatter(read(Path(s['path']))).strip())
    text = '\n\n'.join(parts)
    return text, len(text)
