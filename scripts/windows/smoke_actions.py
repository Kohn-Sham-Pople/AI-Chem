"""Windows B2 actions reached after the isolated driver's source, ACL and campaign checks."""
from dataclasses import asdict
import os
from pathlib import Path
import sys
import time

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import Stop, check
from ai_chem_agent.profiles import MODELS
from ai_chem_agent.readiness import observe_offline, publish
from ai_chem_agent.security import create_private, verify, write_new
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import (Grant, STAGES, digest, fixture_grant, schedule, scope, tariff)
from ai_chem_agent.smoke_report import documents, plan, reconcile
from ai_chem_agent.smoke_secret import WindowsChannel
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Question, Replica, COUNT_FIELDS

WIN = os.name=='nt'


def setup(root,head,create,out):
    context = scope(head)
    marker = root/'state'/'b2.id'
    for folder in (root/'state',root/'audit',root/'live',root/'reports'/'b2'):
        if create and not os.path.lexists(folder):
            create_private(folder)
        verify(folder,directory=True,root=True)
    initial = create and not os.path.lexists(marker)
    ids = {}
    for lane in (('offline','live') if WIN else ('offline',)):
        db = Journal(root/lane,context,create=initial)
        ids[lane] = db.read().installation
    if initial:
        write_new(marker,canonical(dict(ids=ids,pid=os.getpid(),scope=digest(context))))
    verify(marker)
    old = loads(marker.read_bytes())
    check(old['scope']==digest(context) and old['ids']==ids,'INSTALLATION_CHANGED')
    fixed = WIN and root==Path(os.environ['LOCALAPPDATA'])/'AI-Chem'
    if fixed:
        fixed = (not {'tmp','temp','sandbox'} & {p.casefold() for p in root.parts}
                 and all(Path(os.environ[k]) not in (root,*root.parents)
                         for k in ('TEMP','TMP') if k in os.environ))
    out.update(installation=digest(ids),scope_digest=digest(context),
               same_installation_other_process=old['pid']!=os.getpid(),
               windows_persistence='PASS' if fixed and old['pid']!=os.getpid() else 'NOT_RUN')


def read_grant(root,context):
    path = root/'state'/'smoke-approval.json'
    check(os.path.lexists(path),'APPROVAL_REQUIRED')
    verify(path)
    check(path.stat().st_size<=8192,'APPROVAL_SCOPE')
    raw = loads(path.read_bytes())
    check(type(raw) is dict and set(raw)==set(Grant.__dataclass_fields__),'APPROVAL_SCOPE')
    for key in ('models','stages','model_limits'):
        check(type(raw[key]) is list,'APPROVAL_SCOPE')
        raw[key] = tuple(raw[key])
    g = Grant(**raw)
    g.verify(context,int(time.time()),False)
    return g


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
        grant = read_grant(root,ctx)
    except Stop as exc:
        blockers.append(str(exc))
    try:
        for model in (grant.models if grant else MODELS):
            tariff(model,int(time.time()),False)
        statuses.update(PRICING_PROFILE_VALIDATION='PASS',VERIFIED_BOUND_POLICY='PASS')
    except Stop as exc:
        if str(exc) not in blockers:
            blockers.append(str(exc))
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
               verified_live_bound='PER_REQUEST_ONLY')
    try:
        Stage(db,grant,WindowsChannel(grant,db,confirm)).run(args.model,args.stage)
    finally:
        out['smoke'] = reconcile(db)


def commands(root,args,out,unchanged):
    action = args.action
    ctx = scope(out['commit'])
    sim = Journal(root/'offline',ctx)
    if action=='SmokeDryRun':
        check(args.lane=='offline','OFFLINE_ONLY')
        grant=fixture_grant(ctx,int(time.time()))
        if not sim.read().steps:
            with observe_offline(sim.root,smoke=True):
                for model,stage in schedule(grant.models,grant.stages):
                    Stage(sim,grant,Replica()).run(model,stage)
        check(reconcile(sim)['disposition']=='COMPLETE','REVIEW_REQUIRED')
    offline = reconcile(sim)
    grant,preview = preflight(root,ctx,out,offline)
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
