"""Trusted host context and per-call projection of session-scoped references."""
from dataclasses import dataclass
from hashlib import blake2s
from typing import FrozenSet, Optional

from ..provenance import canonical
from .contracts import READS, PLANS
from .snapshot import timestamp

SCOPES = frozenset(READS + ('owner_aggregate',))
PLAN_SCOPES = SCOPES.union(PLANS)


class Stop(Exception):
    """Only the fixed keys in dispatcher.ERRORS may cross the boundary."""


@dataclass(frozen=True)
class SessionContext:
    principal_ref: str
    project_ref: str
    scopes: FrozenSet[str]
    mode: str
    snapshot_ref: str
    policy_ref: str
    as_of: int
    expires_at: int
    profile_sha256: str
    cluster_epoch: str
    snapshot_max_age_seconds: Optional[int]
    timezone: Optional[str]
    call_budget: int = 6
    planning: bool = False

    def check(self, snapshot):
        m = snapshot.manifest
        if not (self.mode == 'LOCAL_OFF' and self.snapshot_ref == m.snapshot_ref
                and self.profile_sha256 == m.profile_sha256 and self.cluster_epoch == m.cluster_epoch
                and all(type(x) is str and x for x in (self.principal_ref, self.project_ref,
                        self.snapshot_ref, self.policy_ref, self.cluster_epoch))
                and type(self.scopes) is frozenset and type(self.planning) is bool
                and self.scopes <= (PLAN_SCOPES if self.planning else SCOPES)
                and timestamp(self.as_of) and timestamp(self.expires_at) and self.as_of < self.expires_at
                and type(self.call_budget) is int and 1 <= self.call_budget <= 6
                and (self.snapshot_max_age_seconds is None or timestamp(self.snapshot_max_age_seconds))):
            raise Stop('SESSION_UNAVAILABLE')


@dataclass(frozen=True)
class Grant:
    """Current local authorization may narrow but never expand the frozen context."""
    principal_ref: str
    project_ref: str
    snapshot_ref: str
    scopes: FrozenSet[str]
    revoked: FrozenSet[str] = frozenset()
    active: bool = True


def authorize(ctx, grant, now, tool):
    if not (timestamp(now) and ctx.as_of <= now < ctx.expires_at
            and type(grant) is Grant and grant.active is True
            and type(grant.scopes) is frozenset and type(grant.revoked) is frozenset
            and (grant.principal_ref, grant.project_ref, grant.snapshot_ref)
            == (ctx.principal_ref, ctx.project_ref, ctx.snapshot_ref)):
        raise Stop('SESSION_UNAVAILABLE')
    needed = {tool}
    if tool == 'get_available_resources':
        needed.add('owner_aggregate')
    if tool in PLANS:
        needed.add('list_templates')
    if not needed <= (ctx.scopes & grant.scopes):
        raise Stop('SCOPE_DENIED')


def alias(secret, kind, *parts):
    return kind + '_' + blake2s(canonical(parts), key=secret, digest_size=16).hexdigest()


@dataclass(frozen=True)
class EvidenceIndex:
    """Private reverse link to one version of a fact, never included in the trace."""
    source_digest: str
    kind: str
    key: object
    observed_at: Optional[int]


class Projection:
    """Private to one request. All lookups start from the permitted subset."""
    def __init__(self, ctx, snapshot, grant, now, secret, issued, cursors):
        self.ctx, self.snapshot, self.now = ctx, snapshot, now
        self._secret = secret
        self._issued = issued
        self._pages = cursors
        self.references = set()
        self._grant = grant
        self.index = {}
        self.evidence = {}
        self.cursors = {}
        self.deadlines = set()
        self.projection_bytes = None

    @property
    def records(self):
        return {r.access.key: r for r in self.snapshot.records if self.visible(r.access)}

    @property
    def subjects(self):
        return {r.key for r in self.snapshot.subjects if self.visible(r)}

    def visible(self, access):
        allowed = (access.project == self.ctx.project_ref and access.visible is True
                and access.key not in self._grant.revoked
                and timestamp(access.expires_at) and access.expires_at > self.now)
        if allowed:
            self.deadlines.add(access.expires_at)
        return allowed

    def ref(self, kind, *parts):
        ref = alias(self._secret, kind, *parts)
        if kind in ('r', 's', 't', 'sp', 'm', 'f', 'o', 'draft'):
            self.references.add((kind, ref))
        return ref

    def issued(self, kind, name, *parts):
        if ((kind, name) not in self._issued or name in self._grant.revoked
                or name != alias(self._secret, kind, *parts)):
            raise Stop('REF_UNAVAILABLE')

    def resolve(self, kind, name, keys):
        if (kind, name) not in self._issued or name in self._grant.revoked:
            raise Stop('REF_UNAVAILABLE')
        for key in keys:
            if name == alias(self._secret, kind, key):
                return key
        raise Stop('REF_UNAVAILABLE')

    def cite(self, kind, key, at):
        ref = self.ref('ev', kind, key, at)
        self.index[ref] = EvidenceIndex(self.snapshot.manifest.source_digest, kind, key, at)
        self.evidence[ref] = dict(ref=ref, kind=kind, observed_at=at)
        return ref

    def page(self, tool, args, rows):
        # Bind to the sorted visible set as well as the filter and page size.
        keys = sorted(rows)
        binding = (tool, {k:v for k,v in args.items() if k != 'cursor'}, keys)
        offset = 0
        if args['cursor'] is not None:
            previous = self._pages.get(args['cursor'])
            if not previous or previous[0] != binding:
                raise Stop('REF_UNAVAILABLE')
            offset = previous[1]
        end = offset + args['limit']
        cursor = None
        if end < len(keys):
            cursor = self.ref('page', binding, end)
            self.cursors[cursor] = (binding, end)
        return [rows[k] for k in keys[offset:end]], cursor
