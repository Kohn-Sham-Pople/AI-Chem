"""Offline, read-only replay of a particular failed acceptance. JSON on stdout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys

import direct_wait as wait
import field_rehearsal as f
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import open_read, pin, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import field
from ai_chem_input.submission.models import checked, DispatchOutcome

JOB = '39682'
AUDIT = 'collection-ptxctmfv'
LEG = field.WAIT_RECOVERY_LEG
FENCE = '063f91cd3a2cdb9e907d74ed424c762aa242a1d2eb40b1cb42678d75a9203aa8'
PINS = {'exit.json':'6a0434a8ea735cdbbec3ee1ffa30a5130a7641b872f51b10530c976d05cbe9c1',
        'measurement':'e55a76eb14742b80aed4b5c106b222ed0cf602b2bfdc4d2810bc01fc0dda727f',
        'report.json':'9afdd0fad0909a7fb2813eaf3814148a202c7fafb678186f526eb9193350e0a8',
        'ordinary-comparison.json':'0a98a2d62fa9624e62ac484dc16e807e93e854cac43156a0e23c6f7bb9625383',
        'qacct.stdout':'1a85691dee771f8b13a3764e88cc519d1cd92bc85c9cfebf6fddba2bd7b88f4d'}
MATCH = 'exact_match'
ALLOC = 'expected_allocation_specific'
DIAG = 'expected_diagnostic_implementation'
MATERIAL = 'material_execution_difference'
UNKNOWN = 'unresolved_difference'
EQUAL = 'shell flags limits umask pe_hostfile machines wrapper wrapper_sha256 cache_sha256 loader resolved_libraries file_hashes'.split()
DIFFERENT = 'argv zero cwd environment fds path signals script_sha256'.split()


def pinned(path, digest):
    raw = read_small(path,8*1024*1024)
    require(sha256(raw) == digest,'REVIEW_PIN_CHANGED',str(path))
    return raw


def row(a,b,classification,reason):
    return dict(ordinary=a,direct=b,classification=classification,reason=reason)


def signal_fields(a,b):
    def masks(lines):
        result = {}
        for line in lines:
            m = re.fullmatch(r'(SigBlk|SigIgn|SigCgt):\s*([0-9a-fA-F]{1,16})',line)
            require(m and m[1] not in result,'REVIEW_SIGNAL_MASK')
            result[m[1]] = int(m[2],16)
        require(set(result) == {'SigBlk','SigIgn','SigCgt'} and not result['SigIgn'] & result['SigCgt'],
                'REVIEW_SIGNAL_MASK')
        return result
    left,right = masks(a),masks(b)
    def state(mask,bit):
        disposition = 'caught' if mask['SigCgt'] & bit else 'ignored' if mask['SigIgn'] & bit else 'default'
        return dict(blocked=bool(mask['SigBlk'] & bit),disposition=disposition)
    changes = {}
    for n in range(1,65):
        x,y = (state(mask,1 << (n-1)) for mask in (left,right))
        if x != y:
            try:
                name = signal.Signals(n).name
            except ValueError:
                name = 'signal_'+str(n)
            changes[str(n)] = dict(name=name,ordinary=x,direct=y)
    return dict(ordinary_raw=a,direct_raw=b,changes=changes,classification=MATERIAL if changes else UNKNOWN,
                reason='Shell state at the sampled instant. Handler addresses, delivery and MPI rank state unmeasured.')


def fd_view(fd):
    if fd is None:
        return None
    info = {}
    for line in fd['info'].splitlines():
        k,sep,v = line.partition(':')
        require(sep and k not in info,'REVIEW_FDINFO')
        info[k] = v.strip()
    require(re.fullmatch('[0-7]+',info.get('flags','')), 'REVIEW_FDINFO')
    flags = int(info['flags'],8)
    return dict(target=fd['target'],device=fd['device'],inode=fd['inode'],mode=oct(fd['mode']),
                file_type=stat.S_IFMT(fd['mode']),info=info,access=flags & os.O_ACCMODE,
                append=bool(flags & os.O_APPEND),nonblocking=bool(flags & os.O_NONBLOCK),
                cloexec_bit_in_fdinfo=bool(flags & os.O_CLOEXEC))


def descriptor_fields(left,right,contexts):
    changes = {}
    for key in sorted(left.keys() | right.keys(),key=int):
        a,b = fd_view(left.get(key)),fd_view(right.get(key))
        cls,reason = UNKNOWN,'Descriptor presence, target, metadata or fdinfo requires review.'
        if a == b and left.get(key) == right.get(key):
            cls,reason = MATCH,'Identical sampled descriptor.'
        elif a and b:
            same_flags = int(a['info']['flags'],8) == int(b['info']['flags'],8)
            if not same_flags or a['file_type'] != b['file_type']:
                cls,reason = MATERIAL,'Open flags or file type differ.'
            elif key in ('0','1','2') and (a['target'],b['target']) != tuple(
                    '/dev/null' if key == '0' else c['output'] for c in contexts):
                cls,reason = MATERIAL,'Standard stream endpoint differs from the expected per-job redirection.'
            elif key in ('1','2') and (a['target'],b['target']) == tuple(c['output'] for c in contexts):
                # Offsets and unrecognized fdinfo fields remain evidence, even for two log files.
                if a['info'] == b['info'] and a['mode'] == b['mode']:
                    cls,reason = ALLOC,'Separate job log objects with matching permissions, offset and flags.'
        changes[key] = row(a,b,cls,reason)
        if a is not None and b is not None:
            changes[key]['differing_fields'] = sorted(k for k in a if a[k] != b[k])
            changes[key]['differing_fdinfo_fields'] = sorted(k for k in a['info'].keys() | b['info'].keys()
                                                             if a['info'].get(k) != b['info'].get(k))
            if key in ('1','2') and (a['target'],b['target']) == tuple(c['output'] for c in contexts):
                changes[key]['target_role'] = 'respective joined job logs'
            if key not in ('0','1','2') and (a['target'],b['target']) == tuple(c.get('script') for c in contexts):
                changes[key]['target_role'] = 'respective payload scripts'
    def joined(fds):
        return all(fds['1'][k] == fds['2'][k] for k in ('device','inode'))
    x,y = joined(left),joined(right)
    changes['stdout_stderr_same_inode'] = row(x,y,MATCH if x == y else MATERIAL,
        'Same file identity does not establish a shared open-file description.')
    return changes


def path_review(a,b,contexts):
    x,y = a.split(':'),b.split(':')
    expected = (x[0],y[0]) == tuple(c['tmp'] for c in contexts) and x[1:] == y[1:]
    return row(x,y,ALLOC if expected else UNKNOWN,
               'Only the verified job TMPDIR differs in the ordered search.' if expected else
               'Component or search order lacks an allocation-only explanation.')


def env_fields(a,b,contexts):
    envs = [f.observed_environment(r) for r in (a,b)]
    values = {}
    for key in sorted(envs[0].keys() | envs[1].keys()):
        x,y = (e.get(key) for e in envs)
        if x == y:
            continue
        cls,reason = UNKNOWN,'Unexplained value or presence change; consult private raw records.'
        visible = False
        for group in ('allocation','diagnostic'):
            if all(key in c[group] for c in contexts) and (x,y) == tuple(c[group][key] for c in contexts):
                cls = ALLOC if group == 'allocation' else DIAG
                reason,visible = 'Both values match their respective job records.',True
                break
        if key == 'PATH' and x is not None and y is not None:
            values[key] = path_review(x,y,contexts)
            continue
        if key == 'LD_LIBRARY_PATH':
            cls,reason = MATERIAL,'Dynamic library search environment differs; inspect private ordered values.'
        if key == 'SHELL' and (x,y) == ('/bin/bash','/bin/csh'):
            cls,reason,visible = MATERIAL,'A consumer of $SHELL would select a different executable. Bash argv is checked separately.',True
        def disclose(value):
            if value is None:
                return {'present':False}
            return {'value':value} if visible else {'present':True,'value_withheld':True}
        values[key] = row(disclose(x),disclose(y),cls,reason)
    order = [list(e) for e in envs]
    return dict(changed_keys=values,ordinary_key_order=order[0],direct_key_order=order[1],
                key_order_classification=MATCH if order[0] == order[1] else UNKNOWN)


def context(r,job,token,manifest,root,cwd,entry):
    cwd = Path(cwd)
    config = f.spool_fields(f.decode(r['config']))
    require(config['job_id'] == job and config['job_name'] == 'ac_'+token and config['cwd'] == r['cwd'] == str(cwd)
            and config['script_file'] == entry and r['tmpdir'] == '/tmp/'+job+'.1.all.q', 'REVIEW_CONTEXT')
    out = str(root/'logs'/(token+'.out'))
    return dict(tmp=r['tmpdir'],output=out,script=str(cwd/r['zero']),allocation=dict(JOB_ID=job,JOB_NAME='ac_'+token,REQUEST='ac_'+token,
        REQNAME='ac_'+token,TMP=r['tmpdir'],TMPDIR=r['tmpdir'],PE_HOSTFILE=config['pe_hostfile'],
        SGE_JOB_SPOOL_DIR=str(Path(config['pe_hostfile']).parent),AI_CHEM_RUN_TOKEN=token,
        SGE_STDOUT_PATH=out,SGE_STDERR_PATH=out),diagnostic=dict(PWD=str(cwd),SGE_O_WORKDIR=str(cwd),
        SGE_CWD_PATH=str(cwd),AI_CHEM_MANIFEST_SHA256=manifest,BASH_ENV=str(cwd/'provenance/observe_field.sh'),
        JOB_SCRIPT=entry))


def summarize(classes):
    for cls in (MATERIAL,UNKNOWN,DIAG,ALLOC):
        if cls in classes:
            return cls
    return UNKNOWN  # unequal serialized dimension with no established explanation


def compare(a,b,contexts,index):
    result = {}
    require(set(index) == set(EQUAL+DIFFERENT),'REVIEW_DIMENSIONS')
    for k in EQUAL+DIFFERENT:
        x,y = a[k],b[k]
        exact = x == y
        hashes = dict(equal=exact,ordinary_sha256=sha256(canonical(x)),direct_sha256=sha256(canonical(y)))
        require(exact == (k in EQUAL) and index[k] == hashes,'REVIEW_COMPARISON',k)
        if exact:
            item = dict(classification=MATCH,value=x)
        elif k == 'signals':
            item = signal_fields(x,y)
        elif k == 'fds':
            fields = descriptor_fields(x,y,contexts)
            item = dict(classification=summarize({v['classification'] for v in fields.values()}),fields=fields)
        elif k == 'environment':
            item = env_fields(a,b,contexts)
            item['classification'] = summarize({v['classification'] for v in item['changed_keys'].values()} |
                                              {item['key_order_classification']})
        elif k == 'path':
            item = path_review(x,y,contexts)
        elif k == 'argv':
            left,right = ([os.fsdecode(s) for s in f.decode(v).split(b'\0')] for v in (x,y))
            explained = left == ['/bin/bash',a['zero'],''] and right == ['/bin/bash','./run.sh','']
            cls = DIAG if explained else UNKNOWN
            reason = 'Exact NUL-split argv. Verified script operand differs between submission modes.'
            if not explained:
                reason = 'Additional arguments or argv[0] differences require review.'
                options = {'-c','-l','-i','-e','--login','--norc','--noprofile','--posix'}
                if ((left[0].startswith('-') != right[0].startswith('-')) or
                        [x for x in left[1:-2] if x in options] != [x for x in right[1:-2] if x in options]):
                    cls,reason = MATERIAL,'Bash login or execution option semantics differ.'
            item = row(left,right,cls,reason)
        else:
            item = row(x,y,DIAG,{'zero':'Verified spooled operand and explicit ./run.sh.',
                'cwd':'Separate verified diagnostic bundles; relative scientific paths need their own check.',
                'script_sha256':'Different pinned diagnostic scripts with distinct observer and exit instrumentation.'}[k])
        result[k] = dict(item,**hashes)
    return result


def log_excerpt(path, pattern):
    """Private local review. Keep file identity, order and context of each selected line."""
    h = hashlib.sha256()
    matches = []
    count = 0
    try:
        with open_read(path) as stream:
            stamp = pin(os.fstat(stream.fileno()))
            for n,line in enumerate(stream,1):
                h.update(line)
                if pattern.search(line):
                    count += 1
                    if count <= 200:
                        matches.append(dict(line=n,text=line[:4096].decode('utf-8','backslashreplace').rstrip(),
                                            clipped=len(line)>4096))
            require(stamp == pin(os.fstat(stream.fileno())), 'REVIEW_LOG_CHANGED')
    except (InputError,OSError) as error:
        return dict(path=str(path),status=getattr(error,'code',type(error).__name__))
    return dict(path=str(path),status='read',sha256=h.hexdigest(),matching_lines=count,excerpts=matches)


def scheduler_records(spool, messages, config_digest):
    # Only a byte-identical measured execd config attributes a per-job spool to this allocation.
    evidence = dict(spool=str(spool),job_files={},messages=[])
    try:
        pinned(spool/'config',config_digest)
    except (InputError,OSError) as error:
        evidence['spool_identity'] = getattr(error,'code',type(error).__name__)
    else:
        evidence['spool_identity'] = 'measured config matched'
        for name in ('trace','error','usage','exit_status','pid'):
            pattern = rb'(?i)(303277|303280|wait|exit|status|signal|shepherd|pe_stop)' if name == 'trace' else rb'.'
            evidence['job_files'][name] = log_excerpt(spool/name,re.compile(pattern))
    for path in dict.fromkeys(messages):
        evidence['messages'].append(log_excerpt(path,re.compile(rb'(?<![0-9])39682(?![0-9])')))
    return evidence


def ordinary_observer(old,profile,ref,policy):
    old_fence = loads(pinned(field.fence_path(profile,field.DIAGNOSTIC_LEG),ref['diagnostic_fence_sha256']))
    old_token = old_fence['token']
    require(old_fence['root'] == str(old) and read_small(old/'token').decode('ascii') == old_token,'REVIEW_ORDINARY')
    old_manifest = sha256(read_small(old/'bundle/provenance/manifest.json'))
    old_audit = old/'collection-t4bm3lfs'
    old_index = loads(pinned(old_audit/'digests.json',ref['collection_index_sha256']))
    require(old_index['fence_sha256'] == ref['diagnostic_fence_sha256'] and
            old_index['files']['joined.stdout'] == ref['joined_sha256'], 'REVIEW_ORDINARY')
    ordinary_joined = pinned(old_audit/'joined.stdout',ref['joined_sha256'])
    require(ordinary_joined == read_small(old/'logs'/(old_token+'.out'),8*1024*1024),'REVIEW_ORDINARY')
    issues = []
    old_rows = wait.v2.records(ordinary_joined,'39639',old_token,old_manifest,issues)
    require(not issues,'REVIEW_ORDINARY_RECORDS')
    ordinary = loads(old_rows['OBSERVER'][0])['measurement']
    old_result = loads(pinned(old_audit/'result.json',ref['result_sha256']))
    old_policy = dict(policy,cwd=str(old/'bundle'),log_dir=str(old/'logs'),mode=wait.v2.MODE,
                      manifest_sha256=old_manifest,script_sha256=wait.v2.FILES['run.sh'])
    job,_,spec = wait.v2.receipt(old,profile,old_policy,old_token,field.DIAGNOSTIC_LEG)
    require(job == '39639' and old_index['files']['qacct.stdout'] == ref['accounting_sha256'],
            'REVIEW_ORDINARY_ACCOUNTING')
    def archived(name):
        return pinned(old_audit/name,old_index['files'][name])
    outcome = DispatchOutcome(**loads(archived('qacct.json')),stdout=archived('qacct.stdout'),
                              stderr=archived('qacct.stderr'))
    require(wait.v2.examine(old,profile,old_policy,old_token,job,spec,outcome,ordinary_joined) == old_result,
            'REVIEW_ORDINARY_REPLAY')
    require(old_result['observer'] == old_result['allocation'] == 'VERIFIED' and
            ordinary['zero'] == old_rows['SHELL'][3] and ordinary['script_sha256'] == wait.v2.FILES['run.sh'], 'REVIEW_PAYLOAD')
    return ordinary,old_token,old_manifest,old_result,old_rows


def replay(base, profile, spool=None, messages=()):
    root = base/'handoff-node134-direct-wait-after-39677'
    old = base/'handoff-node134-script-diagnostic-v2'
    audit = root/AUDIT
    fence = loads(pinned(field.fence_path(profile,LEG),FENCE))
    inputs = {name:pinned(audit/name,digest) for name,digest in PINS.items()}
    report = checked(loads(inputs['report.json']),'field_wait_result')
    measurement = loads(inputs['measurement'])
    index = loads(inputs['ordinary-comparison.json'])
    token = read_small(root/'token').decode('ascii')
    policy_path = root/'recovery-policy.json'
    entry,entry_sha,path,policy_sha,arg_token,manifest = fence['argv'][-6:]
    require(path == str(policy_path) and entry == str(root/'build/ai-chem-handoff') and
            token == arg_token == fence['token'] and fence['root'] == str(root),'REVIEW_FENCE')
    policy = checked(loads(pinned(policy_path,policy_sha)),'field_wait_policy')
    pinned(entry,entry_sha)
    binding = loads(pinned(root/'transition.json',fence['transition_sha256']))
    require(binding['recovery_token'] == token and binding['policy_sha256'] == policy_sha and
            binding['manifest_sha256'] == policy['manifest_sha256'] == manifest and
            binding['bootstrap']['job'] == '39669' and binding['diagnostic']['job'] == '39677', 'REVIEW_TRANSITION')
    refsha = index['reference_sha256']
    require(refsha == policy['reference_review_sha256'],'REVIEW_REFERENCE')
    ref = checked(loads(pinned(root/'reference.json',refsha)), 'field_site_exit_review')
    require(ref['owner'] == profile['expected_owner']['name'] and ref['diagnostic_job'] == '39639'
            and (ref['cluster_id'],ref['cluster_epoch']) == (profile['cluster_id'],profile['cluster_epoch'])
            and ref['site_sha256'] == fence['site_sha256'], 'REVIEW_SITE')
    # Rebuild the fenced command locally and verify the persisted scheduler ID.
    os.environ['FIELD_SITE_SHA256'] = ref['site_sha256']
    job,_,spec = wait.v2.receipt(root,profile,policy,token,LEG)
    require(job == JOB, 'REVIEW_JOB')
    logs = root/'logs'
    identity = dict(job=job,token=token,entry_sha256=entry_sha,policy_sha256=policy_sha,
                    manifest_sha256=manifest,measurement_sha256=PINS['measurement'])
    require(inputs['measurement'] == read_small(logs/(token+'.measurement')) and
            all(measurement.get(k) == v for k,v in dict(job_id=job,token=token,entry_sha256=entry_sha,
                manifest_sha256=manifest,policy_sha256=policy_sha,host='node134',check='MEASURED',
                mode=field.WAIT_MODE,dispatch_allowed=False,scientific_gate='PENDING').items()),'REVIEW_MEASUREMENT')
    receipt,raw = wait.read_exit(logs,identity,measurement)
    require(raw == inputs['exit.json'] and (receipt['supervisor_pid'],receipt['child_pid'],receipt['kind'],
            receipt['wait_status'],receipt['value']) == (303277,303280,'exited',18688,73),'REVIEW_RECEIPT')
    accounting = wait.v2.accounting(DispatchOutcome(**loads(read_small(audit/'qacct.json')),
            stdout=inputs['qacct.stdout'],stderr=read_small(audit/'qacct.stderr')),profile,job,token)
    require((accounting['failed'],accounting['exit_status']) == ('0','0') and
            all(report.get(k) == v for k,v in dict(job=job,token=token,fence_sha256=FENCE,receipt_sha256=PINS['exit.json'],
                process_exit='EXIT_NONZERO',value=73,payload='VERIFIED',comparison='MISMATCH',accounting_exit=0,
                accounting_failed=0,scientific_gate='PENDING',issues=['WAIT_ACCOUNTING_DISAGREEMENT']).items()),
            'REVIEW_ACCOUNTING')
    joined = read_small(audit/'joined.stdout',8*1024*1024)
    require(joined == read_small(logs/(token+'.out'),8*1024*1024),'REVIEW_JOINED')
    rows = [line for line in joined.splitlines(keepends=True) if line.startswith(b'FIELD_WAIT_V3')]
    require(len(rows) == 1 and rows[0].startswith(b'FIELD_WAIT_V3 ') and rows[0].endswith(b'\n'),'REVIEW_OBSERVER')
    sample = loads(rows[0][14:])
    require((sample['job'],sample['token'],sample['manifest'],sample['pid'],sample['ppid']) ==
            (job,token,manifest,receipt['child_pid'],receipt['supervisor_pid']), 'REVIEW_OBSERVER_ID')
    direct = sample['measurement']
    wait.v2.observer_metadata(direct)
    f.verify_allocation(root,profile,policy,token,LEG,job,spec,direct)
    direct_env = f.verify_observation(policy,token,LEG,job,direct)
    start = wait.startup_record(sample,job,token,manifest)
    require(start == report['startup'] and sample['operand'] == report['payload_operand'] == direct['zero'] and
            direct['script_sha256'] == field.WAIT_FILES['run.sh'] and direct['first_command'] == 'explicit_payload_v3'
            and re.fullmatch(r'[0-9]+\.[0-9]+\S*',sample['bash_version'])
            and (sample['job_script_present'],sample['job_script']) ==
            ('x' if 'JOB_SCRIPT' in direct_env else '',direct_env.get('JOB_SCRIPT',''))
            and direct_env.get('JOB_SCRIPT') == report['payload_job_script'], 'REVIEW_STARTUP')
    ordinary,old_token,old_manifest,old_result,old_rows = ordinary_observer(old,profile,ref,policy)
    contexts = [context(ordinary,'39639',old_token,old_manifest,old,old/'bundle',ordinary['zero']),
                context(direct,job,token,manifest,root,policy['cwd'],entry)]
    return dict(version=1,scope='node134_all.q_mpi_32_32_diagnostic',pins=dict(PINS,fence=FENCE),
                ordinary_joined_sha256=ref['joined_sha256'],direct_joined_replay_sha256=sha256(joined),
                dimensions=compare(ordinary,direct,contexts,index['dimensions']),
                startup=dict(ordinary=dict(hook=old_result['startup_hook'],condition=old_result['startup_condition'],
                    operand_at_hook=ref['startup_operand'],payload_operand=ordinary['zero'],bash=old_rows['SHELL'][0],
                    payload_shell_checks=old_result['shell_environment'],exec_time_checks=old_result['exec_environment'],
                    first_command=ordinary['first_command']),
                    direct=dict(hook_record=start,payload_operand=sample['operand'],bash=sample['bash_version'],
                    payload_job_script=sample['job_script'],payload_job_script_present=sample['job_script_present'],
                    first_command=direct['first_command']),
                    instrumentation_classification=DIAG,hook_operand_comparison=UNKNOWN,
                    reason='Different pinned startup instrumentation; ordinary hook operand unavailable.'),
                ordinary_termination=dict(shell_exit=old_result['shell_exit'],terminal_marker=old_result['terminal_marker'],
                    independent_exit=ref['independent_exit'],accounting_exit=old_result['accounting_exit'],
                    accounting_failed=old_result['accounting_failed'],issues=old_result['issues']),
                direct_evidence=dict(measurement=measurement['check'],payload=report['payload'],issues=report['issues']),
                scheduler=dict(job=job,host=accounting['hostname'],queue=accounting['qname'],pe=accounting['granted_pe'],
                    slots=accounting['slots'],failed=0,exit_status=0,terminal_absence='operator_confirmed'),
                child=dict(pid=303280,supervisor_pid=303277,wait_status=18688,exit=73),
                scheduler_records=scheduler_records(spool or Path(policy['active_jobs'])/(job+'.1'),
                    [Path(policy['active_jobs']).parent/'messages',*messages],measurement['allocation_sha256'][0]),
                supervisor_final_os_exit=None,accounting_cause='UNRESOLVED',
                termination='ACCOUNTING_DISAGREEMENT',scientific_gate='PENDING',dispatch_allowed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node-field',required=True)
    parser.add_argument('--config',required=True)
    parser.add_argument('--node-spool',type=Path,help='retained node134 job directory with the measured config')
    parser.add_argument('--messages',type=Path,action='append',default=[],help='additional readable plain-text scheduler log')
    args = parser.parse_args()
    profile = loads(read_small(args.config))['profile']
    result = replay(safe_path(args.node_field),profile,args.node_spool,args.messages)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError,IndexError) as error:
        sys.exit('STOP '+str(error))
