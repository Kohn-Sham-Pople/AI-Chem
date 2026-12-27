# Windows PowerShell 5.1. Runs only offline commands, never an approval or transport.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet(1,2)][int]$Part,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ExpectedCommit
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
trap {
    if ($_.Exception.Message -eq 'INDEPENDENT_RUN') {
        Write-Host 'INDEPENDENT_RUN: close this window and run only Part 2 in a new PowerShell window.'
    }
    Write-Host 'STOP. Keep all installations and ledgers. No retry or approval.'
    exit 4
}
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) { throw 'PS51' }
$parent = '45a7bde09ed963610c913ec351476ebc013f8eab'
$c1Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-1-src'
$previous = 'd58e5f0d08de72a23d8676c6f7898421ae78714d'
$priorSource = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-src'
$base = 'f539f92bb097011fe50cf38e8e9d2ca596222e91'
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-A-src'
$runtime = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-A'
$oldSource = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A-src'
$oldRuntime = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A'
$entry = Join-Path $PSScriptRoot 'Invoke-AIChem.ps1'
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { throw 'Wrong location' }
Set-Location -LiteralPath $source
foreach ($repo in @($source,$oldSource,$priorSource,$c1Source)) {
    $target = if ($repo -eq $source) { $ExpectedCommit } elseif ($repo -eq $priorSource) { $previous } elseif ($repo -eq $c1Source) { $parent } else { $base }
    if ((git -C $repo rev-parse HEAD) -ne $target) { throw 'Commit mismatch' }
    $dirty = git -C $repo status --porcelain --untracked-files=all
    if ($LASTEXITCODE -or $dirty) { throw 'Source changed' }
    $contract = Join-Path $repo 'src\ai_chem_input\early_integration\AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
    if ((Get-FileHash -LiteralPath $contract -Algorithm SHA256).Hash -ne '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635') {
        throw 'Contract mismatch'
    }
}
if ((git show -s --format='%P' HEAD) -ne $parent -or
    (git branch --show-current) -ne 'codex/phase2-early-ei-c2-b4-a' -or
    (git remote get-url origin) -ne 'https://github.com/Kohn-Sham-Pople/AI-Chem.git') { throw 'Release' }

function Invoke-B4AStep([string]$Name, [hashtable]$Setup=@{}) {
    $script:step += 1
    Write-Progress -Activity "B4-A offline part $Part" -Status $Name -PercentComplete ([Math]::Min(99,10*$script:step))
    Write-Host "[$Part] $Name ..."
    $raw = & $entry -Action $Name -Lane offline -Runtime $runtime -ExpectedCommit $ExpectedCommit -Json @Setup
    if ($LASTEXITCODE) {
        if ($raw -match 'INDEPENDENT_RUN') { throw 'INDEPENDENT_RUN' }
        throw $Name
    }
    $r = ConvertFrom-Json -InputObject $raw
    if ($r.commit -ne $ExpectedCommit -or $r.live_dispatch -ne 'HOLD' -or
        $r.actual_api_requests -ne 0 -or $r.actual_cost_usd -ne 0 -or
        $r.operational_budget_nusd -ne 0 -or $r.live_api_approval -ne $false) { throw 'Guard' }
    return $r
}

$script:step = 0
$envCheck = Invoke-B4AStep EnvironmentCheck
$envCheck | Select-Object platform,python,sqlite,git,acl_api,runtime_exists
$prior = (Invoke-B4AStep S2History).prior
if ($prior.release -ne $parent -or $prior.s1.release -ne $base -or
    $prior.s1.measured -ne 4 -or $prior.s1.generation_authority -ne $false -or
    $prior.s1.approval_imported -ne $false -or
    $prior.s1.s1_matrix -ne '1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4') {
    throw 'Prior records'
}
$prior.s1.counts | Format-List

function Assert-S2Offline($r) {
    $s = $r.s2
    $t = $s.synthetic.totals
    if ($r.prior_digest -ne $prior.evidence_digest -or
        $s.plan.matrix -ne '266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e' -or
        $s.plan.requests.Count -ne 8 -or $s.synthetic.disposition -ne 'COMPLETE' -or
        $t.unresolved -ne 0 -or $t.generation_requests -ne 4 -or $t.token_count_requests -ne 4 -or
        $t.settled_nusd -ne 29836800 -or $s.live.totals.total_provider_requests -ne 0 -or
        $s.budget_nusd -ne 0 -or $s.approval_verified -ne $false -or $s.readiness -ne 'BLOCKED' -or
        $s.blockers -notcontains 'BOUND_UNVERIFIED' -or $s.blockers -notcontains 'APPROVAL_REQUIRED' -or
        $s.credential -ne 'NOT_READ' -or $s.plan.campaign_candidate.approved -ne $false) {
        throw 'S2 guard'
    }
    $risk = $s.risk
    $ok = $risk.examples.'risk-offline'
    $bad = $risk.examples.'overspend-offline'
    if ($risk.policy.status -ne 'PROPOSED' -or $risk.policy.default -ne 'STRICT' -or
        $risk.managed_risk_active -ne $false -or $risk.residual_risk_accepted -ne $false -or
        $risk.provider_bound_status -ne 'UNVERIFIED' -or $risk.exception_review -ne 'BLOCKED' -or
        $s.blockers -notcontains 'ACCOUNT_UNVERIFIED' -or $s.blockers -notcontains 'NO_VERIFIED_BUDGET' -or
        $ok.disposition -ne 'COMPLETE' -or $ok.totals.token_count_requests -ne 4 -or
        $ok.totals.generation_requests -ne 4 -or $ok.totals.unresolved -ne 0 -or
        $ok.totals.reserved_nusd -ne 284160000 -or $ok.totals.settled_nusd -ne 29836800 -or
        $bad.disposition -ne 'HOLD' -or $bad.incident -ne 'OVER_LIMIT' -or
        $bad.totals.total_provider_requests -ne 4 -or $bad.totals.incident_exposure_nusd -ne 30640000 -or
        $bad.requests[3].settlement_difference -ne 5040000) { throw 'Risk guard' }
    $expected = @(268800,2688000,5376000,21504000)
    for ($i=0; $i -lt 4; $i++) {
        if ($ok.requests[2*$i+1].actual_usage_cost -ne $expected[$i]) { throw 'Settlement' }
    }
    Write-Host 'Fixture G 284160000 nUSD reserved, 29836800 settled. Overspend stopped after Terra.'
    $t | Select-Object token_count_requests,generation_requests,settled_nusd,unresolved
    $s.plan.scenarios.PSObject.Properties | ForEach-Object {
        [pscustomobject]@{Scenario=$_.Name; S2_nUSD=$_.Value.s2_nusd; Campaign_nUSD=$_.Value.campaign_nusd}
    } | Format-Table
    Write-Host ('Blocked by ' + ($s.blockers -join ', '))
}

if ($Part -eq 1) {
    if (!$envCheck.runtime_exists) {
        $wheel = Join-Path $oldRuntime 'tzdata-2025.2-py2.py3-none-any.whl'
        $init = Invoke-B4AStep InitializePersistent @{Wheel=$wheel}
        if (!$init.venv -or !$init.tzdata -or !$init.zoneinfo) { throw 'Setup' }
    }
    $v = Invoke-B4AStep OfflineValidate
    $m = $v.campaign
    if ($v.offline_validation -ne 'PASS' -or $m.slots -ne 384 -or $m.fixture_pass -ne 384 -or
        $m.tool_calls -ne 432 -or $m.virtual_requests -ne 816 -or $m.missing -or $m.duplicates) {
        throw 'Offline campaign'
    }
    $m | Select-Object slots,fixture_pass,tool_calls,virtual_requests,missing,duplicates
    $dry = Invoke-B4AStep SmokeDryRun
    if (!$dry.smoke.full_replay -or $dry.smoke.totals.unresolved -or
        $dry.smoke.totals.generation_requests -ne 52 -or $dry.smoke.totals.token_count_requests -ne 56) {
        throw 'Offline regression'
    }
    $pilot = Invoke-B4AStep S2Rehearsal
    Assert-S2Offline $pilot
    $pre = Invoke-B4AStep S2Preflight
    Assert-S2Offline $pre
    $first = $pilot
    if ($first.persistence_status -eq 'PERSISTENCE_NOT_RUN') { $first = Invoke-B4AStep PersistenceStart }
    if (!$first.first_receipt -or $first.installation -ne $v.installation) { throw 'First receipt' }
    $first | Select-Object persistence_status,offline_functional
    $final = $first
} else {
    $start = Invoke-B4AStep PersistenceStatus
    $end = $start
    if ($start.persistence_status -eq 'PERSISTENCE_PENDING') { $end = Invoke-B4AStep PersistenceVerify }
    if ($end.persistence_status -ne 'PERSISTENCE_PASS' -or !$end.second_receipt -or
        $start.first_receipt -ne $end.first_receipt -or $start.installation -ne $end.installation) {
        throw 'Continuity'
    }
    $cost = Invoke-B4AStep S2Reconcile
    $review = Invoke-B4AStep S2Preflight
    $export = Invoke-B4AStep ExportS2Report
    foreach ($r in @($cost,$review,$export)) {
        if ($r.installation -ne $end.installation -or $r.first_receipt -ne $end.first_receipt -or
            $r.second_receipt -ne $end.second_receipt -or $r.prior_digest -ne $prior.evidence_digest -or
            $r.s2.synthetic.audit_tip -ne $cost.s2.synthetic.audit_tip -or
            $r.s2.risk.examples.'risk-offline'.audit_tip -ne $cost.s2.risk.examples.'risk-offline'.audit_tip -or
            $r.s2.risk.examples.'overspend-offline'.audit_tip -ne $cost.s2.risk.examples.'overspend-offline'.audit_tip -or
            $r.s2.live.audit_tip -ne $cost.s2.live.audit_tip) { throw 'Reconciliation' }
    }
    Assert-S2Offline $export
    $export | Select-Object persistence_status,offline_functional,export
    $final = $end
}
if ((Invoke-B4AStep S2History).prior.evidence_digest -ne $prior.evidence_digest) { throw 'History' }
$last = Invoke-B4AStep PersistenceStatus
if ($last.installation -ne $final.installation -or $last.first_receipt -ne $final.first_receipt -or
    $last.second_receipt -ne $final.second_receipt -or $last.offline_functional -ne 'OFFLINE_FUNCTIONAL_PASS') {
    throw 'Final comparison'
}
Write-Progress -Activity "B4-A offline part $Part" -Completed
if ($Part -eq 1) {
    Write-Host 'Close this window. Run Part 2 in a new PowerShell window.'
} else {
    Write-Host 'Offline acceptance complete. No paid execution.'
}
