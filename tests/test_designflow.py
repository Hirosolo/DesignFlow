"""DesignFlow offline test suite: runtime logic with deterministic fake agents and a real headless browser.

Run: design --selftest   (or: python -m unittest discover -s tests -v)
No Codex/Claude model usage. Creates temporary repositories only."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'src'))

from designflow import agents, browser as dbrowser, classify, knowledge, skills  # noqa: E402
from designflow.executables import unwrap  # noqa: E402
from designflow.server import port_in_use  # noqa: E402
from designflow.verdict import evaluate, normalize_route, plan_problems  # noqa: E402

PY = sys.executable
FAKES = HERE / 'fakes'
SITE = HERE / 'fixtures' / 'site'
IS_WIN = os.name == 'nt'
CHROMIUM = os.environ.get('DESIGNFLOW_CHROMIUM')


def crit(cid, prio='MANDATORY', methods=('screenshot',), app='APPLICABLE'):
    return {'id': cid, 'requirement': f'requirement {cid}', 'priority': prio, 'category': 'visual',
            'verification': list(methods), 'applicability': app,
            'not_applicable_reason': '' if app == 'APPLICABLE' else 'n/a', 'baseline_observation': ''}


def make_plan(workflow='ENGINEERING', ids=('C-1',), visual=False, motion=False, blockers=(), scenarios=(), routes=('/',)):
    return {
        'workflow': workflow, 'workflow_rationale': 'test', 'objectives': ['o'], 'confirmed_facts': [], 'assumptions': [],
        'execution_blockers': [{'id': f'B{i}', 'description': b, 'needed_from_user': 'decision'} for i, b in enumerate(blockers)],
        'open_questions': [], 'knowledge_gaps': [],
        'design_contract': {'summary': 's', 'product_intent': 'p', 'ux_architecture': 'u', 'art_direction': 'a',
                            'specifications': [], 'constraints': [], 'out_of_scope': [], 'flexible_choices': [],
                            'documentation_updates': []},
        'criteria': [crit(i) for i in ids],
        'validation_plan': {'routes': list(routes), 'viewports': ['desktop', 'mobile'], 'keyboard': False,
                            'reduced_motion': False, 'webgl_fallback': False, 'motion_trace': motion, 'lighthouse': False,
                            'scenarios': list(scenarios)},
        'skills_used': [], 'visual_required': visual, 'motion_required': motion,
    }


def make_review(verdict='PASS', statuses=None, findings=()):
    statuses = statuses or {'C-1': 'PASS'}
    return {'verdict': verdict, 'summary': 's',
            'criteria': [{'id': k, 'status': v, 'evidence': 'seen in 001-desktop-top.jpg' if v == 'PASS' else 'x', 'evidence_refs': []}
                         for k, v in statuses.items()],
            'findings': [{'id': f, 'severity': 'high', 'criterion_ids': [], 'location': 'hero', 'expected': 'e',
                          'observed': 'o', 'evidence': 'ev', 'correction': 'c', 'retest': 'r'} for f in findings],
            'unverified': [], 'blockers': [], 'knowledge_updates': []}


# ----------------------------------------------------------------------------------------------- unit tests
class UnitTests(unittest.TestCase):
    def test_preclassify(self):
        cases = {
            'Audit the current landing page for visual quality. Report issues only. Do not modify any files.': ('AUDIT', True),
            'Audit accessibility and mobile usability': ('AUDIT', False),
            'Redesign this landing page': ('FULL', False),
            'Improve the hero section': ('LIGHTWEIGHT', False),
            'Fix the authentication bug': ('ENGINEERING', False),
            'Increase heading letter spacing slightly': ('LIGHTWEIGHT', False),
        }
        for text, (wf, locked) in cases.items():
            r = classify.preclassify(text)
            self.assertEqual((r['workflow'], r['locked']), (wf, locked), text)
        self.assertTrue(classify.needs_replan('LIGHTWEIGHT', 'FULL'))
        self.assertFalse(classify.needs_replan('FULL', 'LIGHTWEIGHT'))

    def test_verdict_rules(self):
        plan = make_plan(ids=('A', 'B'))
        ok = make_review('PASS', {'A': 'PASS', 'B': 'PASS'})
        tests_ok = [{'name': 't', 'exitCode': 0}]
        self.assertEqual(evaluate('ENGINEERING', plan, ok, tests_ok, None, False)['verdict'], 'PASS')
        self.assertEqual(evaluate('ENGINEERING', plan, ok, [{'name': 't', 'exitCode': 1}], None, False)['verdict'], 'REVISE')
        self.assertEqual(evaluate('ENGINEERING', plan, make_review('REVISE', {'A': 'FAIL', 'B': 'PASS'}), tests_ok, None, False)['verdict'], 'REVISE')
        # unverified mandatory evidence never passes, and does not loop remediation
        r = evaluate('ENGINEERING', plan, make_review('PASS', {'A': 'UNVERIFIED', 'B': 'PASS'}), tests_ok, None, False)
        self.assertEqual(r['verdict'], 'BLOCKED')
        # missing criterion in review -> unverified
        self.assertEqual(evaluate('ENGINEERING', plan, make_review('PASS', {'A': 'PASS'}), tests_ok, None, False)['verdict'], 'BLOCKED')
        # PASS without evidence text is not accepted
        rv = make_review('PASS', {'A': 'PASS', 'B': 'PASS'})
        rv['criteria'][0]['evidence'] = ' '
        self.assertEqual(evaluate('ENGINEERING', plan, rv, tests_ok, None, False)['verdict'], 'BLOCKED')
        # reviewer cannot bypass with NOT_APPLICABLE
        self.assertEqual(evaluate('ENGINEERING', plan, make_review('PASS', {'A': 'NOT_APPLICABLE', 'B': 'PASS'}), tests_ok, None, False)['verdict'], 'BLOCKED')
        # visual work without screenshots cannot pass
        self.assertEqual(evaluate('LIGHTWEIGHT', plan, ok, tests_ok, {'screenshots': []}, True)['verdict'], 'BLOCKED')
        # reviewer REVISE with findings but all criteria PASS -> still REVISE
        rv = make_review('REVISE', {'A': 'PASS', 'B': 'PASS'}, findings=['F1'])
        self.assertEqual(evaluate('ENGINEERING', plan, rv, tests_ok, None, False)['verdict'], 'REVISE')
        # recommended criteria do not block
        plan2 = make_plan(ids=('A',))
        plan2['criteria'].append(crit('R', 'RECOMMENDED'))
        self.assertEqual(evaluate('ENGINEERING', plan2, make_review('PASS', {'A': 'PASS', 'R': 'FAIL'}), tests_ok, None, False)['verdict'], 'PASS')

    def test_plan_problems_and_routes(self):
        self.assertEqual(plan_problems(make_plan()), [])
        p = make_plan(ids=('X', 'X'))
        self.assertIn('duplicate criterion ids', plan_problems(p))
        p = make_plan(routes=('http://evil.example/',))
        self.assertTrue(any('invalid route' in e for e in plan_problems(p)))
        self.assertEqual(normalize_route('http://localhost:4173/#coffee'), '/#coffee')
        self.assertEqual(normalize_route('#story'), '/#story')
        self.assertIsNone(normalize_route('//evil.example'))
        self.assertIsNone(normalize_route('/../secret'))

    def test_codex_isolation_overrides(self):
        toml = textwrap.dedent('''
            model = "x"
            [mcp_servers.node_repl]
            command = "a"
            [mcp_servers.node_repl.env]
            A = "1"
            [mcp_servers.chrome-devtools]
            command = "cmd"
            [plugins."computer-use@openai-bundled"]
            enabled = true
            [plugins."ponytail@ponytail"]
            enabled = true
        ''')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'config.toml'
            p.write_text(toml)
            ov, info = agents.codex_isolation_overrides({'extraOverrides': ['notify=[]']}, p)
        self.assertIn('mcp_servers.node_repl.enabled=false', ov)
        self.assertIn('mcp_servers.chrome-devtools.enabled=false', ov)
        self.assertIn('plugins.computer-use@openai-bundled.enabled=false', ov)
        self.assertIn('plugins.ponytail@ponytail.enabled=false', ov)
        self.assertNotIn('mcp_servers.node_repl.env.enabled=false', ov)
        self.assertIn('notify=[]', ov)

    def test_event_audit(self):
        ev = [
            {'type': 'item.started', 'item': {'id': '1', 'type': 'mcp_tool_call', 'server': 'cua_repl', 'tool': 'js'}},
            {'type': 'item.completed', 'item': {'id': '1', 'type': 'mcp_tool_call', 'server': 'cua_repl', 'tool': 'js'}},
            {'type': 'item.started', 'item': {'id': '2', 'type': 'command_execution', 'command': 'powershell Start-Process msedge http://localhost:4173'}},
            {'type': 'item.started', 'item': {'id': '3', 'type': 'command_execution', 'command': 'Select-String -Pattern playwright'}},
            {'type': 'turn.completed', 'usage': {'input_tokens': 100, 'cached_input_tokens': 40, 'output_tokens': 7}},
        ]
        a = agents.audit_codex_events('\n'.join(json.dumps(e) for e in ev), ['mcp_tool_call', 'web_search'])
        self.assertEqual([v['type'] for v in a['violations']], ['mcp_tool_call', 'browser_launch'])
        self.assertEqual(len(a['warnings']), 1)
        self.assertEqual(a['usage']['input_tokens'], 100)
        t = agents.audit_codex_events('mcp: cua_repl/js started\ntokens used\n100,070\n', [])
        self.assertEqual(t['usage'], {'total_tokens': 100070})
        self.assertEqual(t['violations'][0]['type'], 'mcp_tool_call')

    def test_unwrap_npm_shims(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'node_modules/@openai/codex/bin').mkdir(parents=True)
            (d / 'node_modules/@openai/codex/bin/codex.js').write_text('//')
            (d / 'node_modules/pnpm').mkdir(parents=True)
            (d / 'node_modules/pnpm/pnpm.exe').write_text('x')
            (d / 'codex.cmd').write_text('IF EXIST "%dp0%\\node.exe" (\r\n SET "_prog=%dp0%\\node.exe"\r\n)\r\n'
                                         '"%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n')
            (d / 'pnpm.cmd').write_text('"%dp0%\\node_modules\\pnpm\\pnpm.exe"   %*\r\n')
            argv = unwrap(d / 'codex.cmd')
            self.assertTrue(argv[-1].endswith('codex.js'))
            self.assertIn('node', Path(argv[0]).name.lower())
            self.assertTrue(unwrap(d / 'pnpm.cmd')[0].endswith('pnpm.exe'))

    def test_knowledge_and_init(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / '.git').mkdir()
            (d / 'package.json').write_text(json.dumps({'packageManager': 'pnpm@12.4.2', 'scripts': {'dev': 'next dev', 'build': 'next build', 'typecheck': 'tsc'}, 'dependencies': {'next': '16'}}))
            (d / 'pnpm-lock.yaml').write_text('')
            (d / 'PRODUCT.md').write_text('# Product\nA bakery.')
            dry = knowledge.init_project(d, write=False)
            self.assertIn('.designflow/runtime.json', dry['would_create'])
            self.assertFalse((d / '.designflow').exists())
            res = knowledge.init_project(d, write=True)
            rt = json.loads((d / '.designflow/runtime.json').read_text())
            self.assertEqual(rt['devCommand'][0], 'pnpm')
            self.assertIn('typecheck', rt['checks'])
            self.assertIn('PRODUCT.md', (d / '.designflow/PROJECT.md').read_text())
            self.assertFalse((d / '.designflow/PRODUCT.md').exists(), 'must not duplicate existing PRODUCT.md')
            again = knowledge.init_project(d, write=True)
            self.assertEqual(again['created'], [], 'init never overwrites')
            text = (d / '.designflow/PROJECT.md').read_text()
            self.assertNotIn('espresso', text.lower(), 'no other project aesthetic leaks in')
            (d / '.designflow/PROJECT.md').write_text(text + '\n- Not a Git repository.\n')
            self.assertTrue(knowledge.stale_hints(d))
            sel = knowledge.select(d, 'ENGINEERING', 'fix the api', False, {'perFileChars': 100, 'totalChars': 1000})
            self.assertNotIn('PRODUCT.md', sel['included'])

    def test_skill_selection(self):
        names = lambda wf, role, req, plan=None: [s['name'] for s in skills.select(wf, role, req, plan, [])]
        self.assertEqual(names('ENGINEERING', 'claude', 'Fix the authentication bug'), [])
        self.assertNotIn('motion-design', names('LIGHTWEIGHT', 'codex_plan', 'Increase heading letter spacing'))
        self.assertIn('motion-design', names('LIGHTWEIGHT', 'codex_plan', 'Smooth the scroll animation timing'))
        self.assertIn('professional-ui-design', names('FULL', 'codex_plan', 'Redesign this landing page'))
        self.assertIn('design-validation', names('AUDIT', 'codex_review', 'Audit the page'))
        self.assertIn('motion-design', names('AUDIT', 'codex_review', 'Audit the page', {'motion_required': True}))

    def test_scenario_validation(self):
        good = [{'id': 's', 'route': '/#x', 'steps': [{'action': 'click', 'selector': 'a', 'value': ''}]}]
        self.assertEqual(dbrowser.validate_scenarios(good, 't')[0]['route'], '/#x')
        with self.assertRaises(dbrowser.ScenarioError):
            dbrowser.validate_scenarios([{'id': 's', 'steps': [{'action': 'goto', 'value': 'https://evil.example'}]}], 't')
        with self.assertRaises(dbrowser.ScenarioError):
            dbrowser.validate_scenarios([{'id': 's', 'steps': [{'action': 'eval', 'value': 'x'}]}], 't')


# ----------------------------------------------------------------------------------------------- end-to-end
class E2E(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='df-test-'))
        self.data, self.repo, self.codex_home = self.tmp / 'data', self.tmp / 'repo', self.tmp / 'codex-home'
        for p in (self.data, self.repo, self.codex_home):
            p.mkdir()
        (self.codex_home / 'config.toml').write_text('[plugins."computer-use@openai-bundled"]\nenabled = true\n[mcp_servers.node_repl]\ncommand = "x"\n')
        cfg = {'executables': {'codex': [PY, str(FAKES / 'fake_codex.py')], 'claude': [PY, str(FAKES / 'fake_claude.py')]},
               'browser': {'executablePath': CHROMIUM, 'lighthouse': 'off', 'timeoutSec': 600}}
        (self.data / 'config.json').write_text(json.dumps(cfg))
        shutil.copy(SITE / 'index.html', self.repo / 'index.html')
        (self.repo / 'status.txt').write_text('initial\n')
        (self.repo / 'check.py').write_text("import sys,pathlib\nsys.exit(0 if pathlib.Path('status.txt').read_text().strip() in ('initial','fixed') else 1)\n")
        (self.repo / '.designflow').mkdir()
        self.port = 4190 + (os.getpid() % 50)
        (self.repo / '.designflow/runtime.json').write_text(json.dumps({
            'devCommand': [PY, '-m', 'http.server', str(self.port), '--bind', '127.0.0.1'],
            'previewUrl': f'http://127.0.0.1:{self.port}', 'checks': {'verify': [PY, 'check.py']},
            'protectedPaths': ['secrets/'], 'approvedSkills': []}))
        (self.repo / '.designflow/PROJECT.md').write_text('# Fixture cafe knowledge\n')
        g = ['git', '-c', 'user.email=t@t', '-c', 'user.name=t']
        subprocess.run(['git', 'init', '-q'], cwd=self.repo, check=True)
        subprocess.run(g + ['add', '-A'], cwd=self.repo, check=True)
        subprocess.run(g + ['commit', '-qm', 'init'], cwd=self.repo, check=True)
        self.fake, self.log = self.tmp / 'fake.json', self.tmp / 'calls.json'

    def tearDown(self):
        subprocess.run(['git', 'worktree', 'prune'], cwd=self.repo, capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self):
        e = dict(os.environ, DESIGNFLOW_DATA=str(self.data), DF_FAKE=str(self.fake), DF_FAKE_LOG=str(self.log),
                 CODEX_HOME=str(self.codex_home))
        if CHROMIUM:
            e['DESIGNFLOW_CHROMIUM'] = CHROMIUM
        return e

    def design(self, *args, spec=None, stdin=None, timeout=900):
        if spec is not None:
            self.fake.write_text(json.dumps(spec))
        r = subprocess.run([PY, str(ROOT / 'src' / 'main.py'), *args], cwd=self.repo, env=self.env(), input=stdin,
                           capture_output=True, text=True, timeout=timeout, encoding='utf-8', errors='replace')
        runs = sorted((self.data / 'runs').glob('2*'), key=lambda p: p.stat().st_mtime_ns) if (self.data / 'runs').exists() else []
        summary = json.loads((runs[-1] / 'summary.json').read_text()) if runs else {}
        return r, summary, (runs[-1] if runs else None)

    def calls(self, stage=None):
        c = json.loads(self.log.read_text()) if self.log.exists() else []
        return [x for x in c if stage is None or x['stage'] == stage]

    def assert_original_intact(self, s):
        self.assertIs(s.get('original_preserved'), True)
        st = subprocess.run(['git', 'status', '--porcelain'], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual(st.strip(), '')

    # -- planning ------------------------------------------------------------------------------------
    def test_planning_blockers_stop_before_worktree(self):
        r, s, _ = self.design('Fix the api bug', spec={'plan': [make_plan(blockers=['Two contradictory specs'])]})
        self.assertEqual(s['verdict'], 'BLOCKED', r.stdout + r.stderr)
        self.assertIn('execution blockers', s['error'])
        self.assertIsNone(s['worktree'])
        self.assertEqual(self.calls('claude'), [])
        self.assertEqual(r.returncode, 3)

    def test_unverified_items_are_not_blockers_engineering_pass(self):
        spec = {'plan': [make_plan()], 'review': [make_review()],
                'claude': [{'edits': {'src/feature.py': 'print(1)\n'}}]}
        r, s, folder = self.design('Fix the api bug', spec=spec)
        self.assertEqual(s['verdict'], 'PASS', r.stdout + r.stderr)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(s['changedPaths'], ['src/feature.py'])
        self.assertTrue((folder / 'changes.patch').read_text().strip())
        self.assert_original_intact(s)
        plan_call = self.calls('plan')[0]
        self.assertIn('plugins.computer-use@openai-bundled.enabled=false', plan_call['overrides'])
        self.assertIn('mcp_servers.node_repl.enabled=false', plan_call['overrides'])
        self.assertEqual(Path(plan_call['cwd']).resolve(), self.repo.resolve())
        self.assertNotEqual(Path(self.calls('review')[0]['cwd']).resolve(), self.repo.resolve(), 'review runs in worktree')
        self.assertEqual(Path(self.calls('claude')[0]['cwd']).resolve(), Path(s['worktree']).resolve())
        cl = self.calls('claude')[0]['argv']
        self.assertIn('--strict-mcp-config', cl)
        self.assertIn('Read,Glob,Grep,Edit,Write', cl)
        self.assertTrue(s['usage'] and all('usage' in u for u in s['usage']))

    def test_invalid_structured_output_retry_then_blocked(self):
        r, s, _ = self.design('Fix the api bug', spec={'plan': ['not json at all', {'workflow': 'FULL'}]})
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('schema', s['error'].lower())
        self.assertEqual(len(self.calls('plan')), 2, 'invalid output is retried exactly once')
        self.log.unlink()
        bad_ids = make_plan(ids=('X', 'X'))
        r, s, _ = self.design('Fix the api bug', spec={'plan': [bad_ids, make_plan()], 'review': [make_review()], 'claude': [{}]})
        self.assertNotIn('Invalid plan', s.get('error', ''))

    def test_policy_violation_mcp_call_blocks(self):
        spec = {'plan': [make_plan()], 'plan_events': [{'type': 'item.started', 'item': {'id': 'x', 'type': 'mcp_tool_call', 'server': 'cua_repl', 'tool': 'js'}}]}
        r, s, _ = self.design('Fix the api bug', spec=spec)
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('POLICY', s['error'])
        self.assertIn('cua_repl', s['error'])

    def test_codex_failure_reports_hint(self):
        r, s, _ = self.design('Fix the api bug', spec={'plan': ['__CRASH__']})
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('design --doctor', s['error'])

    # -- implementation / remediation -------------------------------------------------------------------
    def test_remediation_loop_fixes_and_passes(self):
        spec = {'plan': [make_plan()],
                'review': [make_review('REVISE', {'C-1': 'FAIL'}, findings=['F-1']), make_review()],
                'claude': [{'edits': {'status.txt': 'wip\n'}}, {'edits': {'status.txt': 'fixed\n'}}]}
        r, s, folder = self.design('Fix the api bug', '--rounds', '3', spec=spec)
        self.assertEqual(s['verdict'], 'PASS', r.stdout + r.stderr)
        self.assertEqual([x['verdict'] for x in s['rounds']], ['REVISE', 'PASS'])
        cl = self.calls('claude')
        self.assertEqual(len(cl), 2)
        self.assertFalse(cl[0]['has_feedback'])
        self.assertTrue(cl[1]['has_feedback'])
        checks1 = json.loads((folder / 'round-1' / 'checks.json').read_text())
        self.assertEqual(checks1[0]['exitCode'], 1)

    def test_max_rounds_terminates(self):
        spec = {'plan': [make_plan()], 'review': [make_review('REVISE', {'C-1': 'FAIL'}, findings=['F'])],
                'claude': [{'edits': {'status.txt': 'wip\n'}}]}
        r, s, _ = self.design('Fix the api bug', '--rounds', '2', spec=spec)
        self.assertEqual(s['verdict'], 'REVISE')
        self.assertEqual(len(self.calls('claude')), 2)
        self.assertIn('maximum rounds (2) reached', s.get('notes', []))
        self.assertEqual(r.returncode, 2)

    def test_protected_path_blocks(self):
        spec = {'plan': [make_plan()], 'review': [make_review()], 'claude': [{'edits': {'.designflow/runtime.json': '{}'}}]}
        r, s, _ = self.design('Fix the api bug', spec=spec)
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('protected', s['error'])
        spec['claude'] = [{'edits': {'secrets/key.txt': 'x'}}]
        r, s, _ = self.design('Fix the api bug', spec=spec)
        self.assertIn('secrets/key.txt', s['error'])
        self.assert_original_intact(s)

    def test_implementation_failure_blocks(self):
        spec = {'plan': [make_plan()], 'claude': [{'is_error': True}]}
        r, s, _ = self.design('Fix the api bug', spec=spec)
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('Claude implementation reported an error', s['error'])

    def test_contract_tamper_detected(self):
        spec = {'plan': [make_plan()], 'review': [make_review()], 'claude': [{'edits': {}, 'tamper': True}]}
        # The fake implementer cannot reach the run folder, so tamper from the test via a watcher thread.
        import threading

        def tamper():
            for _ in range(600):
                plans = list((self.data / 'runs').glob('*/plan.sha256')) if (self.data / 'runs').exists() else []
                if plans:
                    p = plans[0].parent / 'plan.json'
                    p.write_text(p.read_text() + ' ')
                    return
                time.sleep(0.05)
        t = threading.Thread(target=tamper)
        t.start()
        r, s, _ = self.design('Fix the api bug', spec=spec)
        t.join()
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('contract', s['error'].lower())

    def test_agent_call_limit(self):
        (self.data / 'config.json').write_text(json.dumps({**json.loads((self.data / 'config.json').read_text()), 'limits': {'maxAgentCalls': 3}}))
        spec = {'plan': [make_plan()], 'review': [make_review('REVISE', {'C-1': 'FAIL'}, findings=['F'])], 'claude': [{}]}
        r, s, _ = self.design('Fix the api bug', '--rounds', '3', spec=spec)
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('limit', s['error'])

    def test_dirty_tree_refused_unless_allowed(self):
        (self.repo / 'status.txt').write_text('user edit in progress\n')
        r, s, _ = self.design('Fix the api bug', spec={'plan': [make_plan()], 'review': [make_review()], 'claude': [{}]})
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertIn('uncommitted', s['error'])
        self.assertEqual(self.calls(), [])
        r, s, _ = self.design('Fix the api bug', '--allow-dirty')
        self.assertEqual(s['verdict'], 'PASS', s.get('error'))
        self.assertEqual((self.repo / 'status.txt').read_text(), 'user edit in progress\n', 'user change preserved')

    def test_apply_requires_confirmation(self):
        spec = {'plan': [make_plan()], 'review': [make_review()], 'claude': [{'edits': {'src/new.py': 'x = 1\n'}}]}
        r, s, _ = self.design('Fix the api bug', spec=spec)
        rid = s['run']
        r, _, _ = self.design('--apply', rid, stdin='no\n')
        self.assertFalse((self.repo / 'src/new.py').exists())
        r, _, _ = self.design('--apply', rid, stdin='APPLY\n')
        self.assertTrue((self.repo / 'src/new.py').exists(), r.stdout + r.stderr)
        r, _, _ = self.design('--discard', rid, stdin='y\n')
        self.assertFalse(Path(s['worktree']).exists())

    @unittest.skipIf(IS_WIN, 'POSIX signal delivery')
    def test_cancellation_cleans_up(self):
        spec = {'plan': [make_plan()], 'claude': [{}]}
        self.fake.write_text(json.dumps(spec))
        env = self.env()
        env['DF_FAKE_SLEEP'] = '1'
        sleeper = self.tmp / 'sleep_claude.py'
        sleeper.write_text('import time,sys\nif "--version" in sys.argv or "--help" in sys.argv: print("2.9.0 --tools --strict-mcp-config --permission-mode"); sys.exit(0)\ntime.sleep(120)\n')
        cfg = json.loads((self.data / 'config.json').read_text())
        cfg['executables']['claude'] = [PY, str(sleeper)]
        (self.data / 'config.json').write_text(json.dumps(cfg))
        p = subprocess.Popen([PY, str(ROOT / 'src' / 'main.py'), 'Fix the api bug'], cwd=self.repo, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 60
        while time.time() < deadline and not list((self.data / 'runs').glob('*/round-1/implementation.prompt.md')):
            time.sleep(0.2)
        time.sleep(1)
        p.send_signal(signal.SIGINT)
        out, err = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 130, out + err)
        s = json.loads(next((self.data / 'runs').glob('*/summary.json')).read_text())
        self.assertEqual(s['verdict'], 'CANCELLED')
        left = subprocess.run(['pgrep', '-f', str(sleeper)], capture_output=True, text=True).stdout.strip()
        self.assertEqual(left, '', 'implementer process tree was not stopped')

    # -- browser-backed workflows -------------------------------------------------------------------------
    def test_audit_workflow_headless_no_implementation(self):
        plan = make_plan('AUDIT', ids=('A-1', 'A-2'), visual=True, routes=('/', '/#coffee'))
        review = make_review('REVISE', {'A-1': 'PASS', 'A-2': 'FAIL'}, findings=['AUD-1'])
        req = 'Audit the current landing page for visual quality. Report issues only. Do not modify any files.'
        r, s, folder = self.design(req, '--rounds', '1', spec={'plan': [plan], 'review': [review]})
        self.assertEqual(s['workflow'], 'AUDIT', r.stdout + r.stderr)
        self.assertEqual(s['verdict'], 'REVISE', s.get('error'))
        self.assertEqual(self.calls('claude'), [], 'AUDIT must not invoke Claude')
        self.assertEqual(s.get('changedPaths'), [])
        ev = json.loads((folder / 'round-1' / 'browser' / 'browser.json').read_text())
        self.assertTrue(ev['environment']['headless'])
        self.assertTrue(ev['screenshots'])
        self.assertTrue({'desktop', 'tablet', 'mobile'} <= {p['viewport'] for p in ev['pages']})
        self.assertIsNotNone(ev['keyboard'])
        self.assertGreater(self.calls('review')[0]['images'], 0)
        self.assertFalse(port_in_use(self.port), 'dev server stopped')
        self.assert_original_intact(s)

    def test_lightweight_with_scenario_and_pass(self):
        scen = [{'id': 'ROAST', 'route': '/#coffee', 'viewport': 'desktop', 'reduced_motion': False, 'description': 'kbd',
                 'steps': [{'action': 'focus', 'selector': "summary:has-text('Low Tide')", 'value': ''},
                           {'action': 'press', 'selector': '', 'value': 'Enter'},
                           {'action': 'expect_attribute', 'selector': "details:has(summary:has-text('Low Tide'))", 'value': 'open'}]}]
        plan = make_plan('LIGHTWEIGHT', ids=('L-1',), visual=True, scenarios=scen)
        spec = {'plan': [plan], 'review': [make_review('PASS', {'L-1': 'PASS'})],
                'claude': [{'edits': {'index.html': (SITE / 'index.html').read_text().replace('Coffee between friends.', 'Coffee, between friends.')}}]}
        r, s, folder = self.design('Adjust the hero copy spacing', spec=spec)
        self.assertEqual(s['verdict'], 'PASS', (s.get('error'), r.stdout[-3000:], r.stderr[-2000:]))
        ev = json.loads((folder / 'round-1' / 'browser' / 'browser.json').read_text())
        self.assertTrue(ev['scenarios'][0]['passed'], ev['scenarios'])
        self.assertFalse(port_in_use(self.port))
        self.assertEqual(s['changedPaths'], ['index.html'])

    def test_browser_failure_blocks_visual_work(self):
        rt = json.loads((self.repo / '.designflow/runtime.json').read_text())
        rt['devCommand'] = [PY, '-c', 'import sys; sys.exit(3)']
        (self.repo / '.designflow/runtime.json').write_text(json.dumps(rt))
        subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qam', 'broken dev'], cwd=self.repo, check=True)
        spec = {'plan': [make_plan('LIGHTWEIGHT', visual=True)], 'review': [make_review()], 'claude': [{}]}
        r, s, _ = self.design('Adjust the hero copy spacing', spec=spec)
        self.assertEqual(s['verdict'], 'BLOCKED')
        self.assertTrue(any('screenshots' in x or 'browser' in x for x in s['rounds'][0]['reasons']), s['rounds'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
