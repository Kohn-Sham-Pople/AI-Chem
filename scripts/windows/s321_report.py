"""Result of this grant and selected cross-version cells have distinct digests."""
from ai_chem_agent import check
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
import s321_policy as p


def combined(prior,result):
    sources = prior['origins']
    check(result['predecessor']==prior['incident'] and result['version']=='B3.21'
          and result['matrix']==p.MATRIX and result['reserved']==p.TOTAL,'REPORT_SCOPE')
    cells = []
    for version,records,grant,source in (
            ('B3.20',prior['s2'],sources[-1]['grant'],sources[-1]['result']),
            ('B3.21',result['sessions'],result['grant'],digest(result))):
        active = version=='B3.21'
        check(tuple((r['model'],r['case']) for r in records)==
              (p.ORDER if active else p.old.ORDER[:2]),'REPORT_ORDER')
        policy = p if active else p.old
        plans = loads(policy.artifact('matrix.json',policy.MATRIX))['sessions']
        for i,r in enumerate(records):
            good = r['evaluation']=='GRADED_PASS'
            if not active:
                check(good and r['grade_source']=='RECORDED' and r['execution']=='COMPLETE'
                      and r['citation']=='VERIFIED' and r['late_local'] is False,'S2_REQUIRED')
            if good:
                check(r['arguments_verified']==r['evidence_verified']==2 and
                      r['citation']=='VERIFIED','EVIDENCE')
            observed = None
            if r['evidence_verified']==2:
                observed = plans[i]['rows'][1]['observations']
                if active:
                    observed = dict(observed,metrics=[])
            cells.append(dict(version=version,observations=observed,session_digest=digest(r),
                              attempt=digest([grant,i]),source=source,
                              model=r['model'],case=r['case'],execution=r['execution'],
                              evaluation=r['evaluation'],evidence=r['evidence_verified'],citation=r['citation'],
                              grade_source=r.get('grade_source','WRONG_FIRST_PAGE' if
                                  r.get('unsent')=='WRONG_FIRST_PAGE' else 'UNAVAILABLE'),
                              http=r['http'],tools=r['evidence_verified'],original_cost=r['settled'],
                              new_http=r['http'] if active else 0,new_tools=r['evidence_verified'] if active else 0,
                              new_reserved=r['reserved'] if active else 0,new_paid=r['settled'] if active else 0,
                              new_pending=r['pending'] if active else 0))
    check(sum(c['new_paid'] for c in cells)==result['settled'] and
          sum(c['new_pending'] for c in cells)==result['unresolved'] and
          sum(c['new_reserved'] for c in cells)==p.TOTAL,'REPORT_COST')
    graded = sum(c['evaluation'] in ('GRADED_PASS','GRADED_FAIL') for c in cells)
    passed = sum(c['evaluation']=='GRADED_PASS' for c in cells)
    finished = all(c['execution']=='COMPLETE' for c in cells)
    held = result['disposition']=='HOLD' or result['unresolved']>0 or graded<4
    return dict(scope='SELECTED_SOL_ASTRA_MIXED_VERSIONS',r1=digest(result),cells=cells,
                history=[*prior['previous'],prior['incident']],graded=graded,passed=passed,
                all_correct=passed==4 and finished and not held,execution_complete=finished,
                assessment='PARTIAL' if held else 'COMPLETE',disposition='HOLD' if held else result['disposition'],
                selected_http=12+result['http'],selected_tools=4+result['tools'],
                all_s4_http=22+result['http'],all_s4_tools=6+result['tools'],
                new_http=result['http'],new_tools=result['tools'],new_internal_cost='UNRESOLVED' if result['unresolved'] else
                'RECORDED' if result['settled'] else 'NO_COST_RECORDED',
                paid=result['combined_paid'],pending=result['combined_pending'],exposure=result['exposure'],
                released=0,external_bill='NOT_VERIFIED',full_four_model='NOT_RUN',ranking='HOLD',s5='HOLD',
                next_review=['P1_STATIC_DRAFT_ONLY','S2_S3_PARTIAL','OTHER_MODELS_NOT_RUN',
                             'PRIOR_UNRESOLVED','NEW_SCOPE_LIMITS_AND_AUTHORIZATION_REQUIRED'])
