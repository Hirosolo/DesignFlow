# DesignFlow

**One command that takes a UI/UX request from idea to verified implementation, using two AI coding agents that check each other.**

```powershell
design "Make the coffee collection easier to browse on mobile"
```

<p align="center"><img src="docs/images/architecture.svg" alt="DesignFlow architecture: CLI on top, orchestrator with classifier, knowledge loader, skill selector, pipeline, agent isolation, worktree manager, dev server and headless browser runner; Codex, Claude Code and Chromium outside; your project at the bottom" width="100%"></p>

DesignFlow is a local orchestrator for Windows that coordinates two command-line coding agents:

- **OpenAI Codex CLI** plays product designer, art director and independent reviewer.
- **Anthropic Claude Code** plays implementation engineer.

DesignFlow runs the process between them. It loads the project's knowledge, writes a frozen design contract and builds it in an isolated Git worktree. Then it tests the result in a headless browser, has the work reviewed against real screenshots, and loops back for fixes until the work passes or a limit is reached. Your own checkout is never modified until you approve the change.

It uses the subscriptions you already have (ChatGPT for Codex, Claude for Claude Code), not paid API keys.

---

## Contents

1. [The problem](#1-the-problem)
2. [How DesignFlow solves it](#2-how-designflow-solves-it)
3. [Architecture](#3-architecture)
4. [Workflows](#4-workflows)
5. [Requirements](#5-requirements)
6. [Installation](#6-installation)
7. [Setting up a project](#7-setting-up-a-project)
8. [Everyday use](#8-everyday-use)
9. [Reading the results and applying changes](#9-reading-the-results-and-applying-changes)
10. [What gets verified](#10-what-gets-verified)
11. [Configuration](#11-configuration)
12. [Important notices](#12-important-notices)
13. [Troubleshooting](#13-troubleshooting)
14. [FAQ](#14-faq)
15. [Repository layout](#15-repository-layout)
16. [Project status](#16-project-status)

---

## 1. The problem

AI agents write front-end code quickly, but on design work they fail in four predictable ways:

| # | Problem | What it looks like |
|---|---|---|
| 1 | **No product understanding** | The agent doesn't know what the site is for, who uses it or what visitors must understand or do, so it can't decide what belongs on the page. The result can look attractive and still be wrong for the product. |
| 2 | **No real grasp of the style** | Words like "premium", "cinematic" or "retro" become surface clichés (a gradient, a big font) because nothing turns them into rules for typography, spacing, colour, light, composition or motion. |
| 3 | **No real verification** | "It compiles" counts as done. Nobody checks whether the page communicates the right information, matches the style, works on a phone, can be used with a keyboard, or animates smoothly. |
| 4 | **No professional standards** | Usability heuristics, visual hierarchy, accessibility (WCAG), responsive behaviour, interaction states and performance are applied inconsistently or not at all. |

There are also practical problems when you try to automate this yourself:

- You end up as the go-between, copying specs from one agent to another and re-explaining the project every session.
- An agent that reviews its own work tends to approve it.
- Agents with browser or "computer use" tools may take over your desktop or personal browser to "check" a page.
- Long agent sessions waste tokens on duplicated instructions and unrelated context.

## 2. How DesignFlow solves it

DesignFlow treats design work like a small studio would: brief → spec → build → QA → review → fix.

| Problem | Method |
|---|---|
| **1. Product understanding** | Each project keeps shared, persistent **project knowledge** in its own repository: `PRODUCT.md` (purpose, audience, goals), `DESIGN.md` (style rules), and a `.designflow/` folder covering architecture, UX, motion, decisions and QA. Both agents read the same files. Before any code is written, Codex must state the product intent and say which statements are confirmed facts and which are assumptions. |
| **2. Style** | Codex turns the requested aesthetic into a **design contract**: concrete rules for type scale, spacing, colour roles, composition and motion timing, plus acceptance criteria. The contract is **frozen** (SHA-256 checked every round). Claude must implement it and may not quietly water it down. |
| **3. Verification** | DesignFlow **collects evidence itself** in a headless browser: screenshots on desktop, tablet and mobile, keyboard navigation, accessibility scans, reduced-motion and no-WebGL fallbacks, scroll and animation traces, Lighthouse, and project-specific interaction scenarios. Codex then **reviews the evidence independently** and never sees Claude's own report. |
| **4. Professional standards** | Curated **skills** (professional UI design, design validation, accessibility review, motion design, project knowledge management) are loaded **only when relevant** to the task, so a backend bug fix never gets animation instructions. |
| Go-between work | A **single command** runs the whole pipeline. You only step in to approve a plan (optional) and to apply the result. |
| Self-approval | **Separation of roles.** Codex plans and reviews, Claude builds. DesignFlow, not the reviewer, computes the final verdict from per-criterion results, so a required criterion that failed or has no evidence can never pass. |
| Desktop takeover | **Enforced isolation.** The browser is always headless Playwright Chromium in isolated contexts. Codex runs with your plugins and MCP tools switched off for that call. Its event log is audited, and any tool call or browser launch stops the run. Claude only gets file tools. |
| Token waste | **Selective context.** Only the workflow-relevant knowledge files and skills are sent, under a size budget. Instructions that each CLI already loads natively are not sent again. |

## 3. Architecture

### 3.1 The pipeline

<p align="center"><img src="docs/images/pipeline.svg" alt="One run: Pre-flight, Context, Plan, Freeze, Build, Checks, Shoot, Review, Verdict, with a REVISE loop back to Build and PASS, REVISE or BLOCKED outcomes" width="100%"></p>

| Station | Who | What happens |
|---|---|---|
| **Pre-flight · Context** | DesignFlow | Pre-flight checks, then loads only the project knowledge and skills this task needs |
| **Plan** | Codex (read-only) | Product intent, art direction, acceptance criteria, validation plan and browser scenarios. Stops early only for a real decision it needs from you |
| **Freeze** | DesignFlow | The plan becomes the contract (`plan.json` + SHA-256) and gets an isolated Git worktree |
| **Build** | Claude Code | Implements the contract in the worktree. Skipped for AUDIT |
| **Checks** | DesignFlow | Your project's checks (typecheck, lint, build, test) and guards (protected paths, contract integrity) |
| **Shoot** | Headless browser | Screenshots, keyboard, accessibility, reduced motion, WebGL fallback, motion traces, Lighthouse, scenarios |
| **Review** | Codex (read-only) | Judges every criterion against the evidence only |
| **Verdict** | DesignFlow | Computes PASS / REVISE / BLOCKED from the results. REVISE loops back to Build while rounds remain |

### 3.2 Safety model

<p align="center"><img src="docs/images/safety.svg" alt="Safety model: agents work in a sealed worktree, browser is invisible, changes reach your project only via design --apply" width="100%"></p>

### 3.3 Message sequence

<details>
<summary>Show the detailed sequence of one run</summary>

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "15px", "actorBkg": "#e0e7ff", "actorTextColor": "#1e1b4b", "actorBorder": "#6366f1", "actorLineColor": "#94a3b8", "signalColor": "#475569", "signalTextColor": "#0f172a", "noteBkgColor": "#fef9c3", "noteBorderColor": "#eab308", "labelBoxBkgColor": "#dbeafe", "labelBoxBorderColor": "#3b82f6", "loopTextColor": "#1e3a8a", "activationBkgColor": "#dbeafe", "activationBorderColor": "#3b82f6"}, "sequence": {"mirrorActors": false, "messageAlign": "center", "actorMargin": 70}}}%%
sequenceDiagram
    autonumber
    actor You
    participant DF as ⚙️ DesignFlow
    participant CX as 🎨 Codex · read-only
    participant CL as 🛠️ Claude Code
    participant BR as 📸 Headless browser

    You->>DF: design "task"
    rect rgba(22, 163, 74, 0.08)
        DF->>CX: request + selected knowledge + skills
        CX-->>DF: plan.json · contract, criteria, test plan
    end
    Note over DF: freeze contract · create worktree
    loop up to N rounds
        rect rgba(234, 88, 12, 0.08)
            DF->>CL: frozen contract (+ previous findings)
            CL-->>DF: edits in the worktree
        end
        Note over DF: run project checks
        rect rgba(147, 51, 234, 0.08)
            DF->>BR: viewports · keyboard · a11y · motion · scenarios
            BR-->>DF: browser.json + screenshots
        end
        rect rgba(22, 163, 74, 0.08)
            DF->>CX: contract + evidence (never Claude's report)
            CX-->>DF: per-criterion PASS / FAIL / UNVERIFIED
        end
        Note over DF: compute verdict · stop or fix again
    end
    DF-->>You: verdict · REPORT.md · changes.patch
    You->>DF: design --apply <run> (optional, you confirm)
```

</details>

### 3.4 Trust boundaries

| Actor | Can read | Can write | Can run | Cannot |
|---|---|---|---|---|
| Codex (plan/review) | repository, attached images | nothing (read-only sandbox) | read-only shell | use MCP/plugins, web search, browsers, sub-agents (audited) |
| Claude (implement) | the worktree | the worktree, except protected paths | nothing (no shell) | use MCP, web, hooks; read secret files; touch the original checkout |
| Browser runner | the local preview only | `runs/<id>/` | Playwright Chromium, headless | launch Edge/Chrome, navigate off the preview origin |
| DesignFlow | everything above | `runs/`, `worktrees/` | commands listed in `runtime.json` | commit, push, merge or deploy |

## 4. Workflows

DesignFlow first classifies your request from its wording. Codex then confirms or changes the classification, with two exceptions: a request that says *not to modify anything* is always an AUDIT, and `--workflow` overrides everything. If Codex moves a task up to a bigger workflow, the plan is redone once with the right context.

| Workflow | Use it for | What happens | Typical agent calls |
|---|---|---|---|
| **FULL** | New sites, redesigns, new interfaces, visual identity, major UX changes | Full discovery and art direction → implement → checks → browser on 3 viewports, keyboard, a11y, Lighthouse and motion → review | 1 + 2 per round |
| **LIGHTWEIGHT** | Typography, spacing, a component, icons, small animation tweaks | Focused contract that reuses existing design rules → implement → checks → browser (desktop and mobile) → review | 1 + 2 per round |
| **AUDIT** | Quality, UX, accessibility, responsive or readiness reviews | Plan what to check → checks → browser → review. **Claude is never called and nothing is modified** | 2 |
| **ENGINEERING** | Backend, logic, bug fixes, refactoring, dependencies | Contract → implement → checks → review. Browser evidence only if the UI changes | 1 + 2 per round |

## 5. Requirements

| Requirement | Notes |
|---|---|
| Windows 10/11 with PowerShell 5.1+ | Development and testing were done on Windows. The Python core is cross-platform, but the installer and `design` command target PowerShell |
| Git | Worktree isolation requires the project to be a Git repository |
| Python 3.11+ | Installed into a private `.venv` (only dependency: `jsonschema`) |
| Node.js 22+ | For the browser runner (Playwright, axe-core, Lighthouse) |
| Codex CLI **0.177.0+** | `npm i -g @openai/codex`, then `codex login` with your **ChatGPT** account |
| Claude Code CLI | Signed in with your **Claude** subscription |
| Disk | ~400 MB for Chromium and node modules, plus one worktree per run |

## 6. Installation

```powershell
# 1. Get the code (any folder works; C:\tools\designflow is used in examples)
git clone https://github.com/Hirosolo/DesignFlow.git C:\tools\designflow
cd C:\tools\designflow

# 2. Install (safe to re-run after updates or a Windows reinstall)
powershell -ExecutionPolicy Bypass -File .\install.ps1

# 3. Open a NEW PowerShell window, then check everything (uses no model quota)
design --doctor
design --selftest
```

`install.ps1` does the following:

1. Creates `.venv` and installs the Python dependencies.
2. Installs the browser tools and Playwright's own Chromium. Your installed browsers are never used.
3. Copies the DesignFlow skills to `~/.agents/skills`.
4. Adds the DesignFlow instruction blocks to `~/.codex/AGENTS.md` and `~/.claude/CLAUDE.md`, backing up each file first. Your existing content is kept.
5. Adds the `design` function to your PowerShell profile.

Options: `-SkipBrowser`, `-SkipGlobalInstructions`, and `-Force` (which replaces an existing `design` function that the installer didn't create).

Optional: to also record motion videos, run `npx playwright install ffmpeg` inside `browser\`.

## 7. Setting up a project

DesignFlow is only as good as what it knows about your product. This step takes five minutes and matters more than anything else.

### 7.1 Initialise

```powershell
cd D:\code\MyProject
design --init --dry-run   # preview
design --init             # creates only files that don't exist yet; never overwrites
```

This creates, when missing, `.designflow/PROJECT.md` (the knowledge index), `.designflow/project.json`, `.designflow/runtime.json` (commands, detected from `package.json`) and `.designflow/DECISIONS.md`. Review `runtime.json`, then commit.

### 7.2 Write the two files that matter most

**`PRODUCT.md`** answers problem 1, what the site is for:

```markdown
# Product
## Purpose
What this site/app exists to do, in two sentences.
## Audience
Who visits, what they already know, what device they're likely on.
## What visitors must understand
The 3–5 messages someone must leave with.
## What visitors should do
Primary action, secondary actions. What's out of scope (e.g. no checkout yet).
## Sections and why each exists
1. Hero — establishes … so that …
2. …
```

**`DESIGN.md`** answers problem 2, the style as rules rather than adjectives:

```markdown
# Design direction
## Mood in one line
e.g. "1980s editorial print meets cinematic espresso advert"
## Rules
- Type: display serif X at 64–96 px, body sans Y at 17 px / 1.6; tracking −1% on headings
- Colour roles: background #1d1712, text #f4ead8, one accent only for primary actions
- Space: 8 px grid; sections at least 1 viewport tall on desktop
- Light & material: warm directional light from top-left; matte, never glossy
- Motion: 600–900 ms ease-out; nothing loops in the reading area; honour reduced motion
## Do / Don't
- Do: restrained composition, one focal point per screen
- Don't: gradients on text, glassmorphism, emoji labels
## References
Links or files, and what to take from each.
```

Statements in project knowledge should be labelled **Confirmed**, **Observed**, **Proposed** or **Unknown**, so agents know what they may rely on.

### 7.3 `runtime.json`, the only commands DesignFlow may run

```json
{
  "installCommand": ["pnpm", "install", "--frozen-lockfile"],
  "devCommand": ["pnpm", "dev", "--port", "4173"],
  "previewUrl": "http://localhost:4173",
  "checks": { "typecheck": ["pnpm", "run", "typecheck"], "build": ["pnpm", "run", "build"] },
  "protectedPaths": [],
  "approvedSkills": []
}
```

- Commands are arrays, run without a shell.
- If the port is busy, DesignFlow starts the server on a free port. It never tests a server it didn't start.
- `protectedPaths` are paths Claude must never change. `.designflow/runtime.json` and `.designflow/tests.json` are always protected.
- `approvedSkills` opts the project into optional third-party skills (see [Configuration](#11-configuration)).

### 7.4 Optional: project-specific browser scenarios

`.designflow/tests.json` describes interactions that must keep working, and they run on every visual run:

```json
{
  "scenarios": [
    {
      "id": "ROAST-KEYBOARD",
      "route": "/#coffee",
      "viewport": "desktop",
      "description": "Keyboard opens an alternate roast",
      "steps": [
        { "action": "focus", "selector": "#coffee summary:has-text('Between Classes')" },
        { "action": "press", "value": "Enter" },
        { "action": "expect_attribute", "selector": "#coffee details:has(summary:has-text('Between Classes'))", "value": "open" },
        { "action": "screenshot", "value": "roast-open" }
      ]
    }
  ]
}
```

Available actions: `goto`, `click`, `press`, `type`, `hover`, `focus`, `scroll_to`, `scroll_by`, `scroll_fraction`, `wait`, `wait_for`, `expect_visible`, `expect_hidden`, `expect_text`, `expect_attribute`, `expect_focus`, `expect_in_viewport`, `expect_hash`, `screenshot`. Codex can also add task-specific scenarios to each plan.

## 8. Everyday use

Open PowerShell in the project folder and describe the outcome you want:

```powershell
design "Improve the hero section"                                   # LIGHTWEIGHT
design "Redesign this landing page" --rounds 3 --approve-plan       # FULL, approve the plan first
design "Audit accessibility and mobile usability" --rounds 1        # AUDIT, changes nothing
design "Fix the scroll position bug after reload"                   # ENGINEERING
```

You can keep using your computer while it runs. Nothing opens on screen.

### Commands

| Command | Purpose | Uses model quota |
|---|---|---|
| `design "task"` | Run the pipeline (default **2** rounds) | yes |
| `--rounds 1..3` | Maximum implement → review rounds | — |
| `--approve-plan` | Show the contract and wait for your yes | — |
| `--workflow FULL\|LIGHTWEIGHT\|AUDIT\|ENGINEERING` | Force a workflow | — |
| `--allow-dirty` | Run from `HEAD` even if you have uncommitted edits (your edits are left alone) | — |
| `design --doctor` | Check executables, versions, sign-in, isolation, browser and project config | no |
| `design --selftest` | Offline test suite (fake agents plus a real headless browser) | no |
| `design --measure-baseline` | Compare Codex token overhead with and without isolation | 2 tiny calls |
| `design --init [--dry-run]` | Create missing project knowledge files | no |
| `design --runs` | List recent runs | no |
| `design --show RUN` | Print a run's report | no |
| `design --apply RUN` | Apply a run's changes to your working tree (asks you to type `APPLY`) | no |
| `design --discard RUN` | Delete a run's worktree; its evidence is kept | no |

Exit codes: `0` PASS · `2` REVISE (for an audit: issues found) · `3` BLOCKED · `130` cancelled.

### Writing good requests

- **Say the outcome, not the implementation**: "Make the roast levels readable on phones", not "set font-size to 13px".
- **Name the scope** if it's narrow: "only the hero", "without changing the layout".
- **Say what must not change**: "keep the current animation".
- **For reviews, say "report only" or "do not modify"**, which locks the run to AUDIT.
- **For big changes, use `--approve-plan`** and read the criteria before anything is built.

## 9. Reading the results and applying changes

Each run creates `runs\<run-id>\`:

| File | What it is |
|---|---|
| `REPORT.md` | **Start here.** Verdict, the status of each criterion, findings, usage and changed files |
| `plan.json`, `plan.sha256` | The frozen design contract and its checksum |
| `round-N\checks.json`, `check-*.log` | Typecheck, lint, build and test results |
| `round-N\browser\` | Screenshots, `browser.json` (all measurements), motion contact sheets, `lighthouse.json` |
| `round-N\review.json` | Codex's per-criterion review and findings |
| `round-N\*.audit.json` | Audit of Codex events (proof it used no tools it wasn't allowed) |
| `round-N\verdict.json` | How DesignFlow computed the verdict, including any reviewer verdict it overrode |
| `usage.json` | Token usage reported by each CLI |
| `changes.patch` | Everything Claude changed |
| `*.prompt.md` | The exact prompt sent to each agent |

**Verdicts:**

- **PASS**: every required criterion passed with evidence, and all checks succeeded.
- **REVISE**: there are concrete defects. With rounds left, Claude fixes them automatically; otherwise you get the findings. For an AUDIT, REVISE simply means issues were found.
- **BLOCKED**: DesignFlow couldn't proceed or couldn't verify, for example a decision only you can make, missing evidence, a server that won't start, or a policy violation. The report says why.

**Applying:**

```powershell
design --show 20261214-210401-fbb1cb     # read the report
design --apply 20261214-210401-fbb1cb    # checks your repo is clean, test-applies, then asks you to type APPLY
git diff                                  # review
git commit -am "Hero readability (DesignFlow run 20261214-210401-fbb1cb)"
design --discard 20261214-210401-fbb1cb  # remove the worktree
```

DesignFlow never commits, pushes, merges or deploys.

## 10. What gets verified

All checks run in **Playwright's bundled Chromium, headless, in a fresh isolated context**. Viewports are desktop 1440×900, tablet 768×1024 and mobile 390×844.

| Area | Checks |
|---|---|
| Visual | Screenshots at each viewport, scroll checkpoints, full-page captures for short pages, anchor targets |
| Layout | Horizontal overflow (and which elements cause it), clipped text, text under 12 px, touch targets under 44 px |
| Structure | Headings outline, landmarks, `lang`, canvases and video, WebGL usage |
| Accessibility | axe-core (WCAG 2.0/2.1/2.2 A and AA rules) at desktop and mobile |
| Keyboard | Full Tab-order walk, a focus-visibility check per stop (with screenshots), focus traps; keyboard activation of in-page links, `<details>` disclosures and `aria-expanded` buttons |
| Reduced motion | `prefers-reduced-motion` rendering, running animations, idle pixel change |
| Fallbacks | The page rendered with WebGL disabled |
| Motion | Idle frames, normal and fast wheel scrolling forwards and backwards, frame-timing statistics, scroll-position traces, return-to-start comparison, contact sheets (and video if ffmpeg is installed) |
| Runtime health | Console errors, page errors, failed requests, HTTP 4xx/5xx |
| Performance | Lighthouse (performance, accessibility, best practices) for FULL and AUDIT |
| Project behaviour | Your `.designflow/tests.json` scenarios and the plan's scenarios |
| Code | Your `runtime.json` checks (typecheck, lint, build, test) |

**Verdict rules (enforced by code, not by the reviewer):**

- A criterion the review leaves out counts as **UNVERIFIED**.
- PASS without written evidence counts as **UNVERIFIED**.
- The reviewer can't mark an applicable criterion "not applicable".
- Any required criterion that **FAILs** gives **REVISE**. Any that stays **UNVERIFIED** gives **BLOCKED**, because more rounds can't create missing evidence.
- Failed checks, missing screenshots or a reviewer REVISE all prevent PASS.

## 11. Configuration

Global settings live in `config.json` next to `install.ps1`. Copy `config.example.json` and keep only what you change; anything you leave out uses the default.

| Key | Default | Purpose |
|---|---|---|
| `executables.codex` / `.claude` | auto (from PATH) | Pin an exact binary, e.g. a specific `codex.exe` |
| `minVersions.codex` | `0.177.0` | Older Codex builds are rejected |
| `codex.model` | your Codex config | Force a model |
| `codex.reasoning.plan` / `.review` | low…high per workflow | Reasoning effort per stage |
| `codex.extraOverrides` | notify/hooks/web search off | Extra `-c` overrides for every Codex call |
| `claude.tools` | `Read,Glob,Grep,Edit,Write` | Tools Claude may use |
| `claude.maxTurns` | 120 | Turn cap per implementation |
| `limits.maxRounds` / `maxAgentCalls` | 3 / 9 | Hard caps per run |
| `browser.lighthouse` | `auto` | `on`, `off` or `auto` (FULL and AUDIT) |
| `browser.maxReviewImages` | 20 | Screenshots attached to the review |
| `context.perFileChars` / `totalChars` | 12 000 / 40 000 | Knowledge budget per run |

**Skills.** Built-in skills are chosen automatically by workflow, agent role and request wording; see `skills/SKILL-POLICY.md`. Optional third-party skills listed in `skills/registry.json` (for example `impeccable` or `unslop`) load only when a project lists them in `runtime.json` → `approvedSkills` **and** the request matches the skill's trigger words. Read a skill's `SKILL.md` before approving it.

## 12. Important notices

- **Your original checkout is never edited.** All work happens in `worktrees\<run-id>`. Changes reach your project only through `design --apply`, which asks you to type `APPLY`.
- **Commit or stash your own edits first.** DesignFlow refuses to start on a dirty tree unless you pass `--allow-dirty`, in which case it works from `HEAD` and leaves your edits alone.
- **Your desktop is never used.** No mouse, keyboard, screenshots of your screen, or personal browser. A policy violation stops the run.
- **Subscriptions, not API keys.** DesignFlow strips `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and similar variables from agent processes so they can't switch to paid API billing. Whether heavy use hits plan limits or extra paid usage depends on your account settings, which DesignFlow doesn't change. Token counts per run are in `usage.json`. Claude's `total_cost_usd` is an API-equivalent estimate printed by the CLI, not a charge.
- **Secrets.** Claude is denied access to `.env`, keys and credential files. Keep secrets out of project knowledge, prompts and command lines.
- **Trusted repositories only.** `runtime.json` commands run on your machine, so only use DesignFlow on projects you trust.
- **Automated checks are not certification.** axe-core covers part of WCAG. Headless Chromium uses software WebGL, so motion timings and Lighthouse numbers are indicative. Check important work on real devices.
- **Project knowledge is per project.** Nothing project-specific is stored in this repository, so one project's art direction never leaks into another.
- **Keep this repository private** if your `skills/registry.json` or `config.json` contain personal paths.

## 13. Troubleshooting

Start with `design --doctor`. It checks everything without using any model quota.

| Symptom | Cause / fix |
|---|---|
| `design` is not recognised | Open a **new** PowerShell window after installing, or re-run `install.ps1` |
| `No usable codex executable … version < required` | Update Codex (`npm i -g @openai/codex`) or pin a binary in `config.json` → `executables.codex`. Doctor lists every `codex` on PATH with its version |
| `model … not supported when using Codex with a ChatGPT account` | An old CLI or a model your plan can't use. Update Codex or set `codex.model` |
| `No working pnpm matching the pinned version` | Run `corepack enable`, or install the pnpm version pinned in `package.json` |
| `Working tree has uncommitted changes` | Commit or stash, or use `--allow-dirty` |
| `Planning found execution blockers` | Codex needs a decision from you. Answer it in `PRODUCT.md`/`DESIGN.md` or in the request, then re-run |
| `POLICY: Codex … used forbidden capabilities` | A plugin or MCP tool was still active. See `*.audit.json` and the doctor's isolation section |
| `Port … already in use` | Something else is serving the port. Stop it, or use `{port}` in `devCommand` |
| BLOCKED, `mandatory criteria unverified` | The evidence couldn't be collected. Check `browser.json` → `failures`, or add a scenario |
| Dev server never ready | See `round-N\server.log`. The first Next.js compile can be slow; raise `server.readyTimeoutSec` |
| Doctor reports Codex override warnings | Remove the unrecognised entry from `codex.extraOverrides` |

## 14. FAQ

**Does it only do design?** No. ENGINEERING runs handle backend work, bug fixes and refactoring with the same plan → implement → check → review loop, minus the design skills. They include browser checks only when the UI changes.

**Why two different agents?** Independence. The agent that designs and reviews isn't the one that builds, so the review isn't self-assessment, and the spec can't drift to suit whatever is easier to build.

**Can I use only one agent?** Not at the moment. The role split is the core of the method.

**Can it work on a project without a design yet?** Yes. Run `design --init`, write `PRODUCT.md`, then run a FULL task such as "Create the visual direction and landing page for …". Codex will propose an art direction, recorded as *proposed* until you approve it.

**How much does a run use?** AUDIT uses 2 agent calls. Other workflows use 1 planning call plus 2 calls per round. Each run is capped at 9 calls. Use `--rounds 1` while exploring.

**Does it work on macOS or Linux?** The Python and Node parts are cross-platform and the test suite runs on Linux. The installer and the `design` command are written for Windows PowerShell.

## 15. Repository layout

```text
DesignFlow/
├── install.ps1                 # installer (idempotent)
├── requirements.txt
├── config.example.json         # copy to config.json to customise
├── README.md                   # this document
├── USER-GUIDE.md               # condensed reference
├── VERIFICATION-RECORD.md      # what was tested, how, and what is still unverified
├── src/
│   ├── main.py                 # entry point used by the `design` command
│   └── designflow/
│       ├── cli.py              # commands: run, doctor, init, apply, …
│       ├── orchestrator.py     # the pipeline and remediation loop
│       ├── agents.py           # Codex/Claude invocation, isolation, event audit
│       ├── verdict.py          # verdict rules (pure, unit-tested)
│       ├── schemas.py          # plan / review structured-output schemas
│       ├── classify.py         # local workflow pre-classification
│       ├── knowledge.py        # project knowledge discovery, selection, init
│       ├── skills.py           # task-dependent skill selection
│       ├── browser.py          # builds browser test requests
│       ├── server.py           # dev server lifecycle
│       ├── gitops.py           # worktrees, locks, patches
│       ├── executables.py      # deterministic codex/claude/pnpm resolution
│       ├── config.py           # defaults + runtime.json validation
│       └── util.py             # process handling, cleanup, redaction
├── browser/
│   ├── capture.cjs             # headless Playwright evidence runner
│   └── lighthouse.mjs          # headless Lighthouse
├── docs/images/                # README illustrations (SVG)
├── prompts/                    # role and stage prompts
├── skills/                     # built-in skills, policy, optional registry
├── schemas/                    # reference copies of the JSON schemas
├── templates/                  # project knowledge templates
├── scripts/verify-live.ps1     # guided live verification on your machine
└── tests/                      # offline suite: fake agents + fixture site
```

Created at run time and ignored by Git: `.venv/`, `browser/node_modules/`, `runs/`, `worktrees/`, `logs/`, `backups/`, `config.json`.

## 16. Project status

- **Verified:** the offline suite (`design --selftest`, 26 tests) covers every workflow, invalid output, policy violations, remediation, the round limit, cancellation and cleanup, protected paths, contract tampering, the dirty-tree guard, apply/discard and the headless browser modules. It runs with fake agents, real Git and real headless Chromium.
- **Still to confirm on each new machine:** real Codex and Claude runs, and Windows-specific process handling. Run `scripts\verify-live.ps1`, which asks before every step that uses your subscription.

See `VERIFICATION-RECORD.md` for details.
