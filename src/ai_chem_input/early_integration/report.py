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
    ctx = synthetic.context()
    session = Session(ctx, synthetic.scenario(name), clock=lambda: ctx.as_of,
                      grants=lambda: synthetic.grant(ctx), audit=audit)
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
