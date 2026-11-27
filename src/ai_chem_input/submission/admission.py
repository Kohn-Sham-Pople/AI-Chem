import time
from .models import SchedulerSnapshot
from .sge import command,parse_qstat,parse_detail
from ..errors import require,InputError


CONTROLLER_ADMISSION_POLICY='conservative_all_active_v1'


def successful(outcome):
    return outcome.spawn_status=='PROCESS_STARTED' and outcome.returncode==0 and not outcome.timed_out and not outcome.output_overflow


def snapshot(profile,runner,cwd,deadline=None,ar_detail_policy='explicit_only'):
    started=time.time()
    outcome=runner.query(command(profile,'qstat',cwd,['-xml','-u',profile['expected_owner']['name']]),deadline)
    require(successful(outcome) and not outcome.stderr.strip(),'OBSERVATION_UNKNOWN',exit_code=4)
    raw=[('snapshot',outcome.stdout,outcome.stderr)]
    jobs=list(parse_qstat(outcome.stdout,profile['expected_owner']['name'],require_full_inventory=True))
    require(len(jobs)+1<=profile['max_queries'],'QUERY_LIMIT',exit_code=4)
    for job in jobs:
        detail=runner.query(command(profile,'qstat',cwd,['-j',job['job_id']]),deadline)
        require(successful(detail) and not detail.stderr.strip(),'OBSERVATION_UNKNOWN',exit_code=4)
        raw.append(('detail_'+job['job_id'],detail.stdout,detail.stderr))
        info=parse_detail(detail.stdout,cluster_timezone=profile['cluster_timezone'])
        require(info['job_id']==job['job_id'] and info['owner']==job['owner'] and info['name']==job['name'],'RESOURCE_UNKNOWN',exit_code=4)
        statuses = (job['ar_status'], info['ar_status'])
        require('ar' not in statuses, 'EXTERNAL_AR_JOB', exit_code=4)
        require('unknown' not in statuses, 'AR_STATUS_UNKNOWN', exit_code=4)
        require('non_ar' in statuses or ar_detail_policy == 'verified_omission_means_non_ar',
                'AR_STATUS_UNKNOWN', exit_code=4)
        job['ar_status'] = 'non_ar'
        job['slots']=max(job['slots'],info['slots'])
        # Identity dedup uses validated detail, not a truncated display name.
        job['token']=info['token']
        job['qsub_time']=info['qsub_time']
    return SchedulerSnapshot(profile['cluster_id'],profile['cluster_epoch'],profile['expected_owner']['name'],started,True,tuple(jobs),tuple(raw))


def check_admission(snapshot,reservations,profile,candidate_id=None,now=None):
    """Controller budget, not native RQS usage: count every observed active job.

    Pending/held/error jobs retain their requested upper slots here even though
    they do not consume running slots in OGE's RQS. Unseen reservations are kept
    until terminal evidence; the candidate is charged exactly once.
    """
    require(profile.get('controller_admission_policy')==CONTROLLER_ADMISSION_POLICY,'ADMISSION_POLICY_UNVERIFIED',exit_code=4)
    now=time.time() if now is None else now
    require(snapshot.complete and 0<=now-snapshot.captured_at<=profile['snapshot_max_age_seconds'],'SNAPSHOT_STALE',exit_code=4)
    require((snapshot.cluster_id,snapshot.cluster_epoch,snapshot.owner)==(profile['cluster_id'],profile['cluster_epoch'],profile['expected_owner']['name']),'SNAPSHOT_SCOPE',exit_code=4)
    jobs={}
    for job in snapshot.jobs:
        require(type(job.get('slots')) is int and job['slots']>0 and job['owner']==snapshot.owner,'RESOURCE_UNKNOWN',exit_code=4)
        if job['job_id'] in jobs: require(jobs[job['job_id']]==job,'RESOURCE_UNKNOWN',exit_code=4)
        jobs[job['job_id']]=job
    seen=sum(j['slots'] for j in jobs.values()); unseen=0; outstanding=0
    tokens={j.get('token') for j in jobs.values() if j.get('token')}
    for row in reservations:
        if row['intent_id']==candidate_id or row.get('terminal_observed') or row['state']=='NOT_DISPATCHED': continue
        outstanding+=1
        if row['token'] not in tokens: unseen+=row['slots']
    require(outstanding<profile['max_outstanding_controller_runs'],'PILOT_LIMIT',exit_code=4)
    require(seen+unseen+profile['slots']<=profile['user_quota_slots'],'QUOTA_EXCEEDED',exit_code=4)
    return dict(controller_admission_policy=CONTROLLER_ADMISSION_POLICY,
                S_seen=seen,S_unseen=unseen,S_requested=profile['slots'],requested=profile['slots'],
                cap=profile['user_quota_slots'],snapshot_at=snapshot.captured_at,permitted=True)
