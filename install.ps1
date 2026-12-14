# DesignFlow installer (Windows PowerShell 5.1+). Idempotent: safe to run again after updates or a reinstall.
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 [-SkipBrowser] [-SkipGlobalInstructions] [-Force]
param([switch]$SkipBrowser, [switch]$SkipGlobalInstructions, [switch]$Force)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
function Info($m) { Write-Host "  $m" }
function Need($cmd, $hint) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "Missing '$cmd'. $hint" }
}

Write-Host 'DesignFlow install' -ForegroundColor Cyan
Need git 'Install Git for Windows.'
Need node 'Install Node.js 22 or newer.'
Need npm 'Install Node.js 22 or newer.'
$pyLauncher = Get-Command py -ErrorAction SilentlyContinue
if (-not $pyLauncher) { Need python 'Install Python 3.11 or newer.' }

# 1. Python environment
$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
  Info 'Creating .venv'
  if ($pyLauncher) { & py -3 -m venv (Join-Path $Root '.venv') } else { & python -m venv (Join-Path $Root '.venv') }
}
& $venvPy -m pip install --quiet --upgrade pip
& $venvPy -m pip install --quiet -r (Join-Path $Root 'requirements.txt')
Info 'Python dependencies OK'

# 2. Headless browser test dependencies (Playwright's own Chromium; never your installed browsers)
if (-not $SkipBrowser) {
  Push-Location (Join-Path $Root 'browser')
  try {
    if (Test-Path 'package-lock.json') { npm ci --no-audit --no-fund } else { npm install --no-audit --no-fund }
    npx playwright install chromium
    Info 'Browser dependencies OK (optional motion video: npx playwright install ffmpeg)'
  } finally { Pop-Location }
}

# 3. Shared skills for both agents
$skillsDst = Join-Path $HOME '.agents\skills'
New-Item -ItemType Directory -Force -Path $skillsDst | Out-Null
Get-ChildItem (Join-Path $Root 'skills') -Directory | ForEach-Object {
  $dst = Join-Path $skillsDst $_.Name
  if (Test-Path $dst) {
    $same = (Get-FileHash (Join-Path $_.FullName 'SKILL.md')).Hash -eq (Get-FileHash (Join-Path $dst 'SKILL.md') -ErrorAction SilentlyContinue).Hash
    if ($same) { return }
    Copy-Item $dst "$dst.bak-$stamp" -Recurse
  }
  Copy-Item $_.FullName $dst -Recurse -Force
  Info "Skill installed: $($_.Name)"
}

# 4. Global agent instructions (marker blocks; existing content is kept and backed up)
function Set-Block($file, $name, $content) {
  $begin = "<!-- ${name}:BEGIN -->"; $end = "<!-- ${name}:END -->"
  $block = "$begin`r`n$($content.Trim())`r`n$end"
  New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
  $text = if (Test-Path $file) { Get-Content $file -Raw -Encoding UTF8 } else { '' }
  if ($null -eq $text) { $text = '' }
  $pattern = [regex]::Escape($begin) + '[\s\S]*?' + [regex]::Escape($end)
  if ($text -match $pattern) {
    $new = [regex]::Replace($text, $pattern, [System.Text.RegularExpressions.MatchEvaluator]{ param($m) $block })
  } else {
    $new = ($text.TrimEnd() + "`r`n`r`n" + $block + "`r`n").TrimStart()
  }
  if ($new -ne $text) {
    if (Test-Path $file) { Copy-Item $file "$file.$stamp.bak" }
    [IO.File]::WriteAllText($file, $new, (New-Object Text.UTF8Encoding($false)))
    Info "Updated $name block in $file"
  }
}
if (-not $SkipGlobalInstructions) {
  $p = Join-Path $Root 'prompts'
  $knowledge = Get-Content (Join-Path $p 'project-knowledge.md') -Raw -Encoding UTF8
  Set-Block (Join-Path $HOME '.codex\AGENTS.md') 'DESIGNFLOW' (Get-Content (Join-Path $p 'codex-role.md') -Raw -Encoding UTF8)
  Set-Block (Join-Path $HOME '.codex\AGENTS.md') 'PROJECT-KNOWLEDGE' $knowledge
  Set-Block (Join-Path $HOME '.claude\CLAUDE.md') 'DESIGNFLOW' (Get-Content (Join-Path $p 'claude-role.md') -Raw -Encoding UTF8)
  Set-Block (Join-Path $HOME '.claude\CLAUDE.md') 'PROJECT-KNOWLEDGE' $knowledge
}

# 5. The `design` command in your PowerShell profile (Windows PowerShell and PowerShell 7 if present)
$fn = @"
# >>> designflow >>>
function design { & '$venvPy' '$(Join-Path $Root 'src\main.py')' @args }
# <<< designflow <<<
"@
$profiles = @($PROFILE.CurrentUserAllHosts)
$ps7 = Join-Path $HOME 'Documents\PowerShell\profile.ps1'
if ((Get-Command pwsh -ErrorAction SilentlyContinue) -and ($profiles -notcontains $ps7)) { $profiles += $ps7 }
foreach ($prof in $profiles) {
  New-Item -ItemType Directory -Force -Path (Split-Path $prof) | Out-Null
  $text = if (Test-Path $prof) { Get-Content $prof -Raw } else { '' }
  if ($null -eq $text) { $text = '' }
  $marker = '(?s)# >>> designflow >>>.*?# <<< designflow <<<'
  if ($text -match $marker) {
    $new = [regex]::Replace($text, $marker, [System.Text.RegularExpressions.MatchEvaluator]{ param($m) $fn.Trim() })
  } elseif ($text -match '(?m)^\s*function\s+design\b' -and -not $Force) {
    Write-Warning "$prof already defines a 'design' function (not managed by this installer). Left unchanged; re-run with -Force to add DesignFlow's."
    continue
  } else {
    $new = ($text.TrimEnd() + "`r`n`r`n" + $fn.Trim() + "`r`n").TrimStart()
  }
  if ($new -ne $text) {
    if (Test-Path $prof) { Copy-Item $prof "$prof.$stamp.bak" }
    Set-Content -Path $prof -Value $new -Encoding UTF8
    Info "design command added to $prof"
  }
}

foreach ($d in 'runs', 'worktrees', 'logs', 'backups') { New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null }
Write-Host "`nDone. Open a NEW PowerShell window and run: design --doctor" -ForegroundColor Green
if (-not (Test-Path (Join-Path $Root 'config.json'))) { Write-Host 'Optional: copy config.example.json to config.json to customise.' }
