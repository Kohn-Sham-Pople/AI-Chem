# Windows PowerShell 5.1. Offline by default. Each interactive action requires its own invocation.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedCommit,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedTree,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{64}$')][string]$AuditPin,
    [ValidateSet('Offline','Preflight','Refresh','Review','Practice','Adopt','Issue','Run','Reconcile','Export','Revoke')]
    [string]$Action = 'Offline'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$stage = 'Source'
$watch = [Diagnostics.Stopwatch]::StartNew()
$reason = 'LOCAL_CHECK'
$exitCode = 4
trap {
    Write-Host "stage=$stage reason=$reason HOLD next=preserve_and_inspect_no_retry"
    Write-Host ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("7J247IiYIOykkeuLqCDCtyDquLDsobQg7J6Q66OM66W8IOuztOyhtO2VmOqzoCDtkZzsi5zrkJwg64uo6rOE7JmAIOyCrOycoOulvCDtmZXsnbjtlZjshLjsmpQu")))
    exit $exitCode
}
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) { $reason = 'PS51'; throw $reason }
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-17-src'
$old = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'
$parent = 'fd3a016ce6638ffbd103a8a5797825d040aa6275'
$archive = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6-src'
$prior = git --no-optional-locks -C $archive rev-parse HEAD
if ($LASTEXITCODE -or $prior -cne '43c19534d6aafbcfe3d62c6b5b04c578daa3777e') { $reason = 'ARCHIVE_COMMIT'; throw $reason }
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { $reason = 'SOURCE_LOCATION'; throw $reason }
$tip = git --no-optional-locks -C $source show -s '--format=%H %P %T' HEAD
if ($LASTEXITCODE -or $tip -cne "$ExpectedCommit $parent $ExpectedTree") { $reason = 'COMMIT'; throw $reason }
$dirty = git --no-optional-locks -C $source status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { $reason = 'DIRTY'; throw $reason }
$policy = Join-Path $source 'docs\phase_2\ei_c2_b4_b317_policy'
if ((Get-FileHash -LiteralPath ($policy + '.json') -Algorithm SHA256).Hash -ne 'c17e2b41b0a81801d99dc71fc15ade6c4b07f6a6653bf1b7e4cce1f182c8a381' -or
    (Get-FileHash -LiteralPath ($policy + '.md') -Algorithm SHA256).Hash -ne 'f0d1ec0eaa12e8bf27300d753da1e87d517850b0ef48623870f7f57e8660d509') {
    $reason = 'POLICY_DIGEST'
    throw $reason
}
$matrix = Join-Path $source 'docs\phase_2\ei_c2_b4_b317_matrix.json'
if ((Get-FileHash -LiteralPath $matrix -Algorithm SHA256).Hash -ne 'f8d176efc0643ae53e2c7b527d22ed43b894fb76654bc9a16a4ec610f07d772a') {
    $reason = 'MATRIX_DIGEST'
    throw $reason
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
$entry = Join-Path $PSScriptRoot 's317_cli.py'
$digest = ''
$stages = @('Audit','Verify','Preflight')
if ($Action -cne 'Offline') { $stages = @($Action) }
foreach ($stage in $stages) {
    $reason = 'LOCAL_CHECK'
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $exe
    $start.WorkingDirectory = $source
    $start.Arguments = '-I -S -B -X utf8 "' + $entry + '" ' + $stage + ' ' + $ExpectedCommit + ' ' + $ExpectedTree + ' ' + $AuditPin
    $start.UseShellExecute = $false
    $interactive = $Action -cne 'Offline'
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
            $proc.WaitForExit()
            if ($proc.ExitCode -ne 0) { $exitCode = $proc.ExitCode; $reason = 'ACTION_STOP'; throw $reason }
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
            throw $reason
        }
        if ($message -cnotmatch ('^' + $stage + ' .* SHA256=[0-9a-f]{64}$')) { $reason = 'RESULT'; throw $reason }
        $reported = $message.Substring($message.Length - 64)
        if ($digest -and $digest -cne $reported) { $reason = 'REPORT_CHANGED'; throw $reason }
        $digest = $reported
        Write-Host $message
    } finally { $proc.Dispose() }
}
if ($Action -ceq 'Offline') { Write-Host 'B317_OFFLINE=PASS LIVE_DISPATCH=HOLD S4_FULL=HOLD R1=HOLD RANKING=HOLD' }
