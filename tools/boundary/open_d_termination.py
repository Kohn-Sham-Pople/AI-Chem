"""Offline production termination review. A reviewed context is an external trust anchor."""
import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

import field_diagnostic as diagnostic
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import inspect, open_read, pin, read_small, safe_path
from ai_chem_input.provenance import sha256
from ai_chem_input.submission.models import DispatchOutcome

MODE = 'node134_open_d_candidate_v1'
PINS = ('candidate_sha256','manifest_sha256','policy_sha256','entry_sha256','measurement_sha256',
        'shell_sha256','script_sha256')


def pinned(path, digest):
    raw = read_small(path,8*1024*1024)
    require(sha256(raw) == digest,'OPEN_D_EVIDENCE_CHANGED')
    return raw


def scheduler_record(audit, ctx):
    """Archive shape is the existing active/detail/qacct collector format."""
    def query(name):
        def part(suffix):
            key = name+'.'+suffix
            return pinned(audit/key,ctx['query_sha256'][key])
        return DispatchOutcome(**loads(part('json')),stdout=part('stdout'),stderr=part('stderr'))
    record = dict(job=ctx['job'],host='node134',owner=ctx['owner'],terminal=False,failed=None,exit_status=None)
    try:
        account = diagnostic.accounting(query('qacct'),{'expected_owner':{'name':ctx['owner']}},ctx['job'],ctx['token'])
        for key in ('failed','exit_status'):
            require(re.fullmatch(r'0|[1-9][0-9]{0,2}',account[key]) and int(account[key]) <= 255,'OPEN_D_ACCOUNT')
        record.update(failed=int(account['failed']),exit_status=int(account['exit_status']))
        diagnostic.verify_listing(query('active'),ctx['job'],ctx['token'],ctx['owner'])
        diagnostic.verify_missing_detail(query('detail'),ctx['job'])
        record['terminal'] = True
    except (InputError,OSError,TypeError,ValueError,KeyError) as exc:
        record['issue'] = getattr(exc,'code',type(exc).__name__)
    return record


def process_record(logs, ctx):
    token = ctx['token']
    final = logs/(token+'.exit.json')
    partial = logs/(token+'.exit.partial')
    try:
        names = {p.name for p in logs.iterdir() if p.name.startswith(token+'.exit')}
        if not names:
            return dict(status='MISSING')
        if partial.name in names:
            return dict(status='INTERRUPTED')
        require(names == {final.name},'OPEN_D_RECEIPT_AMBIGUOUS')
        st = safe_path(final).lstat()
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600
                and st.st_uid == os.getuid(),'OPEN_D_RECEIPT_OWNER')
        keys = ('job','token',*PINS,'allocation_sha256','supervisor_pid','child_pid')
        raw = read_small(final,8192)
        value = loads(raw)
        require(set(value) == set(keys) | {'schema_version','mode','kind','wait_status','value'}
                and type(value['schema_version']) is int and value['schema_version'] == 1
                and value['mode'] == MODE and all(value[k] == ctx[k] for k in keys)
                and all(type(value[k]) is int for k in ('supervisor_pid','child_pid','wait_status','value'))
                and value['supervisor_pid'] > 0 and value['child_pid'] != value['supervisor_pid'],
                'OPEN_D_RECEIPT_IDENTITY')
        m = loads(pinned(logs/(token+'.measurement'),ctx['measurement_sha256']))
        require(m['check'] == 'MEASURED' and m['mode'] == 'single_user_handoff_v1' and m['host'] == 'node134'
                and m['job_id'] == ctx['job'] and m['dispatch_allowed'] is False and m['scientific_gate'] == 'PENDING'
                and all(m[k] == ctx[k] for k in ('token','entry_sha256','manifest_sha256','policy_sha256',
                                                  'allocation_sha256')), 'OPEN_D_MEASUREMENT')
        kind,word,code = value['kind'],value['wait_status'],value['value']
        if kind == 'supervisor_failure':
            require(word == code == -1 and value['child_pid'] >= 0,'OPEN_D_WAIT_WORD')
        else:
            require(value['child_pid'] > 0 and 0 <= word <= 65535,'OPEN_D_WAIT_WORD')
            if kind == 'exited':
                require(0 <= code <= 255 and word == code << 8 and os.WIFEXITED(word),'OPEN_D_WAIT_WORD')
            else:
                require(kind == 'signaled' and 0 <= word < 256 and os.WIFSIGNALED(word) and
                        os.WTERMSIG(word) == code and 0 < code <= 64,'OPEN_D_WAIT_WORD')
        return dict(status=kind.upper(),wait_status=word,value=code,receipt_sha256=sha256(raw),
                    child_pid=value['child_pid'],supervisor_pid=value['supervisor_pid'],scope='immediate Bash child')
    except (InputError,OSError,ValueError,KeyError,TypeError) as exc:
        return dict(status='INVALID',issue=getattr(exc,'code',type(exc).__name__))


def disposition(scheduler, process, scientific_failures=()):
    findings = []
    if scheduler['failed'] not in (0,None):
        findings.append('SCHEDULER_EXECUTION_FAILURE')
    if not scheduler['terminal']:
        findings.append('UNRESOLVED_TERMINATION')
    if process['status'] == 'EXITED':
        independent = process['value']
        accounting = scheduler['exit_status']
        if accounting is not None and independent != accounting:
            findings.append('ACCOUNTING_DISAGREEMENT')
        if independent:
            findings.append('PROCESS_NONZERO')
        if scheduler['terminal'] and scheduler['failed'] == 0 and accounting == independent:
            findings.append('MATCHING_UNSUCCESSFUL_TERMINATION' if independent else 'MATCHING_SUCCESSFUL_TERMINATION')
    else:
        findings.append('PROCESS_'+process['status'])
    if scientific_failures:
        findings.append('SCIENTIFIC_VALIDATION_FAILURE')
    return dict(version=1,scheduler=scheduler,process=process,findings=findings,
                scientific=dict(status='FAILED' if scientific_failures else 'PENDING',issues=list(scientific_failures)),
                acceptance='HELD',dispatch_allowed=False)


def inspect_vasprun(path):
    """Hash all bytes and verify XML framing without retaining the calculation tree."""
    from xml.parsers import expat

    parser = expat.ParserCreate()
    root = None
    def start(name, attrs):
        nonlocal root
        if root is None:
            root = name

    def reject_doctype(*args):
        raise InputError('OPEN_D_XML_DOCTYPE')

    parser.StartElementHandler = start
    parser.StartDoctypeDeclHandler = reject_doctype
    digest = hashlib.sha256()
    size = 0
    issue = None
    with open_read(path) as stream:
        before = pin(os.fstat(stream.fileno()))
        while True:
            block = stream.read(1024*1024)
            size += len(block)
            require(size <= 2**40,'SOURCE_LIMIT')
            digest.update(block)
            if issue is None:
                try:
                    parser.Parse(block,not block)
                except expat.ExpatError:
                    issue = 'OPEN_D_XML_MALFORMED'
                except InputError as exc:
                    issue = exc.code
            if not block:
                break
        require(before == pin(os.fstat(stream.fileno())),'SOURCE_CHANGED')
    if issue is None and root != 'modeling':
        issue = 'OPEN_D_XML_ROOT'
    return dict(size_bytes=size,sha256=digest.hexdigest()),issue


def output_review(cwd, ctx):
    # Output identity comes from the private per-run context and immutable bundle.
    # Content hashes alone cannot establish SCF convergence or writer termination.
    pinned(cwd/'provenance/manifest.json',ctx['manifest_sha256'])
    require(str(cwd) == ctx['cwd'],'OPEN_D_OUTPUT_DIRECTORY')
    files,issues = {},[]
    for name in ('OUTCAR','OSZICAR','vasprun.xml'):
        try:
            if name == 'vasprun.xml':
                files[name],issue = inspect_vasprun(cwd/name)
                if issue:
                    issues.append(name+'/'+issue)
            else:
                files[name] = inspect(cwd/name)
            require(files[name]['size_bytes'] > 0,'OPEN_D_OUTPUT_EMPTY')
        except (InputError,OSError) as exc:
            issues.append(name+'/'+getattr(exc,'code',type(exc).__name__))
    return files,issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('context','sha256','audit','logs'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--outputs',help='Optional sealed bundle directory after all output writers have stopped')
    args = parser.parse_args()
    ctx = loads(pinned(args.context,args.sha256))
    require(ctx['mode'] == MODE and re.fullmatch('[0-9a-f]{32}',ctx['token']) and
            re.fullmatch('[1-9][0-9]*',ctx['job']) and len(ctx['allocation_sha256']) == 3 and
            all(re.fullmatch('[0-9a-f]{64}',v) for v in [*(ctx[k] for k in PINS),*ctx['allocation_sha256']])
            and all(type(ctx[k]) is int for k in ('child_pid','supervisor_pid')),'OPEN_D_CONTEXT')
    scheduler = scheduler_record(safe_path(args.audit),ctx)
    process = process_record(safe_path(args.logs),ctx)
    result = disposition(scheduler,process)
    files = {}
    if args.outputs:
        try:
            require(scheduler['terminal'],'OPEN_D_OUTPUTS_BEFORE_TERMINATION')
            files,issues = output_review(safe_path(args.outputs),ctx)
        except (InputError,OSError,ImportError,KeyError) as exc:
            result['scientific']['issues'] = [getattr(exc,'code',type(exc).__name__)]
        else:
            result = disposition(scheduler,process,issues)
    result['scientific']['sampled_outputs'] = files
    print(json.dumps(result,indent=2,sort_keys=True))


# Production analysis runs only on local, sealed files. No text from POTCAR is exported.
def science_measurements(root,plan,species_hint):
    from ai_chem_input.incar import array, boolean, number, parse_incar
    from ai_chem_input.poscar import parse_poscar
    from ai_chem_input.validators import semantic_equal
    import xml.etree.ElementTree as ET

    root = safe_path(root)
    for name,pin_data in plan['inputs'].items():
        inspect(root/name,expected=pin_data)
    tags = parse_incar(read_small(root/'INCAR')).tags
    require(tags == plan['protocol_incar'] and number(tags['EDIFF']) == number('1E-06')
            and number(tags.get('NSW','0')) == 0 and number(tags.get('IBRION','-1')) == -1,
            'PILOT_METHOD')
    structure = parse_poscar(read_small(root/'POSCAR'),species_hint)
    atoms = [name for name,count in zip(structure.species,structure.counts) for _ in range(count)]
    expected = [(name,str(i)) for i,(name,count) in enumerate(zip(structure.species,structure.counts),1)
                for _ in range(count)]
    noncollinear = boolean(tags.get('LNONCOLLINEAR','F')) or boolean(tags.get('LSORBIT','F'))
    dimensions = 3 if noncollinear else 1
    require(len(array(tags['MAGMOM'])) == len(atoms)*dimensions,'PILOT_MAGMOM')
    xml = root/'vasprun.xml'
    xml_pin,issue = inspect_vasprun(xml)
    require(not issue,issue or 'PILOT_XML')
    # Bound the in-memory parse. An oversized file stays unresolved.
    raw = read_small(xml,256*1024*1024)
    require(sha256(raw) == xml_pin['sha256'] and b'<!DOCTYPE' not in raw,'PILOT_XML_CHANGED')
    tree = ET.fromstring(raw)
    require(tree.findtext("./generator/i[@name='version']",'').strip() == '5.4.4','PILOT_VERSION')
    species = [tuple((c.text or '').strip() for c in rc.findall('c'))
               for rc in tree.findall("./atominfo/array[@name='atoms']/set/rc")]
    require(species == expected,'PILOT_SPECIES')
    echoes = {}
    for elem in tree.findall('./incar/*'):
        name = elem.get('name','').strip().upper()
        require(name and name not in echoes,'PILOT_INCAR_DUPLICATE')
        echoes[name] = (elem.text or '').strip()
    for name,value in tags.items():
        if name != 'SYSTEM':
            require(name in echoes and semantic_equal(name,value,echoes[name]),'PILOT_INCAR_ECHO',name)
    for name in ('EDIFF','ISPIN','LSORBIT','LNONCOLLINEAR','LDAU','LDAUTYPE','ENCUT','NSW'):
        entries = tree.findall("./parameters//*[@name='%s']"%name)
        if name == 'EDIFF':
            require(entries,'PILOT_EFFECTIVE_EDIFF')
        for elem in entries:
            if name in tags:
                require(semantic_equal(name,tags[name],elem.text.strip()),'PILOT_EFFECTIVE_METHOD',name)
    calculations = tree.findall('calculation')
    require(len(calculations) == 1,'PILOT_STATIC')
    calc = calculations[0]
    energies = {}
    for elem in calc.findall('./energy/i'):
        require(elem.get('name') not in energies,'PILOT_DUPLICATE_ENERGY')
        energies[elem.get('name')] = str(number(elem.text.strip()))
    require({'e_fr_energy','e_0_energy','e_wo_entrp'} <= energies.keys(),'PILOT_ENERGY')
    for elem in calc.findall('./scstep/energy/i'):
        number(elem.text.strip())
    forces = [v.text.split() for v in calc.findall("./varray[@name='forces']/v")]
    require(len(forces) == len(atoms) and all(len(row)==3 for row in forces),'PILOT_FORCES')
    force_max = max(abs(number(v)) for row in forces for v in row)
    out = read_small(root/'OUTCAR',256*1024*1024)
    osz = read_small(root/'OSZICAR',32*1024*1024)
    text = out.decode('ascii','replace')
    steps = osz.decode('ascii','replace').strip().splitlines()
    reject_fatal(text+'\n'+'\n'.join(steps))
    require(re.search(r'\bvasp\.5\.4\.4\b',text,re.I) and
            re.search(r'\bNIONS\s*=\s*'+str(len(atoms))+r'\b',text) and
            'General timing and accounting' in text,'PILOT_OUTCAR')
    elapsed = re.findall(r'Elapsed time \(sec\):\s*(\S+)',text)
    require(len(elapsed)==1 and number(elapsed[0]) > 0,'PILOT_ELAPSED')
    totals = re.findall(r'free\s+energy\s+TOTEN\s*=\s*(\S+)',text)
    require(totals and number(totals[-1]) == number(energies['e_fr_energy']),'PILOT_TOTAL_ENERGY')
    require(re.search(r'aborting loop because EDIFF is reached',text,re.I)
            and len(steps)>=2 and re.match(r'^\s*1\s+F=',steps[-1]),'PILOT_SCF')
    final = re.fullmatch(r'\s*[A-Z0-9_-]+:\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+.*',steps[-2])
    require(final and int(final[1]) == len(calc.findall('scstep')) > 0
            and abs(number(final[3])) < number(tags['EDIFF']) and abs(number(final[4])) < number(tags['EDIFF']),
            'PILOT_SCF')
    number(final[2])
    summary = re.search(r'F=\s*(\S+)\s+E0=\s*(\S+)\s+d E\s*=\s*(\S+)\s+mag=\s*(.+)$',steps[-1])
    require(summary,'PILOT_MAGNETISM')
    for v in summary.groups()[:3]:
        number(v)
    moments = [str(number(v)) for v in summary[4].split()]
    require(len(moments)==dimensions,'PILOT_MAGNETISM')
    for name,pin_data in plan['inputs'].items():
        inspect(root/name,expected=pin_data)
    return dict(outputs={'vasprun.xml':xml_pin,'OUTCAR':dict(sha256=sha256(out),size_bytes=len(out)),
                         'OSZICAR':dict(sha256=sha256(osz),size_bytes=len(osz))},
                energies_eV=energies,max_abs_force_component_eV_per_A=str(force_max),
                magnetization=moments,elapsed_seconds=elapsed[0],iterations=int(final[1]),
                scf_delta_e=final[3],scf_delta_eps=final[4],species=atoms)


def reject_fatal(text):
    require(not re.search(r'(?i)\b(?:fatal|nan|[+-]?inf(?:inity)?|segmentation fault|mpi_abort|'
                          r'ZBRENT: fatal|BRMIX: very serious|EDDDAV: call to ZHEGV failed|'
                          r'Error EDDDAV|internal error|VERY BAD NEWS|I REFUSE TO CONTINUE|'
                          r'electronic self-consistency was not achieved)\b|^\s*ERROR\s*:',text,re.M),
            'PILOT_FATAL')


def references(roots,plan,species_hint):
    """Search only operator-selected research subtrees. Retain exact-input matches."""
    matches,issues = [],[]
    visited = set()
    for root in roots:
        root = safe_path(root)
        require(root.is_dir() and root != Path('/'),'PILOT_REFERENCE_ROOT')
        def failed(exc):
            issues.append(dict(path=str(exc.filename),issue=type(exc).__name__))
        for folder,dirs,names in os.walk(root,onerror=failed,followlinks=False):
            dirs.sort()
            path = Path(folder)
            if path in visited or path == Path(plan['cwd']):
                dirs.clear()
                continue
            if len(visited) >= 10000:
                issues.append(dict(path=folder,issue='SCAN_LIMIT'))
                break
            visited.add(path)
            if not {'OUTCAR','OSZICAR','vasprun.xml',*plan['inputs']} <= set(names):
                continue
            try:
                for name in ('INCAR','POSCAR','KPOINTS','run.sh','POTCAR'):
                    inspect(path/name,expected=plan['inputs'][name])
                matches.append(dict(path=folder,inputs=plan['inputs'],**science_measurements(path,plan,species_hint)))
            except (InputError,OSError,ValueError,TypeError,AttributeError,KeyError) as exc:
                issues.append(dict(path=folder,issue=getattr(exc,'code',type(exc).__name__)))
    return dict(roots=list(map(str,roots)),directories=len(visited),matches=matches,issues=issues,
                status='REVIEW_REQUIRED' if matches else 'UNRESOLVED',tolerances=None)


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,TypeError,ValueError,KeyError) as exc:
        sys.exit('STOP '+str(exc))
