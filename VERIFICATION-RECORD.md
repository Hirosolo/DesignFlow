# DesignFlow implementation and verification record

## 2026-12-14: repair of runtime v1 → v2 (Steps 19–21 groundwork)

Performed by Claude. File access to `C:\tools\designflow` and `D:\code\OpenCoffee`, read-only access to
`~/.codex`, `~/.agents` and the npm launchers. **No Windows executables could be run in this session.** Codex,
Claude, pnpm, PowerShell and `design` were not executed on the Windows machine. Every "verified" item below was
run in a Linux test environment against copies of these files. Items that need the Windows machine are listed
under *Not yet verified*.

Backups taken before any change: `backups\20261214-2130-pre-repair\` (runtime sources, prompts, skills,
templates, browser `node_modules`, OpenCoffee knowledge files). The original `designflow-runtime.zip` was left
untouched.

### Problems found and root causes

| # | Problem | Root cause (evidence) |
|---|---|---|
| A | `gpt-6.2-sol not supported` in run `20261214-205913-5ff5c2` | That run used npm `codex.CMD` **0.159.3**. `shutil.which('codex')` returned the `.CMD` shim, which also routes every argument through cmd.exe. The npm package is now 0.177.4, the version that worked |
| B | pnpm launcher inconsistency | `pnpm.cmd` → `node_modules\pnpm\pnpm.exe` (standalone 12.4.2, reinstalled 13:54). `.cmd` shims were executed via `shutil.which`, with no version check or Corepack fallback |
| C | Planning stopped on "blockers" that were really untested items | A single `blockers` field plus a prompt saying "identify missing critical information in blockers". Codex listed tests it could not do itself. The runtime aborted on any blocker |
| D | **Codex controlled your desktop browser during planning** | Run `20261214-210401-fbb1cb` log: Codex loaded `computer-use` SKILL.md, made ~60 `mcp: cua_repl/js` calls and "reviewed the preview in Edge at 1528×732…". `--sandbox read-only` does not disable plugins or MCP. Your config enables `computer-use`, `unified-computer-use`, `browser`, `chrome` plugins plus `node_repl` and `chrome-devtools` MCP servers, and `notify` launches `codex-computer-use.exe` |
| E | Browser coverage gaps | v1 runner: viewport screenshots, `window.scrollTo` checkpoints (bypass Lenis), one Tab press, axe only. No scenarios, reduced motion, WebGL fallback, wheel/fast/reverse motion or Lighthouse. Any run with more than 24 screenshots was hard-failed |
| F | Context and token bloat | `~/.codex/AGENTS.md` already embeds the DesignFlow role and project-knowledge protocol, and v1 pasted them again with 3 skills and up to 16 KB per knowledge file. Codex then re-read all 5 skills from disk (log line 1115). The global "local routing" block tells Codex to delegate to sub-agents. About 12 plugins, 3 MCP servers and Ponytail hooks load into every call. The 23,391-token "OK" figure could not be re-measured here; use `design --measure-baseline` |
| G | Stale OpenCoffee knowledge | `PROJECT.md` "Not a Git repository", `project.json` `"git": false`, `DECISIONS.md` proposed "Initialize Git" |
| H | Ponytail hook warnings | Codex 0.159.3 does not recognise `trusted_content_hash`. The 0.177.4 log shows no such warning, so it is irrelevant once 0.177+ is used. Config not modified |
| – | Other defects | Timeouts killed only the `.CMD` process and left the `node`/`codex.exe` children running. No cancellation handling. No worktree lock. AUDIT runs relied on Codex obeying the no-edit instruction. Plan routes were absolute URLs, which v1 rejected as "Invalid route". `schemas\` was empty (schemas were inline) |

### Changes

- `src/main.py` is now a thin entry point. The runtime lives in `src/designflow/`: `cli`, `orchestrator`, `agents`, `executables`, `config`, `schemas`, `verdict`, `knowledge`, `skills`, `classify`, `gitops`, `server`, `browser`, `util`.
- Executable resolution: config path → PATH, unwrapping `.cmd/.ps1` shims to their `.exe` or JS entry (no cmd.exe), with a minimum Codex version. pnpm must match the pinned `packageManager` version, falling back to `corepack pnpm`.
- Codex isolation: per-call `-c` overrides disable every plugin and MCP server in `config.toml`, plus `notify`, hooks and web search. `codex exec --json` events are audited, and an MCP call, web search, file change or browser-launch command stops the run as a POLICY violation. Your `config.toml` is unchanged.
- Claude isolation: file tools only, `--strict-mcp-config` with an empty config, `disableAllHooks`, deny rules for secret files and shell/web tools, `--max-turns`.
- Schemas: `execution_blockers` (each must state what is needed from the user) are now separate from `assumptions`, `open_questions` and `knowledge_gaps`. Criteria carry priority, category, verification methods and applicability, and there is a structured validation plan with browser scenarios. The review has per-criterion PASS/FAIL/UNVERIFIED/NOT_APPLICABLE.
- Verdict computed by the runtime: a reviewer PASS is overridden when criteria are missing, evidence is empty, mandatory items FAIL or are UNVERIFIED, checks fail or screenshots are missing.
- One retry for invalid plan output. One re-plan when Codex escalates the workflow. A cap on agent calls. Bounded rounds.
- AUDIT: Claude is never invoked, and any source change in the worktree stops the run.
- Worktree lock; protected paths (always `.designflow/runtime.json` and `.designflow/tests.json`); a contract SHA-256 check every round; the original repo's HEAD and status are compared before and after; patch export plus `--apply` (typed confirmation, working tree only) and `--discard`.
- Process-tree cleanup on timeout and Ctrl+C (`taskkill /T` on Windows). Dev server on a verified free port. `BROWSER=none`.
- Context: native AGENTS.md/CLAUDE.md are not re-sent, and global blocks are deduplicated. Knowledge is selected per workflow within a budget, with staleness hints. Skills are selected per workflow, role and request.
- `browser/capture.cjs` was rewritten (headless-only guard, isolated contexts, off-origin navigation guard, the modules listed in USER-GUIDE). `browser/lighthouse.mjs` is new.
- Prompts: new `stage-plan.md`, `stage-review.md`, `stage-implement.md`. `skills/SKILL-POLICY.md` and `skills/registry.json` were updated (triggers added).
- New: `USER-GUIDE.md`, this record, `scripts/verify-live.ps1`, `tests/` (suite, fakes, fixture site).
- OpenCoffee: Git facts corrected in `.designflow/PROJECT.md`, `project.json` and `DECISIONS.md`. Added `.designflow/tests.json` with 5 scenarios. No application source was touched.

### Verified (Linux, Python 3.13, Node 22, Playwright 1.66 with Chromium 158 headless, real Git)

`design --selftest`: **26 tests, all passed** (95 s).

- Unit: classification of the brief's example requests; all verdict rules; plan semantic validation; route normalisation; Codex override generation from a config.toml like yours; event audit (MCP call, Edge launch, usage, text fallback); `.cmd` shim unwrapping using your real `codex.cmd`/`pnpm.cmd` layout; knowledge init (no overwrite, no duplicate PRODUCT.md, no OpenCoffee aesthetic leakage, stale hints); skill selection; scenario validation.
- End-to-end with fake Codex/Claude and real Git worktrees: planning blockers stop the run before any worktree exists; untested items are not treated as blockers; invalid output is retried once, then BLOCKED; an MCP call in Codex output gives a POLICY block; a CLI crash comes with a doctor hint; remediation (REVISE → feedback → PASS); max-round termination; protected paths; implementation failure; contract tampering; the agent-call cap; dirty-tree refusal and `--allow-dirty` keeping your edits; apply only after a typed confirmation, then discard; Ctrl+C gives CANCELLED and kills the implementer's process tree; AUDIT in headless Chromium with no Claude call, no changes, and the dev server stopped; LIGHTWEIGHT with a keyboard scenario passing; a dev server that fails gives BLOCKED for visual work. In every run the original repository was preserved.
- Browser runner against the fixture site: invisible focus detected; keyboard activation of anchors, `<details>` and `aria-expanded` buttons; reduced motion (no idle change); WebGL-disabled fallback; motion phases with frame timing and contact sheets; failing scenarios produce screenshots. Lighthouse ran headless against the fixture.
- OpenCoffee `tests.json` passes scenario validation. Its selectors were taken from `app/page.tsx` but **not executed** against the running site.

### Not yet verified (needs your Windows machine: run `scripts\verify-live.ps1`)

- `design --doctor` on Windows: executable selection, `codex login status`, the effect of the overrides in `codex mcp list`, and Claude flag support.
- Python 3.14 / Windows specifics: `taskkill` tree cleanup, `CREATE_NO_WINDOW`, path handling.
- Real Codex and Claude runs: AUDIT, LIGHTWEIGHT, ENGINEERING and FULL on OpenCoffee. Plugin isolation in practice. Token reduction (`design --measure-baseline`).
- pnpm/Corepack selection, `pnpm install` in a worktree, and Next.js dev server startup.
- OpenCoffee scenarios, reduced motion, WebGL fallback and motion trace on the real site. Lighthouse with your Playwright Chromium install.
