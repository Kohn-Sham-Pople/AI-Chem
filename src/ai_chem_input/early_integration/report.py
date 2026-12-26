"""Render only checked replies. Report labels are local to this demonstration."""
from . import synthetic
from .dispatcher import Session


def _row(result, ordinal):
    # The first evidence ref in each status or resource query is the primary fact.
    ev, = result['evidence']
    data = dict(result['data'])
    data.pop('record_ref', None)
    return dict(evidence_id='E' + str(ordinal), scope=ev['kind'], observed_at=ev['observed_at'],
                freshness=result['freshness'], status=result['status'], facts=data,
                reasons=result['reasons'], unresolved=result['unresolved'])


def demo(name, audit):
    planning = name == 'draft-two-spins'
    ctx = synthetic.planning_context() if planning else synthetic.context()
    snapshot = synthetic.scenario(name)
    session = Session(ctx, snapshot, clock=lambda: ctx.as_of,
                      grants=lambda: synthetic.grant(ctx), audit=audit)
    if planning:
        return two_spins(session, ctx, snapshot.templates[0].spins)
    if name == 'missing-ledger':
        reply = session.dispatch('get_available_resources', {})
        if 'data' not in reply:
            return reply
        rows = [_row(reply, 1)]
        d = reply['data']
        if d['observed_gap'] is None:
            summary = "관측 수요와 차액을 확인할 수 없습니다."
        else:
            summary = (f"관측 {d['active_jobs']}건, 수요 {d['S_seen']}/{d['cap']}슬롯. "
                       f"산술 차액 {d['observed_gap']}슬롯.")
        if 'LEDGER_NOT_PROVIDED' in reply['reasons']:
            summary += " 원장 부재로 미관측 예약과 추가 제출 가능 건수는 미확정입니다."
    else:
        listing = session.dispatch('list_calculations', dict(view='OBSERVED_JOBS', window='SNAPSHOT',
                                                             cursor=None, limit=25))
        if 'data' not in listing:
            return listing
        rows = []
        for item in listing['data']['items']:
            reply = session.dispatch('get_job_status', dict(record_ref=item['record_ref']))
            if 'data' not in reply:
                return reply
            rows.append(_row(reply, len(rows)+1))
        summary = "과거 요약을 현재 실행에 적용하지 않습니다."
        if any(row['scope'] == 'ACCOUNTING_ONLY' and row['facts']['scheduler'] == 'TERMINAL'
               and not row['facts']['identity_verified'] for row in rows):
            summary = "회계에서 종료만 확인되며 동일 실행 여부는 미확정입니다. " + summary
    return dict(scenario=name, source='SYNTHETIC', mode=ctx.mode, as_of=ctx.as_of,
                clock='UNIX_SECONDS', records=rows, summary=summary, guards=reply['guards'],
                selected_request_id=None, next_action='HOLD', draft=None)


def two_spins(session, ctx, labels):
    listing = session.dispatch('list_templates', dict(subject_ref=None, cursor=None, limit=10))
    if 'data' not in listing:
        return listing
    row, = listing['data']['items']
    if len(row['spin_refs']) != len(labels) or any(label not in ('FM', 'AFM1') for label in labels):
        raise ValueError('DEMO_CATALOG')
    nodes, edges = [], []
    for index, spin in enumerate(row['spin_refs'], 1):
        nodes.append(dict(node_id=f'n{index}', subject_ref=row['subject_ref'], stage='STATIC',
                          template_ref=row['template_ref'], method_ref=row['method_refs'][0],
                          spin_ref=spin, options=[], walltime_s=3600, storage_bytes=None))
    review = 'n' + str(len(nodes) + 1)
    for n in nodes:
        edges.append(dict(parent=n['node_id'], child=review, requires='VALIDATED'))
    nodes.append(dict(node_id=review, subject_ref=row['subject_ref'], stage='REVIEW', options=[],
                      template_ref=None, method_ref=None, spin_ref=None, walltime_s=None, storage_bytes=None))
    plan = session.dispatch('propose_calculation', dict(nodes=nodes, edges=edges))
    if 'data' not in plan:
        return plan
    result = session.dispatch('preview_workflow', dict(draft_ref=plan['data']['draft_ref']))
    if 'data' not in result:
        return result
    data = dict(result['data'])
    del data['draft_ref']
    seconds = data['estimate']['slot_seconds']
    data['slot_hours'] = seconds // 3600 if seconds is not None and seconds % 3600 == 0 else None
    data['gaps'] = plan['data']['gaps']
    data['spins'] = dict(zip((n['node_id'] for n in nodes[:-1]), labels))
    return dict(scenario='draft-two-spins', source=result['source'], mode=ctx.mode, as_of=ctx.as_of,
                clock='UNIX_SECONDS', status=result['status'], draft=data, evidence_id='E1',
                scope=result['evidence'][0]['kind'], unresolved=result['unresolved'],
                next_action='HOLD', guards=result['guards'], selected_request_id=None,
                summary='합성 요청 예산입니다. 계산별 3,600초는 산술 시험값이며 실제 소요 시간과 저장량은 미확정입니다.')
