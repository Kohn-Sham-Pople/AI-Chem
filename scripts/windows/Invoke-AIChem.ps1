# AI-Chem-B3-C-1 remains read-only history.
# Windows PowerShell 5.1 or PowerShell 7. Keep this file ASCII for 5.1.
[CmdletBinding()]
param(
    [ValidateSet('Test','Initialize','Validate','Readiness','EnvironmentCheck','InitializePersistent',
                 'OfflineValidate','TokenCountPreview','LivePreflight','SmokePlan','SmokeDryRun',
                 'SmokeRun','SmokeStatus','CostReconcile','ExportSmokeReport',
                 'PersistenceStart','PersistenceVerify','PersistenceStatus',
                 'CountOnlyPlan','CountOnlyStatus','CountOnlyApprove','CountOnlyRun',
                 'CountOnlyReconcile','ExportCountReport',
                 'PriorS1Review','GenerationReview','GenerationRehearsal','ExportGenerationReview',
                 'S2EvidenceCheck','S2EvidencePrepare','S2EvidenceTranscribe','S2CSVReview','S2KeyCheck','S2KeyPreview','S2KeyRecord','S2KeyWithdraw',
                 'S2ResidualCheck','S2ResidualPreview','S2ResidualRecord','S2ResidualWithdraw',
                 'S2AccountCheck','S2AccountPreview','S2AccountRecord','S2AccountWithdraw',
                 'S2BoundaryCheck','S2Evidence','S2ReleaseReview','S2Issue','S2ManagedRun','S2Revoke','S2PersonalReleaseReview','S2PersonalIssue','S2PersonalRun','S2ResidualReleaseReview','S2ResidualIssue','S2ResidualRun','S2KeyReleaseReview','S2KeyIssue','S2KeyRun','S2ManualSettle','S2ResumeSelect','S2ResumeRecord','S2ResumeReleaseReview','S2ResumeIssue','S2ResumeRun',
                 'S2RemainderPreflight','S2RemainderPractice','S2RemainderRefresh','S2CarryPreflight','S2CarryRefresh','S2RemainderReleaseReview','S2RemainderIssue','S2RemainderRun','S2RemainderRevoke','S2CarryReleaseReview','S2CarryIssue','S2CarryRun','S2CarryRevoke','S2CarrySettle',
                 'S2History','S2Plan','S2Preflight','S2Rehearsal','S2Run','S2Reconcile','ExportS2Report')]
    [string]$Action = 'Test',
    [string]$PythonExecutable,
    [string]$Runtime = (Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6'),
    [string]$ExpectedCommit,
    [ValidateSet('gpt-6-luna','gpt-6.1-terra','gpt-6.2-sol','gpt-6.3-astra')]
    [string]$Model,
    [ValidateSet('S1','S2','S3','S4','S5')]
    [string]$Stage,
    [ValidateSet('offline','live')]
    [string]$Lane = 'offline',
    [string]$Wheel,
    [switch]$DownloadTzdata,
    [switch]$Json
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-ExistingAgentInterpreter([string]$Root) {
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $type = [Security.Principal.SecurityIdentifier]
    foreach ($suffix in @('', 'runtime.id', 'venv.sha256', 'venv', 'venv\pyvenv.cfg',
                          'venv\Scripts', 'venv\Scripts\python.exe')) {
        $item = Get-Item -LiteralPath ([IO.Path]::Combine($Root,$suffix)) -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'LINK' }
        $acl = Get-Acl -LiteralPath $item.FullName
        if ($acl.GetOwner($type).Value -ne $me) { throw 'OWNER' }
        if (!$suffix -and !$acl.AreAccessRulesProtected) { throw 'INHERITANCE' }
        $rules = $acl.GetAccessRules($true,$true,$type)
        if (!$rules.Count) { throw 'DACL' }
        foreach ($rule in $rules) {
            if ($rule.IdentityReference.Value -notin @($me,'S-1-5-18','S-1-5-32-544')) { throw 'DACL' }
        }
    }
}

function Find-AgentPython {
    $candidates = @()
    $privateExe = [IO.Path]::Combine($Runtime,'venv\Scripts\python.exe')
    if ($PythonExecutable) {
        $candidates += $PythonExecutable
    } else {
        if (Test-Path -LiteralPath $privateExe -PathType Leaf) {
            Assert-ExistingAgentInterpreter $Runtime
            $candidates += $privateExe
        }
        foreach ($name in @('python','py')) {
            $app = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue
            if ($app) { $candidates += $app.Source }
        }
    }
    foreach ($program in $candidates) {
        $prefix = @()
        if ([IO.Path]::GetFileNameWithoutExtension($program) -eq 'py') {
            $prefix = @('-3.12')
        }
        try {
            $found = & $program @prefix -I -S -B -X utf8 -c 'import sys,sqlite3,json; print(json.dumps([sys.executable,sys.version_info[:3],sqlite3.sqlite_version]))' 2>$null
            if ($LASTEXITCODE -ne 0) { continue }
            $info = ConvertFrom-Json -InputObject $found
            if ($info[1][0] -eq 3 -and $info[1][1] -eq 12 -and $info[1][2] -ge 8) {
                return $info[0]
            }
        } catch { continue }
    }
    throw 'PYTHON'
}

try {
    if ([Environment]::OSVersion.Platform -ne 'Win32NT') { throw 'WINDOWS' }
    if (($Wheel -and $DownloadTzdata) -or (($Wheel -or $DownloadTzdata) -and $Action -notin @('Initialize','InitializePersistent'))) {
        throw 'OPTIONS'
    }
    if ($Action -in @('S2RemainderReleaseReview','S2RemainderIssue','S2RemainderRun','S2RemainderRevoke','S2CarryReleaseReview','S2CarryIssue','S2CarryRun','S2CarryRevoke','S2CarrySettle','S2Run','S2ReleaseReview','S2Issue','S2ManagedRun','S2Revoke','S2PersonalReleaseReview','S2PersonalIssue','S2PersonalRun','S2ResidualReleaseReview','S2ResidualIssue','S2ResidualRun','S2KeyReleaseReview','S2KeyIssue','S2KeyRun','S2ManualSettle','S2ResumeSelect','S2ResumeRecord','S2ResumeReleaseReview','S2ResumeIssue','S2ResumeRun')) {
        if ($Lane -ne 'live' -or !$ExpectedCommit -or $PythonExecutable -or $Model -or $Stage) {
            throw 'OPTIONS'
        }
    } elseif ($Lane -ne 'offline' -or $Action -in @('CountOnlyApprove','CountOnlyRun','SmokeRun')) {
        throw 'OPTIONS'
    }
    if (($Action -like 'S2Remainder*' -or $Action -like 'S2Carry*' -or $Action -like 'S2Evidence*' -or $Action -like 'S2Account*' -or $Action -like 'S2Residual*' -or $Action -like 'S2Key*') -and ($PythonExecutable -or !$ExpectedCommit)) { throw 'OPTIONS' }
    $local = [Environment]::GetFolderPath('LocalApplicationData')
    if ($local -notmatch '^[a-zA-Z]:\\' -or $local -ne $env:LOCALAPPDATA -or
        $Runtime -notmatch '^[a-zA-Z]:\\' -or
        !([IO.Path]::GetFullPath($Runtime).StartsWith($local+'\',[StringComparison]::OrdinalIgnoreCase))) {
        throw 'LOCAL_ONLY'
    }
    if ([IO.Path]::GetFullPath($Runtime) -ne (Join-Path $local 'AI-Chem-B4-B3-6')) {
        throw 'LOCAL_ONLY'
    }
    $exe = Find-AgentPython
    $entry = Join-Path $PSScriptRoot 'agent.py'
    $arguments = @('-I','-S','-B','-X','utf8',$entry,$Action,'--runtime',$Runtime)
    if ($Wheel) { $arguments += @('--wheel',(Get-Item -LiteralPath $Wheel).FullName) }
    if ($DownloadTzdata) { $arguments += '--download' }
    if ($ExpectedCommit) { $arguments += @('--expected',$ExpectedCommit) }
    if ($Model) { $arguments += @('--model',$Model) }
    if ($Stage) { $arguments += @('--stage',$Stage) }
    $arguments += @('--lane',$Lane,'--host-pid',[string]$PID)
    $result = & $exe @arguments
    $code = $LASTEXITCODE
    if (!$result) { throw 'EMPTY' }
    $report = ConvertFrom-Json -InputObject $result
    if (!$Json) {
        Write-Host $report.summary
        if ($report.PSObject.Properties['error']) { Write-Host ('error=' + $report.error) }
        if ($report.PSObject.Properties['valid_until']) { Write-Host ('expires_KST=' + $report.valid_until.kst) }
    }
    if (!$Json -and $report.PSObject.Properties['remainder']) {
        $r = $report.remainder
        if ($r.PSObject.Properties['models']) {
            foreach ($p in $r.models.PSObject.Properties) {
                $v = $p.Value
                Write-Host "$($p.Name) requests=$($v.requests) status=$($v.status) paid_nUSD=$($v.settled_nusd) held_nUSD=$($v.unresolved_nusd) grade=$($v.grade) next=$($v.next_action)"
            }
        }
        if ($r.PSObject.Properties['evidence_blockers']) {
            Write-Host ('decisions=' + ($r.pending_decisions -join ',') + ' not_evaluated=' + ($r.not_evaluated -join ','))
            Write-Host ('evidence=' + ($r.evidence_blockers -join ',') + ' code=' + ($r.code_blockers -join ','))
        }
    } else { Write-Output $result }
    exit $code
} catch {
    $reason = $_.Exception.Message
    if ($reason -notin @('OPTIONS','WINDOWS','LOCAL_ONLY','LINK','DACL','OWNER','INHERITANCE','PYTHON')) {
        $reason = 'WINDOWS_SETUP'
    }
    Write-Output (ConvertTo-Json -Compress -InputObject @{error=$reason; live_api_approval=$false; live_dispatch='HOLD'})
    exit 4
}
