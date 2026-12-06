"""One independently admitted node134 inventory for an already prepared wait-v3 token."""
import argparse
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import uuid

import direct_wait as wait
import field_rehearsal as f
from bootstrap.inventory import source_pins
from runtime_preflight import master_preflight
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import field
from ai_chem_input.submission.models import DispatchOutcome
from ai_chem_input.submission.handoff import mapped_files

LEG = field.BOOTSTRAP_LEG
COLLECTOR = '8f9715eb89132812e443558b58864c41fb8a3ae8f8cd5ab2dd9589e1b84d3a6a'
# Canonical {relative path: SHA256} of git archive 2f3c746d src.
WAIT_SOURCE_DIGEST = '6f31d865843948029e21298352be8357914c3277311b3401ef5ad7bcf2ba906b'
RECOVERY = field.RECOVERY_LEG
PERMISSION = field.PERMISSION_LEG
PERMISSION_JOB = '39663'
PERMISSION_AUDIT = 'collection-kug8pz7e'
RECOVERY_COLLECTOR = '6aa098ac9229ba171a60c0e921e94bfadd0a2bdf62d572c11e79c5aaf4e69ec5'
RECOVERY_SOURCE_DIGEST = 'a7ebbf366e95a624a020b46f8d54baa20244db912fc1352ef982d415196686dc'
MASTER_PRELOAD = '/lib64/libxtables.so.12.2'
FAILED_JOB = '39657'
FAILED_AUDIT = 'collection-mtr9u6u2'
PATH = r'/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]+'


def inventory_root(wait_root, leg=LEG):
    if leg == PERMISSION:
        return safe_path(wait_root.with_name('handoff-node134-bootstrap-v3'))
    if leg == RECOVERY:
        return safe_path(wait_root.with_name('handoff-node134-bootstrap-v2'))
    return safe_path(wait_root.with_name('handoff-node134-bootstrap-v1'))


def source_root(wait_root, leg=LEG):
    if leg in (RECOVERY,PERMISSION):
        return safe_path(wait_root/'release-loader-v2/src')
    return safe_path(wait_root/'release/src')


def supplemental(path):
    if not path:
        return [], None
    raw = read_small(safe_path(path))
    lines = raw.decode('ascii').splitlines()
    # Accept an original maps capture or its retained absolute-path listing.
    paths = sorted(set(lines)) if lines and all(line.startswith('/') for line in lines) else sorted(mapped_files(raw))
    require(paths and len(paths) <= 256 and all(re.fullmatch(PATH,p) for p in paths), 'BOOTSTRAP_ARCHIVE')
    return paths, sha256(raw)


def manifest(root, wait_root, p, seed, sample, token, paths, archive_digest, predecessor=None, permission_failure=None):
    leg = PERMISSION if permission_failure else RECOVERY if predecessor else LEG
    source = source_root(wait_root,leg)
    release = source_pins(source)
    require(sha256(canonical(release)) == (RECOVERY_SOURCE_DIGEST if predecessor else WAIT_SOURCE_DIGEST), 'BOOTSTRAP_WAIT_RELEASE')
    def pin(path):
        return dict(path=path,sha256=sample['file_hashes'][path])
    node = dict(cache_sha256=seed['cache_sha256'],job_path=seed['job_path'],library_path=seed['library_path'],
                executables=seed['executables'],shell=pin(sample['shell']),loader=pin(sample['loader']),
                dependencies={'shell':{k:pin(v) for k,v in sample['resolved_libraries'].items()}})
    m = dict(version=1,token=token,wait_token=read_small(wait_root/'token').decode('ascii'),
                reference_sha256=sha256(read_small(wait_root/'reference.json')),uid=seed['uid'],
                owner=p['expected_owner']['name'],active_jobs=seed['active_jobs'],python=seed['python'],
                cwd=str(root/'bundle'),source_root=str(source),source_files=release,
                wait_bundle=str(wait_root/'bundle'),wait_manifest_sha256=sha256(canonical(field.WAIT_MANIFEST)),
                collector_sha256=COLLECTOR,supplemental=paths,archive_sha256=archive_digest,node=node)
    if predecessor:
        require(root == inventory_root(wait_root,leg) and token != predecessor['token'], 'BOOTSTRAP_SCOPE')
        reference_names, reference_interp = f.b.loader_listing(f.decode(sample['loader_list']))
        require(reference_names.keys() == node['dependencies']['shell'].keys()
                and reference_interp in (None, node['loader']['path'], '/lib64/ld-linux-x86-64.so.2'),
                'BOOTSTRAP_REFERENCE_LOADER')
        m.update(version=2,collector_sha256=RECOVERY_COLLECTOR,predecessor=predecessor,
                 reference_loader_list=sample['loader_list'])
    if permission_failure:
        require(predecessor and token != permission_failure['token'], 'BOOTSTRAP_SCOPE')
        m['permission_failure'] = permission_failure
    return m


def acquisition_leg(m):
    if 'permission_failure' in m:
        return PERMISSION
    return RECOVERY if m['version'] == 2 else LEG


def prepare(root, m):
    name = 'inventory.py' if m['version'] == 2 else 'inventory_v1.py'
    collector = read_small(f.TOOLS/'bootstrap'/name)
    require(sha256(collector) == m['collector_sha256'], 'BOOTSTRAP_COLLECTOR')
    root.mkdir(mode=0o700)
    for name in ('bundle','logs'):
        (root/name).mkdir(mode=0o700)
    f.save(root/'bundle/inventory.py',collector)
    f.save(root/'bundle/manifest.json',canonical(m))


def deployed(root, m, seed):
    bundle = f.b.trusted_path(root/'bundle',(0,os.getuid()))
    require({p.name for p in bundle.iterdir()} == {'inventory.py','manifest.json'}
            and read_small(bundle/'manifest.json') == canonical(m), 'BOOTSTRAP_MANIFEST')
    f.b.verify_pin(dict(path=str(bundle/'inventory.py'),sha256=m['collector_sha256']), owners=(0,os.getuid()))
    return dict(seed,cwd=str(bundle),log_dir=str(root/'logs'),manifest_sha256=sha256(canonical(m)))


def submit(prior, root, p, seed, tokens, old_token, policy, m, confirmation):
    recovering = m['version'] == 2
    leg_name = acquisition_leg(m)
    with global_lock(p['roots']['lock']):
        require(confirmation == m['token'], 'FIELD_OPERATOR_CONFIRMATION')
        require(not os.path.lexists(field.fence_path(p,leg_name)), 'FIELD_ALREADY_ARMED')
        require(not os.path.lexists(field.fence_path(p,field.WAIT_LEG)), 'WAIT_ALREADY_ARMED')
        historical = {'script',field.DIAGNOSTIC_LEG}
        if recovering:
            historical.add(LEG)
        if leg_name == PERMISSION:
            historical.add(RECOVERY)
        for leg in field.FIELD_LEGS:
            if leg not in historical:
                field.guard_field_leg(p,leg)
        require(not list((root/'logs').iterdir()), 'BOOTSTRAP_LOG_EXISTS')
        require(deployed(root,m,seed) == policy, 'BOOTSTRAP_MANIFEST')
        if leg_name == PERMISSION:
            local = master_preflight(m)
        scope = wait.recovery(prior,root,p,seed,tokens,old_token)
        if recovering:
            wr = prior.with_name('handoff-node134-direct-wait-v3')
            prior_state = failed_history(wr,p)
            require(prior_state == m['predecessor'], 'BOOTSTRAP_PREDECESSOR_CHANGED')
            scope.update(predecessor=prior_state, reconciliation_39657=fresh_terminal(root,p,FAILED_JOB,prior_state['token']))
        if leg_name == PERMISSION:
            failure = permission_history(wr,p,prior_state)
            require(failure == m['permission_failure'], 'BOOTSTRAP_PREDECESSOR_CHANGED')
            scope.update(permission_failure=failure, master_preflight=local,
                         reconciliation_39663=fresh_terminal(root,p,PERMISSION_JOB,failure['token']))
        spec = f.spec_for(p,policy,leg_name,m['token'])
        f._admit_and_dispatch_locked(root,p,leg_name,m['token'],spec,dict(scope,wait_token=m['wait_token']))


def fresh_terminal(root, p, job, token):
    audit = Path(tempfile.mkdtemp(dir=root,prefix='reconcile-'+job+'-'))
    result = wait.v2.query(p,audit,'qacct',['-j',job],'qacct')
    info = wait.v2.accounting(result,p,job,token)
    require((info.get('failed'),info.get('exit_status')) == ('0','0'), 'BOOTSTRAP_ACCOUNTING')
    wait.v2.verify_absent(p,audit,job,token)
    return dict(directory=str(audit),queries=query_digests(audit))


def failed_history(wr, p):
    root = inventory_root(wr)
    m = loads(read_small(root/'bundle/manifest.json'))
    token = m['token']
    reference = read_small(wr/'reference.json')
    require(m['version'] == 1 and m['collector_sha256'] == COLLECTOR
            and m['source_root'] == str(source_root(wr)) and m['source_files'] == source_pins(source_root(wr))
            and sha256(canonical(m['source_files'])) == WAIT_SOURCE_DIGEST
            and m['wait_token'].encode() == read_small(wr/'token')
            and m['reference_sha256'] == sha256(reference) and read_small(root/'reference.json') == reference,
            'BOOTSTRAP_PREDECESSOR_CHANGED')
    policy = deployed(root,m,dict(python=m['python'],cell=p['sge_client_env']['SGE_CELL']))
    job, fence, _ = wait.v2.receipt(root,p,policy,token,LEG)
    intent = loads(read_small(field.fence_path(p,LEG)))
    require(job == FAILED_JOB and intent['wait_token'] == m['wait_token']
            and not any(os.path.lexists(path) for path in (field.fence_path(p,LEG).with_suffix('.terminal'),
                        root/'verified.json',root/'bootstrap-pins.candidate.json')), 'BOOTSTRAP_PRIOR_ACCEPTANCE')
    joined = read_small(root/'logs'/(token+'.out'))
    require(all(x in joined for x in (b'Traceback (most recent call last)',b'inventory.py',b'validate_node',
            b'parse_loader_list',b'BOUNDARY_LOADER_OUTPUT')) and not any(
            line.startswith(b'NODE134_BOOTSTRAP_') for line in joined.splitlines()), 'BOOTSTRAP_PRIOR_FAILURE')
    audit = root/FAILED_AUDIT
    queries = archived_terminal(audit,p,job,token)
    return dict(job=job,token=token,manifest_sha256=policy['manifest_sha256'],fence_sha256=fence,
                joined_sha256=sha256(joined),audit=FAILED_AUDIT,queries=queries,acceptance='FAILED')


def permission_history(wr,p,predecessor):
    """Replay the specific 39663 rejection; accounting success alone is insufficient."""
    root = inventory_root(wr,RECOVERY)
    m = loads(read_small(root/'bundle/manifest.json'))
    src = source_root(wr,RECOVERY)
    ref = read_small(wr/'reference.json')
    require(acquisition_leg(m) == RECOVERY and m['collector_sha256'] == RECOVERY_COLLECTOR
            and m['source_root'] == str(src) and source_pins(src) == m['source_files']
            and sha256(canonical(m['source_files'])) == RECOVERY_SOURCE_DIGEST
            and m['wait_token'].encode() == read_small(wr/'token') and m['reference_sha256'] == sha256(ref)
            and read_small(root/'reference.json') == ref, 'BOOTSTRAP_PREDECESSOR_CHANGED')
    token = m['token']
    policy = deployed(root,m,dict(python=m['python'],cell=p['sge_client_env']['SGE_CELL']))
    job, fence, _ = wait.v2.receipt(root,p,policy,token,RECOVERY)
    marker = field.fence_path(p,RECOVERY)
    intent = loads(read_small(marker))
    require(job == PERMISSION_JOB and intent['wait_token'] == m['wait_token']
            and predecessor == m['predecessor'] == intent['predecessor']
            and not any(os.path.lexists(path) for path in (marker.with_suffix('.terminal'),root/'verified.json',
                        root/'bootstrap-pins.candidate.json')), 'BOOTSTRAP_PRIOR_ACCEPTANCE')
    audit = root/PERMISSION_AUDIT
    joined = read_small(root/'logs'/(token+'.out'))
    require(read_small(audit/'joined.stdout') == joined and b'module_inventory' in joined, 'BOOTSTRAP_PRIOR_FAILURE')
    records = [row for row in joined.splitlines() if row.startswith((b'NODE134_LOADER_',b'NODE134_BOOTSTRAP_'))]
    require(len(records) == 2 and records[0].startswith(b'NODE134_LOADER_V2 ')
            and records[1].startswith(b'NODE134_BOOTSTRAP_FAILED_V2 '), 'BOOTSTRAP_PRIOR_FAILURE')
    loader, failure = [loads(row.split(b' ',1)[1]) for row in records]
    cache = Path(m['python']['path']).parent.parent/'lib/python3.9/__pycache__'
    identity = dict(job=job,token=token,host='node134',manifest=policy['manifest_sha256'])
    require(all(record.get(k) == v for record in (loader,failure) for k,v in identity.items())
            and read_small(audit/'loader.json') == canonical(loader)
            and read_small(audit/'node-failure.json') == canonical(failure)
            and failure['error'] == 'ValueError' and failure['detail'] == 'unsafe permissions: '+str(cache)
            and failure['loader_probe'] == loader['loader_probe'], 'BOOTSTRAP_PRIOR_FAILURE')
    verify_loader_capture(loader['loader_probe'],m)
    return dict(job=job,token=token,manifest_sha256=policy['manifest_sha256'],fence_sha256=fence,
                joined_sha256=sha256(joined),audit=PERMISSION_AUDIT,queries=archived_terminal(audit,p,job,token),
                loader_sha256=sha256(canonical(loader)),failure_sha256=sha256(canonical(failure)),acceptance='FAILED')


def archived_terminal(audit,p,job,token):
    queries = query_digests(audit)
    def archived(name):
        return DispatchOutcome(**loads(read_small(audit/(name+'.json'))),
                               stdout=read_small(audit/(name+'.stdout'),8*1024*1024),
                               stderr=read_small(audit/(name+'.stderr'),8*1024*1024))
    wait.v2.verify_listing(archived('active'),job,token,p['expected_owner']['name'])
    wait.v2.verify_missing_detail(archived('detail'),job)
    info = wait.v2.accounting(archived('qacct'),p,job,token)
    require((info.get('failed'),info.get('exit_status')) == ('0','0'), 'BOOTSTRAP_PRIOR_ACCOUNTING')
    return queries


def verify_loader_capture(capture,m):
    node = m['node']
    require(capture['argv'] == [node['loader']['path'],'--list',node['shell']['path']]
            and type(capture['returncode']) is int and capture['returncode'] == 0
            and capture['stderr_b64'] == '' and not capture.get('timed_out'), 'BOOTSTRAP_LOADER_CAPTURE')
    # Compare actual lookup spellings with node134 job 39639. Canonicalization,
    # ELF identity, ownership, pin checks and closure equality run on the node.
    names, interp = f.b.loader_listing(f.decode(capture['stdout_b64']))
    previous, _ = f.b.loader_listing(f.decode(m['reference_loader_list']))
    require(names == previous and names.keys() == node['dependencies']['shell'].keys()
            and interp in (node['loader']['path'], '/lib64/ld-linux-x86-64.so.2'),
            'BOOTSTRAP_LOADER_CAPTURE')


def candidate(report, m, job, sample):
    source = Path(m['source_root'])
    py = m['python']['path']
    require(all(report.get(k) == v for k,v in dict(version=m['version'],job=job,token=m['token'],host='node134',
            uid=m['uid'],cwd=m['cwd'],source_root=str(source),python=py,flags=[1,1,1],
            manifest=sha256(canonical(m))).items()) and report['python_version'].startswith('3.9.19 '),
            'BOOTSTRAP_IDENTITY')
    node = m['node']
    probe = dict(report['node_probe'])
    if m['version'] == 2:
        capture = probe.pop('loader_probe')
        verify_loader_capture(capture,m)
    require(probe == dict(mode=field.WAIT_MODE, searches={'rsh':'/tmp/'+job+'.1.all.q/rsh'},
            loader_dependencies={'shell':{k:v['path'] for k,v in node['dependencies']['shell'].items()}}),
            'BOOTSTRAP_NODE_PROBE')
    maps = mapped_files(f.decode(report['maps_b64']))
    files, aliases, modules = report['files'], report['map_files'], report['modules']
    require(node['loader']['path'] in aliases.values(), 'BOOTSTRAP_LOADER_MAPPING')
    require(maps and set(aliases) == set(maps) and py in aliases.values() and
            set(report['archived_files']) == set(m['supplemental']), 'BOOTSTRAP_MAPS')
    if m['version'] == 2:
        require(MASTER_PRELOAD not in files and MASTER_PRELOAD not in aliases
                and MASTER_PRELOAD not in report['archived_files'], 'BOOTSTRAP_MASTER_PRELOAD')
    used = set(report['archived_files'].values()) | set(aliases.values())
    for path,(major,minor,inode) in maps.items():
        record = files[aliases[path]]
        require((major,minor,inode) == (os.major(record['device']),os.minor(record['device']),record['inode']),
                'BOOTSTRAP_MAPPING_CHANGED')
    require({'json','hashlib','encodings','zoneinfo','dataclasses','socket','subprocess'} <= modules.keys(),
            'BOOTSTRAP_MODULE_SET')
    for name,module in modules.items():
        if module['origin'] == 'generated':
            require(name in ('pyexpat.errors','pyexpat.model','typing.io','typing.re') and
                    module['parent'] == name.split('.')[0] and module['parent'] in modules, 'BOOTSTRAP_MODULE')
            continue
        if module['origin'] in ('built-in','frozen'):
            require(set(module) == {'origin'}, 'BOOTSTRAP_MODULE')
            continue
        require(set(module) in ({'origin','path','cache'}, {'origin','path','cache','source'})
                and isinstance(module['origin'],str) and os.path.isabs(module['origin']), 'BOOTSTRAP_MODULE')
        used.add(module['path'])
        used.update(module[k] for k in ('cache','source') if module.get(k))
        if module['path'].endswith('.so'):
            require(module['path'] in aliases.values(), 'BOOTSTRAP_EXTENSION_MAPPING')
    for name in ('handoff','models','field','boundary','sge'):
        require(modules['ai_chem_input.submission.'+name]['path'] == str(source/'ai_chem_input/submission'/(name+'.py')),
                'BOOTSTRAP_VALIDATOR_MODULE')
    require(set(files) == used and files[py]['sha256'] == m['python']['sha256'], 'BOOTSTRAP_FILE_SET')
    pins = []
    for path,r in sorted(files.items()):
        require(r['path'] == path and re.fullmatch(PATH,path) and str(Path(path)) == path and '..' not in Path(path).parts
                and re.fullmatch('[a-f0-9]{64}',r['sha256']) and r['uid'] in (0,m['uid'])
                and stat.S_ISREG(r['mode']) and not r['mode'] & 0o6022 and r['inode'] > 0
                and r['size'] >= 0 and r['gid'] >= 0, 'BOOTSTRAP_FILE')
        if path in sample['file_hashes']:
            require(r['sha256'] == sample['file_hashes'][path], 'BOOTSTRAP_REFERENCE_CHANGED')
        if source in Path(path).parents:
            require(m['source_files'][str(Path(path).relative_to(source))] == r['sha256'], 'BOOTSTRAP_SOURCE')
        elif path not in (py,'/etc/ld.so.cache'):
            pins.append(dict(path=path,sha256=r['sha256']))
    require(pins and len(pins)+len(m['source_files'])+1 <= 1000, 'BOOTSTRAP_PIN_COUNT')
    return pins


def node_record(joined, version=1):
    # PE start/stop helpers can also write to the joined scheduler stream.
    prefix = ('NODE134_BOOTSTRAP_V%d ' % version).encode('ascii')
    records = [line for line in joined.splitlines() if line.startswith(b'NODE134_BOOTSTRAP_')]
    require(len(records) == 1 and records[0].startswith(prefix), 'BOOTSTRAP_NODE_RECORD')
    return records[0][len(prefix):]


def collect(root, p, policy, m, sample):
    with global_lock(p['roots']['lock']):
        token = m['token']
        leg = acquisition_leg(m)
        job, fence_digest, spec = wait.v2.receipt(root,p,policy,token,leg)
        require(job not in ('39612','39639') and (leg == LEG or job != FAILED_JOB) and (leg != PERMISSION or job != PERMISSION_JOB), 'FIELD_JOB_ID_REUSED')
        audit = Path(tempfile.mkdtemp(dir=root,prefix='collection-'))
        print('Capture:',audit)
        outcome = wait.v2.query(p,audit,'qacct',['-j',job],'qacct')
        info = wait.v2.accounting(outcome,p,job,token)
        wait.v2.verify_absent(p,audit,job,token)
        joined = read_small(root/'logs'/(token+'.out'))
        f.save(audit/'joined.stdout',joined)
        identity = dict(job=job,token=token,host='node134',manifest=policy['manifest_sha256'])
        loader = None
        if leg != LEG:
            markers = [r for r in joined.splitlines() if r.startswith(b'NODE134_LOADER_V2')]
            if markers:
                require(len(markers) == 1 and markers[0].startswith(b'NODE134_LOADER_V2 '), 'BOOTSTRAP_LOADER_CAPTURE')
                capture = loads(markers[0].split(b' ',1)[1])
                f.save(audit/'loader.json',canonical(capture))
                require(all(capture.get(k) == v for k,v in identity.items()), 'BOOTSTRAP_LOADER_CAPTURE')
                loader = capture['loader_probe']
        failures = [r for r in joined.splitlines() if r.startswith(b'NODE134_BOOTSTRAP_FAILED_V2 ')]
        if failures:
            require(leg != LEG and len([r for r in joined.splitlines() if r.startswith(
                    b'NODE134_BOOTSTRAP_')]) == 1, 'BOOTSTRAP_NODE_RECORD')
            failure = loads(failures[0].split(b' ',1)[1])
            f.save(audit/'node-failure.json',canonical(failure))
            require(all(failure.get(k) == v for k,v in identity.items()), 'BOOTSTRAP_FAILURE_IDENTITY')
            require(failure.get('loader_probe') == loader, 'BOOTSTRAP_LOADER_CAPTURE')
            raise InputError('BOOTSTRAP_NODE_FAILURE', str(failure.get('error')))
        raw = node_record(joined,m['version'])
        f.save(audit/'node.json',raw)
        require(info.get('failed') == info.get('exit_status') == '0','BOOTSTRAP_ACCOUNTING')
        report = loads(raw)
        if leg != LEG:
            require(loader is not None and report['node_probe']['loader_probe'] == loader, 'BOOTSTRAP_LOADER_CAPTURE')
        pins = candidate(report,m,job,sample)
        f.verify_allocation(root,p,policy,token,leg,job,spec,report['allocation'])
        # Stable, replayable output. Never replace a partial or conflicting result.
        commit = dict(job=job,token=token,wait_token=m['wait_token'],manifest=policy['manifest_sha256'],
                      fence_sha256=fence_digest,joined_sha256=sha256(joined),node_sha256=sha256(raw),pins_sha256=sha256(canonical(pins)),
                      reference_sha256=m['reference_sha256'],accounting_sha256=sha256(outcome.stdout))
        if leg != LEG:
            commit['loader_sha256'] = sha256(read_small(audit/'loader.json'))
        # Bind the completed query files as well as the candidate to this intent.
        # A repeat collect can recheck the original audit after an interrupted publication.
        verified_path = root/'verified.json'
        original = loads(read_small(verified_path))['audit'] if verified_path.exists() else audit.name
        require(re.fullmatch(r'collection-[a-z0-9_]+',original), 'BOOTSTRAP_AUDIT')
        commit['audit'] = original
        commit['queries_sha256'] = query_digests(root/original)
        for name,data in [('bootstrap-pins.candidate.json',canonical(pins)),('verified.json',canonical(commit))]:
            path = root/name
            if not os.path.lexists(path):
                f.save(path,data)
            require(read_small(path) == data,'BOOTSTRAP_RESULT_CHANGED')
        print(root/'bootstrap-pins.candidate.json',commit['pins_sha256'])


def query_digests(audit):
    return {name+suffix:sha256(read_small(audit/(name+suffix),8*1024*1024))
            for name in ('qacct','active','detail') for suffix in ('.stdout','.stderr','.json')}


def transition(wait_root, p, wait_token, review_digest):
    """Only this wait token may consume verified bootstrap evidence; keep every fence."""
    leg = next((leg for leg in (PERMISSION,RECOVERY) if os.path.lexists(field.fence_path(p,leg))), LEG)
    root = inventory_root(wait_root,leg)
    fence = field.fence_path(p,leg)
    raw = read_small(fence)
    intent = loads(raw)
    verified = loads(read_small(root/'verified.json'))
    m = loads(read_small(root/'bundle/manifest.json'))
    require(acquisition_leg(m) == leg and m['version'] == (1 if leg == LEG else 2), 'BOOTSTRAP_TRANSITION')
    if leg != LEG:
        require(failed_history(wait_root,p) == m['predecessor'] == intent['predecessor']
                and sha256(canonical(m['source_files'])) == RECOVERY_SOURCE_DIGEST, 'BOOTSTRAP_PREDECESSOR_CHANGED')
    if leg == PERMISSION:
        require(permission_history(wait_root,p,m['predecessor']) == m['permission_failure'] == intent['permission_failure'],
                'BOOTSTRAP_PREDECESSOR_CHANGED')
    pins_path = root/'bootstrap-pins.candidate.json'
    pins = read_small(pins_path)
    joined = read_small(root/'logs'/(m['token']+'.out'))
    require(intent['root'] == str(root) and intent['wait_token'] == verified['wait_token'] == m['wait_token'] == wait_token
            and verified['fence_sha256'] == sha256(raw) and verified['token'] == intent['token'] == m['token']
            and verified['job'].encode() == read_small(root/(leg+'.id'))
            and verified['manifest'] == sha256(canonical(m)) and verified['reference_sha256'] == m['reference_sha256'] == review_digest
            and verified['joined_sha256'] == sha256(joined) and verified['node_sha256'] == sha256(node_record(joined,m['version']))
            and verified['pins_sha256'] == sha256(pins), 'BOOTSTRAP_TRANSITION')
    require(re.fullmatch(r'collection-[a-z0-9_]+',verified['audit']), 'BOOTSTRAP_AUDIT')
    audit = root/verified['audit']
    require((leg == LEG or (read_small(audit/'joined.stdout') == joined
            and loads(read_small(audit/'loader.json'))['loader_probe'] == loads(read_small(audit/'node.json'))['node_probe']['loader_probe'])) and
            query_digests(audit) == verified['queries_sha256'] and
            verified['accounting_sha256'] == verified['queries_sha256']['qacct.stdout'] and
            verified['node_sha256'] == sha256(read_small(audit/'node.json')), 'BOOTSTRAP_AUDIT')
    require(m['source_root'] == str(source_root(wait_root,leg)) and source_pins(source_root(wait_root,leg)) == m['source_files'],
            'BOOTSTRAP_SOURCE_CHANGED')
    file_hashes = {pin['path']:pin['sha256'] for pin in (
        m['python'],m['node']['shell'],m['node']['loader'],*m['node']['dependencies']['shell'].values())}
    expected = candidate(loads(read_small(audit/'node.json')),m,verified['job'],dict(file_hashes=file_hashes))
    require(canonical(expected) == pins, 'BOOTSTRAP_POLICY_PINS')
    return pins_path, expected, m


def check_wait_policy(root, p, token, policy):
    _, pins, m = transition(root,p,token,policy['reference_review_sha256'])
    source = Path(m['source_root'])
    release = [dict(path=str(source/k),sha256=v) for k,v in sorted(m['source_files'].items())]
    cache = dict(path='/etc/ld.so.cache',sha256=m['node']['cache_sha256'])
    require(policy['source_root'] == str(source) and sorted(policy['bootstrap_files'],key=lambda r:r['path']) ==
            sorted(release+pins+[cache],key=lambda r:r['path']), 'BOOTSTRAP_POLICY_PINS')
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=('preflight','setup','plan','submit','collect'))
    recovery = ap.add_mutually_exclusive_group()
    recovery.add_argument('--recover-39663',action='store_true',help='recover after runtime permission remediation')
    recovery.add_argument('--recover-39657', action='store_true', help='use the versioned successor release and fence')
    ap.add_argument('--confirm-token')
    ap.add_argument('--maps-39368', help='optional original node134 /proc/PID/maps, used only at setup')
    args = ap.parse_args()
    prior = safe_path(os.environ['FIELD_ROOT'])
    wr = prior.with_name('handoff-node134-direct-wait-v3')
    leg = PERMISSION if args.recover_39663 else RECOVERY if args.recover_39657 else LEG
    require(args.action != 'preflight' or leg == PERMISSION,'BOOTSTRAP_SCOPE')
    if leg == PERMISSION:
        require(all(path.is_dir() for path in (prior/'logs',prior.with_name('handoff-node134-script-diagnostic-v2')/'logs')),
                'BOOTSTRAP_PRIOR_DEPLOYMENT')
    root = inventory_root(wr,leg)
    p, seed, tokens = f.load(prior,False)
    review, sample, old = wait.history(prior,p,seed,tokens)
    reference = canonical(review)
    require(read_small(wr/'reference.json') == reference,'WAIT_REFERENCE_CHANGED')
    field.verify_payload(dict(seed,mode=field.WAIT_MODE,cwd=str(wr/'bundle'),script_sha256=field.WAIT_FILES['run.sh'],
                              manifest_sha256=sha256(canonical(field.WAIT_MANIFEST))))
    predecessor = failed_history(wr,p) if leg != LEG else None
    failure = permission_history(wr,p,predecessor) if leg == PERMISSION else None
    if predecessor:
        require(not args.maps_39368, 'BOOTSTRAP_ARCHIVE')
        previous = loads(read_small(inventory_root(wr,RECOVERY if failure else LEG)/'bundle/manifest.json'))
    if args.action == 'preflight':
        print(canonical(master_preflight(previous)).decode())
        return
    if args.action == 'setup':
        paths,digest = (previous['supplemental'],previous['archive_sha256']) if predecessor else supplemental(args.maps_39368)
        m = manifest(root,wr,p,seed,sample,uuid.uuid4().hex,paths,digest,predecessor,failure)
        prepare(root,m)
        f.save(root/'reference.json',reference)
    else:
        require(not args.maps_39368,'BOOTSTRAP_ARCHIVE')
        saved = loads(read_small(root/'bundle/manifest.json'))
        m = manifest(root,wr,p,seed,sample,saved['token'],saved['supplemental'],saved['archive_sha256'],predecessor,failure)
        if predecessor:
            require(m['supplemental'] == previous['supplemental'] and m['archive_sha256'] == previous['archive_sha256'], 'BOOTSTRAP_ARCHIVE')
    require(read_small(root/'reference.json') == reference and re.fullmatch('[a-f0-9]{32}',m['token'])
            and re.fullmatch('[a-f0-9]{32}',m['wait_token']) and len({*tokens.values(),old,m['wait_token'],m['token']}) == 5,
            'BOOTSTRAP_SCOPE')
    policy = deployed(root,m,seed)
    if args.action == 'submit':
        submit(prior,root,p,seed,tokens,old,policy,m,args.confirm_token)
    elif args.action == 'collect':
        collect(root,p,policy,m,sample)
    elif args.action == 'plan':
        require(not os.path.lexists(field.fence_path(p,leg)), 'FIELD_ALREADY_ARMED')
        print(shlex.join(f.spec_for(p,policy,leg,m['token']).argv))
        print('Operator token:',m['token'])


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        sys.exit('STOP '+str(error))
