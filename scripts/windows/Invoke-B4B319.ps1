# Windows PowerShell 5.1. Offline by default. Each interactive action requires its own invocation.
[CmdletBinding()]
param(
    [ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedCommit,
    [ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedTree,
    [ValidatePattern('^[a-f0-9]{64}$')][string]$AuditPin,
    [ValidateSet('Offline','Wizard')]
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
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-19-src'
$old = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'
$parent = '76c34c1c07b8bb68651a3863e7f6ec0bc5ada138'
$archive = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6-src'
$prior = git --no-optional-locks -C $archive rev-parse HEAD
if ($LASTEXITCODE -or $prior -cne '43c19534d6aafbcfe3d62c6b5b04c578daa3777e') { $reason = 'ARCHIVE_COMMIT'; throw $reason }
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { $reason = 'SOURCE_LOCATION'; throw $reason }
$launchPin = $AuditPin
if ($Action -ceq 'Wizard') { $launchPin = 'local' }
elseif (!$launchPin) { throw 'AUDIT_PIN' }
$branch = git -C $source symbolic-ref --short HEAD
if ($LASTEXITCODE -or $branch -cne 'codex/phase2-early-ei-c2-b4-b3-19') { throw 'BRANCH' }
$tip = git --no-optional-locks -C $source show -s '--format=%H %P %T' HEAD
if ($LASTEXITCODE) { throw 'HEAD' }
if ($Action -ceq 'Wizard') {
    $ExpectedCommit = ($tip -split ' ')[0]
    $ExpectedTree = ($tip -split ' ')[2]
}
if ($tip -cne "$ExpectedCommit $parent $ExpectedTree") { $reason = 'COMMIT'; throw $reason }
$dirty = git --no-optional-locks -C $source status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { $reason = 'DIRTY'; throw $reason }
$policy = Join-Path $source 'docs\phase_2\ei_c2_b4_b319_policy'
if ((Get-FileHash -LiteralPath ($policy + '.json') -Algorithm SHA256).Hash -ne 'd592398ea8b69374de2d83e7c9713354bd3de1964fdc19015d5f11f5bfb74b7a' -or
    (Get-FileHash -LiteralPath ($policy + '.md') -Algorithm SHA256).Hash -ne '8a37749fcba171b4bbf42e1a667bd0c69f792ba0d1a3fe704cfd724136d94ca5') {
    $reason = 'POLICY_DIGEST'
    throw $reason
}
$matrix = Join-Path $source 'docs\phase_2\ei_c2_b4_b319_matrix.json'
if ((Get-FileHash -LiteralPath $matrix -Algorithm SHA256).Hash -ne '895875b90a58f542e77e7b51ed66d6c3bf7a5d39c2845098259344d7a6224509') {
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
$entry = Join-Path $PSScriptRoot 's319_cli.py'
$digest = ''
$stages = @('Audit','Verify')
if ($Action -cne 'Offline') { $stages = @($Action) }
foreach ($stage in $stages) {
    $reason = 'LOCAL_CHECK'
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $exe
    $start.WorkingDirectory = $source
    $start.Arguments = '-I -S -B -X utf8 "' + $entry + '" ' + $stage + ' ' + $ExpectedCommit + ' ' + $ExpectedTree + ' ' + $launchPin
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
if ($Action -ceq 'Offline') { Write-Host 'B319_OFFLINE=PASS LIVE_DISPATCH=HOLD S4_LIVE=HOLD S5=HOLD RANKING=HOLD' }
