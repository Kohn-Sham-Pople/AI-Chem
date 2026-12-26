"""Fixed, local test data only. Internal keys never appear in wire responses."""
from dataclasses import replace

from ..provenance import sha256
from .contracts import BASE
from .session import Grant, PLAN_SCOPES, SCOPES, SessionContext
from .snapshot import (ObservationView, Record, ScopeIndex, Snapshot, SnapshotManifest,
                       TemplateCatalog, seal)

AS_OF = 1800000000
OBSERVED = AS_OF - 5
EXPIRES = AS_OF + 90
PROJECT = 'demo_project'
PROFILE = sha256(b'ei-a synthetic profile 1')


def access(key, project=PROJECT):
    return ScopeIndex(key, project, EXPIRES)


def fixture():
    manifest = SnapshotManifest(1, 'SYNTHETIC', '', BASE, PROFILE, 'epoch_demo',
                                OBSERVED, 'UNIX_SECONDS', True, 'snapshot_demo')
    observation = ObservationView((32, 32, 32), 320, 32, None, 0, 12)
    # Accounting and prior reports have independent keys and evidence.
    records = (
        Record(access('account'), 'ACCOUNTING_ONLY', OBSERVED, scheduler='TERMINAL',
               failed=0, exit_status=0),
        Record(access('summary_a'), 'HISTORICAL_SUMMARY', OBSERVED-60, scheduler='TERMINAL',
               execution='PASS', output='VERIFIED', scf='VERIFIED', collector='HELD',
               scientific_gate='PENDING', failed=0, exit_status=0),
        Record(access('summary_b'), 'HISTORICAL_SUMMARY', OBSERVED-180, scheduler='TERMINAL',
               execution='REJECTED', output='VERIFIED', collector='HELD', scientific_gate='PENDING'),
        Record(access('linked'), 'LINKED', OBSERVED, registered=True, identity_verified=True,
               submission='SUBMITTED', scheduler='RUNNING'),
        Record(access('other_run', 'other_project'), 'INVENTORY', OBSERVED, scheduler='RUNNING'),
    )
    catalog = TemplateCatalog(access('row'), 'material', 'v1', 'method', 'STATIC', ('spin1', 'spin2'))
    return seal(Snapshot(manifest, observation, records, (), (catalog,), (access('material'),), False, True))


def context():
    return SessionContext('demo_principal', PROJECT, SCOPES, 'LOCAL_OFF', 'snapshot_demo',
                          'policy_demo', AS_OF, EXPIRES, PROFILE, 'epoch_demo', 5, 'Asia/Seoul')


def grant(ctx):
    return Grant(ctx.principal_ref, ctx.project_ref, ctx.snapshot_ref, ctx.scopes)


def planning_context():
    return replace(context(), scopes=PLAN_SCOPES, policy_ref='static_plan_v1', planning=True)


def scenario(name):
    frozen = fixture()
    if name == 'draft-two-spins':
        row = replace(frozen.templates[0], spins=('FM', 'AFM1'), slots=32)
        return seal(replace(frozen, templates=(row,)))
    if name == 'missing-ledger':
        return frozen
    if name == 'accounting-only':
        return seal(replace(frozen, records=tuple(r for r in frozen.records
                                                 if r.access.key in ('account', 'summary_a'))))
    raise ValueError('SCENARIO')
