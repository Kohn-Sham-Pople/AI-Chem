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
PREC_NAMES = {v.lower():v for v in ('Low','Medium','High','Normal','Accurate','Single')}


def output_equal(name,requested,observed):
    """VASP print conventions belong here, outside the input/protocol validator."""
    from ai_chem_input.incar import number
    from ai_chem_input.validators import semantic_equal

    if name in ('EMIN','EMAX','PSTRESS','IVDW'):
        return number(requested)==number(observed)
    if name in ('LVDW','LUSE_VDW'):
        from ai_chem_input.incar import boolean
        return boolean(requested)==boolean(observed)
    if name=='PREC':
        return requested.lower() in PREC_NAMES and requested.lower()==observed.lower()
    return semantic_equal(name,requested,observed)


def outcar_version(text,xml_version):
    """Read a single VASP header. Build metadata is separate from the version identifier."""
    import pilot_xml

    headers = re.finditer(r'^[ \t]*vasp\.[^\n]*',text,re.M|re.I)
    header = next(headers,None)
    require(header and next(headers,None) is None,'PILOT_OUTCAR_VERSION')
    line = header[0].strip()
    match = re.fullmatch(r'(?i:vasp)\.(\S+)(?:[ \t]+\(build[ \t]+[A-Za-z]{3}[ \t]+[0-9]{1,2}'
                         r'[ \t]+[0-9]{4}[ \t]+[0-9]{2}:[0-9]{2}:[0-9]{2}\)[ \t]+complex)?',line)
    require(match and match[1] in pilot_xml.VASP_VERSIONS,'PILOT_OUTCAR_VERSION')
    require(match[1]==xml_version,'PILOT_VERSION_MISMATCH')
    return line


def precision_review(requested,data,text):
    """Compare each effective scalar with the full INCAR setting after both version checks."""
    import pilot_xml

    echo = data['incar'].get('PREC')
    require(echo is not None and output_equal('PREC',requested,echo.strip()),'PILOT_INCAR_ECHO','PREC')
    expected = PREC_NAMES[requested.lower()]

    def effective(raw,code):
        token = raw.strip()
        # Only the effective XML and OUTCAR fields use this six-character spelling.
        if token=='accura' and data['version'] in pilot_xml.VASP_VERSIONS:
            normalized = 'Accurate'
        else:
            normalized = PREC_NAMES.get(token.lower())
        require(normalized==expected,code,'PREC')
        return dict(raw=raw,normalized=normalized)

    parameters = [effective(v,'PILOT_EFFECTIVE_METHOD') for v in data['effective'].get('PREC',[])]
    require(parameters,'PILOT_EFFECTIVE_METHOD','PREC')
    outcar = []
    for row in re.finditer(r'^[ \t]*PREC\b[^\n]*',text,re.I|re.M):
        # The legacy legend lists other modes. Only the assignment supplies the value.
        match = re.fullmatch(r'PREC[ \t]*=[ \t]*([A-Za-z]+)(?:[ \t]+(?:precision of the calculation|'
                             r'normal[ \t]+or[ \t]+accurate[ \t]*\([ \t]*medium[ \t]*,[ \t]*high'
                             r'[ \t]+low[ \t]+for[ \t]+compatibility[ \t]*\)))?',
                             row[0].strip(),re.I|re.ASCII)
        require(match and len(outcar)<1024,'PILOT_OUTCAR_PREC_FORMAT')
        outcar.append(effective(match[1],'PILOT_OUTCAR_METHOD'))
    require(outcar,'PILOT_OUTCAR_PREC_MISSING')
    return dict(incar=dict(raw=requested,normalized=expected),xml_incar=dict(raw=echo,normalized=expected),
                xml_parameters=parameters,outcar=outcar)


# Require one complete distribution from a single output. Cross-check every
# repeated or partial report in either source against the same 32-rank layout.
DISTRIBUTION = dict(total_ranks=32,ranks_per_kpoint=32,kpoint_groups=1,ranks_per_band=8,band_groups=4)
DISTRIBUTION_LINES = (
    (r'running[ \t]+on\b',r'running\s+on\s+(\d+)\s+total\s+cores?',('total_ranks',)),
    (r'distrk\b',r'distrk[ \t]*:\s*each\s+k-point\s+on\s+(\d+)\s+cores?\s*,\s*(\d+)\s+groups?',
     ('ranks_per_kpoint','kpoint_groups')),
    (r'distr\b',r'distr[ \t]*:\s*one\s+band\s+on\s+(?:NCORES_PER_BAND[ \t]*=[ \t]*)?'
     r'(\d+)\s+cores?\s*,\s*(\d+)\s+groups?',
     ('ranks_per_band','band_groups')),
)


def parallel_review(tags,data,outputs):
    from ai_chem_input.incar import number
    import pilot_xml

    seen = {}
    assignments = {}
    keys_pattern = '|'.join(sorted(pilot_xml.PARALLEL))
    assignment = re.compile(r'\b('+keys_pattern+r')[ \t]*=[ \t]*([^ \t,;\r\n]*)',re.I)
    parameter_line = re.compile(r'^[ \t]*(?:'+keys_pattern+r')[ \t]*=[^\n]*',re.I|re.M)
    for source,text in outputs.items():
        observed = {}
        # Match actual distribution headers and parameter assignments, not
        # boxed VASP tuning advice containing examples such as NCORE = 2.
        # A misspelled header must not disappear behind a second valid source.
        for row in re.finditer(r'^[ \t]*(distr\w*)[ \t]*:[ \t]*(?:one[ \t]+band|each[ \t]+k-point)\b',
                               text,re.M|re.I):
            require(row[1].lower() in ('distr','distrk'),'PILOT_DISTRIBUTION_FORMAT',source)
        for header,pattern,keys in DISTRIBUTION_LINES:
            for row in re.finditer(r'^[ \t]*(?:'+header+r')[^\n]*',text,re.M|re.I):
                match = re.fullmatch(pattern,row[0].strip(),re.I)
                require(match,'PILOT_DISTRIBUTION_FORMAT',source+'/'+keys[0])
                for key,value in zip(keys,match.groups()):
                    require(number(value)==DISTRIBUTION[key],'PILOT_DISTRIBUTION',source+'/'+key)
                    observed[key] = int(value)
        if observed:
            seen[source] = observed
        for line in parameter_line.finditer(text):
            for row in assignment.finditer(line[0]):
                key = row[1].upper()
                prior = assignments.setdefault(source,{}).setdefault(key,row[2])
                require(number(prior)==number(row[2]),'PILOT_PARALLEL_CONFLICT',source+'/'+key)
    complete = [source for source,layout in seen.items() if layout==DISTRIBUTION]
    require(complete,'PILOT_DISTRIBUTION_MISSING')
    layout = seen[complete[0]]
    expected = dict(NPAR=layout['band_groups'],NCORE=layout['ranks_per_band'],KPAR=layout['kpoint_groups'],
                    NCORES_PER_BAND=layout['ranks_per_band'],NCORES_PER_KPOINT=layout['ranks_per_kpoint'])
    require(expected['NPAR']*expected['NCORE']==layout['ranks_per_kpoint'] and
            layout['ranks_per_kpoint']*expected['KPAR']==layout['total_ranks'],'PILOT_PARALLEL_LAYOUT')
    sources = {'INCAR':tags,'xml_incar':data['incar'],**assignments}
    for source,values in sources.items():
        for key in values.keys() & pilot_xml.PARALLEL:
            require(number(values[key])==expected[key],'PILOT_PARALLEL_CONFLICT',source+'/'+key)
    for key in data['effective'].keys() & pilot_xml.PARALLEL:
        require(all(number(v)==expected[key] for v in data['effective'][key]),
                'PILOT_PARALLEL_CONFLICT','xml_parameters/'+key)
    return dict(npar_verification='EFFECTIVE_RUNTIME',npar_xml_incar=data['incar'].get('NPAR'),
                distribution=seen,complete_sources=complete,assignments=assignments,
                npar=expected['NPAR'],ncore=expected['NCORE'],kpar=expected['KPAR'])


def final_outcar_energy(text,step):
    """Use the last electronic iteration and its repeated static summary only."""
    import pilot_xml

    start = 0
    for marker in re.finditer(r'^[ \t-]*Iteration[ \t]+(\d+)\([ \t]*(\d+)\)',text,re.M):
        start = marker.end()
        iteration = (int(marker[1]),int(marker[2]))
    if start:
        require(iteration==(1,step),'PILOT_OUTCAR_ITERATION')
    lines = re.compile(r'^[ \t]*(?:(?:entropy[ \t]+T\*S[ \t]+)?EENTRO\b|free[ \t]+energy[ \t]+TOTEN\b|'
                       r'energy[ \t]+without[ \t]+entropy\b|energy[ \t]*\(sigma)[^\n]*',re.M|re.I)
    fields = dict(entropy=[],free=[],without_entropy=[],zero=[])
    for row in lines.finditer(text,start):
        line = ' '.join(row[0].split())
        match = re.fullmatch(r'(?:entropy T\*S )?EENTRO *= *(\S+)(?: eV)?',line,re.I)
        if match:
            fields['entropy'].append(match[1])
            continue
        match = re.fullmatch(r'free energy TOTEN *= *(\S+)(?: eV)?',line,re.I)
        if match:
            fields['free'].append(match[1])
            continue
        match = re.fullmatch(r'(?:energy without entropy *= *(\S+)(?: eV)? *)?'
                             r'(?:energy *\(sigma *-> *0\) *= *(\S+)(?: eV)?)?',line,re.I)
        require(match,'PILOT_OUTCAR_ENERGY_FORMAT')
        if match[1]:
            fields['without_entropy'].append(match[1])
        if match[2]:
            fields['zero'].append(match[2])
    require(len(fields['entropy'])==1 and len(fields['free'])==len(fields['without_entropy'])
            ==len(fields['zero']) and fields['free'],'PILOT_OUTCAR_ENERGY')
    for values in fields.values():
        pilot_xml.consistent('PILOT_OUTCAR_ENERGY',*values)
    return fields


def outcar_method(text):
    """Collect repeated assignments, including controls after other fields."""
    import pilot_xml

    keys = '|'.join(sorted(pilot_xml.ENERGY_METHOD))
    fields = {}
    # Only parameter rows can supply effective settings. In particular, a
    # quoted example in a VASP warning cannot supply a missing LUSE_VDW.
    rows = re.compile(r'^[ \t]*(?:(?:'+keys+r')\b|[A-Za-z]\w*[ \t]*=)[^\n]*',re.M|re.I)
    assignment = re.compile(r'\b('+keys+r')\b[ \t]*([=:])[ \t]*([^ \t,;\r\n]*)',re.I)
    for row in rows.finditer(text):
        require(re.match(r'[ \t]*\w+[ \t]*=',row[0]),'PILOT_ENERGY_METHOD_FORMAT')
        for item in assignment.finditer(row[0]):
            key = item[1].upper()
            require(item[2]=='=' and item[3] and len(fields.get(key,[]))<1024,'PILOT_ENERGY_METHOD_FORMAT',key)
            fields.setdefault(key,[]).append(item[3])
    return fields


def dispersion_review(tags,data,text,outcar):
    """A missing switch cannot override a positive flag or a measured correction."""
    from ai_chem_input.incar import boolean, number
    import pilot_xml

    for key in ('IVDW','LVDW','LUSE_VDW'):
        values = data['effective'].get(key,[])+outcar.get(key,[])
        values.extend(src[key] for src in (tags,data['incar']) if key in src)
        for value in values:
            disabled = re.fullmatch(r'[+-]?0+',value) if key=='IVDW' else not boolean(value)
            require(disabled,'PILOT_ENERGY_METHOD',key)

    records = []
    def record(source,key,value):
        require(len(records)<1024 and number(value)==0,'PILOT_DISPERSION_ENERGY',source+'/'+key)
        records.append(dict(source=source,field=key,raw=value))

    blocks = [('incar',tags),('xml_incar',data['incar']),('calculation',data['energies'])]
    blocks.extend(('scstep/'+str(i),step) for i,step in enumerate(data['steps'],1))
    for source,block in blocks:
        for key,value in block.items():
            if key.upper() in pilot_xml.DISPERSION_ENERGY:
                record(source,key,value)
    for key in sorted(pilot_xml.DISPERSION_ENERGY):
        for value in data['effective'].get(key,[]):
            record('xml_parameters',key,value)
    names = '|'.join(sorted(pilot_xml.DISPERSION_ENERGY))
    for row in re.finditer(r'\b('+names+r'|(?:dispersion|vdW)[ \t]+energy)\b[^\n]*',text,re.I):
        value = re.fullmatch(r'[ \t]*(?:\([^()\n]*\)[ \t]*)?[=:][ \t]*(\S+)(?:[ \t]+eV)?[ \t\r]*',
                             row[0][len(row[1]):],re.I)
        require(value,'PILOT_DISPERSION_ENERGY_FORMAT',row[1])
        record('OUTCAR',row[1],value[1])
    return records


def legacy_method(tags,data,outcar,plan):
    """Resolve only IVDW by default, after checking the other effective controls."""
    from ai_chem_input.incar import boolean, number
    import pilot_xml

    expected = dict(ISMEAR=-5,SIGMA=number('0.2'),PSTRESS=0,LUSE_VDW=False)
    missing = [key for key in expected if not (data['effective'].get(key) or outcar.get(key))]
    require(not missing,'PILOT_ENERGY_METHOD_MISSING',','.join(missing))
    for key,wanted in expected.items():
        values = data['effective'].get(key,[])+outcar.get(key,[])
        values.extend(src[key] for src in (tags,data['incar']) if key in src)
        parse = boolean if key=='LUSE_VDW' else number
        require(all(parse(v)==wanted for v in values),'PILOT_ENERGY_METHOD',key)

    raw = {key:dict(incar=tags.get(key),xml_incar=data['incar'].get(key),
                    xml_parameters=data['effective'].get(key,[]),outcar=outcar.get(key,[]))
           for key in ('IVDW','LVDW','LUSE_VDW')}
    ivdw = raw['IVDW']
    resolution = dict(value=0,raw=raw)
    if ivdw['xml_parameters'] or ivdw['outcar']:
        resolution['source'] = 'OBSERVED'
    else:
        # The XML echo alone cannot exclude an explicit setting. The caller
        # checks the parsed bytes against both the candidate pin and protocol.
        require(ivdw['incar'] is None and ivdw['xml_incar'] is None,'PILOT_ENERGY_METHOD_MISSING','IVDW')
        identity = plan.get('identity',{})
        require(data['version'] in ('5.4.4','5.4.4.18Apr17-6-g9f103f2a35') and
                plan.get('mode')==MODE and identity.get('calculation_id')=='ac13_d_fm01'
                and identity.get('stage_id')=='s01_e6','PILOT_IVDW_DEFAULT_SCOPE')
        resolution.update(source='DOCUMENTED_DEFAULT',basis=dict(
            reference='https://vasp.at/wiki/IVDW',version=data['version'],
            incar_sha256=plan['inputs']['INCAR']['sha256'],protocol_matches_incar=True,
            rule='IVDW omitted, no enabled LVDW, effective LUSE_VDW false and no conflicting dispersion energy'))
    return dict(xml_parameters={k:v for k,v in data['effective'].items() if k in pilot_xml.ENERGY_METHOD},
                outcar=outcar,ivdw=resolution)


def energy_review(tags,data,text,final,summary,plan):
    """Resolve physical fields only after checking the converged independent prints."""
    from ai_chem_input.incar import number
    import pilot_xml

    calc,scf = data['energies'],data['steps'][-1]
    out = final_outcar_energy(text,len(data['steps']))
    free = [calc['e_fr_energy'],scf['e_fr_energy'],summary[1],final[2],*out['free']]
    zero = [scf['e_0_energy'],summary[2],*out['zero']]
    without = [scf['e_wo_entrp'],*out['without_entropy']]
    pilot_xml.consistent('PILOT_TOTAL_ENERGY',*free)
    pilot_xml.consistent('PILOT_ZERO_ENERGY',*zero)
    pilot_xml.consistent('PILOT_WITHOUT_ENTROPY',*without)
    require('eentropy' in scf,'PILOT_ENTROPY_MISSING')
    entropy = [scf['eentropy'],*out['entropy']]
    if 'eentropy' in calc:
        entropy.append(calc['eentropy'])
    pilot_xml.consistent('PILOT_ENTROPY',*entropy)

    outcar = outcar_method(text)
    dispersion = dispersion_review(tags,data,text,outcar)
    rule = dict(name='XML_NAMED_FIELDS',version=data['version'])
    if number(calc['e_0_energy'])==0 and number(scf['e_0_energy'])!=0:
        # VASP forum p=19242. Only the observed zero-entropy tetrahedron
        # case is supported. Do not extrapolate a different smearing method.
        require(data['version'] in pilot_xml.VASP_VERSIONS and final[0].lstrip().startswith('DAV:'),
                'PILOT_LEGACY_SCOPE')
        method = legacy_method(tags,data,outcar,plan)
        require(all(number(v)==0 for v in entropy),'PILOT_LEGACY_ENTROPY')
        require(all(number(v)!=0 for v in zero+without+free),'PILOT_LEGACY_AMBIGUOUS')
        pilot_xml.consistent('PILOT_LEGACY_ENERGY',calc['e_wo_entrp'],*zero,*without,*free)
        rule = dict(name='VASP_544_STATIC_ZERO_ENTROPY',version=data['version'],method=method,
                    calculation_fields=dict(e_fr_energy='free',e_wo_entrp='zero',e_0_energy='entropy'))
    else:
        pilot_xml.consistent('PILOT_ZERO_ENERGY',calc['e_0_energy'],*zero)
        pilot_xml.consistent('PILOT_WITHOUT_ENTROPY',calc['e_wo_entrp'],*without)

    rule['dispersion_energy_records'] = dispersion
    return dict(energy_interpretation=rule,xml_calculation_eV=calc,final_scf_eV=scf,
                energies_eV={k:scf[k] for k in pilot_xml.REQUIRED},
                printed_energies_eV=dict(outcar=out['free'][-1],outcar_records=out,
                                         oszicar_free=summary[1],oszicar_zero=summary[2]))


def science_measurements(root,plan,species_hint,joined=None):
    from ai_chem_input.incar import array, boolean, number, parse_incar
    from ai_chem_input.poscar import parse_poscar
    import pilot_xml

    runtime = {}
    if joined is not None:
        runtime['joined.log'] = joined.decode('ascii','replace')
        reject_fatal(runtime['joined.log'])
    root = safe_path(root)
    for name,pin_data in plan['inputs'].items():
        inspect(root/name,expected=pin_data)
    incar = read_small(root/'INCAR')
    require(plan['inputs'].get('INCAR',{}).get('sha256')==sha256(incar),'PILOT_INCAR_PIN')
    tags = parse_incar(incar).tags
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
    data = pilot_xml.parse(xml)
    xml_pin = data['pin']
    require(data['species'] == expected,'PILOT_SPECIES')
    echoes = data['incar']
    for name,value in tags.items():
        if name=='NPAR' and name not in echoes:
            continue  # Mandatory runtime verification below, even if an echo exists.
        if name not in ('SYSTEM','PREC'):  # PREC requires a three-source review below.
            require(name in echoes and output_equal(name,value,echoes[name]),'PILOT_INCAR_ECHO',name)
    require(data['effective'].get('EDIFF'),'PILOT_EFFECTIVE_EDIFF')
    for name,values in data['effective'].items():
        if name in tags and name!='PREC':
            require(all(output_equal(name,tags[name],v) for v in values),'PILOT_EFFECTIVE_METHOD',name)
    forces = data['forces']
    require(len(forces) == len(atoms) and all(len(row)==3 for row in forces),'PILOT_FORCES')
    force_max = max(abs(number(v)) for row in forces for v in row)
    out = read_small(root/'OUTCAR',256*1024*1024)
    osz = read_small(root/'OSZICAR',32*1024*1024)
    text = out.decode('ascii','replace')
    evidence = dict(xml_generator=data['generator'],outcar_header=outcar_version(text,data['version']))
    if 'PREC' in tags or 'PREC' in echoes or 'PREC' in data['effective']:
        require('PREC' in tags,'PILOT_METHOD','PREC')
        evidence['prec'] = precision_review(tags['PREC'],data,text)
    if data['lasph']:
        values = re.findall(r'^[ \t]*LASPH[ \t]*=[ \t]*([^ \t,;\r\n]*)',text,re.I|re.M)
        logical = data['lasph'][0]['logical']
        require(all(boolean(v)==logical for v in values+data['effective'].get('LASPH',[])),
                'PILOT_LASPH_CONFLICT')
        evidence['lasph'] = dict(count=len(data['lasph']),records=data['lasph'],outcar=values)
    if 'NPAR' in tags:
        evidence['parallelization'] = parallel_review(tags,data,{'OUTCAR':text,**runtime})
        if joined is not None:
            evidence['joined_sha256'] = sha256(joined)
    steps = osz.decode('ascii','replace').strip().splitlines()
    reject_fatal(text+'\n'+'\n'.join(steps))
    require(re.search(r'\bNIONS\s*=\s*'+str(len(atoms))+r'\b',text) and
            'General timing and accounting' in text,'PILOT_OUTCAR')
    elapsed = re.findall(r'Elapsed time \(sec\):\s*(\S+)',text)
    require(len(elapsed)==1 and number(elapsed[0]) > 0,'PILOT_ELAPSED')
    require(re.search(r'aborting loop because EDIFF is reached',text,re.I)
            and len(steps)>=2 and re.match(r'^\s*1\s+F=',steps[-1]),'PILOT_SCF')
    final = re.fullmatch(r'\s*[A-Z0-9_-]+:\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+.*',steps[-2])
    iterations = re.findall(r'^\s*[A-Z0-9_-]+:\s+(\d+)\s+',osz.decode('ascii','replace'),re.M)
    require(list(map(int,iterations))==list(range(1,len(data['steps'])+1)),'PILOT_SCF_SEQUENCE')
    require(final and int(final[1]) == len(data['steps']) > 0
            and abs(number(final[3])) < number(tags['EDIFF']) and abs(number(final[4])) < number(tags['EDIFF']),
            'PILOT_SCF')
    number(final[2])
    summary = re.fullmatch(r'\s*1\s+F=\s*(\S+)\s+E0=\s*(\S+)\s+d E\s*=\s*(\S+)\s+mag=\s*(.+)$',steps[-1])
    require(summary,'PILOT_MAGNETISM')
    for v in summary.groups()[:3]:
        number(v)
    evidence.update(energy_review(tags,data,text,final,summary,plan))
    moments = [str(number(v)) for v in summary[4].split()]
    require(len(moments)==dimensions,'PILOT_MAGNETISM')
    for name,pin_data in plan['inputs'].items():
        inspect(root/name,expected=pin_data)
    return dict(outputs={'vasprun.xml':xml_pin,'OUTCAR':dict(sha256=sha256(out),size_bytes=len(out)),
                         'OSZICAR':dict(sha256=sha256(osz),size_bytes=len(osz))},
                xml_complete=True,vasp_version=data['version'],incar_consistent=True,
                effective_echoes=data['effective'],scf_converged=True,
                final_algorithm=steps[-2].split(':')[0].strip(),
                final_iteration_energy_eV=final[2],force_vectors_eV_per_A=forces,
                max_abs_force_component_eV_per_A=str(force_max),
                magnetization=moments,elapsed_seconds=elapsed[0],iterations=int(final[1]),
                scf_delta_e=final[3],scf_delta_eps=final[4],species=atoms,**evidence)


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
