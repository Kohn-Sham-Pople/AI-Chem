"""Collect private read-only qstat observations. No submission, state store or approval writer."""
import argparse
import json
from pathlib import Path
import tempfile

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import inspect, read_small, safe_path, write_new
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.admission import (check_inventory_defaults, inventory_args,
                                                qstat_defaults, successful)
from ai_chem_input.submission.evidence import SELECTORS, VIEW_LABELS, inventory_witness, pending_range_witness, range_witness
from ai_chem_input.submission.models import checked
from ai_chem_input.submission.preflight import validate_config_settings, verify_runtime_identity
from ai_chem_input.submission.runner import BoundedRunner
from ai_chem_input.submission.sge import PENDING_STATES, command, parse_detail, parse_qstat


def pin(path, raw):
    return dict(path=str(path), sha256=sha256(raw))


def collect(config, output_parent, prior_dirs, pairs, state_reference):
    doc = loads(read_small(config))
    p = doc['profile']
    checked(doc, 'draft_config' if p['approval']['reviewer'] is None else 'config')
    validate_config_settings(p)
    verify_runtime_identity(p)
    require(Path(p['qstat_path']).name == 'qstat', 'CLIENT_UNAVAILABLE')
    owner = p['expected_owner']['name']
    runner = BoundedRunner(p)
    directory = Path(tempfile.mkdtemp(prefix='admission-', dir=safe_path(output_parent)))
    print('Evidence directory', directory, flush=True)
    report = {'issues':[], 'views':{}, 'prior_records':[], 'pending_requests':[], 'approval_status':'PENDING'}
    capture = dict(scope=dict(owner=owner,cluster_id=p['cluster_id'],cluster_epoch=p['cluster_epoch'],
                              qstat=p['qstat_path']), views={}, pending_range=None)

    def save(name, raw):
        dest = directory/name
        write_new(dest,raw)
        return pin(dest,raw)

    def query(name, args):
        spec = command(p,'qstat',directory,args)
        outcome = runner.query(spec)
        meta = dict(argv=list(spec.argv), started_at=outcome.started_at, finished_at=outcome.finished_at,
                    returncode=outcome.returncode, spawn_status=outcome.spawn_status, timed_out=outcome.timed_out,
                    output_overflow=outcome.output_overflow, stdout=save(name+'.stdout',outcome.stdout),
                    stderr=save(name+'.stderr',outcome.stderr),
                    ok=successful(outcome) and not outcome.stderr.strip())
        save(name+'.command.json',canonical(meta))
        return meta,outcome.stdout

    def witness(xml_path, detail_path):
        xml, detail = read_small(xml_path,8<<20), read_small(detail_path,8<<20)
        result = pending_range_witness(xml,detail,p)
        report['pending_requests'].append(dict(xml=str(xml_path),detail=str(detail_path),**result))
        if capture['pending_range'] is None:
            capture['pending_range'] = dict(xml=pin(xml_path,xml),detail=pin(detail_path,detail))

    # Record provenance of the installed client plus the unfiltered local manual when present.
    capture['qstat_sha256'] = inspect(Path(p['qstat_path']).resolve(strict=True))['sha256']
    report['client_sha256'] = capture['qstat_sha256']
    defaults = qstat_defaults(p)
    capture['defaults'] = {path:None if data is None else save('defaults-'+str(i),data)
                           for i,(path,data) in enumerate(defaults.items())}
    try:
        check_inventory_defaults(defaults)
    except InputError as error:
        report['issues'].append(error.code)
    manual = Path(p['sge_client_env']['SGE_ROOT'])/'man/man1/qstat.1'
    for path in ([state_reference] if state_reference else (manual,Path(str(manual)+'.gz'))):
        if path.is_file():
            raw_manual = read_small(path.resolve(strict=True),8<<20)
            capture['state_reference'] = save('state-reference'+path.suffix,raw_manual)
            report['state_reference_source'] = pin(path,raw_manual)
            break
    jobs = ()
    require(p['max_queries'] >= len(SELECTORS)+2,'QUERY_LIMIT')
    capture['help'], _ = query('help',['-help'])
    for label in VIEW_LABELS:
        args = ['-xml','-u',owner] if label=='default' else inventory_args(owner,label)
        meta, raw = query('view-'+label,args)
        capture['views'][label] = meta
        try:
            require(meta['ok'],'OBSERVATION_UNKNOWN')
            rows = parse_qstat(raw,owner,require_full_inventory=True)
            report['views'][label] = [{'job_id':r['job_id'],'state':r['state'],'xml_slots':r['slots']} for r in rows]
            if label=='a':
                jobs = rows
        except InputError as error:
            report['issues'].append(label+' '+error.code)

    pending = [j for j in jobs if j['state'] in PENDING_STATES]
    for job in pending[:p['max_queries']-len(SELECTORS)-2]:
        meta, _ = query('detail-'+job['job_id'],['-j',job['job_id']])
        try:
            require(meta['ok'],'OBSERVATION_UNKNOWN')
            witness(directory/'view-a.stdout',Path(meta['stdout']['path']))
        except InputError as error:
            report['pending_requests'].append(dict(job_id=job['job_id'],issue=error.code))
    if len(pending)>p['max_queries']-len(SELECTORS)-2:
        report['issues'].append('QUERY_LIMIT')

    # Only operator-selected raw scheduler captures. Keep original paths and bytes.
    for folder in prior_dirs:
        xmls, details = [], {}
        try:
            paths = sorted(safe_path(folder).iterdir())
        except (InputError,OSError) as error:
            report['prior_records'].append(dict(path=str(folder),issue=getattr(error,'code','CAPTURE_UNAVAILABLE')))
            continue
        for path in paths:
            if (not path.is_file() or path.is_symlink() or path.stat().st_size > 8<<20
                    or not any(t in path.name.lower() for t in ('qstat','detail','snapshot','.xml'))):
                continue
            raw = read_small(path,8<<20)
            try:
                if raw.lstrip().startswith(b'<'):
                    rows = parse_qstat(raw,owner)
                    xmls.append((path,rows))
                    report['prior_records'].append(dict(path=str(path), jobs=[(j['job_id'],j['state']) for j in rows]))
                else:
                    info = parse_detail(raw,p['cluster_timezone'])
                    if info['owner']==owner:
                        details.setdefault(info['job_id'],[]).append(path)
                        report['prior_records'].append(dict(path=str(path),job_id=info['job_id'],
                                                            pe=info['pe'],upper=info['slots']))
            except InputError:
                continue
        for path, rows in xmls:
            for job in rows:
                if job['state'] in PENDING_STATES:
                    pairs.extend((path,d) for d in details.get(job['job_id'],[]))
    for xml,detail in pairs:
        try:
            witness(xml,detail)
        except (InputError,OSError) as error:
            report['prior_records'].append(dict(xml=str(xml),detail=str(detail),
                                                issue=getattr(error,'code','CAPTURE_UNAVAILABLE')))
    index = save('admission_capture.json',canonical(capture))
    for capability, check in [('all_active_states',inventory_witness),('requested_upper_slots',range_witness)]:
        try:
            report[capability] = dict(source_observations=check(capture,p),decision='REVIEW_REQUIRED')
        except InputError as error:
            report[capability] = dict(decision='PENDING',issue=error.code)
            report['issues'].append(error.code)
    report['admission_capture'] = index
    save('review.json',canonical(report))
    print(json.dumps(report,indent=2))
    return 4 if report['issues'] else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True)
    parser.add_argument('--output-parent',required=True)
    parser.add_argument('--prior-dir',action='append',default=[],type=Path)
    parser.add_argument('--pair',nargs=2,action='append',default=[],type=Path,metavar=('XML','DETAIL'))
    parser.add_argument('--state-reference',type=Path,help='installed qstat(1) or reviewed matching site implementation')
    args = parser.parse_args()
    try:
        raise SystemExit(collect(args.config,args.output_parent,args.prior_dir,args.pair,args.state_reference))
    except (InputError,OSError,ValueError,KeyError) as error:
        parser.exit(4,'Collection incomplete: '+str(error)+'\n')
