"""Host-only EI-A objects. No field reader, free-form file input or operational identifiers."""
from dataclasses import asdict, dataclass, fields, replace
from typing import Optional, Tuple

from ..errors import require
from ..provenance import canonical, sha256
from .contracts import BASE

TIME_MAX = 253402300799
AXES = {
    'submission': ('UNKNOWN', 'SUBMITTED', 'SUBMISSION_UNCERTAIN', 'NOT_DISPATCHED', 'REVIEW_REQUIRED'),
    'scheduler': ('UNKNOWN', 'QUEUED', 'HELD', 'RUNNING', 'ERROR', 'TERMINAL', 'AWAITING_ACCOUNTING',
                  'CONFLICT', 'SUSPENDED', 'DELETING', 'TRANSFERRING'),
    'execution': ('UNKNOWN', 'REJECTED', 'ACCOUNTING_DISAGREEMENT', 'PASS'),
    'output': ('UNKNOWN', 'INVALID', 'VERIFIED', 'REJECTED'),
    'scf': ('UNKNOWN', 'VERIFIED', 'NOT_CONVERGED', 'REJECTED'),
    'collector': ('UNKNOWN', 'HELD', 'ACCEPTED', 'REJECTED'),
    'scientific_gate': ('UNKNOWN', 'PENDING', 'REJECTED', 'APPROVED'),
}


def timestamp(t):
    return type(t) is int and 0 <= t <= TIME_MAX


@dataclass(frozen=True)
class ScopeIndex:
    key: str
    project: str
    expires_at: int
    visible: bool = True


@dataclass(frozen=True)
class Record:
    access: ScopeIndex
    scope: str
    observed_at: Optional[int]
    ended_at: Optional[int] = None
    identity_verified: bool = False
    submission: str = 'UNKNOWN'
    scheduler: str = 'UNKNOWN'
    execution: str = 'UNKNOWN'
    output: str = 'UNKNOWN'
    scf: str = 'UNKNOWN'
    collector: str = 'UNKNOWN'
    scientific_gate: str = 'UNKNOWN'
    failed: Optional[int] = None
    exit_status: Optional[int] = None
    registered: bool = False


@dataclass(frozen=True)
class ObservationView:
    # One upper demand per distinct owner-wide job. None means no usable inventory.
    demands: Optional[Tuple[int, ...]]
    cap: Optional[int]
    requested: Optional[int]
    unseen: Optional[int]
    flags: Optional[int]
    not_evaluated: Optional[int]
    quality: Tuple[str, ...] = ()
    holds: Tuple[str, ...] = ()
    ledger_present: bool = False


@dataclass(frozen=True)
class Measurement:
    metric: str
    value_decimal: str
    unit: str
    basis: str
    protocol: str
    evidence_key: str
    public: bool


@dataclass(frozen=True)
class ResultIndex:
    record: str
    protocol: str
    version: str
    decision: str
    revoked: bool
    public: bool
    observed_at: int
    evidence_key: str
    metrics: Tuple[Measurement, ...]


@dataclass(frozen=True)
class TemplateCatalog:
    access: ScopeIndex
    subject: str
    revision: str
    method: str
    stage: str
    spins: Tuple[str, ...]
    options: Tuple[Tuple[str, str], ...] = ()
    slots: Optional[int] = None


@dataclass(frozen=True)
class PlanFact:
    # Trusted synthetic context only. No real paths, files, validation or approval issuance.
    binding: str
    input_verified: bool = False
    validation: str = 'UNKNOWN'
    artifacts: Tuple[str, ...] = ()
    approval_verified: bool = False


@dataclass(frozen=True)
class Origin:
    source: str
    digest: str
    policy: str
    as_of: int
    key: str
    identity: Tuple[str, ...]
    reasons: Tuple[str, ...]


@dataclass(frozen=True)
class SnapshotManifest:
    schema_version: int
    source: str
    source_digest: str
    code_sha: str
    profile_sha256: str
    cluster_epoch: str
    observed_at: Optional[int]
    clock_basis: str
    completeness: bool
    snapshot_ref: str


@dataclass(frozen=True)
class Snapshot:
    manifest: SnapshotManifest
    observation: ObservationView
    records: Tuple[Record, ...]
    results: Tuple[ResultIndex, ...]
    templates: Tuple[TemplateCatalog, ...]
    subjects: Tuple[ScopeIndex, ...]
    history_complete: bool
    catalog_complete: bool
    origins: Tuple[Origin, ...] = ()
    facts: Tuple[PlanFact, ...] = ()
    records_complete: bool = True

    def digest(self):
        data = asdict(self)
        del data['manifest']['source_digest']
        return sha256(canonical(data))

    def check(self):
        # A frozen dataclass alone cannot prevent mutation through a list member.
        _immutable(self)
        m = self.manifest
        require(type(m.schema_version) is int and m.schema_version == 1 and m.source == 'SYNTHETIC'
                and m.code_sha == BASE and m.source_digest == self.digest()
                and type(m.profile_sha256) is str and len(m.profile_sha256) == 64
                and not set(m.profile_sha256).difference('0123456789abcdef')
                and (m.observed_at is None or timestamp(m.observed_at)), 'SNAPSHOT')
        require(len({f.binding for f in self.facts}) == len(self.facts), 'SNAPSHOT')
        for f in self.facts:
            require(type(f.input_verified) is type(f.approval_verified) is bool
                    and type(f.binding) is str and len(f.binding) == 64
                    and f.validation in ('VALIDATED', 'REJECTED', 'UNKNOWN')
                    and set(f.artifacts) <= {'CHGCAR', 'WAVECAR'}, 'SNAPSHOT')
        for group in (self.records, self.templates, self.subjects):
            keys = [r.key if type(r) is ScopeIndex else r.access.key for r in group]
            require(len(set(keys)) == len(keys) and all(type(k) is str and k for k in keys), 'SNAPSHOT')
        require(len({r.record for r in self.results}) == len(self.results), 'SNAPSHOT')
        for record in self.records:
            require(record.scope in ('ACCOUNTING_ONLY', 'HISTORICAL_SUMMARY', 'LINKED', 'INVENTORY')
                    and (record.observed_at is None or timestamp(record.observed_at))
                    and (record.ended_at is None or (timestamp(record.ended_at)
                         and record.observed_at is not None and record.ended_at <= record.observed_at))
                    and type(record.registered) is bool and type(record.identity_verified) is bool
                    and (not record.identity_verified or record.scope == 'LINKED')
                    and (not record.registered or record.identity_verified), 'SNAPSHOT')
        for b in (m.completeness, self.history_complete, self.catalog_complete, self.records_complete):
            require(type(b) is bool, 'SNAPSHOT')


def _immutable(value):
    if type(value) is tuple:
        for item in value:
            _immutable(item)
    elif type(value) in (Snapshot, SnapshotManifest, ObservationView, ScopeIndex, Record,
                          ResultIndex, Measurement, TemplateCatalog, Origin, PlanFact):
        for field in fields(value):
            _immutable(getattr(value, field.name))
    else:
        require(type(value) in (str, int, bool, type(None)), 'SNAPSHOT')


def seal(snapshot):
    """Synthetic fixture builder, private to the trusted local host."""
    return replace(snapshot, manifest=replace(snapshot.manifest, source_digest=snapshot.digest()))
