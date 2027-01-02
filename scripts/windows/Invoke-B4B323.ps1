# Windows PowerShell 5.1. Offline by default. Each interactive action requires its own invocation.
[CmdletBinding()]
param(
    [ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedCommit,
    [ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedTree,
    [ValidateSet('Offline','Start','Report')]
    [string]$Action = 'Offline'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$stage = 'Source'
$watch = [Diagnostics.Stopwatch]::StartNew()
$reason = 'LOCAL_CHECK'
$exitCode = 4
trap {
    if ($reason -eq 'LOCAL_CHECK' -and $_.Exception.Message -cmatch '^(ORIGIN|BRANCH|HEAD|DIRTY|CONTRACT|CONSOLE_REQUIRED)$') {
        $reason = $_.Exception.Message
    }
    Write-Host ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("7J247IiYIOykkeuLqCDCtyDquLDsobQg7J6Q66OM66W8IOuztOyhtO2VmOqzoCDtkZzsi5zrkJwg64uo6rOE7JmAIOyCrOycoOulvCDtmZXsnbjtlZjshLjsmpQu")))
    if ($reason -match 'CSV|PAIR') { Write-Host 'Check the original matching exports in Downloads or the existing paired paths.' }
    elseif ($reason -match 'SOURCE|COMMIT|ARCHIVE|BRANCH') { Write-Host 'Check pinned source folders and commits. Do not update historical checkouts.' }
    elseif ($reason -match 'B322|B321|B320|B319|B318|MISSING|CHANGED|PARTIAL|CLAIM') { Write-Host 'Check original installation, seals, result and both journals. Never recreate the one-use anchor.' }
    Write-Host "stage=$stage model=- turn=- tool=- reason=$reason paths=- HTTP=unknown consumed=unknown report=AI-Chem-B4-B3-23 next=inspect_archive_no_retry"
    exit $exitCode
}
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) { $reason = 'PS51'; throw $reason }
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-23-src'
$old = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'
$parent = '6656611e17d5f73b71a204cbc6d5d3b71ddf4074'
$archive = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6-src'
$prior = git --no-optional-locks -C $archive rev-parse HEAD
if ($LASTEXITCODE -or $prior -cne '43c19534d6aafbcfe3d62c6b5b04c578daa3777e') { $reason = 'ARCHIVE_COMMIT'; throw $reason }
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { $reason = 'SOURCE_LOCATION'; throw $reason }
$origin = 'https://github.com/Kohn-Sham-Pople/AI-Chem.git'
foreach ($direction in @('fetch','push')) {
    if ($direction -eq 'fetch') { $url = git -C $source remote get-url --all origin }
    else { $url = git -C $source remote get-url --push --all origin }
    if ($LASTEXITCODE -ne 0 -or @($url).Count -ne 1 -or $url -cne $origin) { throw 'ORIGIN' }
}
$branch = git -C $source symbolic-ref --short HEAD
if ($LASTEXITCODE -or $branch -cne 'codex/phase2-early-ei-c2-b4-b3-23') { throw 'BRANCH' }
$tip = git --no-optional-locks -C $source show -s '--format=%H %P %T' HEAD
if ($LASTEXITCODE) { throw 'HEAD' }
if (!$ExpectedCommit -and !$ExpectedTree) {
    $ExpectedCommit = ($tip -split ' ')[0]
    $ExpectedTree = ($tip -split ' ')[2]
}
if ($tip -cne "$ExpectedCommit $parent $ExpectedTree") { $reason = 'COMMIT'; throw $reason }
$dirty = git --no-optional-locks -C $source status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { $reason = 'DIRTY'; throw $reason }
$contract = 'src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
$blob = git -C $source rev-parse "HEAD:$contract"
if ($LASTEXITCODE -or $blob -cne '94fcd17b451f96b9dec17a6148bd6e4be548bf52') { throw 'CONTRACT' }
$pins = @{
    $contract = '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635'
    'docs/phase_2/ei_c2_b4_b323_policy.json' = '5078fd7b5c787bda6e95842c6505f6b94aa4aae5ed747269a7054f98ceef5cbb'
    'docs/phase_2/ei_c2_b4_b323_policy.md' = '6bb3d5001c25c996d8a5cb06bbdb64378d6bbecabde787c32200abc2c185c998'
    'docs/phase_2/ei_c2_b4_b323_matrix.json' = '660d392298184d5120dfd2202fb3e40a13dcbf7407dc70751b23e6772120f504'
}
foreach ($file in $pins.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $source $file) -Algorithm SHA256).Hash -ne $pins[$file]) {
        $reason = 'DIGEST'
        throw $reason
    }
}
$stage = 'B36Interpreter'
$exe = Join-Path $old 'venv\Scripts\python.exe'
$cfg = Join-Path $old 'venv\pyvenv.cfg'
$sha = [Security.Cryptography.SHA256]::Create()
try {
    [byte[]]$bytes = [IO.File]::ReadAllBytes($exe) + [IO.File]::ReadAllBytes($cfg)
    $pin = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()
} finally { $sha.Dispose() }
if ($pin -cne [IO.File]::ReadAllText((Join-Path $old 'venv.sha256'))) { $reason = 'VENV_CHANGED'; throw $reason }
$entry = Join-Path $PSScriptRoot 's323_cli.py'
$digest = ''
$stages = @('Audit','Verify')
if ($Action -ceq 'Report') { $stages = @('Check') }
if ($Action -ceq 'Start') {
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or [Console]::IsErrorRedirected) {
        throw 'CONSOLE_REQUIRED'
    }
    $stages += 'Start'
}
foreach ($stage in $stages) {
    $reason = 'LOCAL_CHECK'
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $exe
    $start.WorkingDirectory = $source
    $start.Arguments = '-I -S -B -X utf8 "' + $entry + '" ' + $stage + ' ' + $ExpectedCommit + ' ' + $ExpectedTree
    $start.UseShellExecute = $false
    $interactive = $stage -in @('Start','Check')
    if (!$interactive) {
        $start.RedirectStandardInput = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $start.StandardOutputEncoding = [Text.Encoding]::UTF8
    }
    $start.EnvironmentVariables.Clear()
    foreach ($key in @('SystemRoot','PATH','LOCALAPPDATA','USERPROFILE','TEMP','TMP','AICHEM_EXPORT_DIR','AICHEM_USAGE_CSV','AICHEM_COST_CSV','AICHEM_LOCAL_REVIEW','AICHEM_WEEK_USAGE','AICHEM_WEEK_COST','AICHEM_SHIFT_USAGE','AICHEM_SHIFT_COST','AICHEM_SOL_USAGE','AICHEM_SOL_COST')) {
        $v = [Environment]::GetEnvironmentVariable($key)
        if ($v) { $start.EnvironmentVariables[$key] = $v }
    }
    Write-Host "stage=$stage elapsed=$([int]$watch.Elapsed.TotalSeconds)s"
    $proc = [Diagnostics.Process]::Start($start)
    try {
        if ($interactive) {
            [void]$proc.WaitForExit()
            if ($proc.ExitCode -ne 0) { exit $proc.ExitCode }
            continue
        }
        $proc.StandardInput.Close()
        $stdout = $proc.StandardOutput.ReadToEndAsync()
        $stderr = $proc.StandardError.ReadToEndAsync()
        while (!$proc.WaitForExit(15000)) {
            Write-Host "stage=$stage elapsed=$([int]$watch.Elapsed.TotalSeconds)s"
        }
        $message = $stdout.Result.Trim()
        if ($proc.ExitCode -ne 0 -or $stderr.Result) {
            if ($proc.ExitCode -ne 0) { $exitCode = $proc.ExitCode }
            if ($message -cmatch '^[A-Za-z0-9_]{1,64}$') { $reason = $message }
            if ($stderr.Result.Trim() -cmatch '^(HISTORICAL_SOURCE|ISOLATION_REQUIRED)$') { $reason = $stderr.Result.Trim() }
            throw $reason
        }
        if ($message -cnotmatch ('^' + $stage + ' .* SHA256=[0-9a-f]{64}$')) { $reason = 'RESULT'; throw $reason }
        $reported = $message.Substring($message.Length - 64)
        if ($digest -and $digest -cne $reported) { $reason = 'REPORT_CHANGED'; throw $reason }
        $digest = $reported
        Write-Host $message
        if ($stage -ceq 'Verify') {
            Write-Host 'B323_OFFLINE=PASS LIVE_DISPATCH=HOLD S5=HOLD RANKING=HOLD'
        }
    } finally { $proc.Dispose() }
}
exit 0
