"""Versioned SGE fixture dialect. Unconfirmed local dialects cannot dispatch."""
import datetime
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from .models import CommandSpec
from ..errors import require,InputError
from ..provenance import canonical,digest

PENDING_STATES = {'qw','hqw','Eqw','Ehqw','Rq','Rqw','hRqw','EhRqw','h','E'}
ACTIVE = PENDING_STATES | {'r','dr','dt','t','s','S','T','Rr','Rt','Rs','RS','RT','d',
                           'ts','tS','tT','Rts','RtS','RtT'}



def client_env(profile):
    return dict(profile['sge_client_env'],LC_ALL='C',LANG='C')


def command(profile,kind,cwd,arguments):
    require(kind in ('qsub','qstat','qacct'),'COMMAND_FORBIDDEN',exit_code=2)
    exe=profile[kind+'_path']
    return CommandSpec(kind,exe,tuple([exe]+list(arguments)),str(cwd),tuple(sorted(client_env(profile).items())),
                       profile['qsub_timeout_seconds'] if kind=='qsub' else profile['query_timeout_seconds'],
                       1024*1024 if kind=='qsub' else 8*1024*1024)


def job_path_value(profile):
    """One literal -v assignment. Never expand HOME, variables or shell syntax."""
    parts = profile['job_path']
    require(isinstance(parts, list) and 1 <= len(parts) <= 64, 'JOB_PATH_INVALID', exit_code=4)
    for part in parts:
        require(isinstance(part, str) and re.fullmatch(r'/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]+', part)
                and not {'.', '..'}.intersection(part.split('/')), 'JOB_PATH_INVALID', exit_code=4)
    value = ':'.join(parts)
    require(len(value) <= 4096, 'JOB_PATH_INVALID', exit_code=4)
    return value


def build_qsub(profile,bundle_path,manifest_sha,token):
    require(re.fullmatch(r'[0-9a-f]{32}',token) is not None,'TOKEN_INVALID',exit_code=2)
    require(re.fullmatch(r'[0-9a-f]{64}',manifest_sha) is not None,'MANIFEST_INVALID',exit_code=2)
    require(profile.get('advance_reservation_policy', 'disabled') == 'disabled',
            'AR_SUBMISSION_FORBIDDEN', exit_code=4)
    variables = 'AI_CHEM_RUN_TOKEN='+token+',AI_CHEM_MANIFEST_SHA256='+manifest_sha
    if 'job_path' in profile:
        variables += ',PATH=' + job_path_value(profile)
    entry_options = ['-b','n','-S','/bin/bash']
    payload = ['./run.sh']
    output = 'vasp.stdout'
    if 'controlled_boundary' in profile:
        boundary = profile['controlled_boundary']
        require('job_path' in profile, 'BOUNDARY_PROFILE', exit_code=4)
        # Direct binary entry, with the same explicit scheduler resource request.
        entry_options = ['-b','y','-shell','n']
        payload = [boundary['entry']['path'], boundary['entry']['sha256'],
                   boundary['policy']['path'], boundary['policy']['sha256'], token, manifest_sha]
        if 'mode' not in boundary:
            output = str(Path(boundary['policy']['path']).with_name('boundary-measurement.' + token + '.log'))
    args=['-clear','-terse',*entry_options,'-r','n','-cwd','-hard','-q','all.q','-pe','mpi_32','32',
          '-N','ac_'+token,'-j','y','-o',output,'-v',variables]
    site=profile.get('site_options',{})
    for key,flag in (('project','-P'),('account','-A')):
        if site.get(key): args.extend([flag,site[key]])
    if site.get('walltime'): args.extend(['-l','h_rt='+site['walltime']])
    args.extend(payload)
    return command(profile,'qsub',bundle_path,args)


def command_digest(spec):
    return digest('command-v1',dict(argv=spec.argv,cwd=spec.cwd,env=spec.env))


def command_policy(profile,bundle):
    return command_digest(build_qsub(profile,bundle.path,bundle.manifest_sha256,'0'*32))


def parse_qsub(outcome):
    if outcome.spawn_status!='PROCESS_STARTED' or outcome.returncode!=0 or outcome.timed_out or outcome.output_overflow:
        return None
    data=outcome.stdout.strip(b' \t\r\n')
    return data.decode('ascii') if re.fullmatch(rb'[1-9][0-9]*',data) else None


def bounded_xml_root(data):
    require(len(data)<=8*1024*1024 and b'\x00' not in data and not re.search(rb'<!\s*(?:DOCTYPE|ENTITY)',data,re.I),'SGE_XML_UNSAFE',exit_code=4)
    try:
        data.decode('utf-8')
        parser=ET.XMLPullParser(events=('start','end')); root=None; depth=-1; count=0
        for offset in range(0,len(data),4096):
            parser.feed(data[offset:offset+4096])
            for event,node in parser.read_events():
                if event=='start':
                    depth+=1; count+=1
                    require(depth<=16 and count<=100000 and isinstance(node.tag,str) and '{' not in node.tag,'SGE_XML_UNSAFE',exit_code=4)
                    if root is None: root=node
                else: depth-=1
        parser.close()
    except (ET.ParseError,ValueError,UnicodeError): raise InputError('SGE_XML_INVALID',exit_code=4) from None
    require(root is not None and depth==-1,'SGE_XML_INVALID',exit_code=4)
    return root


def xml_root(data):
    root = bounded_xml_root(data)
    require(root.tag=='job_info' and (not root.attrib or root.attrib=={'version':'sge_xml_v1'}),'SGE_DIALECT_UNKNOWN',exit_code=4)
    return root


def upper_slots(raw):
    require(isinstance(raw,str) and re.fullmatch(r'[1-9][0-9]*(?:-[1-9][0-9]*)?',raw) is not None,'RESOURCE_UNKNOWN',exit_code=4)
    parts=[int(x) for x in raw.split('-')]
    require(parts[-1]>=parts[0] and parts[-1]<=1000000,'RESOURCE_UNKNOWN',exit_code=4)
    return parts[-1]


def reservation_fields(values, *, accounting=False):
    """Keep missing markers distinct from a confirmed non-AR observation."""
    keys = {'advance_reservation', 'advance_reservation_id', 'reservation_id', 'ar_id', 'arid', 'jb_ar', 'ar'}
    markers = set()
    for key, value in values.items():
        label = key.lower().replace(' ', '_')
        if label in keys:
            if accounting and label == 'arid' and value == 'undefined':
                value = '0'
            markers.add(value)
        elif 'advance_reserv' in label or label.startswith(('ar_', 'arid_', 'jb_ar_')):
            return {'ar_status': 'unknown'}
    if not markers:
        return {'ar_status': 'absent'}
    if markers == {'0'}:
        return {'ar_status': 'non_ar'}
    if len(markers) == 1:
        marker = markers.pop()
        if re.fullmatch(r'[1-9][0-9]*', marker):
            return {'ar_status': 'ar', 'ar_id': marker}
    return {'ar_status': 'unknown'}


def reservation_status(values):
    """Original status-only parser interface."""
    return reservation_fields(values)['ar_status']


def combined_ar_fields(*records):
    observations = {(r['ar_status'], r.get('ar_id')) for r in records if r['ar_status'] != 'absent'}
    if not observations:
        return {'ar_status': 'absent'}
    if len(observations) == 1:
        status, identifier = observations.pop()
        if status == 'ar' and identifier:
            return {'ar_status': 'ar', 'ar_id': identifier}
        if status == 'non_ar':
            return {'ar_status': 'non_ar'}
    return {'ar_status': 'unknown'}


def parse_qstat(data,owner,*,require_full_inventory=False):
    root=xml_root(data); jobs={}; retained=set()
    require(len(root)>0 and all(group.tag in ('queue_info','job_info') and not group.attrib for group in root),'SGE_DIALECT_UNKNOWN',exit_code=4)
    if require_full_inventory:
        require(sorted(group.tag for group in root) == ['job_info','queue_info'],
                'SNAPSHOT_INCOMPLETE', exit_code=4)
    require(all(node.tag=='job_list' for group in root for node in group),'SGE_DIALECT_UNKNOWN',exit_code=4)
    for group_tag,node in ((group.tag,node) for group in root for node in group):
        values={}
        for child in node:
            require(child.tag not in values,'SGE_XML_INVALID',exit_code=4)
            values[child.tag]=(child.text or '').strip()
        require(set(node.attrib) <= {'state'},'SGE_DIALECT_UNKNOWN',exit_code=4)
        category=node.get('state')
        require(category in (None,'running','pending','error','finished','zombie'),'SGE_DIALECT_UNKNOWN',exit_code=4)
        if category in ('finished','zombie'):
            # A retained record cannot release an intent. Conflicting live/terminal
            # classifications make this inventory unusable, including across rows.
            job_id=values.get('JB_job_number','')
            require(group_tag=='job_info' and re.fullmatch('[1-9][0-9]*',job_id)
                    and values.get('JB_owner')==owner and values.get('state') in ('','z','x')
                    and job_id not in jobs,'RESOURCE_UNKNOWN',exit_code=4)
            retained.add(job_id)
            continue
        require(values.get('JB_job_number') not in retained,'RESOURCE_UNKNOWN',exit_code=4)
        require(all(k in values for k in ('JB_job_number','JB_name','JB_owner','state','slots')),'RESOURCE_UNKNOWN',exit_code=4)
        require(re.fullmatch(r'[1-9][0-9]*',values['JB_job_number']) and values['JB_owner']==owner and values['state'] in ACTIVE,'RESOURCE_UNKNOWN',exit_code=4)
        require(not values.get('tasks'),'ARRAY_UNSUPPORTED',exit_code=4)
        slots=upper_slots(values['slots'])
        for key in ('requested_pe','pe_range'):
            if key in values:
                slots=max(slots,upper_slots(values[key]))
        job=dict(job_id=values['JB_job_number'],name=values['JB_name'],owner=owner,state=values['state'],slots=slots,**reservation_fields(values),
                 token=values['JB_name'][3:] if re.fullmatch(r'ac_[0-9a-f]{32}',values['JB_name']) else None)
        if job['job_id'] in jobs:
            previous=jobs[job['job_id']]
            require((previous['ar_status'],previous.get('ar_id'))==(job['ar_status'],job.get('ar_id')),'AR_STATUS_UNKNOWN',exit_code=4)
            require(all(previous[k]==job[k] for k in ('name','owner')),'RESOURCE_UNKNOWN',exit_code=4)
        if job['job_id'] in jobs: job['slots']=max(job['slots'],jobs[job['job_id']]['slots'])
        jobs[job['job_id']]=job
    return tuple(jobs.values())


def cluster_zone(name):
    """Only profile-approved names; never the process's implicit local zone."""
    require(name in ('UTC','Asia/Seoul'),'SGE_TIMEZONE_UNKNOWN',exit_code=4)
    if name=='UTC': return datetime.timezone.utc
    try: return ZoneInfo(name)
    except (ZoneInfoNotFoundError,ValueError,OSError):
        raise InputError('SGE_TIMEZONE_UNKNOWN',exit_code=4) from None


def timestamp(raw,cluster_timezone=None):
    zone=cluster_zone(cluster_timezone) if cluster_timezone is not None else None
    if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',raw):
        value=float(raw)
        require(math.isfinite(value),'SGE_TIME_UNKNOWN',exit_code=4)
        return value
    # OGE's LC_ALL=C asctime output. Hard-coded English tokens avoid strptime's
    # process locale, and a weekday check detects inconsistent/corrupt dates.
    weekdays=('Mon','Tue','Wed','Thu','Fri','Sat','Sun')
    months=('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')
    match=re.fullmatch(r'(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) ([ 0-9][0-9]) ([0-9]{2}):([0-9]{2}):([0-9]{2}) ([0-9]{4})',raw)
    if match:
        require(zone is not None,'SGE_TIMEZONE_UNKNOWN',exit_code=4)
        try:
            naive=datetime.datetime(int(match[7]),months.index(match[2])+1,int(match[3]),int(match[4]),int(match[5]),int(match[6]))
        except ValueError: raise InputError('SGE_TIME_UNKNOWN',exit_code=4) from None
        require(weekdays[naive.weekday()]==match[1],'SGE_TIME_UNKNOWN',exit_code=4)
        # Round-trip both folds. A gap has no valid instant; a fold has two.
        instants=set()
        try:
            for fold in (0,1):
                aware=naive.replace(tzinfo=zone,fold=fold)
                utc=aware.astimezone(datetime.timezone.utc)
                if utc.astimezone(zone).replace(tzinfo=None)==naive: instants.add(utc.timestamp())
        except (ValueError,OverflowError): raise InputError('SGE_TIME_UNKNOWN',exit_code=4) from None
        require(len(instants)==1,'SGE_TIME_AMBIGUOUS',exit_code=4)
        return instants.pop()
    try:
        value=datetime.datetime.fromisoformat(raw.replace('Z','+00:00'))
        require(value.tzinfo is not None,'SGE_TIME_UNKNOWN',exit_code=4)
        return value.timestamp()
    except ValueError: raise InputError('SGE_TIME_UNKNOWN',exit_code=4) from None


def fields(data):
    require(len(data)<=8*1024*1024,'SGE_OUTPUT_LIMIT',exit_code=4)
    try: text=data.decode('utf-8')
    except UnicodeError: raise InputError('SGE_TEXT_INVALID',exit_code=4) from None
    require(re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]',text) is None,'SGE_TEXT_INVALID',exit_code=4)
    result={}
    for line in text.splitlines():
        if not line.strip() or set(line.strip())=={'='}: continue
        # A colon key consists of identifier words, never numeric words such as
        # a date's day/hour. Keep qstat compound keys (parallel environment,
        # hard resource_list, scheduling info, ...); dates stay value data.
        text_line=line.strip()
        match=re.fullmatch(r'([A-Za-z_][A-Za-z0-9_]*(?: [A-Za-z_][A-Za-z0-9_]*)*):[ \t]*(.*)',text_line)
        if match is None:
            # Noncanonical spacing before a key colon is ambiguous.
            require(re.match(r'[A-Za-z_][A-Za-z0-9_]*(?:[ \t]+[A-Za-z_][A-Za-z0-9_]*)*[ \t]*:',text_line) is None,'SGE_TEXT_INVALID',exit_code=4)
            match=re.fullmatch(r'([A-Za-z_][A-Za-z0-9_]*)[ \t]+(.*)',text_line)
        require(match is not None,'SGE_TEXT_INVALID',exit_code=4)
        key=match[1].strip(); require(key not in result,'SGE_TEXT_INVALID',exit_code=4); result[key]=match[2].strip()
    return result


def parse_detail(data,cluster_timezone=None):
    f=fields(data)
    required={'job_number','job_name','owner','sge_o_workdir','env_list','submission_time','parallel environment'}
    require(required<=set(f),'SGE_DETAIL_INCOMPLETE',exit_code=4)
    pe=re.fullmatch(r'(\S+)\s+range:\s*(\S+)',f['parallel environment'])
    require(pe is not None and re.fullmatch(r'[1-9][0-9]*',f['job_number']),'SGE_DETAIL_INCOMPLETE',exit_code=4)
    environment={}
    for pair in ([] if f['env_list'] == 'NONE' else f['env_list'].split(',')):
        require('=' in pair,'SGE_DETAIL_INCOMPLETE',exit_code=4)
        key,value=pair.split('=',1); require(key not in environment,'SGE_DETAIL_INCOMPLETE',exit_code=4); environment[key]=value
    return dict(job_id=f['job_number'],name=f['job_name'],owner=f['owner'],cwd=f['sge_o_workdir'],
        token=environment.get('AI_CHEM_RUN_TOKEN'),manifest=environment.get('AI_CHEM_MANIFEST_SHA256'),
        **reservation_fields(f),pe=pe[1],slots=upper_slots(pe[2]),qsub_time=timestamp(f['submission_time'],cluster_timezone),terminal=False)


def parse_accounting(data,cluster_timezone=None):
    if not data.strip(): return ()
    chunks=re.split(rb'(?m)^=+\s*$',data); jobs={}
    for chunk in chunks:
        if not chunk.strip(): continue
        f=fields(chunk)
        require({'jobnumber','jobname','owner','qsub_time','slots','granted_pe'}<=set(f),'SGE_ACCOUNTING_INCOMPLETE',exit_code=4)
        require(re.fullmatch(r'[1-9][0-9]*',f['jobnumber']),'SGE_ACCOUNTING_INCOMPLETE',exit_code=4)
        record=dict(job_id=f['jobnumber'],name=f['jobname'],owner=f['owner'],qsub_time=timestamp(f['qsub_time'],cluster_timezone),
                    slots=upper_slots(f['slots']),pe=f['granted_pe'],terminal=True,
                    **reservation_fields(f,accounting=True))
        key=(record['job_id'],record['name'],record['owner'],record['qsub_time'])
        require(f.get('taskid','undefined') in ('undefined','NONE','0'),'ARRAY_UNSUPPORTED',exit_code=4)
        # OGE 6.2u7 omits pe_taskid for its single summary/master record.
        # Absence is not a PE task; explicit task rows still require a master.
        master=f.get('pe_taskid','NONE') in ('NONE','undefined','0')
        if key not in jobs: jobs[key]=[]
        jobs[key].append((master,record))
    result=[]
    for entries in jobs.values():
        masters=[record for master,record in entries if master]
        require(masters and all(record==masters[0] for record in masters),'SGE_ACCOUNTING_INCOMPLETE',exit_code=4)
        master = masters[0]
        observation = combined_ar_fields(*(r for _, r in entries))
        # A task row alone cannot certify an unmarked master as non-AR.
        if observation['ar_status'] != 'non_ar' or master['ar_status'] == 'non_ar':
            master.pop('ar_id', None)
            master.update(observation)
        result.append(master)
    return tuple(result)
