"""In-process wizard. No decisions or credentials accepted from files, CLI or IPC."""
from threading import Event
from uuid import uuid4

from ai_chem_agent import check, smoke_secret, remainder
from ai_chem_agent.smoke_policy import digest
import s3_book as ledger
import s319_archive as archive
import s319_book as books
import s319_policy as p
import s319_session as session

STEPS = ('Refresh','Review','Practice','Adopt','Risk','Issue','Run')
BUDGET = ('budget','sol','astra','issue','replacement','claim')


class Flow:
    def __init__(self,book,window,public):
        from s319_ui import Window
        check(type(book) is books.Campaign and (window is None if book.memory else type(window) is Window),
              'UI_REQUIRED')
        book.vacant()
        self.book,self.ui,self.public = book,window,dict(public)
        self.release = book.identity
        self.window = uuid4().hex
        self.cancel = Event()
        self.index = 0
        self.secret = self.issued = self.ticket = self.form = None
        self.pending = []
        self.risk = []
        self.costs = p.projection(book.prior,book.clock.now())
        self.at = book.clock.now()
        self.opened = min(self.at+3600,(p.gate.day(self.at)+1)*86400-9*3600)
        book.panel = self

    @property
    def stage(self):
        return STEPS[self.index]

    def progress(self,model,case,turn,kind):
        if self.ui:
            self.ui.status = '%s %s · %d턴 · %s'%(model,case,turn,'계수' if kind=='count' else '생성')

    def route(self):
        if self.book.memory:
            return []
        for k in archive.PUBLIC:
            archive.match(self.book.prior,k,self.public[k])
        return [self.public[k] for k in archive.PUBLIC[:2]]

    def names(self):
        if self.stage=='Refresh':
            return list(p.FACTS)
        if self.stage=='Adopt':
            return p.amendments(self.form)
        if self.stage=='Risk':
            return [k for k in p.required(self.form['obs']) if k not in BUDGET]
        if self.stage=='Issue':
            return list(BUDGET)
        return [{'Practice':'practice','Review':'review','Run':'final'}[self.stage]]

    def page(self):
        check(self.ticket is None and not self.cancel.is_set(),'STALE')
        self.ticket = object()
        return self.ticket

    def capture(self,sender,ticket):
        """Read the mounted controls once, synchronously on the owning Tk thread."""
        check(not self.book.memory and self.ui is sender and sender.flow is self and
              ticket is self.ticket and ticket is not None,'STALE')
        names = self.names()
        check(list(sender.boxes)==names and all(sender.boxes[n].get()==1 for n in names),'UNSELECTED')
        if self.stage=='Run':
            check(sender.secret.get(),'CREDENTIAL')
            try:
                self.secret = smoke_secret.inject(sender.secret.get)
                remainder.credential_boundary(self.secret,self.book.prior['target']['key_label'])
            finally:
                sender.clear_key()
        self.__seal(ticket,names,{k:v.get() for k,v in sender.entries.items()})

    def rehearse(self):
        check(self.book.memory and self.ui is None,"MEMORY_ONLY")
        self.__seal(self.page(),self.names(),dict(org="NOT_VISIBLE",project="NOT_VISIBLE",
                                                 balance="NOT_DISPLAYED",wrong="STOP"))

    def __seal(self,ticket,names,fields):
        check(ticket is self.ticket and ticket is not None and names==self.names()
              and not self.cancel.is_set() and self.book.panel is self,'STALE')
        self.ticket = None
        self.pending = list(names)
        self.fields = fields
        now = self.book.clock.now()
        check(self.at<=now<self.opened,'TIME_SHORT')
        self.event = digest([self.release,self.window,self.stage,self.index,uuid4().hex,
                             self.form,self.costs,self.issued,names,now])

    def take(self,name,token):
        check(self.pending and self.pending.pop(0)==name and len(token)==64
              and not self.cancel.is_set(),'DECLINED')
        return True

    def advance(self):
        b = self.book
        check(self.pending and not self.cancel.is_set() and self.ticket is None and b.panel is self,'STALE')
        stage = self.stage
        if stage=='Refresh':
            for k in archive.PUBLIC:
                if not b.memory and k not in self.public:
                    self.public[k] = self.fields[k]
            self.route()
            self.pending.clear()
            balance = 'ENFORCED '+self.costs['prior']['utc_month']+' 2.00 '+self.fields['balance']
            obs = p.observation(self.at,{k:'YES' for k in p.FACTS},self.fields['org'],
                                self.fields['project'],balance)
            check(self.fields['wrong'] in ('STOP','CONTINUE'),'CHOICE_REQUIRED')
            obs.update(window=self.window,activity=digest(b.activity),event=self.event,
                       continue_wrong=self.fields['wrong']=='CONTINUE')
            self.costs = b.refresh(obs)
        else:
            check(b.latest()[1]==self.form,'WINDOW_CHANGED')
            b.session(self.form)
            b.validate(self.form,b.clock.now())
            if stage in ('Review','Practice'):
                self.route()
                if stage=='Practice':
                    p.policy()
                b.step(stage.lower(),self.take)
            elif stage=='Adopt':
                b.adopt()
            elif stage=='Risk':
                self.risk_event = self.event
                self.risk,self.pending = self.pending,[]
            elif stage=='Issue':
                complete = self.risk+self.pending
                check(len(set(complete))==len(complete) and
                      set(complete)==set(p.required(self.form['obs']))|{'claim'},'RISK_REQUIRED')
                self.pending = [*p.required(self.form['obs']),'claim']
                self.issued = b.issue()
                self.opened = self.issued['end']
                if self.cancel.is_set():
                    self.stop()
            elif stage=='Run':
                check(b.memory or self.secret is not None,'CREDENTIAL')
                self.route()
                self.index+=1
                try:
                    return session.run(b,session.Witness() if b.memory else None)
                finally:
                    self.secret = None
        check(not self.pending,'DECISIONS')
        self.form = b.latest()[1]
        b.session(self.form)
        self.index+=1

    def stop(self):
        self.cancel.set()
        self.secret = self.ticket = None
        if self.issued and not ledger.exists(self.book.stopped):
            self.book.revoke()
