"""Windows B2 actions reached after the isolated driver's source, ACL and campaign checks."""
from dataclasses import asdict
import os
from uuid import uuid4
import sys
import time

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import Stop, check, count_only, persistence, tariff_evidence as evidence
from ai_chem_agent.profiles import MODELS
from ai_chem_agent.readiness import observe_offline, publish
from ai_chem_agent.security import create_private, verify, write_new
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import (Grant, CountGrant, COUNT_MATRIX, COUNT_TTL, COUNT_URL,
                                        digest, rehearsal_grant, schedule, scope, LIVE_OPERATIONS, RISK_LANES, CHECK_LANES, PERSONAL_LANES, RESIDUAL_LANES, KEY_LANES)
from ai_chem_agent.smoke_report import documents, plan, reconcile
from ai_chem_agent.smoke_secret import WindowsChannel
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Question, Replica, COUNT_FIELDS

WIN = os.name=='nt'


def setup(root,head,create,out):
    context = scope(head)
    folders = [root/'state',root/'audit',root/'live',root/'reports'/'b2']
    extra = ()
    if root.name=='AI-Chem-B3-C-1':
        extra = ('s2-offline',)
    if root.name in ('AI-Chem-B4-A','AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'):
        extra = ('s2-offline',*RISK_LANES)
    if root.name in ('AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'):
        extra += CHECK_LANES
    if root.name in ('AI-Chem-B4-B2','AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'):
        extra += PERSONAL_LANES
    if root.name in ('AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'):
        extra += RESIDUAL_LANES
    if root.name in ('AI-Chem-B4-B3-1', 'AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'):
        extra += KEY_LANES
    folders.extend(root/lane for lane in extra)
    for folder in folders:
        if create and not os.path.lexists(folder):
            create_private(folder)
        verify(folder,directory=True,root=True)
    lanes = ('offline','live') if WIN else ('offline',)
    lanes += extra
    installation = persistence.marker(root,context,lanes,create)
    out.update(installation=installation,scope_digest=digest(context),
               windows_persistence='NOT_RUN',persistence_status='PERSISTENCE_NOT_RUN',
               same_installation_other_process=False)


def host_check(root,args,out,offline):
    if not WIN:
        return
    try:
        persistence.native_locations(root)
    except (Stop,OSError,KeyError):
        out.update(windows_persistence='BLOCKED',persistence_status='PERSISTENCE_BLOCKED')
        if args.action in persistence.ACTIONS:
            raise Stop('PERSISTENCE_ROOT') from None
        return
    run = None
    if args.action in ('PersistenceStart','PersistenceVerify'):
        check(offline['full_replay'] and args.lane=='offline','OFFLINE_REQUIRED')
        run = persistence.launch(args.host_pid)
    status,first,second = persistence.continuity(root,out['installation'],args.action,run)
    out.update(windows_persistence=status,persistence_status='PERSISTENCE_'+status,
               first_receipt=first,second_receipt=second,
               same_installation_other_process=status=='PASS')


def read_grant(root,context):
    path = root/'state'/'smoke-approval.json'
    g = load_grant(path,Grant)
    g.verify(context,int(time.time()),False)
    return g


def load_grant(path,cls):
    check(os.path.lexists(path),'APPROVAL_REQUIRED')
    verify(path)
    check(path.stat().st_size<=8192,'APPROVAL_SCOPE')
    return decode_grant(path.read_bytes(),cls)


def decode_grant(data,cls):
    raw = loads(data)
    check(type(raw) is dict and set(raw)==set(cls.__dataclass_fields__),'APPROVAL_SCOPE')
    tuples = ('models','stages','model_limits')
    if 'endpoints' in cls.__dataclass_fields__:
        tuples += ('endpoints',)
    for key in tuples:
        check(type(raw[key]) is list,'APPROVAL_SCOPE')
        raw[key] = tuple(raw[key])
    return cls(**raw)


def preflight(root,ctx,out,offline):
    # Reopening and replaying the hash chain is separate from counting fixture scores.
    preview = {}
    for model in MODELS:
        q = Question('S1','G4',model,1024)
        try:
            pair = q.build()
            preview[model] = dict(**pair.binding,bytes=len(pair.count),verified_input_tokens=None)
        finally:
            q.conv.close()
    statuses = dict(SOURCE_INTEGRITY='PASS',CONTRACT_INTEGRITY='PASS',DATASET_INTEGRITY='PASS',
                    MODEL_PROFILE_VALIDATION='PASS',PRICING_PROFILE_VALIDATION='UNVERIFIED',
                    TOKEN_COUNT_ADAPTER='PASS',VERIFIED_BOUND_POLICY='BLOCKED',COST_LEDGER='PASS',
                    COST_RECOVERY='BLOCKED' if offline['disposition']=='HOLD' else 'PASS',
                    WINDOWS_BOOTSTRAP=out['gates']['WINDOWS_BOOTSTRAP'],
                    WINDOWS_NATIVE_ACL=out['gates']['WINDOWS_NATIVE_ACL'],
                    WINDOWS_PERSISTENCE=out['windows_persistence'],
                    SECRET_PROVIDER_IMPLEMENTATION='PASS',SECRET_ACTUAL_ACCESS='NOT_RUN',
                    TRANSPORT_IMPLEMENTATION='PASS',OFFLINE_SMOKE_REPLAY=(
                        'PASS' if offline['full_replay'] else
                        'FAIL' if offline['disposition']=='HOLD' else 'NOT_RUN'),
                    ACCOUNT_ACCESS='NOT_RUN',PROVIDER_COMPATIBILITY='NOT_RUN',
                    LIVE_API_APPROVAL='APPROVAL_REQUIRED',MODEL_EVALUATION='NOT_RUN',
                    LIVE_DISPATCH='BLOCKED')
    blockers = []
    for name in ('WINDOWS_PERSISTENCE','WINDOWS_NATIVE_ACL','WINDOWS_BOOTSTRAP','OFFLINE_SMOKE_REPLAY'):
        if statuses[name]!='PASS':
            blockers.append(name)
    grant = None
    try:
        check(root.name not in ('AI-Chem-B4-A','AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'),'APPROVAL_REQUIRED')
        grant = read_grant(root,ctx)
    except Stop as exc:
        blockers.append(str(exc))
    # Report independent evidence even with no local grant or Windows installation.
    statuses.update(REQUEST_EQUIVALENCE='PASS',BILLABLE_INPUT_BOUND='UNVERIFIED',
                    GENERATION_COST_BOUND='UNVERIFIED', BUDGET_RESERVATION='BLOCKED',
                    COUNT_ONLY_READINESS='BLOCKED', GENERATION_READINESS='BLOCKED')
    for name,validate in (('TARIFF_EVIDENCE',lambda:[evidence.price_pin(m) for m in MODELS]),
                          ('COUNT_FEE_EVIDENCE',evidence.count_fee_usd),
                          ('OUTPUT_BOUND',evidence.output_pin)):
        try:
            validate()
            statuses[name]='PASS'
        except Stop as exc:
            statuses[name]='UNVERIFIED'
            if grant and grant.operation=='COUNT_ONLY' and name!='COUNT_FEE_EVIDENCE':
                continue
            if str(exc) not in blockers:
                blockers.append(str(exc))
    statuses['PRICING_PROFILE_VALIDATION']=statuses['TARIFF_EVIDENCE']
    if not LIVE_OPERATIONS:
        blockers.append('GENERAL_SMOKE_DISABLED')
    if not grant or grant.operation!='COUNT_ONLY':
        blockers.append('GENERATION_COST_BOUND_UNVERIFIED')
    if WIN:
        ledger = Journal(root/'live',ctx)
        live = ledger.read()
        if live.held:
            statuses['COST_RECOVERY']='BLOCKED'
            blockers.append('CAMPAIGN_HELD')
        elif live.steps and grant:
            rows = grant.verify(ctx,int(time.time()),False)
            if live.manifest!=digest([asdict(grant),[asdict(t) for t in rows]]):
                blockers.append('APPROVAL_CHANGED')
            elif reconcile(ledger)['disposition']=='COMPLETE':
                blockers.append('SCOPE_COMPLETE')
    state = 'BLOCKED'
    if 'EXPIRED' in blockers:
        state='EXPIRED'
    elif blockers==['APPROVAL_REQUIRED']:
        state='READY_FOR_APPROVAL'
    elif not blockers:
        state='APPROVED_FOR_SMOKE'
        statuses['LIVE_API_APPROVAL']='PASS'
    out.update(smoke_readiness=statuses,blockers=blockers,approval_state=state,
               technical_state='TECHNICALLY_READY' if state in ('READY_FOR_APPROVAL','APPROVED_FOR_SMOKE')
               else 'BLOCKED')
    return grant,preview


def live(root,args,out,ctx,grant,unchanged):
    check(WIN and out['approval_state']=='APPROVED_FOR_SMOKE' and grant is not None,'LIVE_DISABLED')
    check(args.model in grant.models and args.stage in grant.stages,'APPROVAL_SCOPE')
    check(sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
    db = Journal(root/'live',ctx)
    # The CLI never accepts an input file, key, policy substitution or endpoint.
    display = dict(stage=args.stage,model=args.model,operation=grant.operation,
                   campaign=grant.campaign,models=grant.models,stages=grant.stages,
                   count_cap=grant.max_counts,generation_cap=grant.max_generations,
                   request_cap=grant.max_requests,maximum_nusd=grant.total_limit,
                   daily_nusd=grant.daily_limit,per_model_nusd=grant.model_limits,
                   per_request_nusd=grant.request_limit,input_cap=grant.input_limit,
                   output_cap=grant.output_limit,expires=grant.expires,scope=ctx,
                   stored=plan(ctx)['stored'],usage=reconcile(db)['totals'])
    print(canonical(display).decode(),file=sys.stderr,flush=True)
    phrase = 'SMOKE '+grant.fingerprint[:12]+' '+args.stage
    print('Confirm exactly '+phrase,file=sys.stderr,flush=True)
    check(input()==phrase,'CANCELLED')

    def confirm():
        check(unchanged() and read_grant(root,ctx)==grant,'APPROVAL_CHANGED')
        verify(root/'audit',directory=True,root=True)
        verify(root/'state',directory=True,root=True)
        db.private()

    confirm()
    out.update(api_synthetic='ONE_STAGE',actual_api_requests=None,actual_cost_usd=None,
               operational_budget_nusd=grant.total_limit,live_api_approval=True,
               verified_live_bound='NOT_APPLICABLE' if grant.operation=='COUNT_ONLY' else 'PER_REQUEST_ONLY')
    try:
        Stage(db,grant,WindowsChannel(grant,db,confirm)).run(args.model,args.stage)
    finally:
        out['smoke'] = reconcile(db)


def commands(root,args,out,unchanged):
    action = args.action
    ctx = scope(out['commit'])
    sim = Journal(root/'offline',ctx)
    review = action in ('GenerationReview','GenerationRehearsal','ExportGenerationReview')
    if review:
        check(args.lane=='offline' and not args.model and not args.stage,'OFFLINE_ONLY')
    if action in ('SmokeDryRun','GenerationRehearsal'):
        check(args.lane=='offline','OFFLINE_ONLY')
        before = sim.read()
        check(not before.held, 'REVIEW_REQUIRED')
        # Only an explicit rehearsal resumes between passed stages. Reuse this
        # installation's synthetic ledger, including any completed dry run.
        if not before.steps or action=='GenerationRehearsal':
            start = before.plan['not_before'] if before.plan else int(time.time())
            grant = rehearsal_grant(sim,start)
            with observe_offline(sim.root,smoke=True):
                for model,stage in schedule(grant.models,grant.stages)[len(before.steps):]:
                    Stage(sim,grant,Replica()).run(model,stage)
        check(reconcile(sim)['disposition']=='COMPLETE','REVIEW_REQUIRED')
    offline = reconcile(sim)
    if offline['full_replay']:
        out['offline_functional']='OFFLINE_FUNCTIONAL_PASS'
    host_check(root,args,out,offline)
    if action.startswith('S2') or action=='ExportS2Report':
        from s2_actions import commands as pilot_commands
        pilot_commands(root,args,out,ctx,offline,unchanged)
        check(unchanged(),'SOURCE_CHANGED')
        return
    grant,preview = preflight(root,ctx,out,offline)
    if action.startswith('CountOnly') or action in ('ExportCountReport','Readiness'):
        count_actions(root,args,out,ctx,offline,unchanged)
    if review:
        from ai_chem_agent import generation_review
        report = generation_review.report(ctx)
        history = sim.read()
        check(history.tip==offline['audit_tip'],'AUDIT_CHANGED')
        report.update(synthetic_journal=offline,synthetic_metrics=generation_review.summary(history))
        out.update(generation_review=report,smoke=offline)
        if action=='ExportGenerationReview':
            filename = 'generation-'+digest(report)[:24]+'.json'
            publish(root/'reports'/'b2',{filename:canonical(report)},True)
            out['export'] = filename
    if action=='TokenCountPreview':
        out['fields']=COUNT_FIELDS
        out['preview']=preview
    if action=='SmokePlan':
        out['plan']=plan(ctx)
    if action=='SmokeRun':
        live(root,args,out,ctx,grant,unchanged)
    if action in ('SmokeDryRun','SmokeStatus','CostReconcile','ExportSmokeReport'):
        check(args.lane=='offline' or WIN,'WINDOWS_REQUIRED')
        db = sim if args.lane=='offline' else Journal(root/'live',ctx)
        out['smoke']=reconcile(db)
        if action=='ExportSmokeReport':
            files=documents(db,out['smoke_readiness'])
            name=args.lane+'-'+digest({k:digest(v.hex()) for k,v in files.items()})[:16]
            folder=root/'reports'/'b2'/name
            if not os.path.lexists(folder):
                create_private(folder)
            publish(folder,files,True)
            out.update(export=name,files=sorted(files))
    check(unchanged(),'SOURCE_CHANGED')


def prompt_count(action, plan, installation, progress):
    check(sys.stdin.isatty() and sys.stderr.isatty(), 'CONSOLE')
    print(canonical(dict(plan=plan,installation=installation,completed=progress,
                         lifetime_s=COUNT_TTL, generation=False, live_dispatch='HOLD',
                         outbound='fixed G4 synthetic input, instructions and response schema only',
                         store='digests, counts, status and times only')).decode(),
          file=sys.stderr,flush=True)
    phrase = action+' S1 '+digest([plan,installation,progress])[:12]
    print('Confirm exactly '+phrase,file=sys.stderr,flush=True)
    check(input()==phrase,'CANCELLED')


def count_actions(root,args,out,ctx,offline,unchanged):
    action = args.action
    active = action in ('CountOnlyApprove','CountOnlyRun')
    if action!='Readiness':
        check(args.lane==('live' if active else 'offline') and not args.model and not args.stage,
              'EXPLICIT_SCOPE')
    installation = out['installation']
    status = out['smoke_readiness']
    state = dict(capability='COUNT_ONLY',approval='MISSING',readiness='BLOCKED',
                 credential='WINDOWS_CONSOLE_REQUIRED',observed='NOT_RUN',blockers=[])
    state['interactive_console'] = bool(sys.stdin and sys.stderr and
                                        sys.stdin.isatty() and sys.stderr.isatty())
    out['count_only'] = state
    blockers = state['blockers']
    required = ('WINDOWS_BOOTSTRAP','WINDOWS_NATIVE_ACL','WINDOWS_PERSISTENCE',
                'OFFLINE_SMOKE_REPLAY','COST_RECOVERY','COUNT_FEE_EVIDENCE')
    blockers.extend(k for k in required if status[k]!='PASS')
    if not WIN:
        blockers.append('WINDOWS_REQUIRED')
    if not offline['full_replay'] or offline['disposition']!='COMPLETE':
        blockers.append('OFFLINE_REQUIRED')
    if status['COUNT_FEE_EVIDENCE']!='PASS':
        check(not active,'COUNT_TARIFF_UNVERIFIED')
        return
    plan = count_only.plan(ctx)
    if action=='CountOnlyPlan':
        out['count_plan'] = plan
    if not WIN or root.name in ('AI-Chem-B4-A','AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3','AI-Chem-B4-B3-1','AI-Chem-B4-B3-2','AI-Chem-B4-B3-3','AI-Chem-B4-B3-4','AI-Chem-B4-B3-5','AI-Chem-B4-B3-6'):
        check(not active and action not in ('CountOnlyReconcile','ExportCountReport'),
              'WINDOWS_REQUIRED')
        return

    db = Journal(root/'live',ctx)
    path = root/'state'/'count-only.json'
    grant = load_grant(path,CountGrant) if os.path.lexists(path) else None
    report = count_only.report(db,installation,grant)
    state.update(observed=report['disposition'],measured=report['measured'])
    if grant:
        state.update(expires=grant.expires,run_id=grant.fingerprint)
        try:
            count_only.verify_grant(db,installation,grant,int(time.time()))
            state['approval']='VALID'
        except Stop as exc:
            state['approval']=str(exc)
            blockers.append(str(exc))
    if report['disposition'] in ('COMPLETE','HOLD'):
        blockers.append('SCOPE_'+report['disposition'])
    if not grant and action!='CountOnlyApprove':
        blockers.append('APPROVAL_REQUIRED')
    if not blockers and grant:
        status['COUNT_ONLY_READINESS']=state['readiness']='READY_FOR_CONFIRMATION'
    if action in ('CountOnlyReconcile','ExportCountReport'):
        out['count_report']=report
        if action=='ExportCountReport':
            filename='count-s1-'+digest(report)[:24]+'.json'
            publish(root/'reports'/'b2',{filename:canonical(report)},True)
            out['export']=filename
        return
    if not active:
        return

    if blockers:
        raise Stop(blockers[0])
    check(args.expected==ctx['commit'] and root.name.casefold()=='ai-chem-b3-a'
          and out['offline_validation']=='PASS' and out['venv'],'EXPLICIT_SCOPE')

    def confirm():
        check(unchanged() and scope(ctx['commit'])==ctx, 'SOURCE_CHANGED')
        persistence.native_locations(root)
        check(persistence.marker(root,ctx,('offline','live'))==installation,'INSTALLATION_CHANGED')
        check(persistence.continuity(root,installation,'PersistenceStatus')==
              ('PASS',out['first_receipt'],out['second_receipt']), 'RECEIPT')
        check(reconcile(Journal(root/'offline',ctx))['audit_tip']==offline['audit_tip'],
              'AUDIT_CHANGED')
        verify(root/'audit',directory=True,root=True)
        if grant:
            check(load_grant(path,CountGrant)==grant,'APPROVAL_CHANGED')
            count_only.verify_grant(db,installation,grant,int(time.time()))

    confirm()
    if action=='CountOnlyApprove':
        check(grant is None and not db.read().steps,'APPROVAL_EXISTS')
        prompt_count('APPROVE COUNT_ONLY',plan,installation,0)
        confirm()
        now = int(time.time())
        approved = CountGrant(
            approval_id=uuid4().hex,campaign='count-b3',operation='COUNT_ONLY',mode='API_SYNTHETIC',
            scope_digest=digest(ctx),models=MODELS,stages=('S1',),not_before=now,
            expires=now+COUNT_TTL,duration=COUNT_TTL,total_limit=0,daily_limit=0,
            model_limits=(0,)*4,request_limit=0,max_requests=4,max_counts=4,max_generations=0,
            input_limit=8192,output_limit=1024,commit=ctx['commit'],installation=installation,
            journal_id=db.read().installation,plan_digest=COUNT_MATRIX,endpoint=COUNT_URL)
        count_only.verify_grant(db,installation,approved,now)
        write_new(path,canonical(asdict(approved)))
        check(load_grant(path,CountGrant)==approved,'APPROVAL_CHANGED')
        state.update(approval='VALID',expires=approved.expires,run_id=approved.fingerprint,
                     readiness='READY_FOR_CONFIRMATION')
        status['COUNT_ONLY_READINESS']=state['readiness']
        return

    check(grant is not None and state['approval']=='VALID','APPROVAL_REQUIRED')
    prompt_count('RUN COUNT_ONLY',plan,installation,report['measured'])
    confirm()
    check(db.read().tip==report['audit_tip'],'AUDIT_CHANGED')
    channel = WindowsChannel(grant,db,confirm)
    out.update(api_synthetic='COUNT_ONLY',actual_api_requests=None,actual_cost_usd=None)
    status['COUNT_ONLY_READINESS']=state['readiness']='BLOCKED'
    state['observed']='UNKNOWN'
    result = count_only.execute(db,installation,grant,channel)
    out.update(count_report=result,actual_api_requests=result['measured']-report['measured'],
               actual_cost_usd=0)
    status['SECRET_ACTUAL_ACCESS']='USED_IN_SESSION'
    state.update(observed=result['disposition'],measured=result['measured'])
    blockers.append('SCOPE_COMPLETE')
