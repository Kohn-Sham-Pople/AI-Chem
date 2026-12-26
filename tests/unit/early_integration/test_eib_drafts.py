"""Static planning only. Neither the graph nor the resource estimate creates an intent."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace

import pytest

from ai_chem_input.early_integration import contracts, drafts, synthetic as syn
from ai_chem_input.early_integration.session import Stop
from ai_chem_input.early_integration.snapshot import PlanFact, seal
from ei_support import listing, session
from eib_support import (PLAN, PREVIEW, LIST, catalog, edge, example_map, host, nodes,
                         project, translate)

DOC = contracts._doc


def test_example_roundtrip_all_seven():
    base = syn.scenario('draft-two-spins')
    snapshot = seal(replace(base, records=base.records[:1]))
    for examples in (DOC['synthetic_examples'][:4], DOC['synthetic_examples'][4:]):
        s = host(snapshot)
        mapping = {}
        for case in examples:
            name = case['tool']
            result = s.dispatch(name, translate(case['arguments'], mapping))
            assert contracts.success(name, result)
            for alias, actual in [('snap_test', result['snapshot_ref']), ('policy_test', result['policy_ref'])]:
                assert mapping.setdefault(alias, actual) == actual
            data = result['data']
            if name == 'list_calculations':
                mapping['r_test'] = data['items'][0]['record_ref']
            if name == 'list_templates':
                mapping.update(example_map(data['items'][0]))
            if name == PLAN:
                mapping['draft_demo'] = data['draft_ref']
            # The example reuses ev_PLAN across catalog and draft. Distinct sources
            # have distinct citations. Verify both against the private reverse index.
            ev, = result['evidence']
            entry = s._evidence[ev['ref']]
            assert entry.source_digest == snapshot.digest()
            if name in contracts.PLANS:
                assert entry.key == data['draft_ref']
            elif name == 'list_templates':
                assert entry.key == base.templates[0].access.key
            mapping['ev_' + ev['kind']] = ev['ref']
            assert result == translate(case['expected'], mapping)
        assert len(set(mapping.values())) == len(mapping)


@pytest.mark.parametrize('example', DOC['negative_vectors'])
def test_live_negative_contract(example):
    s = host()
    row = s.dispatch('list_templates', LIST)['data']['items'][0]
    mapping = example_map(row)
    mapping['r_test'] = listing(s)['data']['items'][0]['record_ref']
    actual = s.dispatch(example['tool'], translate(example['arguments'], mapping))
    assert dict(contracts.error(actual), trace_ref='trace_demo') == example['expected']
    assert not s._drafts._items


@pytest.mark.parametrize('case', DOC['synthetic_examples'], ids=lambda e: e['tool'])
def test_individual_grants(case):
    ctx = syn.planning_context()
    ctx = replace(ctx, scopes=ctx.scopes - {case['tool']})
    assert host(ctx=ctx).dispatch(case['tool'], case['arguments'])['reason'] == 'SCOPE_DENIED'
    if case['tool'] in contracts.PLANS:
        assert session().dispatch(case['tool'], case['arguments'])['reason'] == 'TOOL_NOT_ALLOWED'


def test_draft_requires_catalog_scope():
    ctx = syn.planning_context()
    ctx = replace(ctx, scopes=ctx.scopes - {'list_templates'})
    assert host(ctx=ctx).dispatch(PREVIEW, dict(draft_ref='other'))['reason'] == 'SCOPE_DENIED'


def test_order_immutable_edits_and_diff():
    s = host(catalog(3, options=(('a','a1'), ('b','b1'))))
    body = nodes(s, 3)
    body['nodes'][0]['options'] = s.dispatch('list_templates', LIST)['data']['items'][0]['allowed_options']
    body['edges'] = [edge(0, 2), edge(1, 2)]
    first = s.dispatch(PLAN, body)
    old = first['data']['draft_ref']
    body['nodes'][0]['options'].reverse()
    body['nodes'].reverse()
    body['edges'].reverse()
    assert s.dispatch(PLAN, body) == first
    first['data']['nodes'].clear()
    body['nodes'][0]['storage_bytes'] = 25
    new = s.dispatch(PLAN, body)['data']['draft_ref']
    assert old != new and s.changes(old, new)['changed'] == ['n2']
    assert s.dispatch(PREVIEW, dict(draft_ref=old))['data']['estimate']['storage_bytes'] == 39
    assert len(s._drafts._items) == 2


@pytest.mark.parametrize('case,reason', [
    ('label','DUPLICATE_NODE'), ('same','DUPLICATE_CALCULATION'), ('cycle','CYCLE'),
    ('parent','INVALID_EDGE'), ('child','INVALID_EDGE'), ('self','INVALID_EDGE'),
    ('edge','DUPLICATE_EDGE'), ('field','DUPLICATE_OPTION'), ('duplicate','DUPLICATE_OPTION'),
    ('cross','REF_UNAVAILABLE'), ('stage','REF_UNAVAILABLE'), ('file','INVALID_EDGE'),
    ('review','REVIEW_INPUT'), ('overflow','RESOURCE_RANGE'), ('zero','RESOURCE_RANGE')])
def test_bad_graph_no_partial_publication(case, reason):
    s = host(catalog(options=(('a','a1'), ('a','a2'), ('b','b1'))))
    body = nodes(s)
    a, b = body['nodes']
    x, y, z = s.dispatch('list_templates', LIST)['data']['items'][0]['allowed_options']
    old = s.dispatch(PLAN, body)['data']['draft_ref']
    prior = deepcopy((s._references, s._evidence, s._drafts._items))
    if case == 'label':
        b['node_id'] = a['node_id']
    if case == 'same':
        b.update(spin_ref=a['spin_ref'], walltime_s=999)
    if case in ('cycle','parent','child','self','edge'):
        body['edges'] = dict(cycle=[edge(1,0),edge(0,1)], parent=[edge(3,0)], child=[edge(0,3)],
                             self=[edge(0,0)], edge=[edge(1,0)]*2)[case]
    if case in ('field','duplicate','cross'):
        b['options'] = dict(field=[x,y], duplicate=[x,x], cross=[dict(x,option_ref=z['option_ref'])])[case]
    if case == 'stage':
        b['stage'] = 'DOS'
    if case in ('file','review'):
        a['stage'] = 'REVIEW'
        if case == 'file':
            body['edges'] = [edge(0,1,'WAVECAR')]
    if case in ('overflow','zero'):
        b['storage_bytes'] = drafts.MAX if case == 'overflow' else 0
    assert s.dispatch(PLAN, body)['reason'] == reason
    assert prior == (s._references, s._evidence, s._drafts._items)
    assert s.dispatch(PREVIEW, dict(draft_ref=old))['status'] == 'DRAFT_ONLY'


@pytest.mark.parametrize('field', ['subject_ref','template_ref','method_ref','spin_ref'])
def test_foreign_references(field):
    s = host()
    body = nodes(s)
    body['nodes'][0][field] = nodes(host())['nodes'][0][field]
    assert s.dispatch(PLAN, body)['reason'] == 'REF_UNAVAILABLE'


def test_cross_row_and_unissued_method():
    base = catalog()
    other = replace(base.templates[0], access=syn.access('other'), method='different')
    s = host(seal(replace(base, templates=base.templates+(other,))))
    body = nodes(s)
    row = s.dispatch('list_templates', LIST)['data']['items'][1]
    body['nodes'][0]['method_ref'] = row['method_refs'][0]
    assert s.dispatch(PLAN, body)['reason'] == 'REF_UNAVAILABLE'
    fresh = host()
    assert fresh.dispatch(PLAN, body)['reason'] == 'REF_UNAVAILABLE'


def test_unregistered_subject_not_inferred():
    base = catalog()
    s = host(seal(replace(base, subjects=base.subjects+(syn.access('unknown'),))))
    ref = s.confirmed_subject('unknown')
    body = nodes(s, 1)
    node = body['nodes'][0]
    node['subject_ref'] = ref
    assert s.dispatch(PLAN, body)['reason'] == 'REF_UNAVAILABLE'
    node.update(template_ref=None, method_ref=None, spin_ref=None, storage_bytes=None, walltime_s=None)
    body['nodes'].extend(dict(node, node_id='intent%d' % i) for i in range(8))
    proposal = s.dispatch(PLAN, body)['data']
    assert proposal['estimate'] == dict(jobs=9, slot_seconds=None, storage_bytes=None)
    assert proposal['nodes'] == sorted(body['nodes'], key=lambda n:n['node_id'])
    checks = s.dispatch(PREVIEW, dict(draft_ref=proposal['draft_ref']))['data']['checks']
    assert len(checks) == 9 and all(x['state']=='WAIT_INPUT' and {'SPIN_UNKNOWN','SUBJECT_UNREGISTERED'} <= set(x['reasons']) for x in checks)
    with pytest.raises(Stop):
        s.confirmed_subject('missing')


@pytest.mark.parametrize('slots,wall,size,expected', [
    (8,10,30,(160,60)), (None,10,30,(None,60)), (7,None,4,(None,8)),
    (9,12,None,(216,None)), (drafts.MAX,1,None,None), (True,2,1,None)])
def test_costs(slots,wall,size,expected):
    s = host(catalog(slots=slots))
    body = nodes(s)
    for n in body['nodes']:
        n.update(walltime_s=wall, storage_bytes=size)
    if expected is None:
        assert s.dispatch(PLAN,body)['reason'] == 'RESOURCE_RANGE'
    else:
        d = project(s,body)['data']
        assert d['estimate']==dict(jobs=2,slot_seconds=expected[0],storage_bytes=expected[1])


def test_maximum_graph():
    s = host(catalog(32))
    body = nodes(s,32)
    edges = [edge(i,j) for j in range(32) for i in range(j)]
    body['edges'] = edges[:96]
    d = project(s,body)['data']
    assert d['estimate']['jobs'] == 32
    assert sum(map(len,d['layers'])) == 32
    assert s.dispatch(PLAN, dict(body,edges=edges[:97]))['reason']=='SCHEMA'
    assert s.dispatch(PLAN, dict(body,nodes=body['nodes']*2))['reason']=='SCHEMA'


def test_branch_blocking_and_requirements():
    base = catalog(5)
    def graph(s):
        body = nodes(s,5)
        body['edges'] = [edge(0,2,'CHGCAR'),edge(0,2,'WAVECAR'),edge(1,2),edge(2,3)]
        return project(s,body)['data']
    first = host(base)
    draft = first._drafts.fetch(graph(first)['draft_ref'])
    bindings = dict(draft.bindings)
    assert draft.dependencies[0][2] == ('CHGCAR','VALIDATED','WAVECAR')
    facts = (PlanFact(bindings['n0'],True,'REJECTED'), PlanFact(bindings['n4'], True))
    d = graph(host(seal(replace(base,facts=facts))))
    assert d['layers'] == [['n0','n1','n4'],['n2'],['n3']]
    checks = {n['node_id']:n for n in d['checks']}
    assert [checks['n%d'%i]['state'] for i in range(5)] == [
        'BLOCKED','WAIT_INPUT','BLOCKED','BLOCKED','REVIEW_ONLY']
    assert set(checks['n2']['reasons']) == {'INPUT_UNAVAILABLE','CHGCAR_REQUIRED','WAVECAR_REQUIRED',
                                           'VALIDATED_PARENT_REQUIRED','PARENT_REJECTED'}
    facts = (PlanFact(bindings['n0'],True,'VALIDATED',('CHGCAR',)),
             PlanFact(bindings['n1'],True,'VALIDATED'), PlanFact(bindings['n2'],True))
    approval = graph(host(seal(replace(base,facts=facts))))['checks'][3]
    assert approval['state']=='WAIT_PARENT' and 'PARENT_APPROVAL_REQUIRED' in approval['reasons']
    facts = tuple(replace(f,approval_verified=True) for f in facts)
    d = graph(host(seal(replace(base,facts=facts))))
    assert d['checks'][3]['state']=='WAIT_PARENT' and d['checks'][3]['reasons']==['WAVECAR_REQUIRED']
    facts = (replace(facts[0],artifacts=('CHGCAR','WAVECAR')),)+facts[1:]
    assert graph(host(seal(replace(base,facts=facts))))['checks'][3]['state']=='REVIEW_ONLY'


def test_concurrent_and_budget():
    s = host()
    body = nodes(s)
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(lambda _:s.dispatch(PLAN,body), range(5)))
    assert len({x['data']['draft_ref'] for x in replies}) == len(s._drafts._items) == 1
    assert s.dispatch(PLAN,body)['reason'] == 'CALL_LIMIT'


@pytest.mark.parametrize('metric,unit,basis,value,ok',[
    ('SCF_ITERATIONS','COUNT','CALCULATION','27',True),
    ('SCF_ITERATIONS','COUNT','CALCULATION','-3',False),
    ('SCF_ITERATIONS','COUNT','CALCULATION','1.5',False),
    ('TOTAL_MAGNETIZATION','MU_B','CELL','8.0000',True),
    ('TOTAL_MAGNETIZATION','EV','CELL','8.0000',False)])
def test_metric_semantics(metric,unit,basis,value,ok):
    from ai_chem_input.early_integration.snapshot import Measurement, ResultIndex
    from ei_support import single
    base = catalog()
    r = replace(base.records[3],scheduler='TERMINAL',ended_at=syn.OBSERVED-1,
                failed=0,exit_status=0,execution='PASS',output='VERIFIED',scf='VERIFIED',
                collector='ACCEPTED',scientific_gate='APPROVED')
    m = Measurement(metric,value,unit,basis,'synthetic_static','proof',True)
    v = ResultIndex('linked','synthetic_static','v1','VALIDATED',False,True,syn.OBSERVED,'proof',(m,))
    s = host(seal(replace(base,records=(r,),results=(v,))))
    response = s.dispatch('inspect_results', dict(record_ref=single(s),metric_group='SUMMARY'))
    if ok:
        assert response['data']['metrics'][0]['value_decimal']==value
    else:
        assert not response.get('data',{}).get('metrics')


def test_partial_method_no_inference():
    s = host()
    body = nodes(s,1)
    body['nodes'][0]['method_ref'] = None
    data = s.dispatch(PLAN,body)['data']
    assert data['nodes'][0]['method_ref'] is None
    assert {'node_id':'n0','reason':'METHOD_UNKNOWN'} in data['gaps']


def test_review_only_zero_cost():
    s = host()
    body = nodes(s,1)
    body['nodes'][0].update(template_ref=None,stage='REVIEW',method_ref=None,
                            spin_ref=None,walltime_s=None,storage_bytes=None)
    data = project(s,body)['data']
    assert data['estimate']==dict(jobs=0,slot_seconds=0,storage_bytes=0)
    assert data['checks'][0]['state']=='REVIEW_ONLY'


def test_comparison_rechecks_both_drafts():
    ctx = syn.planning_context()
    current = syn.grant(ctx)
    s = host(grants=lambda:current)
    body = nodes(s)
    a = s.dispatch(PLAN,body)['data']['draft_ref']
    body['edges'] = [edge(1,0)]
    b = s.dispatch(PLAN,body)['data']['draft_ref']
    assert s.changes(a,b)['edges_added'] == [('n1','n0','VALIDATED')]
    current = replace(current,revoked=frozenset({a}))
    with pytest.raises(Stop,match='REF_UNAVAILABLE'):
        s.changes(a,b)
    s.close()
    with pytest.raises(Stop,match='SESSION_UNAVAILABLE'):
        s.changes(a,b)
