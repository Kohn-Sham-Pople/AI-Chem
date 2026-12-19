"""Linux x86-64 child-only process observation for the bounded local rehearsal."""
import ctypes
import os
from pathlib import Path
import signal
import time

from ai_chem_input.errors import require

# Linux 2.6.32 supports these events. No attachment to an existing process.
TRACEME, CONT, SETOPTIONS, GETEVENTMSG = 0, 7, 0x4200, 0x4201
FORK, VFORK, CLONE, EXEC, EXIT = 1, 2, 3, 4, 6
OPTIONS = sum(1 << event for event in (FORK,VFORK,CLONE,EXEC,EXIT))
WALL = 0x40000000
_libc = ctypes.CDLL(None,use_errno=True)
_libc.ptrace.restype = ctypes.c_long


def trace(request,pid,data=0):
    if _libc.ptrace(request,pid,0,data) == -1:
        number = ctypes.get_errno()
        raise OSError(number,os.strerror(number))


def identity(pid):
    path = Path('/proc')/str(pid)
    fields = (path/'stat').read_text().rsplit(') ',1)[1].split()
    return dict(pid=pid,start_ticks=int(fields[19]))


def read_maps(proc):
    with (proc/'maps').open('rb') as f:
        raw = f.read(1024*1024+1)
    require(0 < len(raw) <= 1024*1024 and raw.endswith(b'\n'),'PILOT_MAP_READ')
    return raw


def live_maps(task,exe):
    proc = Path('/proc')/str(task['pid'])
    def check():
        require(identity(task['pid']) == task and os.readlink(proc/'exe') == exe,
                'PILOT_SAMPLE_RACE',str(task['pid']))
    check()
    raw = read_maps(proc)
    check()
    return raw


def process(pid,full=False):
    proc = Path('/proc')/str(pid)
    record = dict(identity(pid),exe=os.readlink(proc/'exe'),cwd=os.readlink(proc/'cwd'),
                  argv=os.fsdecode((proc/'cmdline').read_bytes()).rstrip('\0').split('\0'))
    cwd = (proc/'cwd').stat()
    record['cwd_identity'] = [cwd.st_dev,cwd.st_ino]
    initial = (proc/'environ').read_bytes().split(b'\0')
    record['library_path'] = [os.fsdecode(v.split(b'=',1)[1]) for v in initial if v.startswith(b'LD_LIBRARY_PATH=')]
    record['mpi_rank'] = [os.fsdecode(v.split(b'=',1)[1]) for v in initial if v.startswith(b'OMPI_COMM_WORLD_RANK=')]
    record['mpi_size'] = [os.fsdecode(v.split(b'=',1)[1]) for v in initial if v.startswith(b'OMPI_COMM_WORLD_SIZE=')]
    if full:
        record['maps'] = read_maps(proc).decode('ascii')
        record['signals'] = [line for line in (proc/'status').read_text().splitlines() if line.startswith('Sig')]
        record['fds'] = {str(i):os.readlink(proc/'fd'/str(i)) for i in range(3) if (proc/'fd'/str(i)).is_symlink()}
    return record


def child(argv,env):
    pid = os.fork()
    if pid == 0:
        try:
            trace(TRACEME,0)
            os.kill(os.getpid(),signal.SIGSTOP)
            os.execve(argv[0],argv,env)
        finally:
            os._exit(126)
    return pid


def terminate_owned(active,limit,*,stopped=None,cleanup=None):
    # A tracee stays waitable until reaped. Never signal a pid after its final wait.
    while active and time.monotonic() < limit:
        for pid in list(active):
            try:
                if identity(pid) == active[pid]:
                    os.kill(pid,signal.SIGKILL)
                    if pid == stopped:
                        # The observer already consumed this stop. An exit-event
                        # stop needs a resume before the final wait is available.
                        trace(CONT,pid,signal.SIGKILL)
                        stopped = None
            except (ProcessLookupError,FileNotFoundError):
                pass
        for task in list(active):
            try:
                pid,status = os.waitpid(task,WALL|os.WNOHANG)
            except ChildProcessError:
                continue
            if not pid:
                continue
            if os.WIFSTOPPED(status):
                if status >> 16 in (FORK,VFORK,CLONE):
                    new = register_child(active,pid)
                    if cleanup is not None:
                        cleanup['forks'].append(dict(parent=active[pid],child=active[new]))
                try:
                    trace(CONT,pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif os.WIFEXITED(status) or os.WIFSIGNALED(status):
                row = active.pop(pid)
                if cleanup is not None:
                    cleanup['waits'].append(dict(row,raw=status))
        if active:
            time.sleep(0.01)
    require(not active,'MPI_CLEANUP_UNVERIFIED')


def register_child(active,parent):
    created = ctypes.c_ulong()
    trace(GETEVENTMSG,parent,ctypes.byref(created))
    pid = created.value
    active[pid] = identity(pid)
    return pid


def observe(argv,env,deadline,record,validate_exec,ready=None,*,validate_maps=None,retain_cleanup=False,sampler=None):
    """Run in a single-threaded observer with no unrelated children."""
    root = child(argv,env)
    active = {root:identity(root)}
    newborn = {root}
    sent = set()
    stopped = None
    record.update(root=active[root],execs=[],forks=[],waits=[],maps=[],signals=[],cleanup='PENDING')

    def sample(pid,final=False):
        evidence = process(pid,full=True)
        if sampler is not None:
            evidence['phase'] = 'exit' if final else 'launch'
            require(identity(pid)==active[pid] and evidence['start_ticks']==active[pid]['start_ticks'],
                    'PILOT_SAMPLE_RACE')
        record['maps'].append(evidence)
        if validate_maps is not None:
            validate_maps(evidence)

    try:
        while active:
            require(time.monotonic() < deadline,'MPI_TIMEOUT')
            require(len(record['signals']) <= 4096 and len(record['execs']) <= 34,'MPI_TRACE_LIMIT')
            # Query only traced tasks. A newborn can stop before its parent's fork event.
            progress = False
            for task in list(active):
                pid,status = os.waitpid(task,WALL|os.WNOHANG)
                if not pid:
                    continue
                progress = True
                if os.WIFEXITED(status) or os.WIFSIGNALED(status):
                    record['waits'].append(dict(active.pop(pid),raw=status))
                    continue
                require(os.WIFSTOPPED(status) and active[pid] == identity(pid),'MPI_TRACE_IDENTITY')
                stopped = pid
                event,signo = status >> 16,os.WSTOPSIG(status)
                deliver = 0
                if pid in newborn:
                    require(signo == signal.SIGSTOP,'MPI_TRACE_START')
                    newborn.remove(pid)
                    trace(SETOPTIONS,pid,OPTIONS)
                elif event in (FORK,VFORK,CLONE):
                    new = register_child(active,pid)
                    newborn.add(new)
                    record['forks'].append(dict(parent=active[pid],child=active[new]))
                    require(len(record['forks']) <= 256,'MPI_PROCESS_LIMIT')
                elif event == EXEC:
                    actual = process(pid)
                    record['execs'].append(actual)
                    validate_exec(actual)
                    if len(record['execs']) == 3:
                        # Sample the live launcher while ranks start, before MCA teardown.
                        launcher = record['execs'][1]['pid']
                        if launcher in active:
                            sample(launcher)
                elif event == EXIT:
                    # Stop before mm teardown. Thread exits may share the same image.
                    sample(pid,final=True)
                    if sampler is not None:
                        sampler.finished(active[pid])
                else:
                    require(event == 0 and signo != signal.SIGSTOP,'MPI_TRACE_EVENT')
                    deliver = signo
                    record['signals'].append(dict(active[pid],signal=signo))
                trace(CONT,pid,deliver)
                stopped = None
            if sampler is not None:
                sampler.tick(active)
            if ready and not sent:
                targets = ready(record,active)
                if targets:
                    for pid in targets:
                        require(active[pid] == identity(pid),'MPI_SIGNAL_IDENTITY')
                        os.kill(pid,signal.SIGTERM)
                        sent.add(pid)
            if not progress:
                time.sleep(0.005)
        require(not newborn and (ready is None or len(sent) == 32),'MPI_SIGNAL_MISSING')
        record['cleanup'] = 'REAPED'
    except BaseException as exc:
        if retain_cleanup:
            # A cleanup error can replace this exception in the outer failure record.
            record['observation_failure'] = dict(kind=type(exc).__name__,issue=str(exc))
        raise
    finally:
        if active:
            cleanup = None
            if retain_cleanup:
                # Keep forced-phase receipts separate. They cannot satisfy normal termination.
                cleanup = dict(initial=list(active.values()),forks=[],waits=[],complete=False)
                record.update(cleanup='FORCED_INCOMPLETE',forced_cleanup=cleanup)
            try:
                terminate_owned(active,time.monotonic()+10,stopped=stopped,cleanup=cleanup)
                record['cleanup'] = 'FORCED'
            finally:
                if cleanup is not None:
                    cleanup.update(remaining=list(active.values()),complete=not active)
