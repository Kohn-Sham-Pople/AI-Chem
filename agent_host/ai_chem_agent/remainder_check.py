"""One generated B3.5 stop; only the existing socket-free IsolatedIO transport."""
from pathlib import Path
from tempfile import TemporaryDirectory

from ai_chem_input.config import loads
from . import (Stop, boundary_check, capacity, capacity_check, check, fixtures,
               operations as ops, remainder, resume_check, security, transport)
from .smoke_policy import digest, remainder_matrix
from .smoke_store import Journal
from .smoke_wire import wire


def predecessor(folder,ctx,tree):
    old = capacity_check.sandbox(folder,ctx,tree)
    def peer(path,body):
        if path==transport.COUNT:
            return 200,wire(dict(object='response.input_tokens',input_tokens=349))
        data = loads(fixtures.Fixture('TARGET').send(body,20,lambda:False).raw)
        data['usage'].update(input_tokens=349,output_tokens=51,total_tokens=400,
                             output_tokens_details=dict(reasoning_tokens=18))
        return 200,wire(data)
    old.io.respond = peer
    desk = old.desk()
    capacity.refresh(desk)
    desk.review_release()
    desk.issue()
    try:
        desk.run()
    except Stop as exc:
        check(str(exc)=='INTENT','OFFLINE_ONLY')
    check(len(old.io.sent)==2,'OFFLINE_ONLY')
    return old


def successor(old,ctx,tree):
    root = old.db.root.parent.with_name(ops.REMAINDER_ROOT)
    security.create_private(root)
    security.create_private(root/old.io.lane)
    db = Journal(root/old.io.lane,ctx,create=True)
    binding = ops.Binding(tree,digest('successor'),old.local().owner,digest('receipts'),())
    old.db = Journal(old.db.root,old.db.context,readonly=True)
    io = boundary_check.IsolatedIO(db,binding.installation,tree)
    io.epoch = old.io.epoch+1000
    io.plan = remainder_matrix()[1]
    io.answers.update(dict.fromkeys(remainder.CURRENT,'YES'),key_id=resume_check.KEY,
                      key_limit='ENFORCED 202612 0.50 NOT_DISPLAYED')
    old.io = old.old.io = io
    return remainder.Book(old,db,lambda:binding,lambda:None)


def exercise(root,ctx,tree):
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root/'temp') as tmp:
        book = successor(predecessor(Path(tmp),ctx,tree),ctx,tree)
        desk = book.desk()
        capacity.refresh(desk)
        desk.review_release()
        desk.issue()
        result = desk.run()
        check(len(book.io.sent)==4 and result['all_correct'],'OFFLINE_ONLY')
        return dict(transport='MEMORY_ONLY',requests=4,real_calls=0)
