"""B3.5 isolated acceptance using a disposable incident and the same command dispatcher."""
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (boundary_check, capacity, carry, carry_check, check, evidence, operations as ops,
               resume_check, s2, Stop)
from .security import create_private
from .smoke_policy import KEY_LANES, MODELS, digest, resume_matrix, scope
from .smoke_store import Journal


def sandbox(folder,ctx,tree,index=0):
    source = folder/ops.CARRY_ROOT
    create_private(source)
    create_private(source/KEY_LANES[index])
    context = scope(ops.B35_PARENT)
    context.update(policy='ei-c2-b4-b34-1',code='021097b16f2f9accb63cc721e6a823a19b4f4d3c840d99f55bcae7afdf6c34e3')
    previous = Journal(source/KEY_LANES[index],context,create=True)
    prior = dict(resume_check.PRIOR,report='s2-d3deaf16c9dcfb7acc0119bc.json',release=ops.B34_PARENT)
    old_binding = ops.Binding('05e7071e451594c4ddebb36c3faa09bec96f2b7d',digest('old'),digest('isolated'),
                              digest('old receipts'),())
    io = boundary_check.IsolatedIO(previous,old_binding.installation,tree)
    io.release = 'REVIEW '+ctx['commit']+' '+tree
    io.plan = resume_matrix(MODELS[1:])[1]
    io.answers.update(key_id=resume_check.KEY,key_limit='ENFORCED 202612 0.50 REMAINING 0.4998931')
    resume_check.pair(source)
    old = carry.Case(Journal(previous.root,context,readonly=True),lambda:old_binding,io,prior,
                     isolated_files=dict(folder=source))
    evidence.save_review(old,old.local(),old.evidence(),evidence.observations(resume_check.KEY),old.now())
    unknown = capacity.limit('ENFORCED 202612 0.50 NOT_DISPLAYED')
    carry_check.observe(old,limit=dict(unknown,basis='LIMIT_ONLY'))
    check(evidence.report(old)['review']['reason']=='CURRENT_NET_BALANCE_REQUIRED','OFFLINE_ONLY')
    io.epoch += capacity.policy()['observation_seconds']+1
    io.answers.update(dict.fromkeys(capacity.CURRENT,'YES'),key_limit='ENFORCED 202612 0.50 NOT_DISPLAYED')
    root = folder/ops.CAPACITY_ROOT
    create_private(root)
    create_private(root/io.lane)
    db = Journal(root/io.lane,ctx,create=True)
    binding = ops.Binding(tree,digest('new'),old.local().owner,digest('new receipts'),())
    return capacity.Book(old,db,lambda:binding,digest('previous'),lambda:None)


def exercise(root,ctx,tree):
    results = []
    with boundary_check.no_external_io():
        for i in range(3):
            with TemporaryDirectory(dir=root/'temp') as tmp:
                book = sandbox(Path(tmp),ctx,tree,i)
                out = {}
                for suffix in ('Preflight','Refresh','ReleaseReview','Issue'):
                    capacity.dispatch(book,'S2Carry'+suffix,out)
                check(not book.io.sent and out['capacity']['next_action']=='S2CarryRun','OFFLINE_ONLY')
                try:
                    capacity.dispatch(book,'S2CarryRun',out)
                except Stop:
                    if not i:
                        raise
                audit = s2.review(book.db)
                check(audit['settlement']=='ISOLATED_HTTP' and audit['previous_exposure_nusd']==2560000
                      and len(book.io.sent)==(2 if i else 6) and (audit['disposition']=='COMPLETE' if not i
                      else audit['incident']=='OVER_LIMIT' if i==1 else audit['combined_unknown_nusd']==28160000),
                      'OFFLINE_ONLY')
                results.append(len(book.io.sent))
    return dict(requests=results,transport='MEMORY_ONLY',real_calls=0)
