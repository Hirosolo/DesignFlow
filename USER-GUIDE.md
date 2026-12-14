# DesignFlow user guide

DesignFlow runs one task through two agents, each with a fixed role. **Codex** plans and reviews.
**Claude Code** implements. A **headless browser** collects the evidence. Run it from any Git project:

```powershell
design "Improve the hero section"
```

Codex works out the product and the task, then writes a frozen design contract with acceptance criteria. Claude implements the contract in an isolated Git worktree. DesignFlow then runs the project's checks and tests the result in its own headless Chromium. Codex reviews the screenshots and test data without seeing Claude's report. If the review says REVISE, Claude gets the findings and the run repeats, up to the round limit. Your original checkout is never edited, committed or pushed.

## Requirements

- Windows PowerShell 5.1+, Git, Node.js 22+, Python venv at `C:\tools\designflow\.venv` (with `jsonschema`).
- Codex CLI **0.177.0 or newer**, signed in with ChatGPT (`codex login`). Claude Code CLI signed in with your
  Claude subscription. DesignFlow removes `OPENAI_API_KEY`/`ANTHROPIC_API_KEY`-style variables from the agent
  processes, so they cannot switch to paid API billing.
- Browser deps in `C:\tools\designflow\browser` (Playwright + Chromium, axe-core, Lighthouse). Optional: `npx playwright install ffmpeg`
  there to also record a motion video.

## Commands

| Command | What it does | Uses subscription |
|---|---|---|
| `design "task"` | Full pipeline (default 2 rounds) | yes |
| `design "task" --rounds 3 --approve-plan` | Show the plan and ask before implementing | yes |
| `design "task" --workflow AUDIT` | Force a workflow (FULL, LIGHTWEIGHT, AUDIT, ENGINEERING) | yes |
| `design "task" --allow-dirty` | Run against HEAD even with uncommitted changes (they are left alone) | yes |
| `design --doctor` | Executables, versions, auth, isolation, browser, project config | no |
| `design --selftest` | Offline test suite: fake agents plus the real headless browser | no |
| `design --measure-baseline` | Two tiny Codex calls: token overhead with your config vs. DesignFlow isolation | small |
| `design --init [--dry-run]` | Create missing `.designflow/` files in a project (never overwrites) | no |
| `design --runs` / `--show RUN` | List runs / show a run report | no |
| `design --apply RUN` | Apply a run's patch to your working tree (type `APPLY` to confirm; nothing is committed) | no |
| `design --discard RUN` | Remove a run's worktree (evidence is kept) | no |

Exit codes: 0 PASS, 2 REVISE (for an audit this means issues were found), 3 BLOCKED, 130 cancelled (Ctrl+C).

## Workflows

DesignFlow first guesses the workflow locally from your wording. That guess decides which skills and context the planning call gets. Codex then makes the final classification. Two exceptions: a request that says not to modify anything is always run as AUDIT, and `--workflow` always wins. If Codex moves the task to a bigger workflow (for example LIGHTWEIGHT to FULL), planning runs once more with the right context.

| Workflow | When | What runs |
|---|---|---|
| FULL | new sites, redesigns, new UI, major UX changes | full discovery and contract → Claude → checks → browser (desktop/tablet/mobile, keyboard, a11y, Lighthouse, motion if relevant) → review |
| LIGHTWEIGHT | typography, spacing, small components, minor animation | focused contract that reuses existing design rules → Claude → checks → browser (desktop and mobile) → review |
| AUDIT | quality, UX, accessibility, responsive and readiness reviews | plan of what to check → checks → browser → review. **Claude is never called and no source files change** |
| ENGINEERING | backend, logic, bug fixes, refactors, dependencies | contract → Claude → checks → review. Browser evidence only if the UI changes |

## How skills are selected

See `skills/SKILL-POLICY.md`. Each stage gets only the skills that match the workflow, the agent's role and your request: backend tasks get no motion or design skills. The large third-party skills (`design-taste-frontend`, `impeccable`, `unslop`) load only if a project lists them in `.designflow/runtime.json` under `"approvedSkills"`.

## How project context works

Each project keeps its own knowledge in its own repository, and both agents read the same files:

- `AGENTS.md` / `CLAUDE.md` are loaded natively by Codex and Claude, so DesignFlow does not paste them again.
- `.designflow/PROJECT.md` is the index. DesignFlow sends it plus the knowledge files relevant to the workflow (for example `ARCHITECTURE.md` for ENGINEERING, `DESIGN.md`/`UX.md` for design work, `MOTION.md` only for motion), within a size budget. The rest is listed by path.
- Outdated statements are flagged to the agents (for example "not a Git repository" in a Git repo).
- Implementation rounds update the knowledge files named in the contract, in the worktree, so documentation changes arrive in the same patch as the code. Audits never write files.
- One project's art direction never reaches another: nothing project-specific is stored in `C:\tools\designflow`.

### New project

```powershell
cd D:\code\MyApp
design --init --dry-run    # shows what would be created
design --init              # creates .designflow/PROJECT.md, project.json, runtime.json, DECISIONS.md if missing
# review .designflow/runtime.json (install/dev/check commands), commit, then:
design "Audit accessibility and mobile usability" --rounds 1
```

`runtime.json` lists the only commands DesignFlow will run, as arrays with no shell: `installCommand`, `devCommand`, `previewUrl`, `checks`, `protectedPaths`, `approvedSkills`. If the preview port is busy, DesignFlow starts the dev server on a free port. It never tests a server it did not start.

Optional `.designflow/tests.json` holds project-specific browser scenarios (click, press, type, scroll, expect…). They run on every visual run, and agents cannot edit the file during a run. OpenCoffee's file is an example.

## Verification

All browser testing happens in Playwright's bundled Chromium, **always headless**, with a fresh context per test. Your desktop, mouse, keyboard and personal browsers are never used:

- the runner refuses Edge/Chrome install paths;
- Codex runs with all your plugins (computer-use, browser, chrome…) and MCP servers switched off for that call only;
- every Codex event log is audited, and any MCP tool call, web search or browser launch stops the run as a **policy violation**;
- Claude gets file tools only (no shell, no MCP, hooks disabled).

Evidence collected per run, as relevant: screenshots at three viewports and scroll checkpoints, overflow, clipped and small text, touch targets, headings and landmarks, axe-core, console and network errors, a Tab-order walk with focus-visibility checks and focus crops, keyboard activation of in-page links, disclosures and `aria-expanded` buttons, reduced-motion rendering, a WebGL-disabled fallback, a motion trace (idle frames, normal, fast and reverse wheel scrolling with frame timings and contact sheets), Lighthouse, and your scenarios. The limits are recorded in each `browser.json`: Chromium only, software WebGL, and axe is not a WCAG certification.

The final verdict is computed by DesignFlow, not taken from Codex. Any mandatory criterion that FAILs → REVISE. Any that is UNVERIFIED → BLOCKED (more rounds cannot create missing evidence). Failed checks or missing screenshots also prevent PASS.

## Inspecting a run

`C:\tools\designflow\runs\<run>\` contains `REPORT.md` (read this first), `summary.json`, `plan.json` (the frozen contract), `plan.sha256` and `usage.json`. Each `round-N\` folder holds `implementation.*`, `checks.json` with per-check logs, `browser\` (screenshots, `browser.json`, motion sheets, `lighthouse.json`), `review.json` with `review.audit.json` (Codex event audit), and `verdict.json`. Prompts are saved next to each call as `*.prompt.md`.

## Applying changes safely

1. `design --show <run>`: read the report and the criteria.
2. Optionally open the worktree (`C:\tools\designflow\worktrees\<run>`) and run it yourself.
3. `design --apply <run>`: checks that your repo is clean, does a dry-run apply, then asks you to type `APPLY`. It changes only your working tree; you review with `git diff` and commit yourself.
4. `design --discard <run>` removes the worktree when you are done.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No usable codex executable … version < required` | Update the npm package (`npm i -g @openai/codex`) or set `"executables": {"codex": ["C:\\path\\to\\codex.exe"]}` in `C:\tools\designflow\config.json`. `design --doctor` lists every codex on PATH with its version |
| `model … not supported` | Old CLI or a model your plan cannot use. Run doctor, or set `"codex": {"model": "<model>"}` in `config.json` |
| `No working pnpm matching the pinned version` | DesignFlow tries the pnpm on PATH and then `corepack pnpm`. Run `corepack enable` or install the pinned version |
| `POLICY: Codex … used forbidden capabilities` | A plugin or MCP tool was still active. Check `review.audit.json`/`plan.audit.json` and the doctor isolation section |
| `Port … already in use` | Something else is serving the preview port and no free port could be substituted. Stop it, or use `{port}` in `devCommand` |
| `Working tree has uncommitted changes` | Commit or stash, or use `--allow-dirty` (the run uses HEAD and leaves your edits alone) |
| BLOCKED, `mandatory criteria unverified` | Evidence was missing. Look at `browser.json` → `failures`, add a scenario to `.designflow/tests.json`, or rerun |
| Codex override errors in doctor | Remove the offending entry from `codex.extraOverrides` in `config.json` |

## Managing subscription usage

- Agent calls per run are capped (`limits.maxAgentCalls`, default 9). A typical run makes 1 plan call, plus 1 Claude call and 1 review call per round. AUDIT makes 2 calls in total.
- Reasoning effort is set per workflow and stage (`codex.reasoning` in `config.json`). LIGHTWEIGHT plans at low effort and FULL at high.
- Each run's `usage.json`/`REPORT.md` shows the token counts the CLIs report. Claude's `total_cost_usd` is an API-equivalent estimate printed by the CLI, not a charge. Whether usage counts against plan limits or extra paid usage depends on your account settings, which DesignFlow does not change.
- Use `--rounds 1` for exploratory runs and `--approve-plan` before expensive FULL runs.

## Known limitations

- Codex/Claude CLI flags evolve. `design --doctor` checks the flags DesignFlow relies on; the Claude `--tools` flag falls back to `--allowedTools`/`--disallowedTools` automatically.
- Codex plugin isolation uses per-invocation `-c` overrides. If a future CLI ignores them, the event audit still blocks the run instead of letting a desktop tool act.
- Headless Chromium with software WebGL: motion smoothness and Lighthouse numbers are indicative. Real-device checks remain your call.
- Your hooks in `~/.codex/hooks.json` may still run inside DesignFlow Codex calls if the `features.codex_hooks` override is not recognised by your CLI version (doctor shows Codex warnings).
