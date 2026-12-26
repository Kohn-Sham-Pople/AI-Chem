"""Trusted host fixtures and explicit example-to-session alias translation."""
from dataclasses import replace
from pathlib import Path

from ai_chem_input.config import loads
from ai_chem_input.early_integration import synthetic as syn
from ai_chem_input.early_integration.snapshot import seal
from ai_chem_input.monitoring.identity import fingerprint
from ei_support import session

PLAN, PREVIEW = 'propose_calculation', 'preview_workflow'
LIST = dict(subject_ref=None, limit=10, cursor=None)
FIX = Path(__file__).parent / 'fixtures'


def host(snapshot=None, **kw):
    ctx = kw.pop('ctx', syn.planning_context())
    return session(snapshot or syn.scenario('draft-two-spins'), ctx, **kw)


def catalog(n=2, **changes):
    base = syn.scenario('draft-two-spins')
    row = replace(base.templates[0], spins=tuple('spin%d' % i for i in range(n)), **changes)
    return seal(replace(base, templates=(row,)))


def nodes(s, count=2):
    row = s.dispatch('list_templates', LIST)['data']['items'][0]
    return dict(nodes=[dict(node_id='n%d' % i, subject_ref=row['subject_ref'],
                            template_ref=row['template_ref'], method_ref=row['method_refs'][0],
                            spin_ref=row['spin_refs'][i], stage='STATIC', options=[],
                            walltime_s=42, storage_bytes=13) for i in range(count)], edges=[])


def edge(parent, child, requires='VALIDATED'):
    return dict(parent='n%d' % parent, child='n%d' % child, requires=requires)


def project(s, body):
    proposal = s.dispatch(PLAN, body)
    return s.dispatch(PREVIEW, {'draft_ref': proposal['data']['draft_ref']})


def example_map(row):
    fm, afm = row['spin_refs']
    return dict(s_demo=row['subject_ref'], t_demo=row['template_ref'], v_demo=row['revision_ref'],
                m_demo=row['method_refs'][0], sp_fm=fm, sp_afm1=afm)


def translate(data, mapping):
    if type(data) is dict:
        return {k: translate(v, mapping) for k, v in data.items()}
    if type(data) is list:
        return [translate(v, mapping) for v in data]
    return mapping.get(data, data)


def fixtures():
    cap, measured = (loads((FIX/'observation'/(k+'.json')).read_bytes()) for k in ('capture', 'measured'))
    hist = tuple(loads((FIX/'monitoring'/(k+'.json')).read_bytes())
                 for k in ('39682', '40052', '40058', '40093'))
    return cap, measured, hist


def scope(cap, hist=()):
    ctx = replace(syn.planning_context(), as_of=cap['as_of'], timezone=cap['timezone'],
                  profile_sha256=cap['profile_sha256'], cluster_epoch=cap['profile']['cluster_epoch'])
    keys = [('synthetic_summary', fingerprint(h)) for h in hist]
    keys.extend(('synthetic_sge', fingerprint(case['submission']['intent']))
                for case in (cap['ledger'] or {}).get('cases', []))
    keys.extend(('ACCOUNTING_ONLY', fingerprint(q)) for q in cap['queries'] if q['role']=='accounting')
    return ctx, frozenset((ctx.project_ref, *key) for key in keys)
