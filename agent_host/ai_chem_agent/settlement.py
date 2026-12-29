"""One immutable incident settlement, separate from both historical installations."""
import os
from pathlib import Path

from . import Stop, check, incident, operations as ops, reconciliation, security
from .smoke_policy import KEY_LANES, digest, integer

REPORT = 's2-32d45626b90ddc823f8cc3aa.json'
TREE = '169e6e1762147a65e3044566280cf7daec18f176'
CODE = '24b4b0678f712f2c1f033ac6270be7f38413fb56e4fda60e857c9bd98ca4c119'


def context():
    ctx = ops.scope(ops.B33_PARENT)
    ctx.update(policy='ei-c2-b4-b32-1',code=CODE)
    check(digest(ctx)=='372970b8c74a0a57284309b1f0c91d98f246e0981efd1d47a2259e5c52c22604','PRIOR_RELEASE')
    return ctx


class Book:
    """The Windows anchor survives replacement of the new versioned installation."""
    def __init__(self,db,local,io,prior,*,isolated_files=None):
        from .boundary_check import IsolatedIO
        root = db.root.parent
        self.db,self.local,self.io = db,local,io
        old = root.name==ops.RESUME_ROOT and prior['report']==REPORT and prior['release']==ops.B33_PARENT
        new = (root.name==ops.CARRY_ROOT and prior['report']=='s2-d3deaf16c9dcfb7acc0119bc.json'
               and prior['release']==ops.B34_PARENT)
        check((old or new) and prior['incident']['diagnosis']==incident.REASON
              and prior['incident']['unresolved']==1,'PRIOR_SCOPE')
        self.event = prior['event']
        self.review = root/'luna-review'
        self.previous = prior['evidence_digest']
        self.files = isolated_files
        if type(io) is IsolatedIO:
            check(db.root.name in KEY_LANES and isolated_files,'OFFLINE_ONLY')
            self.state = root.with_name('isolated-settlement')
        else:
            check(type(io) is ops.LocalIO and os.name=='nt' and db.root.name=='live'
                  and root.parent==Path(os.environ['LOCALAPPDATA']) and isolated_files is None,
                  'WINDOWS_REQUIRED')
            self.state = root.with_name('AI-Chem-Luna-settlement-v1')
        self.entry = self.state/'settlement'
        self.hold = self.state/'adjustment-required'

    def now(self):
        return int(self.io.wall())

    def evidence(self):
        args = self.files
        if args is None:
            folder = Path(os.getenv('AICHEM_EXPORT_DIR') or Path.home()/'Downloads')
            args = dict(folder=folder,usage=os.getenv('AICHEM_USAGE_CSV'),cost=os.getenv('AICHEM_COST_CSV'),
                        support=os.getenv('AICHEM_LOCAL_REVIEW'))
        return reconciliation.inspect(self.event,now=self.now(),**args)

    def binding(self,b):
        return dict(event=digest(self.event),previous=self.previous,owner=b.owner,realm=self.io.realm,
                    installation=b.installation,journal=self.db.read().installation,
                    release=digest(self.db.context),tree=b.tree,receipts=b.receipts)

    def decision(self,row,b,at):
        check(row['evidence_status']=='MANUAL_REVIEW_CANDIDATE' and not row['missing_evidence']
              and row['cost_attribution'] in ('DIRECT_REQUEST','UNIQUE_ORGANIZATION')
              and row['billing']=='REVIEWABLE_COST' and row['key_binding']=='MANUALLY_LINKED'
              and integer(at,row['end'],self.now()),'PRIOR_UNRESOLVED')
        amount = row['reported_nusd']
        check(integer(amount,1,self.event['reserved']) and amount==row['calculated_nusd'],'AMOUNT_MISMATCH')
        return dict(version=1,**self.binding(b),reviewer=b.owner,at=at,decision='MANUAL_SETTLEMENT',
                    basis=row['cost_attribution'],sources=row['sources'],evidence=digest(row),
                    before=dict(unknown_nusd=self.event['reserved'],settled_nusd=0),
                    after=dict(unknown_nusd=0,settled_nusd=amount),evaluation='UNAVAILABLE')

    def verify(self,b,row=None,*,lock=False):
        check(os.path.lexists(self.entry),'PRIOR_UNRESOLVED')
        security.verify(self.state,directory=True,root=True)
        check(not os.path.lexists(self.hold),'ADJUSTMENT_REQUIRED')
        original = ops.read_record(self.entry)
        try:
            expected = self.decision(row if row is not None else self.evidence(),b,original.get('at'))
            check(digest(expected)==digest(original),'EVIDENCE_CHANGED')
        except Stop:
            # Only a separate operational command can append a hold. CSV preview never writes.
            if lock:
                ops.save(self.hold,dict(previous=digest(original),at=self.now(),reason='ADJUSTMENT_REQUIRED'))
            raise Stop('ADJUSTMENT_REQUIRED') from None
        return original

    def summary(self,b):
        row = self.evidence()
        result = dict(row,historical_unresolved=1,effective_unresolved=1,settled_nusd=0,
                      exposure_nusd=self.event['reserved'],settlement_status='NOT_SETTLED',
                      evaluation_status='UNAVAILABLE',disposition='HOLD',new_real_api_calls=0,
                      external_bill='NOT_VERIFIED')
        if os.path.lexists(self.state):
            try:
                entry = self.verify(b,row)
            except Stop as exc:
                result.update(settlement_status='ADJUSTMENT_REQUIRED',missing_evidence=[str(exc)])
            else:
                result.update(settlement_status='MANUALLY_SETTLED',effective_unresolved=0,
                              exposure_nusd=0,settled_nusd=entry['after']['settled_nusd'])
        return result

    def settle(self):
        check(type(self) is Book and self.db.root.parent.name==ops.RESUME_ROOT,'PRIOR_SCOPE')
        b = self.local()
        check(not b.blockers and not self.db.read().steps and
              not os.path.lexists(self.db.root.parent/'state'/'s2-revoked'),'OFFLINE_RELEASE')
        if os.path.lexists(self.state):
            self.verify(b,lock=True)
            raise Stop('ALREADY_SETTLED')
        row = self.evidence()
        preview = self.decision(row,b,self.now())
        token = 'SETTLE '+digest(preview)[:16]
        check(self.io.ask(f"원자료와 대조한 {preview['basis']}에 한해 수동 정산합니다. "
                          f"보류 {self.event['reserved']} → 0 nUSD, 원가 0 → {row['reported_nusd']} nUSD. "
                          f"내부 보류 차액 {row['release_candidate_nusd']} nUSD. 환급이나 결제 확정 아님. "
                          "키 귀속·기간·필터·누락·지연·조정과 다른 활동을 직접 확인하세요. "
                          "최초 평가 불가, 실행 권한 없음.\n"+token)==token,'CANCELLED')
        check(self.local()==b and not self.db.read().steps and self.evidence()==row and
              not os.path.lexists(self.db.root.parent/'state'/'s2-revoked'),'EVIDENCE_CHANGED')
        decision = self.decision(row,b,self.now())
        check(decision['at']>=preview['at'],'CLOCK')
        # mkdir is the cross-process claim. A crash in between leaves a blocking directory.
        security.create_private(self.state)
        ops.save(self.entry,decision)
        return self.verify(self.local(),lock=True)
