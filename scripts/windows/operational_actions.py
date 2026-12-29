"""Windows composition root. The acceptance action cannot select any operational ports."""
import os
import time
from pathlib import Path
import subprocess
import sys

from ai_chem_agent import account, boundary_check, check, operations, key_limit, personal, residual, persistence, risk, s2, Stop
from ai_chem_agent.security import verify
from ai_chem_agent.smoke_policy import digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.provenance import canonical


def release_tree(commit):
    repo = Path(__file__).resolve().parents[2]
    raw = subprocess.check_output(['git','--no-optional-locks','-C',str(repo),'show','-s',
                                   '--format=%H %P %T','HEAD'],stderr=subprocess.DEVNULL,timeout=20)
    head,parent,tree = raw.decode('ascii').split()
    check(head==commit and parent==operations.B36_PARENT,'OFFLINE_RELEASE')
    return tree


def managed(root,args,out,ctx,offline,prior,unchanged,db,summary):
    from s2_actions import history, operator, prior_snapshot
    action = args.action
    resume_action = action in operations.RESUME_ACTIONS
    csv_review = action=='S2CSVReview' or (
        root.name==operations.RESUME_ROOT and db is not None and
        action in ('S2Reconcile','ExportS2Report') and
        os.path.lexists(root.with_name('AI-Chem-Luna-settlement-v1')))
    live = action in operations.ACTIONS or resume_action
    if resume_action or csv_review:
        check(root.name==operations.RESUME_ROOT and db and prior,'WINDOWS_REQUIRED')
    use_key = action.startswith('S2Key')
    use_b3 = action.startswith('S2Residual')
    interactive = action in ('S2AccountPreview','S2AccountRecord','S2AccountWithdraw',
                             'S2ResidualPreview','S2ResidualRecord','S2ResidualWithdraw',
                             'S2KeyPreview','S2KeyRecord','S2KeyWithdraw')
    use_personal = action in operations.PERSONAL_ACTIONS
    tree = release_tree(ctx['commit'])
    installation = out['installation']
    lanes = ('offline','live') if db else ('offline',)
    lanes += ('s2-offline',*risk.RISK_LANES,*boundary_check.LANES)
    examples = summary['risk']['examples']
    policy = key_limit.policy()
    check(policy['scenario_s2_nusd']=={k:v['s2_nusd'] for k,v in summary['plan']['scenarios'].items()},
          'ARITHMETIC')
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
    if exercise and root.name in (operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
        from ai_chem_agent import resume_check
        out['resume_checks'] = resume_check.exercise(root,ctx,tree)
        if root.name in (operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
            from ai_chem_agent import carry_check
            out['carry_checks'] = carry_check.exercise(root,ctx,tree)
        if root.name in (operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
            from ai_chem_agent import capacity_check
            out['capacity_checks'] = capacity_check.exercise(root,ctx,tree)
        if root.name==operations.REMAINDER_ROOT:
            from ai_chem_agent import remainder_check
            out['remainder_check'] = remainder_check.exercise(root,ctx,tree)
    # Retain B4-A's illustrative report separately. Its constant missing list is
    # not an assessment of the new release.
    summary['risk']['scope'] = 'B4_A_FIXTURES_ONLY'
    checks = [x for x in summary['strict_blockers'] if x in (
        'WINDOWS_REQUIRED','VERIFIED_INSTALLATION_REQUIRED','INSTALLATION_RECEIPTS',
        'OFFLINE_REQUIRED','REHEARSAL_REQUIRED','REVIEW_REQUIRED')]
    if not ok or len(results)!=len(boundary_check.LANES):
        checks.append('BOUNDARY_CHECK_REQUIRED')
    if not db:
        check(not (live or interactive),'WINDOWS_REQUIRED')
        _,facts = personal.assess(None,dict(realm='WINDOWS'),int(time.time()),())
        summary['personal'] = dict(evidence=facts,active=False,decisions=0,default='STRICT',
                                   blockers=sorted(set(checks+list(operations.REQUIRED)+
                                            ['PRICE_SCOPE_UNVERIFIED','OFFLINE_RELEASE'])))
        _,facts = residual.assess(None,dict(realm='WINDOWS'),int(time.time()),())
        summary['residual'] = dict(summary['personal'],evidence=facts,
            review=residual.explain(facts,0,summary['personal']['blockers']))
        _,facts = key_limit.assess(None,dict(realm='WINDOWS'),int(time.time()),())
        summary['key'] = dict(summary['personal'],evidence=facts,
            review=residual.explain(facts,0,summary['personal']['blockers']))
        state = dict(implementation='CONNECTED',default='STRICT',provider_bound_status='UNVERIFIED',
                     active=False,decisions=0,release_eligible=False,actual_result='NOT_RUN',
                     blockers=sorted(set(checks+list(operations.REQUIRED)+
                                         ['PRICE_SCOPE_UNVERIFIED','OFFLINE_RELEASE'])))
    else:
        snapshot = None
        if action in operations.KEY_ACTIONS or resume_action or csv_review:
            snapshot = prior_snapshot(root)
            check(history(root)==prior and prior_snapshot(root)==snapshot,'PRIOR_CHANGED')

        def local():
            expected = (out['windows_persistence'],out['first_receipt'],out['second_receipt'])
            if live or csv_review or action in ('S2AccountRecord','S2ResidualRecord','S2KeyRecord'):
                check(unchanged() and scope(ctx['commit'])==ctx,'SOURCE_CHANGED')
                verify(root/'audit',directory=True,root=True)
                persistence.native_locations(root)
                check_installation()
                if snapshot:
                    check(prior_snapshot(root)==snapshot,'PRIOR_CHANGED')
                else:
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

        if resume_action or csv_review:
            from ai_chem_agent import resume, settlement
            io = operations.LocalIO()
            book = settlement.Book(db,local,io,prior)
            b = local()
            check(not b.blockers or not resume_action,'OFFLINE_REQUIRED')
            if resume_action:
                check(args.host_pid and sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
                if action=='S2ManualSettle':
                    book.settle()
                elif action=='S2ResumeSelect':
                    resume.select(book)
                else:
                    book.verify(b,lock=True)
                    desk = operations.Desk(db,local,io,key=True,book=book)
                    if action=='S2ResumeRecord':
                        out['observation'] = personal.interview(desk,store=True)
                    elif action=='S2ResumeReleaseReview':
                        desk.review_release()
                    elif action=='S2ResumeIssue':
                        out['valid_until'] = operations.expiry(desk.issue().expires)
                    elif action=='S2ResumeRun':
                        out.update(actual_api_requests=None,actual_cost_usd=None)
                        try:
                            desk.run()
                        finally:
                            summary['live'] = s2.review(db)
            out['reconciliation'] = book.summary(local())
            if not out['reconciliation']['effective_unresolved']:
                summary['strict_blockers'] = [r for r in summary['strict_blockers'] if r!='PRIOR_UNRESOLVED']
            live = False  # never fall through to a legacy operational action
        independent = operations.Desk(db,local,operations.LocalIO())
        operator_desk = operations.Desk(db,local,operations.LocalIO(),operator=True)
        residual_desk = operations.Desk(db,local,operations.LocalIO(),residual=True)
        key_desk = operations.Desk(db,local,operations.LocalIO(),key=True)
        desk = independent
        if use_key:
            desk = key_desk
        elif use_b3:
            desk = residual_desk
        elif use_personal or interactive:
            desk = operator_desk
        if interactive:
            check(args.host_pid and sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
            if action in ('S2AccountWithdraw','S2ResidualWithdraw','S2KeyWithdraw'):
                personal.withdraw(desk)
            else:
                out['observation'] = personal.interview(desk,store=action.endswith('Record'))
        if live:
            check(args.host_pid and sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
            if action in ('S2ReleaseReview','S2PersonalReleaseReview','S2ResidualReleaseReview','S2KeyReleaseReview'):
                desk.review_release()
            elif action in ('S2Issue','S2PersonalIssue','S2ResidualIssue','S2KeyIssue'):
                out['valid_until'] = operations.expiry(desk.issue().expires)
            elif action in ('S2ManagedRun','S2PersonalRun','S2ResidualRun','S2KeyRun'):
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
            state = independent.status()
            summary['personal'] = operator_desk.status()
            summary['residual'] = residual_desk.status()
            summary['key'] = key_desk.status()
        except (Stop,ValueError,OSError,TypeError):
            if action not in ('S2Reconcile','ExportS2Report'):
                raise
            state = dict(active=False,blockers=['EVIDENCE_INVALID'],release_eligible=False)
            summary['personal'] = summary['residual'] = summary['key'] = state
    summary['managed'] = state
    summary['personal']['strict_reason'] = 'BOUND_UNVERIFIED'
    if action=='S2KeyCheck':
        out['key_check'] = summary['key']['review']
    if action=='S2ResidualCheck':
        out['residual_check'] = summary['residual']['review']
    if action=='S2AccountCheck':
        out['account_check'] = summary['personal']['evidence']
    summary['blockers'] = sorted(set(summary['strict_blockers']+state['blockers']))
    if 'reconciliation' in out:
        # Old desks stay closed. Their historical reason isn't a second outstanding charge.
        if not out['reconciliation']['effective_unresolved']:
            summary['blockers'] = [x for x in summary['blockers'] if x!='PRIOR_UNRESOLVED']
        out['reconciliation']['new_unresolved'] = summary['live']['totals']['unresolved']
        out['reconciliation']['new_exposure_nusd'] = summary['live']['totals']['exposure_nusd']
        summary['incident_effective'] = out['reconciliation']
    summary['required_evidence'] = {code:risk.REMEDY.get(code,'중단 후 기록 대조')
                                    for code in summary['blockers']}
    summary['strict'] = dict(provider_bound='UNVERIFIED',reason='BOUND_UNVERIFIED',
                             automatic_exception=False)
