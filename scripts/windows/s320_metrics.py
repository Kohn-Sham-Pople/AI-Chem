"""Exclusive durations, in nanoseconds. No frame arguments, names from input, or clock dates."""
from contextlib import contextmanager
from functools import wraps
import sys
import time


class Meter:
    def __init__(self):
        self.totals = {}
        self.stack = []
        self.status = ('-', '-', 0)
        self.stage = 'audit'
        self.start = time.monotonic_ns()
        self.until = None

    @contextmanager
    def span(self,name):
        previous = self.stage
        self.stage = name
        self.stack.append([time.monotonic_ns(),0])
        try:
            yield
        finally:
            self.finish(name)
            self.stage = previous

    def finish(self,name):
        at,child = self.stack.pop()
        elapsed = time.monotonic_ns()-at
        entry = self.totals.setdefault(name,[0,0])
        entry[0] += 1
        entry[1] += elapsed-child
        if self.stack:
            self.stack[-1][1] += elapsed

    def report(self):
        return {k:list(v) for k,v in self.totals.items()}

    @contextmanager
    def sample(self):
        """Instrument the actual legacy graph only during local profiling, never transport."""
        from ai_chem_agent import security, operations
        from ai_chem_input.provenance import sha256
        from pathlib import Path
        import s3_book, s318_book, s319_book
        tracked = {f.__code__:k for k,f in (
            ('read',Path.read_bytes),('acl',security.verify),('hash',sha256),
            ('record',operations.read_record),('writer_check',s3_book.Writer.check),
            ('check_install',s319_book.Campaign.check_install),
            ('authority',s319_book.Campaign.authority),('rows',s318_book.Campaign.rows))}
        def profile(frame,event,arg):
            if event in ('call','return') and frame.f_code in tracked:
                if event=='call':
                    self.stack.append([time.monotonic_ns(),0])
                else:
                    self.finish(tracked[frame.f_code])
        previous = sys.getprofile()
        sys.setprofile(profile)
        try:
            yield
        finally:
            sys.setprofile(previous)


def measured(name):
    def decorate(fn):
        @wraps(fn)
        def wrapped(self,*args,**kwargs):
            with self.meter.span(name):
                return fn(self,*args,**kwargs)
        return wrapped
    return decorate
