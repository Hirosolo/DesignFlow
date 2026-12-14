# DesignFlow

Global UX/UI + engineering automation: Codex plans and reviews, Claude Code implements, a headless browser verifies.

```powershell
design "Improve the hero section"
```

## Install on a fresh Windows machine

Prerequisites: Git, Python 3.11+, Node.js 22+, Codex CLI (`npm i -g @openai/codex`, then `codex login` with ChatGPT),
Claude Code CLI (signed in with your Claude subscription).

```powershell
git clone <your-repo-url> C:\tools\designflow
cd C:\tools\designflow
powershell -ExecutionPolicy Bypass -File .\install.ps1
# open a new PowerShell window, then:
design --doctor
```

`install.ps1` is safe to re-run. It creates `.venv`, installs browser test dependencies and headless Chromium,
installs the DesignFlow skills into `~/.agents/skills`, adds the DesignFlow blocks to `~/.codex/AGENTS.md` and
`~/.claude/CLAUDE.md` (backing them up first), and adds the `design` command to your PowerShell profile.

Full usage: [USER-GUIDE.md](USER-GUIDE.md). Verification history: [VERIFICATION-RECORD.md](VERIFICATION-RECORD.md).
Project-specific knowledge lives in each project's own `.designflow/` folder, never in this repo.
