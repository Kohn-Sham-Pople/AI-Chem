"""Synthetic EI-A host controls for tests only."""
from dataclasses import replace

from ai_chem_input.early_integration import synthetic as syn
from ai_chem_input.early_integration.dispatcher import Session
from ai_chem_input.early_integration.snapshot import seal


def session(snap=None, ctx=None, now=syn.AS_OF, grants=None, audit=None):
    ctx = ctx or syn.context()
    return Session(ctx, snap or syn.fixture(), clock=now if callable(now) else lambda: now,
                   grants=grants or (lambda: syn.grant(ctx)), audit=audit)


def snapshot(**changes):
    return seal(replace(syn.fixture(), **changes))


def listing(s, view='OBSERVED_JOBS', window='SNAPSHOT', cursor=None, limit=25):
    return s.dispatch('list_calculations', dict(view=view, window=window, cursor=cursor, limit=limit))


def single(s, view='CALCULATIONS'):
    return listing(s, view)['data']['items'][0]['record_ref']
