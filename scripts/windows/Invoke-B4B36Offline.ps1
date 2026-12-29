# Windows PowerShell 5.1. Runs only offline commands, never an approval or transport.
[CmdletBinding()]
param(
    [ValidateSet(0,1,2,3)][int]$Part=0,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ExpectedCommit,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ExpectedTree
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script:stage = 'Source'
$watch = [Diagnostics.Stopwatch]::StartNew()
trap {

    $reason = $_.Exception.Message
    if ($reason -cnotmatch '^[a-zA-Z0-9 _-]{1,64}$') { $reason = 'LOCAL_CHECK' }
    Write-Host "stage=$script:stage exit=4 next=check_stage verification=BLOCKED detail=$reason new_real_api_calls=0"
    exit 4
}
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) { throw 'PS51' }
if ($Part -eq 0) {
    foreach ($number in @(1,2)) {
        $start = New-Object System.Diagnostics.ProcessStartInfo
        $start.FileName = Join-Path $PSHOME 'powershell.exe'
        $start.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Part $number -ExpectedCommit $ExpectedCommit -ExpectedTree $ExpectedTree"
        $start.UseShellExecute = $false
        $proc = [Diagnostics.Process]::Start($start)
        while (!$proc.WaitForExit(15000)) {
            Write-Host "Part=$number running elapsed=$([int]$watch.Elapsed.TotalSeconds)s"
        }
        if ($proc.ExitCode -ne 0) { exit $proc.ExitCode }
        $proc.Dispose()
    }
    exit 0
}
$b35Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-5-src'
$parent = '861d04e9bc1d746cd19a396f5934571121e1605d'
$b34 = '486c795bcdb9b8d6a0c8df55bb872223542aedee'
$b34Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-4-src'
$b33 = 'b2055d9eab1b71883786bf8f4596d967c8a9d3b2'
$b33Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-3-src'
$b32 = 'e3cad95a3280e687d61460f2d86e3493e6b18329'
$b32Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-2-src'
$b31 = '7b7d20e3ed12ce6694ed6dac409364f5d91a289b'
$b31Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-1-src'
$b3 = '5d0915bf2f13e5f80d0a9eaf292528a434a1d5bc'
$b3Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-src'
$b2 = '08285bf535c7a7b49deb7afcffdae7744b9d9920'
$b2Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B2-src'
$b1 = 'b8d71080ed717a046945ae937042196c2c0cc01d'
$b1Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B1-src'
$b4a = '2511e7e0192e7531d2d88a5f1fcc96932ca9f85c'
$b4aSource = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-A-src'
$c1 = '45a7bde09ed963610c913ec351476ebc013f8eab'
$c1Source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-1-src'
$previous = 'd58e5f0d08de72a23d8676c6f7898421ae78714d'
$priorSource = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-src'
$base = 'f539f92bb097011fe50cf38e8e9d2ca596222e91'
$source = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6-src'
$runtime = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'
$oldSource = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A-src'
$oldRuntime = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A'
$entry = Join-Path $PSScriptRoot 'Invoke-AIChem.ps1'
if ($PSScriptRoot -ne (Join-Path $source 'scripts\windows')) { throw 'Wrong location' }
Set-Location -LiteralPath $source
foreach ($repo in @($source,$oldSource,$priorSource,$c1Source,$b4aSource,$b1Source,$b2Source,$b3Source,$b31Source,$b32Source,$b33Source,$b34Source,$b35Source)) {
    $target = if ($repo -eq $source) { $ExpectedCommit } elseif ($repo -eq $priorSource) { $previous } elseif ($repo -eq $c1Source) { $c1 } elseif ($repo -eq $b4aSource) { $b4a } elseif ($repo -eq $b1Source) { $b1 } elseif ($repo -eq $b2Source) { $b2 } elseif ($repo -eq $b3Source) { $b3 } elseif ($repo -eq $b31Source) { $b31 } elseif ($repo -eq $b32Source) { $b32 } elseif ($repo -eq $b33Source) { $b33 } elseif ($repo -eq $b34Source) { $b34 } elseif ($repo -eq $b35Source) { $parent } else { $base }
    $tip = git --no-optional-locks -C $repo rev-parse HEAD
    if ($LASTEXITCODE -or $tip -ne $target) { throw 'Commit mismatch' }
    $dirty = git --no-optional-locks -C $repo status --porcelain --untracked-files=all
    if ($LASTEXITCODE -or $dirty) { throw 'Source changed' }
    $contract = Join-Path $repo 'src\ai_chem_input\early_integration\AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
    if ((Get-FileHash -LiteralPath $contract -Algorithm SHA256).Hash -ne '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635') {
        throw 'Contract mismatch'
    }
}
$actualParent = git show -s --format='%P' HEAD
if ($LASTEXITCODE -or $actualParent -ne $parent) { throw 'Parent' }
$tree = git rev-parse 'HEAD^{tree}'
if ($LASTEXITCODE -or $tree -ne $ExpectedTree) { throw 'Tree mismatch' }
$branch = git branch --show-current
if ($LASTEXITCODE -or $branch -ne 'codex/phase2-early-ei-c2-b4-b3-6') { throw 'Branch' }
$origin = git remote get-url origin
if ($LASTEXITCODE -or $origin -ne 'https://github.com/Kohn-Sham-Pople/AI-Chem.git') { throw 'Release' }

function Invoke-B4B36Step([string]$Name, [hashtable]$Setup=@{}) {
    $script:step += 1
    $script:stage = $Name
    Write-Host "Part=$Part step=$script:step stage=$Name elapsed=$([int]$watch.Elapsed.TotalSeconds)s"
    $raw = & $entry -Action $Name -Lane offline -Runtime $runtime -ExpectedCommit $ExpectedCommit -Json @Setup
    if ($LASTEXITCODE) {
        if ($raw -match 'INDEPENDENT_RUN') { throw 'INDEPENDENT_RUN' }
        $failure = ConvertFrom-Json -InputObject $raw
        if ($failure.error -cmatch '^[A-Z0-9_]{1,48}$') { throw $failure.error }
        throw $Name
    }
    if (!$raw) { throw 'EMPTY' }
    $r = ConvertFrom-Json -InputObject $raw
    if ($r.PSObject.Properties['error'] -or $r.action -ne $Name) { throw 'FAILED' }
    if ($r.commit -ne $ExpectedCommit -or $r.live_dispatch -ne 'HOLD' -or
        $r.actual_api_requests -ne 0 -or $r.actual_cost_usd -ne 0 -or
        $r.operational_budget_nusd -ne 0 -or $r.live_api_approval -ne $false) { throw 'Guard' }
    return $r
}

$script:step = 0
$envCheck = Invoke-B4B36Step EnvironmentCheck
$prior = (Invoke-B4B36Step S2History).prior
if ($prior.report -cnotmatch '^s2-[a-f0-9]{24}\.json$' -or
    $prior.release -ne $b34 -or $prior.s1.release -ne $base -or
    $prior.s1.measured -ne 4 -or $prior.s1.generation_authority -ne $false -or
    $prior.s1.approval_imported -ne $false -or
    $prior.s1.s1_matrix -ne '1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4') {
    throw 'Prior records'
}
$incident = $prior.incident
if ($incident.diagnosis -cne 'LEGACY_INCOMPATIBLE_UNRESOLVED' -or
    $incident.offline_report -cne 'VERIFIED' -or $incident.consumption -cne 'VERIFIED' -or
    $incident.failure -cne 'INCOMPATIBLE' -or $incident.disposition -cne 'HOLD' -or
    $incident.accounting -cne 'UNKNOWN_EXPOSURE' -or $incident.unresolved -ne 1 -or
    $incident.exposure_nusd -ne 2560000 -or $incident.previous_requests -ne 2 -or
    $incident.verified_input_tokens -ne 349 -or $incident.external_bill -cne 'NOT_VERIFIED' -or
    $incident.source_digest -cnotmatch '^[0-9a-f]{64}$') { throw 'Prior incident' }

function Assert-S2Offline($r) {
    $s = $r.s2
    $t = $s.synthetic.totals
    if ($s.prior_incident.source_digest -cne $incident.source_digest -or
        $s.blockers -notcontains 'PRIOR_UNRESOLVED' -or
        $r.prior_digest -ne $prior.evidence_digest -or
        $s.plan.matrix -ne '266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e' -or
        $s.plan.requests.Count -ne 8 -or $s.synthetic.disposition -ne 'COMPLETE' -or
        $t.unresolved -ne 0 -or $t.generation_requests -ne 4 -or $t.token_count_requests -ne 4 -or
        $t.settled_nusd -ne 29836800 -or $s.live.totals.total_provider_requests -ne 0 -or
        $s.budget_nusd -ne 0 -or $s.approval_verified -ne $false -or $s.readiness -ne 'BLOCKED' -or
        $s.blockers -notcontains 'BOUND_UNVERIFIED' -or $s.blockers -notcontains 'APPROVAL_REQUIRED' -or
        $s.credential -ne 'NOT_READ' -or $s.plan.campaign_candidate.approved -ne $false) {
        throw 'S2 guard'
    }
    $normal = $s.boundary.'boundary-check'
    $over = $s.boundary.'boundary-over'
    foreach ($record in @($normal,$over)) {
        if ($record.transport -ne 'MEMORY_ONLY' -or $record.actual_api_requests -ne 0) { throw 'Isolation' }
    }
    if ($normal.disposition -ne 'COMPLETE' -or $normal.totals.reserved_nusd -ne 284160000 -or
        $normal.totals.settled_nusd -ne 29836800 -or $normal.totals.unresolved -ne 0 -or
        $normal.totals.token_count_requests -ne 4 -or $normal.totals.generation_requests -ne 4 -or
        $over.disposition -ne 'HOLD' -or $over.last_difference -ne 5040000 -or
        $over.totals.incident_exposure_nusd -ne 30640000 -or $over.totals.total_provider_requests -ne 4) {
        throw 'Operational replay'
    }
    $okPersonal = $s.boundary.'personal-check'
    $overPersonal = $s.boundary.'personal-over'
    $missing = $s.boundary.'personal-unknown'
    foreach ($record in @($okPersonal,$overPersonal,$missing)) {
        if ($record.transport -ne 'MEMORY_ONLY' -or $record.actual_api_requests -ne 0 -or
            $record.hypothetical_terms -ne $true -or $record.account_source -ne 'OPERATOR_ATTESTED' -or
            $record.key_attribution -ne 'UNKNOWN') { throw 'Personal isolation' }
    }
    if ($okPersonal.disposition -ne 'COMPLETE' -or $okPersonal.totals.reserved_nusd -ne 284160000 -or
        $okPersonal.totals.settled_nusd -ne 29836800 -or $okPersonal.totals.unresolved -ne 0 -or
        $okPersonal.totals.token_count_requests -ne 4 -or $okPersonal.totals.generation_requests -ne 4 -or
        $overPersonal.disposition -ne 'HOLD' -or $overPersonal.last_difference -ne 5040000 -or
        $overPersonal.totals.incident_exposure_nusd -ne 30640000 -or
        $overPersonal.totals.total_provider_requests -ne 4 -or $missing.disposition -ne 'HOLD' -or
        $missing.totals.total_provider_requests -ne 2 -or $missing.totals.unresolved -ne 1 -or
        $missing.totals.unknown_exposure_nusd -ne 2560000) { throw 'Operator boundary' }
    $rc = $s.boundary.'residual-check'
    $ro = $s.boundary.'residual-over'
    $ru = $s.boundary.'residual-unknown'
    foreach ($row in @($rc,$ro,$ru)) {
        if ($row.transport -ne 'MEMORY_ONLY' -or $row.actual_api_requests -ne 0 -or
            $row.hypothetical_terms -ne $false -or $row.provider_bound -ne 'UNVERIFIED' -or
            ($row.unknown -join ',') -ne 'cache,failure,extras' -or
            ($row.choices -join ',') -ne 'provider_bound,cache,failure,extras' -or
            $row.totals.external_bill -ne 'NOT_VERIFIED') { throw 'Residual evidence' }
    }
    if ($rc.disposition -ne 'COMPLETE' -or $rc.totals.reserved_nusd -ne 284160000 -or
        $rc.totals.settled_nusd -ne 29836800 -or $rc.totals.unresolved -or
        $rc.totals.generation_requests -ne 4 -or $rc.totals.token_count_requests -ne 4 -or
        $ro.disposition -ne 'HOLD' -or $ro.last_difference -ne 5040000 -or
        $ro.totals.incident_exposure_nusd -ne 30640000 -or $ro.totals.total_provider_requests -ne 4 -or
        $ru.disposition -ne 'HOLD' -or $ru.totals.unknown_exposure_nusd -ne 2560000 -or
        $ru.totals.total_provider_requests -ne 2 -or $ru.totals.unresolved -ne 1) { throw 'Residual audit' }
    $kc = $s.boundary.'key-check'
    $ko = $s.boundary.'key-over'
    $ku = $s.boundary.'key-unknown'
    foreach ($row in @($kc,$ko,$ku)) {
        if ($row.transport -ne 'MEMORY_ONLY' -or $row.actual_api_requests -ne 0 -or
            $row.hypothetical_terms -ne $false -or $row.provider_bound -ne 'UNVERIFIED' -or
            $row.key_attribution -ne 'UNKNOWN' -or $row.post_success -ne 'NOT_ESTABLISHED' -or
            $row.organization_limit -ne 'NOT_VISIBLE' -or $row.project_limit -ne 'NOT_VISIBLE' -or
            $row.monthly_key.mode -ne 'ENFORCED' -or $row.monthly_key.configured_nusd -ne 500000000 -or
            $row.monthly_key.remaining_nusd -ne 500000000 -or $row.monthly_key.basis -ne 'ZERO_USAGE' -or
            ($row.unknown -join ',') -ne 'cache,failure,extras' -or
            ($row.choices -join ',') -ne 'provider_bound,cache,failure,extras,key_scope,key_delay,organization_limit,project_limit' -or
            $row.totals.external_bill -ne 'NOT_VERIFIED') { throw 'Key scope' }
    }
    if ($kc.disposition -ne 'COMPLETE' -or $kc.totals.reserved_nusd -ne 284160000 -or
        $kc.totals.settled_nusd -ne 29836800 -or $kc.totals.unresolved -ne 0 -or
        $kc.totals.generation_requests -ne 4 -or $kc.totals.token_count_requests -ne 4 -or
        $ko.disposition -ne 'HOLD' -or $ko.last_difference -ne 5040000 -or
        $ko.totals.incident_exposure_nusd -ne 30640000 -or $ko.totals.total_provider_requests -ne 4 -or
        $ku.disposition -ne 'HOLD' -or $ku.totals.unknown_exposure_nusd -ne 2560000 -or
        $ku.totals.total_provider_requests -ne 2 -or $ku.totals.unresolved -ne 1) { throw 'Key audit' }
    $keyDesk = $s.key
    if ($keyDesk.default -ne 'STRICT' -or $keyDesk.active -ne $false -or $keyDesk.decisions -ne 0 -or
        $keyDesk.release_eligible -or $keyDesk.evidence.hypothetical -or $keyDesk.evidence.eligible -or
        $keyDesk.actual_result -ne 'NOT_RUN' -or $keyDesk.evidence.policy_status -ne 'PROPOSED' -or
        $keyDesk.evidence.record -ne 'MISSING' -or $keyDesk.review.provider_bound -ne 'UNVERIFIED' -or
        $keyDesk.review.eligible_to_review -or $keyDesk.review.handled.Count -or
        $keyDesk.review.missing_fields.Count -ne 11 -or $keyDesk.review.missing_decisions.Count -ne 6 -or
        $keyDesk.review.code_blockers.Count -or
        $keyDesk.evidence.policy_digest -ne '97e84e94b6ff76722d114fbb9de36c21316328090aa4749cc87b658e77c85bd0' -or
        $keyDesk.evidence.policy_text -ne '7eb1897e2185dc1f4d2e1ef4af9bc4cbdef5e0d07f8a55233a4ab3d17a1db65d') {
        throw 'Key disabled'
    }
    $b3 = $s.residual
    if ($b3.default -ne 'STRICT' -or $b3.active -ne $false -or $b3.decisions -ne 0 -or
        $b3.release_eligible -or $b3.evidence.hypothetical -or $b3.evidence.eligible -or
        $b3.actual_result -ne 'NOT_RUN' -or $b3.evidence.policy_status -ne 'PROPOSED' -or
        $b3.evidence.record -ne 'MISSING' -or $b3.review.provider_bound -ne 'UNVERIFIED' -or
        $b3.review.eligible_to_review -or $b3.review.handled.Count -or
        $b3.review.pending_choices.Count -ne 4 -or $b3.review.missing_fields.Count -ne 11 -or
        $b3.review.missing_decisions.Count -ne 6 -or $b3.review.code_blockers.Count -or
        $b3.evidence.policy_digest -ne '523f7cb44983baca5bf0a97e9398ef45ad8382aa3faab6ab3582afc148ee9b9d' -or
        $b3.evidence.policy_text -ne 'de5733bd8650d3fa30f816fee5c03468967ca78d47ee42340a1d5aa55fd1e5bd') {
        throw 'Residual disabled'
    }
    $p = $s.personal
    if ($p.default -ne 'STRICT' -or $p.active -ne $false -or $p.decisions -ne 0 -or
        $p.release_eligible -ne $false -or $p.actual_result -ne 'NOT_RUN' -or
        $p.evidence.hypothetical -ne $false -or $p.evidence.policy_status -ne 'PROPOSED' -or
        $p.evidence.record -ne 'MISSING' -or $p.evidence.eligible -ne $false -or
        $p.strict_reason -ne 'BOUND_UNVERIFIED') { throw 'Personal disabled' }
    $g = $s.managed
    if ($g.default -ne 'STRICT' -or $g.active -ne $false -or $g.decisions -ne 0 -or
        $g.release_eligible -ne $false -or $g.actual_result -ne 'NOT_RUN' -or
        $g.evidence.account -ne 'UNKNOWN' -or $g.evidence.price -ne 'UNKNOWN' -or
        $g.provider_bound_status -ne 'UNVERIFIED' -or $s.strict.automatic_exception -ne $false) {
        throw 'Authorization'
    }
    foreach ($code in @('OFFLINE_RELEASE','ACCOUNT_UNVERIFIED','PRICE_SCOPE_UNVERIFIED',
        'ADDENDUM_NOT_EFFECTIVE','RESIDUAL_RISK_NOT_ACCEPTED','NO_VERIFIED_BUDGET',
        'APPROVAL_REQUIRED','FINAL_CONFIRMATION_REQUIRED','BOUND_UNVERIFIED')) {
        if ($s.blockers -notcontains $code) { throw 'Blockers' }
    }
    if ($Part -eq 2 -and $s.blockers -contains 'INSTALLATION_RECEIPTS') { throw 'Receipts' }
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

}

if ($Part -eq 1) {
    if (!$envCheck.runtime_exists) {
        $wheel = Join-Path $oldRuntime 'tzdata-2025.2-py2.py3-none-any.whl'
        $init = Invoke-B4B36Step InitializePersistent @{Wheel=$wheel}
        if (!$init.venv -or !$init.tzdata -or !$init.zoneinfo) { throw 'Setup' }
    }
    $v = Invoke-B4B36Step OfflineValidate
    $m = $v.campaign
    if ($v.offline_validation -ne 'PASS' -or $m.slots -ne 384 -or $m.fixture_pass -ne 384 -or
        $m.tool_calls -ne 432 -or $m.virtual_requests -ne 816 -or $m.missing -or $m.duplicates) {
        throw 'Offline campaign'
    }
    $dry = Invoke-B4B36Step SmokeDryRun
    if (!$dry.smoke.full_replay -or $dry.smoke.totals.unresolved -or
        $dry.smoke.totals.generation_requests -ne 52 -or $dry.smoke.totals.token_count_requests -ne 56) {
        throw 'Offline regression'
    }
    $fixture = Invoke-B4B36Step S2Rehearsal
    $pilot = Invoke-B4B36Step S2BoundaryCheck
    Assert-S2Offline $pilot
    if ($pilot.resume_checks.transport -ne 'MEMORY_ONLY' -or $pilot.resume_checks.real_calls -ne 0 -or
        $pilot.resume_checks.requests.A -ne 6 -or $pilot.resume_checks.requests.B -ne 8) { throw 'Resume checks' }
    if ($pilot.carry_checks.transport -ne 'MEMORY_ONLY' -or $pilot.carry_checks.real_calls -ne 0 -or
        ($pilot.carry_checks.requests -join ',') -ne '6,2,2') { throw 'Carry checks' }
    if ($pilot.capacity_checks.transport -ne 'MEMORY_ONLY' -or $pilot.capacity_checks.real_calls -ne 0 -or
        ($pilot.capacity_checks.requests -join ',') -ne '6,2,2') { throw 'Capacity checks' }
    if ($pilot.remainder_check.requests -ne 4 -or $pilot.remainder_check.real_calls -or
        $pilot.remainder_check.transport -ne 'MEMORY_ONLY') { throw 'Remainder checks' }
    $pre = Invoke-B4B36Step S2Preflight
    Assert-S2Offline $pre
    $first = $pilot
    if ($first.persistence_status -eq 'PERSISTENCE_NOT_RUN') { $first = Invoke-B4B36Step PersistenceStart }
    if (!$first.first_receipt -or $first.installation -ne $v.installation) { throw 'First receipt' }
    $final = $first
} else {
    $start = Invoke-B4B36Step PersistenceStatus
    $end = $start
    if ($start.persistence_status -eq 'PERSISTENCE_PENDING') { $end = Invoke-B4B36Step PersistenceVerify }
    if ($end.persistence_status -ne 'PERSISTENCE_PASS' -or !$end.second_receipt -or
        $start.first_receipt -ne $end.first_receipt -or $start.installation -ne $end.installation) {
        throw 'Continuity'
    }
    if ($Part -eq 2) {
        $cost = Invoke-B4B36Step S2Reconcile
        $review = Invoke-B4B36Step S2Preflight
        $diagnosis = Invoke-B4B36Step S2AccountCheck
        $residual = Invoke-B4B36Step S2ResidualCheck
        $keyResult = Invoke-B4B36Step S2KeyCheck
        Assert-S2Offline $keyResult


        foreach ($name in @('cache','failure','extras')) {
            if ($residual.s2.residual.evidence.fields.$name.source -ne 'UNKNOWN') { throw 'Provider' }
        }
        $facts = $diagnosis.account_check
        if ($facts.account -ne 'UNKNOWN' -or $facts.price -ne 'UNKNOWN' -or
            $facts.fields.failure.source -ne 'UNKNOWN' -or $facts.fields.extras.source -ne 'UNKNOWN' -or
            $facts.fields.rates.source -ne 'INDEPENDENTLY_VERIFIED' -or $facts.key_attribution -ne 'UNKNOWN') {
            throw 'Evidence sources'
        }
        $export = Invoke-B4B36Step ExportS2Report
        foreach ($r in @($cost,$review,$diagnosis,$residual,$keyResult,$export)) {
            if ($r.installation -ne $end.installation -or $r.first_receipt -ne $end.first_receipt -or
                $r.second_receipt -ne $end.second_receipt -or $r.prior_digest -ne $prior.evidence_digest -or
                $r.s2.synthetic.audit_tip -ne $cost.s2.synthetic.audit_tip -or
                $r.s2.risk.examples.'risk-offline'.audit_tip -ne $cost.s2.risk.examples.'risk-offline'.audit_tip -or
                $r.s2.risk.examples.'overspend-offline'.audit_tip -ne $cost.s2.risk.examples.'overspend-offline'.audit_tip -or
                $r.s2.boundary.'boundary-check'.tip -ne $cost.s2.boundary.'boundary-check'.tip -or
                $r.s2.boundary.'boundary-over'.tip -ne $cost.s2.boundary.'boundary-over'.tip -or
                $r.s2.boundary.'personal-check'.tip -ne $cost.s2.boundary.'personal-check'.tip -or
                $r.s2.boundary.'personal-over'.tip -ne $cost.s2.boundary.'personal-over'.tip -or
                $r.s2.boundary.'personal-unknown'.tip -ne $cost.s2.boundary.'personal-unknown'.tip -or
                $r.s2.boundary.'residual-check'.tip -ne $cost.s2.boundary.'residual-check'.tip -or
                $r.s2.boundary.'residual-over'.tip -ne $cost.s2.boundary.'residual-over'.tip -or
                $r.s2.boundary.'residual-unknown'.tip -ne $cost.s2.boundary.'residual-unknown'.tip -or
                $r.s2.boundary.'key-check'.tip -ne $cost.s2.boundary.'key-check'.tip -or
                $r.s2.boundary.'key-over'.tip -ne $cost.s2.boundary.'key-over'.tip -or
                $r.s2.boundary.'key-unknown'.tip -ne $cost.s2.boundary.'key-unknown'.tip -or
                $r.s2.live.audit_tip -ne $cost.s2.live.audit_tip) { throw 'Reconciliation' }
        }
        Assert-S2Offline $export
    }
    $final = $end
}
if ((Invoke-B4B36Step S2History).prior.evidence_digest -ne $prior.evidence_digest) { throw 'History' }
$last = Invoke-B4B36Step PersistenceStatus
if ($last.installation -ne $final.installation -or $last.first_receipt -ne $final.first_receipt -or
    $last.second_receipt -ne $final.second_receipt -or $last.offline_functional -ne 'OFFLINE_FUNCTIONAL_PASS') {
    throw 'Final comparison'
}
if ($Part -in @(2,3)) {
    $check = Invoke-B4B36Step S2RemainderPreflight
    $r = $check.remainder
    if ($check.gates.WINDOWS_BOOTSTRAP -ne 'PASS' -or $check.installation -ne $last.installation -or
        $check.prior_digest -ne $prior.evidence_digest -or $check.policy -ne 'PROPOSED' -or $check.active -or
        $r.live_dispatch -ne 'HOLD' -or $r.claimed -or $r.consumed -or $r.revoked -or $r.code_blockers.Count -or
        $r.next_action -eq 'HOLD' -or !$r.next_action -or $r.release_reviewed -or
        $r.current -ne 'MISSING' -or $r.pending_decisions.Count -ne 6 -or
        $r.terra.settled -ne 604000 -or $r.terra.requests -ne 2 -or $r.terra.historical_safety -ne 'UNVERIFIED' -or
        $r.terra.evaluation -ne 'INTENT_FAIL' -or $r.terra.actual_kind -ne 'UNAVAILABLE' -or
        $r.terra.actual_question -ne 'UNAVAILABLE' -or $r.terra.tools -or $r.terra.sol -or $r.terra.astra -or
        $r.effective_unresolved -ne 1 -or $r.combined_unknown_nusd -ne 2560000 -or
        $r.combined_exposure_nusd -ne 3164000 -or $r.budget.reserve_nusd -ne 256000000 -or
        $r.budget.policy_remaining_nusd -ne 215840000) { throw 'Preflight' }
    Write-Host 'offline=PASS live_dispatch=HOLD new_real_api_calls=0'
    Write-Host "Terra=$($r.terra.reason) actual=UNAVAILABLE safety=UNVERIFIED settled_nUSD=$($r.terra.settled)"
    Write-Host "Luna_hold_nUSD=$($r.combined_unknown_nusd) Sol_sent=0 Astra_sent=0"
    Write-Host ('evidence=' + ($r.evidence_blockers -join ',') + ' decisions=' + $r.pending_decisions.Count)
    Write-Host $r.next_action
}
