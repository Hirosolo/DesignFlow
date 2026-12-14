"""Cheap local pre-classification (no agent call). It chooses skills/context for the planning call.
Codex makes the final classification, with two hard rules enforced by the runtime:
- a request that says not to modify files is locked to AUDIT;
- a user --workflow override cannot be changed by an agent."""
from __future__ import annotations

import re

NO_MODIFY = re.compile(r"\b(do not|don't|dont|never|without)\s+(modify|change|edit|touch|write)\w*\b|\breport (issues|findings|problems)? ?only\b|\bread[- ]only\b|\bno (code )?changes\b", re.I)
AUDIT = re.compile(r'\b(audit|review|assess\w*|evaluat\w*|inspect|critique|analy[sz]e)\b', re.I)
FULL = re.compile(r'\b(redesign|re-design|rebrand|new (website|site|landing page|interface|app|page|visual identity|design)|from scratch|overhaul|visual identity|build (a|an|the) (website|site|landing page|app|interface)|create (a|an) (website|site|landing page|interface))\b', re.I)
ENGINEERING = re.compile(r'\b(backend|api|endpoint|database|db|schema|auth\w*|login|bug|crash|error|exception|refactor\w*|dependenc\w*|upgrade|migrat\w*|integration|webhook|server|test(s|ing)?|ci|build (fails|failure|error)|performance|memory|logic|cli|script)\b', re.I)
LIGHT = re.compile(r'\b(typograph\w*|font|spacing|padding|margin|color|colour|icon\w*|button|hover|tweak|adjust|polish|small|minor|align\w*|hero|header|footer|card|component|animation|easing|copy|label|contrast|improve)\b', re.I)
UI_WORDS = re.compile(r'\b(ui|ux|page|screen|layout|visual|design|style|css|component|section|hero|mobile|responsive)\b', re.I)


def preclassify(request: str) -> dict:
    signals = []
    no_modify = bool(NO_MODIFY.search(request))
    if no_modify:
        signals.append('explicit no-modification instruction')
    if no_modify or (AUDIT.search(request) and not FULL.search(request) and not re.search(r'\b(fix|implement|change|update|add)\b', request, re.I)):
        signals.append('audit wording')
        return {'workflow': 'AUDIT', 'locked': no_modify, 'signals': signals}
    if FULL.search(request):
        return {'workflow': 'FULL', 'locked': False, 'signals': ['major redesign / new interface wording']}
    eng = ENGINEERING.search(request)
    light = LIGHT.search(request)
    if eng and not (light and UI_WORDS.search(request)):
        return {'workflow': 'ENGINEERING', 'locked': False, 'signals': [f'engineering term: {eng.group(0)}']}
    if light:
        return {'workflow': 'LIGHTWEIGHT', 'locked': False, 'signals': [f'localized design term: {light.group(0)}']}
    if eng:
        return {'workflow': 'ENGINEERING', 'locked': False, 'signals': [f'engineering term: {eng.group(0)}']}
    # Unknown scope: plan with the broad design context; Codex may narrow it.
    return {'workflow': 'FULL', 'locked': False, 'signals': ['no specific signal; broad context']}


RANK = {'LIGHTWEIGHT': 1, 'ENGINEERING': 1, 'AUDIT': 2, 'FULL': 3}


def needs_replan(pre: str, final: str) -> bool:
    """Re-plan once when Codex escalated to a workflow that needs more context/skills than were loaded."""
    if pre == final:
        return False
    if final == 'FULL':
        return True
    if final == 'AUDIT' and pre in ('LIGHTWEIGHT', 'ENGINEERING'):
        return True
    if {pre, final} == {'LIGHTWEIGHT', 'ENGINEERING'}:
        return True
    return False
