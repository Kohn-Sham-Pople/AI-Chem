"""Read-only projections from sealed Windows installations. No setup or recovery actions."""
from contextlib import contextmanager
from functools import lru_cache
import os

from ai_chem_agent import check, security, Stop, persistence, count_only
from ai_chem_agent.smoke_policy import digest, scope, tariff, COUNT_MATRIX, COUNT_TTL, COUNT_URL
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import campaign_offline
import s3_book as ledger
import s3_cli
import s316_csv
import s316_gate
import s321_archive
import s323_cli as final
from s324_review import MODELS, rules

PARENT = 'b1a31b252b1b53b8d048848eeb725564ec8f7a4b'
TREE = '20eedfec5c984e5341550bc7bc9717070457ea41'
p = final.p
POLICIES = (*s321_archive.VERSIONS,p.old.old,p.old,p)


def sources(local,repo,head,tree):
    campaign_offline.source(repo,head,PARENT,tree)
    campaign_offline.source(final.REPO,PARENT,p.PARENT,TREE)
    old = final.old
    for module,rule in ((old,p),(old.old,p.old),(old.old.old,p.old.old),(old.old.old.old,p.old.old.old),
                        (old.old.old.old.old,p.old.old.old.old),
                        (old.old.old.old.old.previous,p.old.old.old.old.old)):
        check(module.REPO==local/(rule.old.ROOT+'-src'),'HISTORICAL_SOURCE')
        campaign_offline.source(module.REPO,rule.PARENT,rule.old.PARENT,rule.TREE)
    old.old.old.old.old.previous.previous.sources(
        local,p.old.old.old.old.old.old.PARENT,p.old.old.old.old.old.old.TREE)


def read(path,expected=None):
    security.verify(path)
    check(path.stat().st_size<=2**20,'REPORT_SIZE')
    raw = path.read_bytes()
    check(not expected or sha256(raw)==expected,'REPORT_PIN')
    body = loads(raw)
    check(canonical(body)==raw,'REPORT_FORMAT')
    return body


def extract(root,anchor,report):
    # Validate the duplicate copy as a chain of pointers, never a second revenue stream.
    log = root/'journal'
    for folder in (root,log,anchor):
        ledger.checked_directory(folder)
    grant = ledger.read(log/'started')
    check(grant==ledger.read(anchor/'started') and grant['id']==report['grant']
          and not ledger.exists(anchor/'revoked'),'START')
    names = sorted(x.name for x in log.glob('e*'))
    check(names==sorted(x.name for x in anchor.glob('e*'))==['e%03d'%i for i in range(len(names))]
          and 1<=len(names)<=121,'EVENT_SEQUENCE')
    rows = []
    previous = digest(grant)
    for name in names:
        row = ledger.read(log/name)
        check(row['previous']==previous and ledger.read(anchor/name)==dict(pin=digest(row)),'MIRROR')
        previous = digest(row)
        rows.append(row)
    check(digest(rows)==report['tip'],'TIP')
    return rows


def reports(local):
    hot = local/campaign_offline.ROOT
    s2 = read(hot/campaign_offline.REPORT)
    seal = read(hot/'review.json')
    check(seal==dict(proof=digest({k:v for k,v in s2.items() if k!='s3'}),
                      installation=persistence.identity(hot,True)),'S2_SEAL')
    s3_cli.verify_file(hot/'offline-receipt.json',dict(seal,export=digest(s2)))
    middle = local/s316_gate.ROOT
    s3 = read(middle/'s3-audit.json')
    receipt = read(middle/'receipt.json')
    check(receipt['s3']==digest(s3) and receipt['installation']==persistence.identity(middle,True)
          and receipt['matrix']==s316_gate.MATRIX and receipt['policy']==s316_gate.PIN,'S3_SEAL')
    pack = []
    pins = (*s321_archive.RESULTS,p.old.RESULT,p.RESULT,rules()['result'])
    for policy,pin in zip(POLICIES,pins):
        root = local/policy.ROOT
        body = read(root/('result-'+pin[:24]+'.json'),pin)
        pack.append((body,extract(root,local/policy.ANCHOR,body)))
    check(pack[-1][0]['tip']==rules()['tip'] and digest(pack[-1][0]['s4'])==p.SELECTED,'B323_SEAL')
    s3_cli.verify_file(local/p.old.old.ROOT/('selected-'+p.SELECTED[:24]+'.json'),pack[-1][0]['s4'])
    return s2,s3,pack


def s1_result(counts,reason,proof=None):
    check(set(counts)<=set(MODELS) and all(type(n) is int and 0<n<=8192 for n in counts.values()),'S1')
    return dict(status='VERIFIED' if len(counts)==4 else 'EVIDENCE_INSUFFICIENT',
                operation='COUNT_ONLY',generation='N/A',accuracy='N/A',matrix=COUNT_MATRIX,
                measured=len(counts),counts=counts,proof=proof,reason=reason,
                verified_internal_nusd=0 if counts else None,
                needed=None if len(counts)==4 else 'B3-A 원본 설치, 양쪽 지속성 영수증과 live COUNT_ONLY 응답 체인')


def incomplete(root):
    # prior_s1 only returns complete scopes. Recheck an incomplete prefix, without
    # constructing an approval, using the same B3-A journal and tariff verifier.
    ctx = scope('f539f92bb097011fe50cf38e8e9d2ca596222e91')
    ctx.update(policy='ei-c2-b3-a-1',code='00a546cdbd9e2c99489c358778cb379ddf6f3b51159467522b0d80d41d810b85')
    check(digest(ctx)=='93bcab9507b2ea8ba23df36368483fedb6ae2d4c628dc72a3a83d5c94dcc3c0d','S1_SCOPE')
    installation = persistence.marker(root,ctx,('offline','live'),readonly=True)
    check(persistence.continuity(root,installation,'PersistenceStatus')[0]=='PASS','S1_RECEIPTS')
    journal = Journal(root/'live',ctx,readonly=True)
    h = journal.read()
    if not h.steps:
        return s1_result({},'INIT_ONLY')
    g = h.plan
    check(not h.tools and 0<len(h.steps)<=4 and g['operation']=='COUNT_ONLY'
          and g['campaign']=='count-b3' and g['mode']=='API_SYNTHETIC' and g['endpoint']==COUNT_URL
          and g['scope_digest']==digest(ctx) and g['commit']==ctx['commit'] and g['models']==list(MODELS)
          and g['stages']==['S1'] and g['plan_digest']==COUNT_MATRIX and g['installation']==installation
          and g['journal_id']==h.installation and g['duration']==g['expires']-g['not_before']==COUNT_TTL
          and g['max_counts']==g['max_requests']==4 and g['max_generations']==g['total_limit']==0
          and g['model_limits']==[0]*4 and g['daily_limit']==g['request_limit']==0
          and (g['input_limit'],g['output_limit'])==(8192,1024)
          and count_only._hash(h.manifest) and count_only._hash(h.claims[0]['approval']),'S1_SCOPE')
    rates = [tariff(m,g['not_before'],False,count_only=True) for m in MODELS]
    obs = count_only._observations(h,False,count_only.count_matrix(),rates,g,h.claims[0]['approval'])
    counts = {v['model']:v['input_tokens'] for v in obs if v['disposition']=='MEASURED'}
    check(len(counts)<4 and journal.read().tip==h.tip,'S1_CONFLICT')
    return s1_result(counts,'PARTIAL',digest([installation,h.tip]))


def first(root):
    if not ledger.exists(root/'state'/'b2.id'):
        return s1_result({},'MISSING')
    try:
        data = count_only.prior_s1(root)
    except FileNotFoundError:
        return s1_result({},'MISSING')
    except Stop as error:
        if str(error)=='PRIOR_INCOMPLETE':
            return incomplete(root)
        if str(error) in ('PRIOR_RECEIPTS','NOT_INITIALIZED'):
            return s1_result({},str(error))
        raise
    check(data['measured']==4 and data['s1_matrix']==COUNT_MATRIX,'S1')
    return s1_result(data['counts'],None,data['evidence_digest'])


@contextmanager
def retained_inputs(local):
    # One isolated process per audit. Share the successful S1 proof with B3.6
    # only in this invocation. Keep later optional exports out of B3.16 selection.
    saved = count_only.prior_s1
    candidates = s316_csv.candidates
    allowed = set(read(local/'AI-Chem-B4-B3-15'/'audit.json')['comparison']['pins'])
    for file in (local/'AI-Chem-B4-B3-18').glob('review-*.json'):
        allowed.update(read(file)['activity']['pins'])

    def pinned():
        return [{k:v for k,v in group.items() if k in allowed} for group in candidates()]
    try:
        count_only.prior_s1 = lru_cache(maxsize=1)(saved)
        s316_csv.candidates = pinned
        yield
    finally:
        count_only.prior_s1 = saved
        s316_csv.candidates = candidates


def snapshot_s1(root):
    files = [root/k/'b2-smoke.sqlite3' for k in ('live','offline')]
    check(not any(os.path.lexists(str(f)+suffix) for f in files
                  for suffix in ('-journal','-wal','-shm')),'S1_BUSY')
    files.extend(sorted((root/'state').glob('*')))
    return [(persistence.identity(f),sha256(f.read_bytes())) for f in files if ledger.exists(f)]


def history(local,owner,progress):
    root = local/p.ROOT
    p.policy()
    start = local/'AI-Chem-B3-A'
    before = snapshot_s1(start)
    s1 = first(start)
    if s1['status']!='VERIFIED':
        # S2's release binds the *complete* S1 digest. Only retained summary
        # checks are possible here, never substitute a simulated S1.
        data = reports(local)
        def limited():
            check(snapshot_s1(start)==before and data==reports(local),'ARCHIVE_CHANGED')
        return (s1,*data),None,limited,'SUMMARY_ONLY'
    progress('B3.6–22')
    pin = final.predecessor_pin(local)
    clock = ledger.Clock()
    prior,unchanged = final.archive.historical(local,owner,pin,clock)
    progress('B3.23')
    manifest = dict(head=PARENT,tree=TREE,audit=pin)

    def stable():
        unchanged()
        check(ledger.read(root/'installation')==manifest,'B323_INSTALLATION')
    binding = final.engine.binding(root,prior,owner,PARENT,TREE,'operator')
    guard,_ = final.install(root,binding,stable,'Report',False)
    book = final.engine.Campaign(root,binding,guard,clock)
    frozen = s321_archive.snapshot(book)
    auth = book.authority()
    report = final.session.reconcile(book)
    check(auth['id']==report['grant'] and digest(report)==rules()['result']
          and report['tip']==rules()['tip'] and prior['s4']==report['s4'],'B323_RESULT')
    s321_archive.timing(root,report)
    data = reports(local)

    def verify():
        guard()
        check(snapshot_s1(start)==before and not book.revoked() and
              s321_archive.snapshot(book)==frozen,'ARCHIVE_CHANGED')
    return (s1,*data),prior,verify,'LEDGER_REPLAY'
