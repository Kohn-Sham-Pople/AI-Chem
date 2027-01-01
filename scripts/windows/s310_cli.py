"""B3.10 standalone Windows audit. The only actions are publish and verify."""
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if __name__=='__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
            sys.flags.utf8_mode and os.name=='nt'):
        raise SystemExit('ISOLATION_REQUIRED')
    sys.path[:0] = [str(HERE),str(REPO/'agent_host'),str(REPO/'src')]

from ai_chem_agent import Stop, boundary_check, check, operations as ops, persistence, security
from ai_chem_agent.smoke_policy import digest, scope
import campaign_offline as archive
import campaign_review as review
import s3_cli
import s3_policy
import s39_acceptance
import s39_engine
import s39_incident
import s39_policy as p
import s310_audit as audit
import s310_exports
import s310_response


def historical(local,head,tree):
    import agent
    from ai_chem_agent.readiness import zone_ready
    runtime = local/ops.REMAINDER_ROOT
    hot,history,astra = local/archive.ROOT,local/s3_policy.ROOT,local/p.ROOT
    def sources():
        archive.source(REPO,head,audit.PARENT,tree)
        archive.source(local/(p.ROOT+'-src'),audit.PARENT,p.PARENT,audit.TREE)
        archive.source(local/(s3_policy.ROOT+'-src'),p.PARENT,s3_policy.HOTFIX,p.TREE)
        archive.source(local/(archive.ROOT+'-src'),s3_policy.HOTFIX,archive.PARENT,s3_policy.TREE)
        archive.source(local/(runtime.name+'-src'),review.BASE,ops.B36_PARENT,review.TREE)
        return True
    sources()
    agent.contract_check(agent.CONTRACT)
    persistence.native_locations(runtime)
    agent.runtime(runtime,False)
    check(agent.windows_setup(SimpleNamespace(action='Audit',child=True),runtime) and zone_ready(),'RUNTIME')
    p.policy()
    binding,_,ready = s3_cli.archive_binding(history,p.PARENT,p.TREE,runtime,hot,sources)
    sol = s3_cli.Book(history,binding,ready,s3_cli.Clock())
    evidence = s39_incident.audit(sol)
    def guard():
        ready()
        check(s39_incident.snapshot(sol)==evidence['archive'],'SOL_CHANGED')
    # The parent checkout is verified independently. Never bind the new tree to its grant.
    prior = dict(binding['prior'],s3=evidence)
    release = dict(lane='operator',installation=persistence.identity(astra,True),
                   operator=binding['operator'],prior=prior,source=scope(audit.PARENT),
                   tree=audit.TREE,policy=p.PIN,text=p.TEXT)
    def verify():
        s39_acceptance.verify(astra,release,guard)
    return sol,s39_engine.Followup(astra,release,verify,s3_cli.Clock())


def publish(folder,result,release,stable,create):
    stable()
    if not os.path.lexists(folder):
        check(create,'AUDIT_MISSING')
        security.create_private(folder)
    ident = persistence.identity(folder,True)
    body = dict(result,release=release,installation=ident)
    receipt = dict(report=digest(body),release=release,live_dispatch='HOLD')
    names = ('s3-audit.json','receipt.json')
    present = {item.name for item in folder.iterdir()}
    check(present in (set(),{names[0]},set(names)),'AUDIT_FILES')
    for name,value in zip(names,(body,receipt)):
        path = folder/name
        def before():
            stable()
            check(persistence.identity(folder,True)==ident,'DIRECTORY_CHANGED')
            if name==names[1]:
                s3_cli.verify_file(folder/names[0],body)
        before()
        if create:
            archive.publish(path,value,before)
        s3_cli.verify_file(path,value)
    before()
    check({item.name for item in folder.iterdir()}==set(names),'AUDIT_FILES')
    s3_cli.verify_file(folder/names[1],receipt)


def display(result,comparison):
    astra = result['astra']
    print('AUDIT=PASS','S3_HTTP='+str(result['s3_http']),
          'S3_LOCAL_TOOLS='+str(result['s3_local_tools']),'ASTRA_GRADE='+astra['grade'])
    print('ASTRA_REFERENCE_NUSD='+str(astra['reference']),
          'COMBINED_UNRESOLVED_NUSD='+str(result['combined_unresolved']),
          'COMBINED_EXPOSURE_NUSD='+str(result['combined_exposure']))
    for name in ('sol','astra'):
        m = result[name]
        print(name.upper(),m['reason'],m['grade'],'HTTP',m['http'],'보류',m['held'],'참고',m['reference'])
    print('UTC',astra['time']['utc'],'KST',astra['time']['kst'])
    print('선택 CSV',comparison)
    print('선택 자료 위치 %LOCALAPPDATA%\\'+audit.CSV_ROOT+' · completions_usage_*.csv 및 cost_*.csv 각 1개')
    print('EXTERNAL_BILL='+result['external_bill'],'LIVE_DISPATCH=HOLD NEW_REAL_API_CALLS=0 OPERATIONAL_BUDGET=0')


def execute(action,head,tree,report_pin,tip_pin):
    import agent
    check(action in ('Audit','Verify') and os.name=='nt' and
          all(re.fullmatch('[a-f0-9]{40}',v) for v in (head,tree)),'WINDOWS')
    local = Path(os.environ['LOCALAPPDATA'])
    check(REPO==local/(audit.ROOT+'-src'),'LOCATION')
    root = local/audit.ROOT
    agent.confined(root)
    sol,astra = historical(local,head,tree)
    result,stamps = audit.replay(sol,astra,report_pin,tip_pin)
    with boundary_check.no_external_io():
        result['compatibility'] = s310_response.self_check()
    def stable():
        audit.unchanged(sol,astra,stamps)
    publish(root,result,dict(head=head,tree=tree),stable,action=='Audit')
    if action=='Verify':
        comparison = s310_exports.optional(local/audit.CSV_ROOT,result['astra'],astra.prior)
        stable()
        display(result,comparison)
    else:
        print('과거 실행권 소모·보고서 대조 및 독립 감사 자료 저장 완료 · HOLD')


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        reason = str(exc) if isinstance(exc,Stop) else {
            FileNotFoundError:'MISSING_RECORD',PermissionError:'PERMISSION',KeyError:'RECORD_FIELDS',
            ValueError:'RECORD_FORMAT',OSError:'READ_FAILED'}.get(type(exc),'LOCAL_CHECK')
        print(reason if re.fullmatch('[A-Z0-9_]{1,64}',reason) else 'LOCAL_CHECK')
        sys.exit(4)
