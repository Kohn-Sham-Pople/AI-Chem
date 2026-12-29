"""Proposed exception for ONE completed, unresolved Luna exchange. Never a paid receipt."""
import os
from dataclasses import asdict

from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256
from . import Stop, check, key_limit as key, resume, risk, settlement, security
from .profiles import MODELS
from .smoke_policy import CARRY_ID as ID, digest, integer, tariff
from .smoke_store import day

BASE = resume.BASE.with_name('ei_c2_b4_b34_policy')
PIN = 'aeb473a6aef8a37967cfd6dfb52ca453f40db4b79132950f6bb52343ef960efe'
TEXT = '2adbc595e2b340dffe1818d49079c68a3fb328a96a780e6b6ccd46754f62bf61'
HISTORY = 'FULL_LUNA_HOLD'
EXTRA = dict(finality='Luna 최종 집계 시각은 확인되지 않았습니다.',
             adjustment='추후 추가 청구나 조정이 발생할 수 있습니다.',
             hold_overrun='최종 비용이 내부 보류액을 초과할 수 있습니다.',
             dual_exposure='과거 사건과 새 미정산 한 건이 동시에 남을 수 있습니다.')
RISKS = dict(key.RISKS,**EXTRA)


def policy():
    parent = resume.policy()
    raw,text = [BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(text)==TEXT and text.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    check(p['id']==ID and p['inherits']==resume.PIN and p['inherits_text']==resume.TEXT and
          not p['active'] and p['authorization']=='ISOLATED_ONLY' and p['risk_order']==list(RISKS)
          and p['history']==HISTORY and p['options']=={'A':parent['options']['A']}
          and p['historical_unresolved']==1 and not p['release_nusd'] and all(
              p[k]==parent[k] for k in ('default','status','active','stage','case','campaigns',
              'provider_bound','matrix','configured_nusd','candidate_nusd','approval_seconds',
              'minimum_send_seconds','concurrent_unsettled','automatic_retry','decisions')), 'POLICY_SCOPE')
    return dict(p,observation_seconds=parent['observation_seconds'])


def budget(event,now,choice='A'):
    return _budget(event,now,choice,policy())


def _budget(event,now,choice,p):
    check(choice in ('A','B') and event['reserved']==risk.ESTIMATE[0],'PRIOR_EXPOSURE')
    caps = p['candidate_nusd']
    held = event['reserved']
    new = sum(risk.ESTIMATE[1:] if choice=='A' else risk.ESTIMATE)
    luna = held+(risk.ESTIMATE[0] if choice=='B' else 0)
    daily = held if day(now)==day(event['sent']) else 0
    return dict(held_nusd=held,reserve_nusd=new,total_nusd=held+new,luna_nusd=luna,
                excess_nusd=max(0,luna-caps['models'][0]),daily_prior_nusd=daily,
                before_nusd=caps['stage']-held,after_nusd=caps['stage']-held-new)


def capacity(event,row,value,exclusive,at,until):
    """Calendar intersection, exact independent observation or review-only estimate."""
    result = dict(configured_nusd=None,observed_remaining='UNKNOWN',internal_nusd=None,
                  basis='UNKNOWN',reason='CURRENT_NET_BALANCE_REQUIRED')
    if not value:
        return result
    month = value['month']
    first,last = key.month_window(month)
    if not first<=at<until<=last or month<event['month']:
        return dict(result,reason='PERIOD')
    amount = value.get('remaining_nusd')
    if value['configured_nusd']!=key.CAP or value['mode']!='ENFORCED':
        return dict(result,reason='KEY_HARD_LIMIT')
    result['configured_nusd'] = key.CAP
    same = month==event['month']
    cap = key.CAP-(event['reserved'] if same else 0)
    if amount is not None:
        if value.get('basis')!='REMAINING' or not integer(amount,0,key.CAP):
            return dict(result,reason='KEY_HARD_LIMIT')
        result.update(observed_remaining=amount,basis='OBSERVED_NET')
        if amount<sum(risk.ESTIMATE[1:]):
            return dict(result,reason='REMAINING')
        if amount!=key.CAP-(row['reported_nusd'] if same else 0):
            return dict(result,reason='BALANCE_CONFLICT')
        if exclusive:
            result.update(internal_nusd=min(cap,amount),reason=None)
    elif exclusive:
        result.update(internal_nusd=cap,basis='REVIEW_ESTIMATE_ONLY')
    return result


def scope_fields(p,start):
    caps = p['candidate_nusd']
    option = p['options']['A']
    held = p['held']
    models = MODELS[1:]
    return dict(models=models,plan_digest=option['matrix'],max_counts=len(models),
                max_generations=len(models),max_requests=option['max_http'],
                tariffs_digest=digest([asdict(tariff(m,start,False)) for m in models]),
                total_limit=caps['campaign']-held,stage_limit=caps['stage']-held,
                daily_limit=caps['daily']-(held if p['previous_day']==day(start) else 0),
                request_limit=caps['request'],model_limits=tuple(caps['models'][1:]))


class Case(settlement.Book):
    """The same exclusive directory as Book.settle, with a disjoint record type."""
    def claim(self,choice):
        from . import operations as ops, evidence
        check(choice=='A','LUNA_MODEL_LIMIT')
        b = self.local()
        check(not b.blockers and not self.db.read().steps and not os.path.lexists(self.state),'CLAIMED')
        check(self.io.realm=='ISOLATED','POLICY_INACTIVE')
        record = evidence.eligible(self,b)
        token = 'CARRY A '+digest(record)[:16]
        check(self.io.ask('잠정 A를 고정하면 이후 정산해도 B 실행은 불가합니다. 전액 보류, 승인 별도.\n'
                          +token)==token,'CANCELLED')
        check(self.local()==b and not self.db.read().steps and evidence.eligible(self,b)==record,
              'EVIDENCE_CHANGED')
        security.create_private(self.state)
        ops.save(self.state/'carry',dict(record,at=self.now()))

    def settlement_review(self):
        """Separate append after a terminal run. Never reopens choice or rewrites the DB."""
        from . import operations as ops, evidence, s2
        b = self.local()
        claim = ops.read_record(self.state/'carry')
        check(self.io.realm=='ISOLATED' and not b.blockers and not self.hold.exists(),'POLICY_INACTIVE')
        dest = self.state/'follow-up'
        check(not os.path.lexists(dest),'ALREADY_SETTLED')

        def preview():
            h = self.db.read()
            check(h.steps and (h.steps[-1]['status']=='STOP' or (len(h.steps)==3 and h.steps[-1]['status']=='PASS')) and
                  h.last_time<=self.now() and h.plan['policy_id']==ID and
                  ops.read_record(self.state/'s2-consumed')==dict(run=h.claims[0]['approval']),
                  'RUN_NOT_TERMINAL')
            check(self.local()==b and self.binding(b)==claim['binding'] and
                  claim['policy']==PIN and claim['choice']=='A' and
                  ops.read_record(self.state/'s2-release')['binding']['choice']['claim']==digest(claim),
                  'CLAIM_CHANGED')
            check(not os.path.lexists(self.state/'s2-revoked') and
                  not os.path.lexists(self.db.root.parent/'state'/'s2-revoked'),'REVOKED')
            audit = s2.review(self.db)
            row = self.evidence()
            check(row['evidence_status']!='ARITHMETIC_MATCH_ONLY','FINALITY_REQUIRED')
            check(evidence.base_sources(row)==claim['csv'] and
                  row['evidence_status']=='MANUAL_REVIEW_CANDIDATE' and
                  row['reported_nusd']==claim['observed'] and not row['missing_evidence'],
                  'ADJUSTMENT_REQUIRED')
            return dict(previous=digest(claim),tip=h.tip,reviewer=b.owner,proof=digest(row),
                        retained_new=audit['totals'],held_before=claim['held'],held_after=0,
                        replaced_nusd=row['reported_nusd'],released_nusd=claim['held']-row['reported_nusd'],
                        disposition='HOLD',evaluation='UNAVAILABLE')

        try:
            row = preview()
            token = 'FINAL '+digest(row)[:16]
            check(self.io.ask('독립 근거와 대조하여 과거 한 건만 정산. 선택·신규 노출 유지.\n'+token)
                  ==token,'CANCELLED')
            check(preview()==row and not self.hold.exists(),'ADJUSTMENT_REQUIRED')
            ops.save(dest,dict(row,at=self.now()))
            return self.final_view()
        except Stop as exc:
            if str(exc)=='ADJUSTMENT_REQUIRED' and not self.hold.exists():
                ops.save(self.hold,dict(reason=str(exc),previous=digest(claim),at=self.now(),
                                        observed_nusd=self.evidence().get('reported_nusd')))
            raise


    def final_view(self):
        from . import operations as ops, s2, evidence
        final = ops.read_record(self.state/'follow-up')
        claim = ops.read_record(self.state/'carry')
        row = self.evidence()
        t = s2.review(self.db)['totals']
        check(not self.hold.exists() and claim['binding']==self.binding(self.local())
              and ops.read_record(self.state/'s2-release')['binding']['choice']['claim']==digest(claim)
              and final['previous']==digest(claim) and final['tip']==self.db.read().tip
              and final['proof']==digest(row) and row['evidence_status']=='MANUAL_REVIEW_CANDIDATE'
              and evidence.base_sources(row)==claim['csv'] and t==final['retained_new']
              and final['held_after']==0 and final['held_before']==claim['held']==self.event['reserved']
              and final['replaced_nusd']==row['reported_nusd']==claim['observed']
              and final['released_nusd']==claim['held']-claim['observed'],'ADJUSTMENT_REQUIRED')
        return dict(final,combined_nusd=final['replaced_nusd']+t['exposure_nusd'],
                    effective_unresolved=t['unresolved'],historical_unresolved=1)


def bind(book,b,release,p):
    from . import evidence, operations as ops
    claim = ops.read_record(book.state/'carry')
    check(integer(claim.get('at'),book.event['reply'],book.now()) and
          digest(claim)==digest(dict(evidence.eligible(book,b),at=claim['at'])) and
          not any(os.path.lexists(book.state/n) for n in ('settlement','choice','follow-up',
                  'adjustment-required','s2-revoked')),'CLAIM_CHANGED')
    release.update(carry=PIN,carry_text=TEXT,choice=dict(option='A',at=claim['at'],claim=digest(claim)),
                   held=claim['held'],matrix=claim['matrix'],previous_target=book.event['target'],
                   balance=claim['balance'],until=claim['until'],previous_day=day(book.event['sent']))
    return dict(p,held=claim['held'],previous_day=release['previous_day'])


def assess(record,release,now,terms,*,draft=False):
    form,f = key.assess(record,release,now,terms,draft=draft)
    p = policy()
    if f['record'] in ('RECORDED','DRAFT'):
        v = record['values']
        check(all(v[k]==x for k,x in release['previous_target'].items()),'TARGET_CHANGED')
        for name,ok in [('history',v['history']==HISTORY),('key_limit',v['key_limit']==release['balance'])]:
            f['fields'][name].update(eligible=ok,reason=None if ok else 'CARRY_OBSERVATION')
    missing = [k for k in key.QUESTIONS if not f['fields'][k]['eligible']]
    good = not missing and f['record']=='RECORDED' and not f['conflicts']
    required = [*form['required'],*EXTRA]
    form.update(required=required,policy=digest(p),review=digest([form['review'],PIN,TEXT,release]))
    expires = min(f['valid_until'],release['until']) if good else None
    if good and form['terms']:
        expires = min(expires,form['terms']['expires'])
    f.update(policy=ID,policy_digest=PIN,policy_text=TEXT,held=release['held'],option=p['options']['A'],
             missing_fields=missing,account_eligible=not missing,reviewable=good,expires=expires,
             monthly_key=release['balance'],risk_notices=RISKS,required_choices=required,pending_choices=required)
    return form,f
