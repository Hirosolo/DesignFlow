# DesignFlow live verification (Windows PowerShell 5.1+). Runs sequentially and asks before every step that
# uses your Codex/Claude subscriptions. Nothing is committed; all implementation happens in worktrees.
#   powershell -ExecutionPolicy Bypass -File .\scripts\verify-live.ps1 -Project D:\code\OpenCoffee
param([string]$Project = 'D:\code\OpenCoffee')
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $Root '.venv\Scripts\python.exe'
$main = Join-Path $Root 'src\main.py'
$record = Join-Path $Root 'VERIFICATION-LIVE.md'

function Step($title, [string[]]$designArgs, [switch]$UsesAgents) {
  Write-Host "`n=== $title ===" -ForegroundColor Cyan
  if ($UsesAgents) {
    $a = Read-Host 'This step uses your Codex/Claude subscription. Run it? [y/N]'
    if ($a -ne 'y') { Add-Content $record "- $title : SKIPPED by user"; return }
  }
  Push-Location $Project
  try { & $py $main @designArgs; $code = $LASTEXITCODE } finally { Pop-Location }
  Add-Content $record ("- {0} : exit {1} ({2})" -f $title, $code, (Get-Date -Format s))
}

Add-Content $record "`n## Live verification $(Get-Date -Format s) on $Project"
Step '1. Doctor (no model usage)' @('--doctor')
Step '2. Offline self-test (mocked agents + headless browser)' @('--selftest')
Step '3. AUDIT workflow (Codex only, no file changes)' @('Audit the current landing page for visual quality, art direction, typography, content hierarchy, responsive behavior and UX. Report issues only. Do not modify any files.', '--rounds', '1') -UsesAgents
Step '4. LIGHTWEIGHT workflow (small reversible change, worktree only)' @('Make the roast level labels in the coffee collection easier to read on mobile without changing the layout.', '--rounds', '2') -UsesAgents
Step '5. ENGINEERING workflow (non-visual)' @('Add a short comment to app/coffee/logo.ts explaining what logoPath is used for. Engineering change only.', '--rounds', '1') -UsesAgents
Write-Host "`nDone. Results appended to $record. Inspect runs with: design --runs ; design --show <run>"
Write-Host 'Remove the test worktrees afterwards with: design --discard <run>'
