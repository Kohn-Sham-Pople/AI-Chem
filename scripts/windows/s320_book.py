"""Single linked claim after two distinct decisions. The approval capability stays in-process."""
from uuid import uuid4
from ai_chem_agent import check, persistence, security
from ai_chem_agent.account import pin
from ai_chem_agent.smoke_policy import digest, integer
import s3_book as ledger
import s318_book
import s319_book
from s320_metrics import Meter, measured
import s320_policy as p


def binding(root,prior,owner,head,tree,lane):
    return dict(lane=lane,head=head,tree=tree,operator=owner,policy=p.PIN,text=p.TEXT,
                matrix=p.MATRIX,installation=persistence.identity(root,True),
                prior=prior,event=digest(prior))


def offer(book,at,fields,nonce):
    check(pin(nonce),'NONCE')
    return dict(version='B3.20',fixture=book.memory,release=book.identity,policy=p.PIN,matrix=p.MATRIX,
                predecessor=book.binding['event'],at=at,nonce=nonce,fields=fields,
                costs=p.budget(book.prior,at,fields),summary=digest(p.SUMMARY),
                target=digest([book.prior.get('target'),book.prior.get('tracking')]))


def deadline(at,start):
    return min(at+3600,start+p.TTL,(p.gate.day(at)+1)*86400-9*3600)


def decision(form,at):
    return dict(bundle=digest(form),at=at,kind='MEMORY' if form.get('fixture') else 'BUNDLE')


def final(review,start):
    return dict(bundle_event=digest(review),at=start,kind='SYNTHETIC' if review['kind']=='MEMORY' else 'PAID_EXECUTION')


class Campaign(ledger.Book):
    policy = p
    order = s319_book.Campaign.order
    requests = 24

    def revoked(self):
        return ledger.exists(self.stopped) or ledger.exists(self.root.parent/(p.ROOT+'-revoked'))

    rows = measured('journal')(s318_book.Campaign.rows)

    def __init__(self,*args,meter=None):
        self.meter = meter or Meter()
        self.active = None
        super().__init__(*args)

    @measured('installation')
    def check_install(self):
        super().check_install()
        check(self.root.name==p.ROOT and self.binding['event']==digest(self.prior)
              and self.binding['matrix']==p.MATRIX and self.binding['text']==p.TEXT
              and self.prior['incident']['spent'] is True
              and self.prior['evidence']==('ISOLATED_HTTP' if self.memory else 'PROVIDER_USAGE'),
              'B320_LANE')

    def vacant(self):
        super().vacant()
        check(not self.revoked(),'REVOKED')

    def issue(self,panel):
        from s320_console import Console
        check(type(panel) is Console and panel.book is self and self.active is panel
              and panel.paid and not panel.spent,'FINAL_REQUIRED')
        panel.spent = True
        self.vacant()
        form,review,paid = panel.form,panel.review,panel.paid
        self.validate_decisions(form,review,paid)
        check(digest([form,review,paid])==panel.seal,'DECISION_CHANGED')
        start = paid['at']
        end = deadline(form['at'],start)
        now = self.clock.now()
        check(start<=now<=end-p.MIN_ISSUE,'ISSUE_MARGIN')
        check(not self.revoked(),'REVOKED')
        self.meter.until = end
        security.create_private(self.anchor)
        claim = dict(id=uuid4().hex,form=form,review=review,final=paid,end=end,start=start,
                     anchor=persistence.identity(self.anchor,True))
        ledger.append(self.anchor/'claim',claim)
        security.create_private(self.log)
        ledger.append(self.log/'claim',claim)
        grant = dict(version='B320',claim=digest(claim))
        ledger.append(self.anchor/'grant',grant)
        ledger.append(self.log/'grant',grant)
        panel.auth = self.authority(True,self.requests)
        return panel.auth

    def validate_decisions(self,form,review,paid):
        check(digest(form)==digest(offer(self,form['at'],form['fields'],form['nonce']))
              and review==decision(form,review['at']) and paid==final(review,paid['at'])
              and integer(review['at'],form['at'],paid['at'])
              and integer(paid['at'],review['at'],deadline(form['at'],paid['at'])-p.MIN_ISSUE),
              'DECISION_CHANGED')

    @measured('authority')
    def authority(self,current=False,remaining=0):
        self.check_install()
        for root in (self.anchor,self.log):
            check(ledger.exists(root),'PARTIAL_CLAIM')
            ledger.checked_directory(root)
            check(all(ledger.exists(root/k) for k in ('claim','grant')),'PARTIAL_CLAIM')
        claim,grant = (ledger.read(self.anchor/key) for key in ('claim','grant'))
        self.validate_decisions(claim['form'],claim['review'],claim['final'])
        start = claim['start']
        end = deadline(claim['form']['at'],start)
        check(set(claim)==set('id form review final end start anchor'.split())
              and claim['final']['at']==start and end==claim['end']
              and claim['anchor']==persistence.identity(self.anchor,True)
              and claim==ledger.read(self.log/'claim') and grant==ledger.read(self.log/'grant')
              and grant==dict(version='B320',claim=digest(claim)),'CLAIM_CHANGED')
        self.continue_wrong = claim['form']['fields']['wrong']=='CONTINUE'
        if current:
            check(not self.revoked(),'REVOKED')
            check(self.active and self.active.seal==digest([claim['form'],claim['review'],claim['final']]),
                  'DECISION_CHANGED')
            check(start<=self.clock.now()<=end-margin(remaining),'GRANT_MARGIN')
        return dict(id=digest(grant),end=end,issued=start)

    def consume(self):
        check(self.active and self.active.auth and not ledger.exists(self.used),'ALREADY_USED')
        auth = self.authority(True,self.requests)
        check(auth==self.active.auth,'CLAIM_CHANGED')
        for root in (self.anchor,self.log):
            check({f.name for f in root.iterdir()}=={'claim','grant'},'PARTIAL_RUN')
        ledger.append(self.used,auth)
        ledger.append(self.log/'started',auth)
        return auth


def margin(remaining):
    return 300+40*remaining


class Writer(ledger.Writer):
    def __init__(self,book,auth):
        super().__init__(book,auth)
        self.meter = book.meter

    @measured('journal_write')
    def add(self,kind,**values):
        super().add(kind,**values)

    @measured('check')
    def check(self,remaining):
        # A single current full authorization + byte/ACL and chain replay per operation.
        check(self.book.authority(True,remaining)==self.auth and
              self.book.rows(self.auth)==self.rows,'AUDIT_CHANGED')
        self.ready(remaining)

    def ready(self,remaining):
        now = self.book.clock.now()
        check(not self.book.revoked(),'REVOKED')
        check(self.last<=now<=self.auth['end']-margin(remaining),'GRANT_MARGIN')
        self.last = now
        check(self.book.active.auth==self.auth,'SESSION_CHANGED')
        check(self.send_left()>=30,'SESSION_SEND_MARGIN')

    def before_write(self,seq):
        # Recheck live state after DNS/TLS without a second historical replay.
        b = self.book
        last = 'e%03d'%(len(self.rows)-1)
        grant = ledger.read(b.anchor/'grant')
        claim = ledger.read(b.anchor/'claim')
        check(self.auth['id']==digest(grant) and grant['claim']==digest(claim)
              and claim['anchor']==persistence.identity(b.anchor,True)
              and ledger.read(b.log/'claim')==claim and ledger.read(b.log/'grant')==grant
              and ledger.read(b.used)==self.auth==ledger.read(b.log/'started')
              and ledger.read(b.log/last)==self.rows[-1]
              and ledger.read(b.anchor/last)==dict(pin=digest(self.rows[-1]))
              and not any(ledger.exists(root/('e%03d'%len(self.rows))) for root in (b.log,b.anchor)),
              'AUDIT_CHANGED')
        self.ready(24-seq)

    def send_left(self):
        import time
        return self.deadline-time.monotonic()
