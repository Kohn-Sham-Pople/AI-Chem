# B3.24 · Windows PowerShell 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedCommit,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{40}$')][string]$ExpectedTree
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$stage = 'Source'
$reason = 'LOCAL_CHECK'
$root = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-24'
$last = ''
trap {
    if ($_.Exception.Message -cmatch '^[A-Z0-9_]+$') { $reason = $_.Exception.Message }
    if ($last -like 'stage=*') { Write-Host "$last 보존=$root" }
    else { Write-Host "stage=$stage reason=$reason 보존=$root 원본 설치와 지문을 확인하세요." }
    exit 4
}
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) { $reason = 'PS51'; throw $reason }
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-24-src'
$old = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'
$parent = 'b1a31b252b1b53b8d048848eeb725564ec8f7a4b'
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
if ($LASTEXITCODE -or $branch -cne 'codex/phase2-early-ei-c2-b4-b3-24') { throw 'BRANCH' }
$tip = git --no-optional-locks -C $source show -s '--format=%H %P %T' HEAD
if ($LASTEXITCODE) { throw 'HEAD' }
if ($tip -cne "$ExpectedCommit $parent $ExpectedTree") { $reason = 'COMMIT'; throw $reason }
$dirty = git --no-optional-locks -C $source status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { $reason = 'DIRTY'; throw $reason }
$contract = 'src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
$blob = git -C $source rev-parse "HEAD:$contract"
if ($LASTEXITCODE -or $blob -cne '94fcd17b451f96b9dec17a6148bd6e4be548bf52') { throw 'CONTRACT' }
$pins = @{
    'docs/phase_2/ei_c2_b4_b324_rules.json' = '2540e1d61c2f6d9bbab47b4455c13cfa7ca8895be0265b8a152e7b1ea89b95d0'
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

$entry = Join-Path $PSScriptRoot 's324_cli.py'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$package = ''
foreach ($stage in @('Audit','Verify')) {
    $params = @('-I','-S','-B','-X','utf8',$entry,$stage,$ExpectedCommit,$ExpectedTree)
    if ($stage -ceq 'Verify') { $params += $package }
    $last = ''
    & $exe @params | ForEach-Object {
        $last = [string]$_
        if ($last -notlike 'B324_PACKAGE=*') { Write-Host $last }
    }
    if ($LASTEXITCODE -ne 0 -or $last -cnotmatch '^B324_PACKAGE=[0-9a-f]{64}$') {
        $reason = 'REPLAY_FAILED'
        throw $reason
    }
    $pin = $last.Substring(13)
    if ($stage -ceq 'Verify' -and $package -cne $pin) { throw 'RESULT_CHANGED' }
    $package = $pin
}
Write-Host "보고서 및 독립 영수증" (Join-Path $root $package)
exit 0
