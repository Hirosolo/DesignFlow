"""Final verdict computation. Pure functions so the rules are unit-tested.

The reviewer's verdict is an input, never the answer: the runtime re-derives the verdict from per-criterion
statuses, test exit codes and evidence availability. Mandatory criteria that failed or lack evidence can never
produce PASS."""
from __future__ import annotations


def plan_problems(plan: dict) -> list[str]:
    """Semantic checks beyond the JSON schema."""
    errs = []
    ids = [c['id'].strip() for c in plan['criteria']]
    if not ids:
        errs.append('plan has no acceptance criteria')
    if any(not i for i in ids):
        errs.append('empty criterion id')
    if len(set(ids)) != len(ids):
        errs.append('duplicate criterion ids')
    for c in plan['criteria']:
        if c['applicability'] == 'NOT_APPLICABLE' and not c['not_applicable_reason'].strip():
            errs.append(f'{c["id"]}: NOT_APPLICABLE without reason')
        if c['applicability'] == 'APPLICABLE' and not c['verification']:
            errs.append(f'{c["id"]}: no verification method')
    if not any(c['priority'] == 'MANDATORY' and c['applicability'] == 'APPLICABLE' for c in plan['criteria']):
        errs.append('plan has no applicable mandatory criterion')
    for b in plan['execution_blockers']:
        if not b['needed_from_user'].strip():
            errs.append(f'blocker {b["id"]} does not state what is needed from the user')
    for r in plan['validation_plan']['routes']:
        if not normalize_route(r):
            errs.append(f'invalid route {r!r}')
    return errs


def normalize_route(r: str):
    """Accept '/path#hash' or a localhost URL; return a same-origin path or None."""
    from urllib.parse import urlparse
    r = (r or '').strip()
    if r.startswith('http://') or r.startswith('https://'):
        u = urlparse(r)
        if u.hostname not in ('localhost', '127.0.0.1'):
            return None
        r = (u.path or '/') + (('?' + u.query) if u.query else '') + (('#' + u.fragment) if u.fragment else '')
    if r.startswith('#'):
        r = '/' + r
    if not r.startswith('/') or r.startswith('//') or '\\' in r or '..' in r.split('#')[0]:
        return None
    return r


def evaluate(workflow: str, plan: dict, review: dict | None, tests: list[dict], evidence: dict | None,
             visual_required: bool) -> dict:
    """Returns {'verdict', 'criteria', 'reasons', 'mandatory_open', 'overrides'}."""
    reasons, overrides = [], []
    crit_plan = {c['id']: c for c in plan['criteria']}
    rows = {}
    if review:
        for r in review['criteria']:
            if r['id'] in crit_plan and r['id'] not in rows:
                rows[r['id']] = dict(r)
        extra = [r['id'] for r in review['criteria'] if r['id'] not in crit_plan]
        if extra:
            overrides.append(f'reviewer added unknown criteria ignored: {extra}')
    final = []
    for cid, c in crit_plan.items():
        r = rows.get(cid)
        status = r['status'] if r else 'UNVERIFIED'
        evidence_text = (r or {}).get('evidence', '').strip()
        if not r:
            overrides.append(f'{cid}: missing from review -> UNVERIFIED')
        if status == 'PASS' and not evidence_text:
            status = 'UNVERIFIED'
            overrides.append(f'{cid}: PASS without evidence -> UNVERIFIED')
        if status == 'NOT_APPLICABLE' and c['applicability'] == 'APPLICABLE':
            status = 'UNVERIFIED'
            overrides.append(f'{cid}: reviewer marked an applicable criterion NOT_APPLICABLE -> UNVERIFIED')
        if c['applicability'] == 'NOT_APPLICABLE':
            status = 'NOT_APPLICABLE'
        final.append({'id': cid, 'priority': c['priority'], 'status': status, 'evidence': evidence_text,
                      'requirement': c['requirement']})

    mandatory = [f for f in final if f['priority'] == 'MANDATORY' and f['status'] != 'NOT_APPLICABLE']
    failed = [f['id'] for f in mandatory if f['status'] == 'FAIL']
    unverified = [f['id'] for f in mandatory if f['status'] == 'UNVERIFIED']
    test_fail = [t['name'] for t in tests if t.get('exitCode') != 0]
    if test_fail:
        reasons.append('technical checks failed: ' + ', '.join(test_fail))
    if failed:
        reasons.append('mandatory criteria failed: ' + ', '.join(failed))
    if unverified:
        reasons.append('mandatory criteria unverified: ' + ', '.join(unverified))
    evidence_missing = False
    if visual_required:
        if not evidence or not evidence.get('screenshots'):
            evidence_missing = True
            reasons.append('no browser screenshots were captured')
        elif evidence.get('fatal'):
            evidence_missing = True
            reasons.append('browser evidence collection failed: ' + str(evidence.get('fatal'))[:200])
    review_blockers = (review or {}).get('blockers') or []
    if review is None:
        reasons.append('no valid review')

    if review is None or review_blockers or evidence_missing:
        verdict = 'BLOCKED'
        if review_blockers:
            reasons.append('reviewer blockers: ' + '; '.join(b['description'] for b in review_blockers))
    elif failed or test_fail:
        verdict = 'REVISE'
    elif unverified:
        # Remediation by the implementer cannot create missing evidence: stop instead of looping.
        verdict = 'BLOCKED'
    else:
        verdict = 'PASS'
    if review and review['verdict'] == 'PASS' and verdict != 'PASS':
        overrides.append(f'reviewer said PASS; runtime verdict {verdict}')
    if review and review['verdict'] != 'PASS' and verdict == 'PASS':
        # The reviewer saw a problem it did not attach to a mandatory criterion: do not pass silently.
        verdict = 'REVISE' if review['verdict'] == 'REVISE' else 'BLOCKED'
        reasons.append(f'reviewer verdict {review["verdict"]} with findings: ' +
                       '; '.join(f['id'] for f in review.get('findings', [])[:10]))
    return {'verdict': verdict, 'criteria': final, 'reasons': reasons, 'overrides': overrides,
            'mandatory_failed': failed, 'mandatory_unverified': unverified, 'tests_failed': test_fail}


def remediation_feedback(review: dict, result: dict, tests: list[dict]) -> dict:
    """Compact, actionable input for the next implementation round (not the full evidence dump)."""
    open_ids = set(result['mandatory_failed']) | set(result['mandatory_unverified'])
    return {
        'open_criteria': [c for c in result['criteria'] if c['id'] in open_ids or c['status'] == 'FAIL'],
        'findings': review.get('findings', []),
        'failed_checks': [t for t in tests if t.get('exitCode') != 0],
        'runtime_reasons': result['reasons'],
    }
