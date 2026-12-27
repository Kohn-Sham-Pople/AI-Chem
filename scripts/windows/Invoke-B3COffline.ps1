# Windows PowerShell 5.1. Runs only offline commands, never an approval or transport.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet(1,2)][int]$Part,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ExpectedCommit
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$base = 'f539f92bb097011fe50cf38e8e9d2ca596222e91'
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-src'
$runtime = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C'
$oldSource = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A-src'
$oldRuntime = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A'
$entry = Join-Path $PSScriptRoot 'Invoke-AIChem.ps1'
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { throw 'Wrong location' }
Set-Location -LiteralPath $source
foreach ($repo in @($source,$oldSource)) {
    $target = if ($repo -eq $source) { $ExpectedCommit } else { $base }
    if ((git -C $repo rev-parse HEAD) -ne $target) { throw 'Commit mismatch' }
    $dirty = git -C $repo status --porcelain --untracked-files=all
    if ($LASTEXITCODE -or $dirty) { throw 'Source changed' }
    $contract = Join-Path $repo 'src\ai_chem_input\early_integration\AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
    if ((Get-FileHash -LiteralPath $contract -Algorithm SHA256).Hash -ne '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635') {
        throw 'Contract mismatch'
    }
}
if ((git show -s --format='%P' HEAD) -ne $base -or
    (git branch --show-current) -ne 'codex/phase2-early-ei-c2-b3-c' -or
    (git remote get-url origin) -ne 'https://github.com/Kohn-Sham-Pople/AI-Chem.git') { throw 'Release' }

function Invoke-B3CStep([string]$Name, [hashtable]$Setup=@{}) {
    Write-Host "[$Part] $Name ..."
    $raw = & $entry -Action $Name -Lane offline -Runtime $runtime -ExpectedCommit $ExpectedCommit -Json @Setup
    if ($LASTEXITCODE) { Write-Host $raw; throw $Name }
    $r = ConvertFrom-Json -InputObject $raw
    if ($r.commit -ne $ExpectedCommit -or $r.live_dispatch -ne 'HOLD' -or
        $r.actual_api_requests -ne 0 -or $r.actual_cost_usd -ne 0 -or
        $r.operational_budget_nusd -ne 0 -or $r.live_api_approval -ne $false) { throw 'Guard' }
    return $r
}

$envCheck = Invoke-B3CStep EnvironmentCheck
$envCheck | Select-Object platform,python,sqlite,git,acl_api,runtime_exists
$prior = (Invoke-B3CStep PriorS1Review).prior_s1
if ($prior.source -ne 'B3_A_READ_ONLY' -or $prior.release -ne $base -or $prior.measured -ne 4 -or
    $prior.generation_authority -ne $false -or $prior.approval_imported -ne $false -or
    $prior.s1_matrix -ne '1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4') { throw 'Prior evidence' }
$prior.counts | Format-List
if ($Part -eq 1) {
    if (!$envCheck.runtime_exists) {
        $wheel = Join-Path $oldRuntime 'tzdata-2025.2-py2.py3-none-any.whl'
        $init = Invoke-B3CStep InitializePersistent @{Wheel=$wheel}
        if (!$init.venv -or !$init.tzdata -or !$init.zoneinfo) { throw 'Setup' }
    }
    $v = Invoke-B3CStep OfflineValidate
    $m = $v.campaign
    if ($v.offline_validation -ne 'PASS' -or $m.slots -ne 384 -or $m.fixture_pass -ne 384 -or
        $m.tool_calls -ne 432 -or $m.virtual_requests -ne 816 -or $m.missing -or $m.duplicates) {
        throw 'Offline campaign'
    }
    $m | Select-Object slots,fixture_pass,tool_calls,virtual_requests,missing,duplicates
    $dry = Invoke-B3CStep GenerationRehearsal
    if ($dry.offline_functional -ne 'OFFLINE_FUNCTIONAL_PASS' -or !$dry.smoke.full_replay -or
        $dry.smoke.disposition -ne 'COMPLETE' -or $dry.smoke.totals.unresolved -or
        $dry.smoke.totals.token_count_requests -ne 56 -or $dry.smoke.totals.generation_requests -ne 52) {
        throw 'Synthetic rehearsal'
    }
    $first = $dry
    if ($dry.persistence_status -eq 'PERSISTENCE_NOT_RUN') { $first = Invoke-B3CStep PersistenceStart }
    if (!$first.first_receipt -or $first.installation -ne $v.installation) { throw 'First receipt' }
    $first | Select-Object persistence_status,offline_functional
    Write-Host 'Close this window. Run Part 2 in a new PowerShell window.'
} else {
    $start = Invoke-B3CStep PersistenceStatus
    $end = $start
    if ($start.persistence_status -eq 'PERSISTENCE_PENDING') { $end = Invoke-B3CStep PersistenceVerify }
    if ($end.persistence_status -ne 'PERSISTENCE_PASS' -or !$end.second_receipt -or
        $start.first_receipt -ne $end.first_receipt -or $start.installation -ne $end.installation) { throw 'Continuity' }
    $cost = Invoke-B3CStep CostReconcile
    $review = Invoke-B3CStep GenerationReview
    $export = Invoke-B3CStep ExportGenerationReview
    foreach ($r in @($cost,$review,$export)) {
        if ($r.installation -ne $end.installation -or $r.first_receipt -ne $end.first_receipt -or
            $r.second_receipt -ne $end.second_receipt -or $r.smoke.audit_tip -ne $cost.smoke.audit_tip -or
            $r.smoke.disposition -ne 'COMPLETE' -or !$r.smoke.full_replay -or $r.smoke.totals.unresolved) {
            throw 'Reconciliation'
        }
    }
    $g = $export.generation_review
    if ($g.s1_matrix -ne $prior.s1_matrix -or $g.generation_approval -ne $false -or
        $g.generation_cost_bound -ne 'UNVERIFIED' -or $g.generation_readiness -ne 'BLOCKED' -or
        $g.scenarios.G.total_nusd -ne 3694080000 -or $g.policy_candidate.approved -ne $false) { throw 'Review' }
    if ((Invoke-B3CStep PriorS1Review).prior_s1.evidence_digest -ne $prior.evidence_digest) { throw 'History' }
    $g | Select-Object generation_readiness,generation_cost_bound,generation_approval,operational_budget_nusd,live_dispatch
    $g.scenarios.PSObject.Properties | ForEach-Object {
        [pscustomobject]@{Scenario=$_.Name; Total_nUSD=$_.Value.total_nusd; Remaining_nUSD=$_.Value.remaining_nusd}
    } | Format-Table
    $export | Select-Object persistence_status,offline_functional,export
    Write-Host 'Offline review complete. No paid execution.'
}
