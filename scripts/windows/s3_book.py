"""S3-only append records. A second copy of every tip is kept outside the install."""
import os
import time
from uuid import uuid4

from ai_chem_agent import (check, operations as ops, persistence, security)
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.smoke_store import day
import s3_policy as p


class Clock:
    def __init__(self):
        self.start = time.time()-time.monotonic()
        self.last = 0

    def now(self):
        wall = time.time()
        check(wall>=self.last and abs(wall-time.monotonic()-self.start)<3,'CLOCK_CHANGED')
        self.last = wall
        return int(wall)


def read(path):
    return ops.read_record(path)


def exists(path):
    return os.path.lexists(path)


def append(path,body):
    check(not exists(path),'ALREADY_USED')
    ops.save(path,body)


def checked_directory(path):
    security.verify(path,directory=True,root=True)


def revoke(anchor,identity,clock):
    checked_directory(anchor)
    append(anchor/'revoked',dict(at=clock.now(),release=identity))


class Book:
    policy = p
    requests = 8

    def __init__(self,root,binding,guard,clock):
        self.root,self.binding,self.guard,self.clock = root,binding,guard,clock
        self.prior = binding['prior']
        self.memory = binding['lane']=='memory'
        check(self.memory or (binding['lane']=='operator' and os.name=='nt' and
              root.name==self.policy.ROOT and self.prior['evidence']=='PROVIDER_USAGE'),'LANE')
        self.anchor = root.parent/self.policy.ANCHOR
        self.used = self.anchor/'started'
        self.stopped = self.anchor/'revoked'
        self.prep = root/'preparation'
        self.log = root/'journal'
        self.identity = digest(binding)
        self.check_install()

    def check_install(self):
        check(self.identity==digest(self.binding) and
              persistence.identity(self.root,True)==self.binding['installation'] and
              self.binding['policy']==self.policy.PIN,'INSTALLATION_CHANGED')
        self.policy.check_files()
        self.guard()

    def vacant(self):
        self.check_install()
        check(not exists(self.anchor) and not exists(self.log),'ALREADY_CLAIMED')

    def latest(self):
        checked_directory(self.prep)
        files = sorted(self.prep.iterdir())
        check(0<len(files)<=9999,'REFRESH_REQUIRED')
        previous = self.identity
        last = None
        for i,path in enumerate(files,1):
            check(path.name=='%04d'%i,'PREPARATION_GAP')
            row = read(path)
            check(row['previous']==previous,'PREPARATION_CHANGED')
            check(row['release']==self.identity and row['kind'] in ('refresh','review','practice'),
                  'PREPARATION_CHANGED')
            if last is not None:
                check(last['at']<=row['at'],'CLOCK_CHANGED')
            if row['kind']!='refresh':
                check(last is not None and last['kind']=={'review':'refresh','practice':'review'}[row['kind']]
                      and row==dict(last,kind=row['kind'],previous=previous,at=row['at']),'PREPARATION_CHANGED')
            previous,last = digest(row),row
        return files[-1],row

    def refresh(self,obs):
        self.vacant()
        now = self.clock.now()
        costs = self.policy.budget(self.prior,obs,now)
        if not exists(self.prep):
            security.create_private(self.prep)
        seq,previous = 1,self.identity
        if any(self.prep.iterdir()):
            path,prev = self.latest()
            check(obs['at']>=prev['at'],'CLOCK_CHANGED')
            seq,previous = int(path.name)+1,digest(prev)
        append(self.prep/('%04d'%seq),dict(previous=previous,kind='refresh',at=now,
               obs=obs,costs=costs,release=self.identity))
        return costs

    def step(self,kind,confirm):
        self.vacant()
        path,prior = self.latest()
        check(prior['kind']=={'review':'refresh','practice':'review'}[kind],'ORDER')
        self.validate(prior,self.clock.now())
        check(confirm(kind,digest(prior)) is True,'DECLINED')
        self.vacant()
        now = self.clock.now()
        self.validate(prior,now)
        append(self.prep/('%04d'%(int(path.name)+1)),dict(prior,kind=kind,previous=digest(prior),at=now))

    def validate(self,row,now):
        check(row['release']==self.identity and now>=row['at'] and
              row['costs']==self.policy.budget(self.prior,row['obs'],now),'RELEASE_CHANGED')

    def issue(self,confirm):
        self.vacant()
        _,form = self.latest()
        check(form['kind']=='practice','PRACTICE_REQUIRED')
        self.validate(form,self.clock.now())
        check(confirm('claim',digest(form)) is True,'DECLINED')
        self.vacant()
        start = self.clock.now()
        self.validate(form,start)
        end = min(start+900,form['obs']['expires'],(day(start)+1)*86400-9*3600)
        check(end-start>=self.requests*31,'TIME_SHORT')
        # The exclusive directory creation, even if followed by a power loss,
        # spends the sole cross-install opportunity. Never replace or resume it.
        security.create_private(self.anchor)
        claim = dict(id=uuid4().hex,release=self.identity,form=digest(form),start=start,end=end,
                     anchor=persistence.identity(self.anchor,True))
        append(self.anchor/'claim',claim)
        security.create_private(self.log)
        append(self.log/'claim',claim)
        choices = []
        for name in self.policy.required(form['obs']):
            check(not exists(self.stopped) and confirm(name,digest([claim,choices])) is True,'DECLINED')
            at = self.clock.now()
            check(start<=at<=end-self.requests*31,'TIME_SHORT')
            choices.append([name,at])
        self.check_install()
        check(not exists(self.stopped) and form==self.latest()[1],'REVOKED_OR_CHANGED')
        grant = dict(claim=digest(claim),choices=choices)
        append(self.anchor/'grant',grant)
        append(self.log/'grant',grant)
        return self.authority(True,self.requests)

    def authority(self,current=False,remaining=0):
        self.check_install()
        _,form = self.latest()
        checked_directory(self.log)
        claim,grant = (read(self.anchor/k) for k in ('claim','grant'))
        check(read(self.log/'claim')==claim and read(self.log/'grant')==grant and
              claim['anchor']==persistence.identity(self.anchor,True)
              and claim['release']==self.identity and claim['form']==digest(form)
              and form['kind']=='practice' and grant['claim']==digest(claim),'CLAIM_CHANGED')
        start,end = claim['start'],claim['end']
        check(end==min(start+900,form['obs']['expires'],(day(start)+1)*86400-9*3600)
              and [x[0] for x in grant['choices']]==self.policy.required(form['obs']),'DECISION')
        last = start
        for _,at in grant['choices']:
            check(integer(at,last,end-self.requests*31),'DECISION_TIME')
            last = at
        now = self.clock.now() if current else last
        self.validate(form,now)
        if current:
            check(not exists(self.stopped),'REVOKED')
            check(last<=now<end and end-now>=remaining*31,'TIME_SHORT')
        return dict(id=digest(grant),end=end,issued=last)

    def consume(self):
        auth = self.authority(True,self.requests)
        check(not exists(self.used),'ALREADY_USED')
        # Even cancellation at the final console must not permit a second attempt.
        append(self.used,auth)
        append(self.log/'started',auth)
        return auth

    def revoke(self):
        revoke(self.anchor,self.identity,self.clock)

    def rows(self,auth):
        check(read(self.used)==auth==read(self.log/'started'),'RUN_CHANGED')
        files = sorted(self.log.glob('e*'))
        mirror = sorted(self.anchor.glob('e*'))
        check(len(files)==len(mirror)<=64,'AUDIT_GAP')
        for root in (self.log,self.anchor):
            allowed = {'claim','grant','started',*(path.name for path in files)}
            if root==self.anchor and exists(self.stopped):
                allowed.add('revoked')
                check(read(self.stopped)['release']==self.identity,'REVOKED')
            check({path.name for path in root.iterdir()}==allowed,'AUDIT_GAP')
        previous = digest(auth)
        rows = []
        for i,path in enumerate(files):
            check(path.name==mirror[i].name=='e%03d'%i,'AUDIT_GAP')
            row = read(path)
            check(row['previous']==previous and read(mirror[i])==dict(pin=digest(row)),'AUDIT_CHANGED')
            previous = digest(row)
            rows.append(row)
        return rows


class Writer:
    """One process owns all calls. No reconstruction of a sender from a journal."""
    def __init__(self,book,auth):
        self.book,self.auth,self.rows = book,auth,[]
        self.last = auth['issued']

    def check(self,remaining):
        check(self.book.authority(True,remaining)==self.auth and
              self.rows==self.book.rows(self.auth),'AUDIT_CHANGED')
        now = self.book.clock.now()
        check(self.last<=now<self.auth['end'] and self.auth['end']-now>=remaining*31,'TIME_SHORT')
        self.last = now

    def add(self,kind,**fields):
        path = 'e%03d'%len(self.rows)
        row = dict(previous=digest(self.rows[-1] if self.rows else self.auth),
                   kind=kind,at=self.book.clock.now(),**fields)
        append(self.book.log/path,row)
        append(self.book.anchor/path,dict(pin=digest(row)))
        self.rows.append(row)
