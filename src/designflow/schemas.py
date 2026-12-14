"""Structured-output schemas. Codex `--output-schema` requires every property to be listed in `required`
and `additionalProperties: false`, so optional values are expressed as empty strings/arrays."""
from __future__ import annotations

WORKFLOWS = ['FULL', 'LIGHTWEIGHT', 'AUDIT', 'ENGINEERING']
METHODS = ['screenshot', 'responsive', 'interaction', 'keyboard', 'axe', 'contrast', 'reduced_motion',
           'webgl_fallback', 'motion_trace', 'lighthouse', 'console', 'network', 'build', 'typecheck', 'test',
           'code_review', 'documentation']
CATEGORIES = ['product', 'content', 'ux', 'visual', 'responsive', 'accessibility', 'motion', 'performance',
              'functional', 'engineering', 'documentation']
ACTIONS = ['goto', 'click', 'press', 'type', 'hover', 'focus', 'scroll_to', 'scroll_by', 'scroll_fraction', 'wait',
           'wait_for', 'expect_visible', 'expect_hidden', 'expect_text', 'expect_attribute', 'expect_focus',
           'expect_in_viewport', 'expect_hash', 'screenshot']

S = {'type': 'string'}
B = {'type': 'boolean'}
SA = {'type': 'array', 'items': S}


def obj(props: dict) -> dict:
    return {'type': 'object', 'properties': props, 'required': list(props), 'additionalProperties': False}


def enum(values):
    return {'type': 'string', 'enum': list(values)}


STEP = obj({'action': enum(ACTIONS), 'selector': S, 'value': S})
SCENARIO = obj({'id': S, 'route': S, 'viewport': enum(['desktop', 'tablet', 'mobile']), 'reduced_motion': B,
                'description': S, 'steps': {'type': 'array', 'items': STEP}})

PLAN = obj({
    'workflow': enum(WORKFLOWS),
    'workflow_rationale': S,
    'objectives': SA,
    'confirmed_facts': SA,
    'assumptions': SA,
    'execution_blockers': {'type': 'array', 'items': obj({'id': S, 'description': S, 'needed_from_user': S})},
    'open_questions': SA,
    'knowledge_gaps': SA,
    'design_contract': obj({
        'summary': S, 'product_intent': S, 'ux_architecture': S, 'art_direction': S,
        'specifications': SA, 'constraints': SA, 'out_of_scope': SA, 'flexible_choices': SA,
        'documentation_updates': SA,
    }),
    'criteria': {'type': 'array', 'items': obj({
        'id': S, 'requirement': S,
        'priority': enum(['MANDATORY', 'RECOMMENDED']),
        'category': enum(CATEGORIES),
        'verification': {'type': 'array', 'items': enum(METHODS)},
        'applicability': enum(['APPLICABLE', 'NOT_APPLICABLE']),
        'not_applicable_reason': S,
        'baseline_observation': S,
    })},
    'validation_plan': obj({
        'routes': SA,
        'viewports': {'type': 'array', 'items': enum(['desktop', 'tablet', 'mobile'])},
        'keyboard': B, 'reduced_motion': B, 'webgl_fallback': B, 'motion_trace': B, 'lighthouse': B,
        'scenarios': {'type': 'array', 'items': SCENARIO},
    }),
    'skills_used': SA,
    'visual_required': B,
    'motion_required': B,
})

REVIEW = obj({
    'verdict': enum(['PASS', 'REVISE', 'BLOCKED']),
    'summary': S,
    'criteria': {'type': 'array', 'items': obj({
        'id': S, 'status': enum(['PASS', 'FAIL', 'UNVERIFIED', 'NOT_APPLICABLE']),
        'evidence': S, 'evidence_refs': SA,
    })},
    'findings': {'type': 'array', 'items': obj({
        'id': S, 'severity': enum(['critical', 'high', 'medium', 'low']), 'criterion_ids': SA,
        'location': S, 'expected': S, 'observed': S, 'evidence': S, 'correction': S, 'retest': S,
    })},
    'unverified': {'type': 'array', 'items': obj({'criterion_id': S, 'reason': S, 'required_evidence': S})},
    'blockers': {'type': 'array', 'items': obj({'description': S, 'needed': S})},
    'knowledge_updates': SA,
})

IMPLEMENTATION = {
    'type': 'object',
    'properties': {
        'status': {'type': 'string', 'enum': ['IMPLEMENTED', 'PARTIAL', 'BLOCKED']},
        'changed_files': SA, 'criteria_addressed': SA, 'unresolved': SA, 'documentation_updated': SA,
        'notes': S,
    },
    'required': ['status', 'changed_files'],
}
