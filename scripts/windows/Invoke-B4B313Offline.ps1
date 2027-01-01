# Windows PowerShell 5.1. Read-only replay, then independent receipt verification.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedCommit,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedTree,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{64}$')][string]$AuditPin,
    [string]$WeekUsage = '',
    [string]$WeekCost = ''
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$stage = 'Source'
$watch = [Diagnostics.Stopwatch]::StartNew()
$reason = 'LOCAL_CHECK'
trap {
    Write-Host "stage=$stage reason=$reason HOLD next=verify_retained_files_and_rerun_same_block"
    Write-Host ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("7J247IiYIOykkeuLqCDCtyDquLDsobQg7J6Q66OM66W8IOuztOyhtO2VmOqzoCDtkZzsi5zrkJwg64uo6rOE7JmAIOyCrOycoOulvCDtmZXsnbjtlZjshLjsmpQu")))
    exit 4
}
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) { $reason = 'PS51'; throw $reason }
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-13-src'
$old = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'
$parent = 'ae7556a27545e16e9c34273023c975896ebc9f37'
$archive = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6-src'
$prior = git --no-optional-locks -C $archive rev-parse HEAD
if ($LASTEXITCODE -or $prior -cne '43c19534d6aafbcfe3d62c6b5b04c578daa3777e') { $reason = 'ARCHIVE_COMMIT'; throw $reason }
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { $reason = 'SOURCE_LOCATION'; throw $reason }
$tip = git --no-optional-locks -C $source show -s '--format=%H %P %T' HEAD
if ($LASTEXITCODE -or $tip -cne "$ExpectedCommit $parent $ExpectedTree") { $reason = 'COMMIT'; throw $reason }
$dirty = git --no-optional-locks -C $source status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { $reason = 'DIRTY'; throw $reason }
if ([bool]$WeekUsage -ne [bool]$WeekCost) { $reason = 'EXPLICIT_PAIR_REQUIRED'; throw $reason }
$stage = 'B36Interpreter'
$exe = Join-Path $old 'venv\Scripts\python.exe'
$cfg = Join-Path $old 'venv\pyvenv.cfg'
$sha = [Security.Cryptography.SHA256]::Create()
try {
    [byte[]]$bytes = [IO.File]::ReadAllBytes($exe) + [IO.File]::ReadAllBytes($cfg)
    $pin = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()
} finally { $sha.Dispose() }
if ($pin -cne [IO.File]::ReadAllText((Join-Path $old 'venv.sha256'))) { $reason = 'VENV_CHANGED'; throw $reason }
$entry = Join-Path $PSScriptRoot 's313_cli.py'
$digest = ''
foreach ($stage in @('Audit','Verify','Export','Compare')) {
    $reason = 'LOCAL_CHECK'
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $exe
    $start.WorkingDirectory = $source
    $start.Arguments = '-I -S -B -X utf8 "' + $entry + '" ' + $stage + ' ' + $ExpectedCommit + ' ' + $ExpectedTree + ' ' + $AuditPin
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [Text.Encoding]::UTF8
    $start.EnvironmentVariables.Clear()
    foreach ($key in @('SystemRoot','PATH','LOCALAPPDATA','USERPROFILE','TEMP','TMP','AICHEM_EXPORT_DIR','AICHEM_USAGE_CSV','AICHEM_COST_CSV','AICHEM_LOCAL_REVIEW')) {
        $v = [Environment]::GetEnvironmentVariable($key)
        if ($v) { $start.EnvironmentVariables[$key] = $v }
    }
    if ($WeekUsage) {
        $start.EnvironmentVariables['AICHEM_WEEK_USAGE'] = $WeekUsage
        $start.EnvironmentVariables['AICHEM_WEEK_COST'] = $WeekCost
    }
    Write-Host "stage=$stage elapsed=$([int]$watch.Elapsed.TotalSeconds)s"
    $proc = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $proc.StandardOutput.ReadToEndAsync()
        $stderr = $proc.StandardError.ReadToEndAsync()
        while (!$proc.WaitForExit(15000)) {
            Write-Host "stage=$stage elapsed=$([int]$watch.Elapsed.TotalSeconds)s"
        }
        $message = $stdout.Result.Trim()
        if ($proc.ExitCode -ne 0 -or $stderr.Result) {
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
