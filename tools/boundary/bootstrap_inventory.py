"""One independently admitted node134 inventory for an already prepared wait-v3 token."""
import argparse
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile
import uuid

import direct_wait as wait
import field_rehearsal as f
from bootstrap.inventory import source_pins
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import field
from ai_chem_input.submission.handoff import mapped_files

LEG = field.BOOTSTRAP_LEG
COLLECTOR = '8f9715eb89132812e443558b58864c41fb8a3ae8f8cd5ab2dd9589e1b84d3a6a'
# Canonical {relative path: SHA256} of git archive 2f3c746d src.
WAIT_SOURCE_DIGEST = '6f31d865843948029e21298352be8357914c3277311b3401ef5ad7bcf2ba906b'
PATH = r'/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]+'


def inventory_root(wait_root):
    return safe_path(wait_root.with_name('handoff-node134-bootstrap-v1'))


def source_root(wait_root):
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


def manifest(root, wait_root, p, seed, sample, token, paths, archive_digest):
    source = source_root(wait_root)
    release = source_pins(source)
    require(sha256(canonical(release)) == WAIT_SOURCE_DIGEST, 'BOOTSTRAP_WAIT_RELEASE')
    def pin(path):
        return dict(path=path,sha256=sample['file_hashes'][path])
    node = dict(cache_sha256=seed['cache_sha256'],job_path=seed['job_path'],library_path=seed['library_path'],
                executables=seed['executables'],shell=pin(sample['shell']),loader=pin(sample['loader']),
                dependencies={'shell':{k:pin(v) for k,v in sample['resolved_libraries'].items()}})
    return dict(version=1,token=token,wait_token=read_small(wait_root/'token').decode('ascii'),
                reference_sha256=sha256(read_small(wait_root/'reference.json')),uid=seed['uid'],
                owner=p['expected_owner']['name'],active_jobs=seed['active_jobs'],python=seed['python'],
                cwd=str(root/'bundle'),source_root=str(source),source_files=release,
                wait_bundle=str(wait_root/'bundle'),wait_manifest_sha256=sha256(canonical(field.WAIT_MANIFEST)),
                collector_sha256=COLLECTOR,supplemental=paths,archive_sha256=archive_digest,node=node)


def prepare(root, m):
    collector = read_small(f.TOOLS/'bootstrap/inventory.py')
    require(sha256(collector) == COLLECTOR, 'BOOTSTRAP_COLLECTOR')
    root.mkdir(mode=0o700)
    for name in ('bundle','logs'):
        (root/name).mkdir(mode=0o700)
    f.save(root/'bundle/inventory.py',collector)
    f.save(root/'bundle/manifest.json',canonical(m))


def deployed(root, m, seed):
    bundle = f.b.trusted_path(root/'bundle',(0,os.getuid()))
    require({p.name for p in bundle.iterdir()} == {'inventory.py','manifest.json'}
            and read_small(bundle/'manifest.json') == canonical(m), 'BOOTSTRAP_MANIFEST')
    f.b.verify_pin(dict(path=str(bundle/'inventory.py'),sha256=COLLECTOR), owners=(0,os.getuid()))
    return dict(seed,cwd=str(bundle),log_dir=str(root/'logs'),manifest_sha256=sha256(canonical(m)))


def submit(prior, root, p, seed, tokens, old_token, policy, m, confirmation):
    with global_lock(p['roots']['lock']):
        require(confirmation == m['token'], 'FIELD_OPERATOR_CONFIRMATION')
        require(not os.path.lexists(field.fence_path(p,LEG)), 'FIELD_ALREADY_ARMED')
        require(not os.path.lexists(field.fence_path(p,field.WAIT_LEG)), 'WAIT_ALREADY_ARMED')
        for leg in field.FIELD_LEGS:
            if leg not in ('script',field.DIAGNOSTIC_LEG):
                field.guard_field_leg(p,leg)
        require(not list((root/'logs').iterdir()), 'BOOTSTRAP_LOG_EXISTS')
        require(deployed(root,m,seed) == policy, 'BOOTSTRAP_MANIFEST')
        scope = wait.recovery(prior,root,p,seed,tokens,old_token)
        spec = f.spec_for(p,policy,LEG,m['token'])
        f._admit_and_dispatch_locked(root,p,LEG,m['token'],spec,dict(scope,wait_token=m['wait_token']))


def candidate(report, m, job, sample):
    source = Path(m['source_root'])
    py = m['python']['path']
    require(all(report.get(k) == v for k,v in dict(version=1,job=job,token=m['token'],host='node134',
            uid=m['uid'],cwd=m['cwd'],source_root=str(source),python=py,flags=[1,1,1],
            manifest=sha256(canonical(m))).items()) and report['python_version'].startswith('3.9.19 '),
            'BOOTSTRAP_IDENTITY')
    node = m['node']
    require(report['node_probe'] == dict(mode=field.WAIT_MODE, searches={'rsh':'/tmp/'+job+'.1.all.q/rsh'},
            loader_dependencies={'shell':{k:v['path'] for k,v in node['dependencies']['shell'].items()}}),
            'BOOTSTRAP_NODE_PROBE')
    maps = mapped_files(f.decode(report['maps_b64']))
    files, aliases, modules = report['files'], report['map_files'], report['modules']
    require(node['loader']['path'] in aliases.values(), 'BOOTSTRAP_LOADER_MAPPING')
    require(maps and set(aliases) == set(maps) and py in aliases.values() and
            set(report['archived_files']) == set(m['supplemental']), 'BOOTSTRAP_MAPS')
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


def node_record(joined):
    # PE start/stop helpers can also write to the joined scheduler stream.
    prefix = b'NODE134_BOOTSTRAP_V1 '
    records = [line for line in joined.splitlines() if line.startswith(prefix.rstrip())]
    require(len(records) == 1 and records[0].startswith(prefix), 'BOOTSTRAP_NODE_RECORD')
    return records[0][len(prefix):]


def collect(root, p, policy, m, sample):
    with global_lock(p['roots']['lock']):
        token = m['token']
        job, fence_digest, spec = wait.v2.receipt(root,p,policy,token,LEG)
        require(job not in ('39612','39639'), 'FIELD_JOB_ID_REUSED')
        audit = Path(tempfile.mkdtemp(dir=root,prefix='collection-'))
        print('Capture:',audit)
        outcome = wait.v2.query(p,audit,'qacct',['-j',job],'qacct')
        info = wait.v2.accounting(outcome,p,job,token)
        require(info.get('failed') == info.get('exit_status') == '0','BOOTSTRAP_ACCOUNTING')
        wait.v2.verify_absent(p,audit,job,token)
        joined = read_small(root/'logs'/(token+'.out'))
        raw = node_record(joined)
        f.save(audit/'node.json',raw)
        report = loads(raw)
        pins = candidate(report,m,job,sample)
        f.verify_allocation(root,p,policy,token,LEG,job,spec,report['allocation'])
        # Stable, replayable output. Never replace a partial or conflicting result.
        commit = dict(job=job,token=token,wait_token=m['wait_token'],manifest=policy['manifest_sha256'],
                      fence_sha256=fence_digest,joined_sha256=sha256(joined),node_sha256=sha256(raw),pins_sha256=sha256(canonical(pins)),
                      reference_sha256=m['reference_sha256'],accounting_sha256=sha256(outcome.stdout))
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
    root = inventory_root(wait_root)
    fence = field.fence_path(p,LEG)
    raw = read_small(fence)
    intent = loads(raw)
    verified = loads(read_small(root/'verified.json'))
    m = loads(read_small(root/'bundle/manifest.json'))
    pins_path = root/'bootstrap-pins.candidate.json'
    pins = read_small(pins_path)
    joined = read_small(root/'logs'/(m['token']+'.out'))
    require(intent['root'] == str(root) and intent['wait_token'] == verified['wait_token'] == m['wait_token'] == wait_token
            and verified['fence_sha256'] == sha256(raw) and verified['token'] == intent['token'] == m['token']
            and verified['job'].encode() == read_small(root/(LEG+'.id'))
            and verified['manifest'] == sha256(canonical(m)) and verified['reference_sha256'] == m['reference_sha256'] == review_digest
            and verified['joined_sha256'] == sha256(joined) and verified['node_sha256'] == sha256(node_record(joined))
            and verified['pins_sha256'] == sha256(pins), 'BOOTSTRAP_TRANSITION')
    require(re.fullmatch(r'collection-[a-z0-9_]+',verified['audit']), 'BOOTSTRAP_AUDIT')
    audit = root/verified['audit']
    require(query_digests(audit) == verified['queries_sha256'] and
            verified['accounting_sha256'] == verified['queries_sha256']['qacct.stdout'] and
            verified['node_sha256'] == sha256(read_small(audit/'node.json')), 'BOOTSTRAP_AUDIT')
    require(m['source_root'] == str(source_root(wait_root)) and source_pins(source_root(wait_root)) == m['source_files'],
            'BOOTSTRAP_SOURCE_CHANGED')
    file_hashes = {pin['path']:pin['sha256'] for pin in (
        m['python'],m['node']['shell'],m['node']['loader'],*m['node']['dependencies']['shell'].values())}
    expected = candidate(loads(read_small(audit/'node.json')),m,verified['job'],dict(file_hashes=file_hashes))
    require(canonical(expected) == pins, 'BOOTSTRAP_POLICY_PINS')
    return pins_path, expected, m


def check_wait_policy(root, p, token, policy):
    _, pins, m = transition(root,p,token,policy['reference_review_sha256'])
    source = source_root(root)
    release = [dict(path=str(source/k),sha256=v) for k,v in sorted(m['source_files'].items())]
    cache = dict(path='/etc/ld.so.cache',sha256=m['node']['cache_sha256'])
    require(policy['source_root'] == str(source) and sorted(policy['bootstrap_files'],key=lambda r:r['path']) ==
            sorted(release+pins+[cache],key=lambda r:r['path']), 'BOOTSTRAP_POLICY_PINS')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=('setup','plan','submit','collect'))
    ap.add_argument('--confirm-token')
    ap.add_argument('--maps-39368', help='optional original node134 /proc/PID/maps, used only at setup')
    args = ap.parse_args()
    prior = safe_path(os.environ['FIELD_ROOT'])
    wr = prior.with_name('handoff-node134-direct-wait-v3')
    root = inventory_root(wr)
    p, seed, tokens = f.load(prior,False)
    review, sample, old = wait.history(prior,p,seed,tokens)
    reference = canonical(review)
    require(read_small(wr/'reference.json') == reference,'WAIT_REFERENCE_CHANGED')
    field.verify_payload(dict(seed,mode=field.WAIT_MODE,cwd=str(wr/'bundle'),script_sha256=field.WAIT_FILES['run.sh'],
                              manifest_sha256=sha256(canonical(field.WAIT_MANIFEST))))
    if args.action == 'setup':
        paths,digest = supplemental(args.maps_39368)
        m = manifest(root,wr,p,seed,sample,uuid.uuid4().hex,paths,digest)
        prepare(root,m)
        f.save(root/'reference.json',reference)
    else:
        require(not args.maps_39368,'BOOTSTRAP_ARCHIVE')
        saved = loads(read_small(root/'bundle/manifest.json'))
        m = manifest(root,wr,p,seed,sample,saved['token'],saved['supplemental'],saved['archive_sha256'])
    require(read_small(root/'reference.json') == reference and re.fullmatch('[a-f0-9]{32}',m['token'])
            and re.fullmatch('[a-f0-9]{32}',m['wait_token']) and len({*tokens.values(),old,m['wait_token'],m['token']}) == 5,
            'BOOTSTRAP_SCOPE')
    policy = deployed(root,m,seed)
    if args.action == 'submit':
        submit(prior,root,p,seed,tokens,old,policy,m,args.confirm_token)
    elif args.action == 'collect':
        collect(root,p,policy,m,sample)
    elif args.action == 'plan':
        require(not os.path.lexists(field.fence_path(p,LEG)), 'FIELD_ALREADY_ARMED')
        print(shlex.join(f.spec_for(p,policy,LEG,m['token']).argv))
        print('Operator token:',m['token'])


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError) as error:
        sys.exit('STOP '+str(error))
