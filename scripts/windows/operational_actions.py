"""Windows composition root. The acceptance action cannot select any operational ports."""
import os
from pathlib import Path
import subprocess
import sys

from ai_chem_agent import account, boundary_check, check, operations, persistence, risk, s2, Stop
from ai_chem_agent.security import verify
from ai_chem_agent.smoke_policy import CHECK_LANES, digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.provenance import canonical


def release_tree(commit):
    repo = Path(__file__).resolve().parents[2]
    raw = subprocess.check_output(['git','--no-optional-locks','-C',str(repo),'show','-s',
                                   '--format=%H %P %T','HEAD'],stderr=subprocess.DEVNULL,timeout=20)
    head,parent,tree = raw.decode('ascii').split()
    check(head==commit and parent==operations.BASE,'OFFLINE_RELEASE')
    return tree


def managed(root,args,out,ctx,offline,prior,unchanged,db,summary):
    from s2_actions import history, operator
    action = args.action
    live = action in operations.ACTIONS
    tree = release_tree(ctx['commit'])
    installation = out['installation']
    lanes = ('offline','live') if db else ('offline',)
    lanes += ('s2-offline',*risk.RISK_LANES,*CHECK_LANES)
    examples = summary['risk']['examples']
    ok = (offline['full_replay'] and summary['synthetic']['disposition']=='COMPLETE'
          and examples['risk-offline']['disposition']=='COMPLETE'
          and examples['overspend-offline']['incident']=='OVER_LIMIT')

    def check_installation():
        check(persistence.marker(root,ctx,lanes)==installation,'INSTALLATION_CHANGED')

    exercise = action=='S2BoundaryCheck'
    if exercise:
        check(ok and not (db and db.read().steps) and not any(
            os.path.lexists(root/'state'/('s2-'+name)) for name in
            ('approval.json','issue','release','consumed','revoked','decision-1')),
            'OFFLINE_REQUIRED')
    results = boundary_check.checks(root,ctx,installation,tree,check_installation,exercise)
    summary['boundary'] = results
    # Retain B4-A's illustrative report separately. Its constant missing list is
    # not an assessment of the new release.
    summary['risk']['scope'] = 'B4_A_FIXTURES_ONLY'
    checks = [x for x in summary['strict_blockers'] if x in (
        'WINDOWS_REQUIRED','VERIFIED_INSTALLATION_REQUIRED','INSTALLATION_RECEIPTS',
        'OFFLINE_REQUIRED','REHEARSAL_REQUIRED','REVIEW_REQUIRED')]
    if not ok or len(results)!=2:
        checks.append('BOUNDARY_CHECK_REQUIRED')
    if not db:
        check(not live,'WINDOWS_REQUIRED')
        state = dict(implementation='CONNECTED',default='STRICT',provider_bound_status='UNVERIFIED',
                     active=False,decisions=0,release_eligible=False,actual_result='NOT_RUN',
                     blockers=sorted(set(checks+list(operations.REQUIRED)+
                                         ['PRICE_SCOPE_UNVERIFIED','OFFLINE_RELEASE'])))
    else:
        def local():
            expected = (out['windows_persistence'],out['first_receipt'],out['second_receipt'])
            if live:
                check(unchanged() and scope(ctx['commit'])==ctx,'SOURCE_CHANGED')
                verify(root/'audit',directory=True,root=True)
                persistence.native_locations(root)
                check_installation()
                check(history(root)==prior,'PRIOR_CHANGED')
                seal = root/'state'/'s2-prior.json'
                verify(seal)
                check(seal.read_bytes()==canonical(prior['evidence_digest']),'PRIOR_CHANGED')
                check(persistence.continuity(root,installation,'PersistenceStatus')==expected,'RECEIPT')
                tips = {**{k:v['audit_tip'] for k,v in examples.items()},
                        **{k:v['tip'] for k,v in results.items()},
                        'offline':offline['audit_tip'],'s2-offline':summary['synthetic']['audit_tip']}
                for lane,tip in tips.items():
                    check(Journal(root/lane,ctx).read().tip==tip,'AUDIT_CHANGED')
            evidence = digest([prior['evidence_digest'],expected,offline['audit_tip'],
                               summary['synthetic']['audit_tip'],examples,results])
            return operations.Binding(tree,installation,operator(),evidence,tuple(checks))

        desk = operations.Desk(db,local,operations.LocalIO())
        if live:
            check(args.host_pid and sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
            if action=='S2ReleaseReview':
                desk.review_release()
            elif action=='S2Issue':
                out['valid_until'] = operations.expiry(desk.issue().expires)
            elif action=='S2ManagedRun':
                # On interruption, never claim zero requests or zero incurred cost.
                out.update(actual_api_requests=None,actual_cost_usd=None)
                try:
                    desk.run()
                finally:
                    summary['live'] = s2.review(db)
            else:
                raise Stop('EXPLICIT_SCOPE')
        if action=='S2Evidence':
            out['form'] = account.template()
            out['form']['account'].update(installation=installation,journal=db.read().installation)
        try:
            state = desk.status()
        except (Stop,ValueError,OSError,TypeError):
            if action not in ('S2Reconcile','ExportS2Report'):
                raise
            state = dict(active=False,blockers=['EVIDENCE_INVALID'],release_eligible=False)
    summary['managed'] = state
    summary['blockers'] = sorted(set(summary['strict_blockers']+state['blockers']))
    summary['required_evidence'] = {code:risk.REMEDY.get(code,'중단 후 기록 대조')
                                    for code in summary['blockers']}
    summary['strict'] = dict(provider_bound='UNVERIFIED',reason='BOUND_UNVERIFIED',
                             automatic_exception=False)
