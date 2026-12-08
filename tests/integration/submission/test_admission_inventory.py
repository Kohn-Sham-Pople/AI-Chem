from dataclasses import replace
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical
from ai_chem_input.submission.admission import check_admission, snapshot
from ai_chem_input.submission.evidence import check_admission_capture, pending_range_witness
from ai_chem_input.submission.sge import parse_qstat
from submission_support import FakeScheduler, make_case


def xml(owner, category, state, *, slots=1, extra=''):
    return (f'<job_info><queue_info/><job_info><job_list state="{category}">'
            f'<JB_job_number>1001</JB_job_number><JB_owner>{owner}</JB_owner><JB_name>manual</JB_name>'
            f'<state>{state}</state><slots>{slots}</slots>{extra}</job_list></job_info></job_info>').encode()


def detail(owner, pe_range):
    return (f'job_number: 1001\nowner: {owner}\njob_name: manual\nsge_o_workdir: /work\n'
            f'env_list: NONE\nsubmission_time: 1700000000\nparallel environment: mpi_32 range: {pe_range}\n'
            'ar_id: 0\n').encode()


@pytest.mark.parametrize('upper,admitted',[(288,True),(289,False)])
def test_real_pending_summary_is_not_the_requested_upper(tmp_path, upper, admitted):
    _,_,config,bundle = make_case(tmp_path)
    p = config['profile']
    owner = p['expected_owner']['name']
    class Probe(FakeScheduler):
        def query(self,spec,deadline=None):
            result = super().query(spec,deadline)
            if '-xml' in spec.argv:
                assert list(spec.argv[1:]) == ['-xml','-s','a','-u',owner]
                return replace(result,stdout=xml(owner,'pending','hqw'))
            assert list(spec.argv[1:]) == ['-j','1001']
            return replace(result,stdout=detail(owner,f'1-{upper}'))

    snap = snapshot(p,Probe(p,tmp_path/'scheduler'),bundle)
    assert snap.jobs[0]['slots'] == upper
    if admitted:
        assert check_admission(snap,[],p)['S_seen'] == 288
    else:
        with pytest.raises(InputError,match='QUOTA_EXCEEDED'):
            check_admission(snap,[],p)


@pytest.mark.parametrize('category,state', [('finished',''),('zombie','z')])
def test_only_identified_retained_rows_are_excluded(category,state):
    assert parse_qstat(xml('user',category,state),'user',require_full_inventory=True) == ()
    with pytest.raises(InputError,match='RESOURCE_UNKNOWN'):
        parse_qstat(xml('user',category,'r'),'user')
    with pytest.raises(InputError,match='SGE_DIALECT_UNKNOWN'):
        parse_qstat(xml('user','other','z'),'user')


def test_requested_pe_xml_and_unbounded_detail():
    raw = xml('user','pending','Ehqw',extra='<requested_pe name="mpi_32">1-32</requested_pe>')
    assert parse_qstat(raw,'user')[0]['slots'] == 32
    p = dict(expected_owner=dict(name='user'),cluster_timezone='UTC')
    with pytest.raises(InputError,match='RESOURCE_UNKNOWN'):
        pending_range_witness(raw,detail('user','1-'),p)
    with pytest.raises(InputError,match='DIALECT_PENDING_RANGE_UNOBSERVED'):
        pending_range_witness(raw,detail('user','32'),p)


def test_filtered_default_blocks_even_when_both_xml_sections_exist(tmp_path):
    _,_,config,bundle = make_case(tmp_path)
    p = config['profile']
    (tmp_path/'.sge_qstat').write_text('-q other.q\n')
    fake = FakeScheduler(p,tmp_path/'scheduler')
    with pytest.raises(InputError,match='QSTAT_DEFAULTS_UNVERIFIED'):
        snapshot(p,fake,bundle)
    assert not fake.calls


def test_approved_flags_alone_cannot_replace_pending_and_selector_records(tmp_path):
    _,_,config,_ = make_case(tmp_path)
    p = config['profile']
    proof = loads(Path(p['dialect_evidence']['path']).read_bytes())
    capture = loads(Path(proof['source_records']['admission_capture']['path']).read_bytes())
    assert check_admission_capture(canonical(capture),p)['charged_slots'] == 32
    capture['views']['a']['argv'].remove('-s')
    with pytest.raises(InputError,match='DIALECT_INVENTORY_COMMAND'):
        check_admission_capture(canonical(capture),p)
    capture['views']['a']['argv'].insert(2,'-s')
    capture['pending_range'] = None
    with pytest.raises(InputError,match='DIALECT_PENDING_RANGE_UNOBSERVED'):
        check_admission_capture(canonical(capture),p)


def test_collector_preserves_inputs_and_reports_both_missing_capabilities(tmp_path,monkeypatch):
    import runpy
    from ai_chem_input.submission.models import DispatchOutcome
    main = runpy.run_path('tools/collect_admission_evidence.py')['collect']
    _,config_path,config,_ = make_case(tmp_path,live=False)
    saved = config_path.read_bytes()
    calls = []
    def query(self,spec,deadline=None):
        assert spec.kind == 'qstat'
        calls.append(spec.argv[1:])
        raw = b'Grid Engine 6.2u7' if '-help' in spec.argv else b'<job_info><queue_info/><job_info/></job_info>'
        return DispatchOutcome('PROCESS_STARTED',0,stdout=raw)
    monkeypatch.setattr('ai_chem_input.submission.runner.BoundedRunner.query',query)
    assert main(str(config_path),str(tmp_path),[],[],None) == 4
    directory, = (path for path in tmp_path.glob('admission-*') if path.is_dir())
    report = loads((directory/'review.json').read_bytes())
    assert report['all_active_states']['issue'] == 'DIALECT_STATE_REFERENCE_REQUIRED'
    assert report['requested_upper_slots']['issue'] == 'DIALECT_PENDING_RANGE_UNOBSERVED'
    assert report['approval_status'] == 'PENDING'
    assert ('-xml','-s','a','-u',config['profile']['expected_owner']['name']) in calls
    assert config_path.read_bytes() == saved


@pytest.mark.parametrize('terminal_first',[False,True])
def test_retained_and_active_rows_for_same_identity_block(terminal_first):
    live = xml('user','pending','hqw')
    retained = xml('user','finished','x')
    marker = b'</job_info></job_info>'
    first,second = (retained,live) if terminal_first else (live,retained)
    rows = first[:-len(marker)] + second[second.index(b'<job_list'):]
    with pytest.raises(InputError,match='RESOURCE_UNKNOWN'):
        parse_qstat(rows,'user',require_full_inventory=True)


def test_active_job_only_in_default_view_requires_review(tmp_path):
    _,_,c,_ = make_case(tmp_path)
    p = c['profile']
    proof = loads(Path(p['dialect_evidence']['path']).read_bytes())
    capture = loads(Path(proof['source_records']['admission_capture']['path']).read_bytes())
    for selector in ('a','p'):
        capture['views'][selector]['stdout'] = capture['views']['s']['stdout']
    with pytest.raises(InputError,match='DIALECT_INVENTORY_DRIFT'):
        check_admission_capture(canonical(capture),p)


@pytest.mark.parametrize('marker,wrong_uid,issue', [
    ('<JB_ar>0</JB_ar>', False, None),
    ('<JB_ar>42</JB_ar>', False, 'EXTERNAL_AR_JOB'),
    ('', False, 'AR_STATUS_UNKNOWN'),
    ('<JB_ar>0</JB_ar>', True, 'RESOURCE_UNKNOWN'),
])
def test_omitted_ar_resolved_only_by_matching_qmaster_xml(tmp_path, marker, wrong_uid, issue):
    from ai_chem_input.submission.models import DispatchOutcome
    _,_,config,bundle = make_case(tmp_path)
    p = config['profile']
    owner = p['expected_owner']['name']
    uid = p['expected_owner']['uid'] + int(wrong_uid)
    calls = []
    class Probe:
        def query(self,spec,deadline=None):
            args = tuple(spec.argv[1:])
            calls.append(args)
            if args == ('-xml','-s','a','-u',owner):
                raw = xml(owner,'pending','hqw')
            elif args == ('-j','1001'):
                raw = detail(owner,'1-32').replace(b'ar_id: 0\n',b'')
            elif args == ('-xml','-j','1001'):
                raw = (f'<detailed_job_info><djob_info><element>'
                       f'<JB_job_number>1001</JB_job_number><JB_owner>{owner}</JB_owner>'
                       f'<JB_uid>{uid}</JB_uid><JB_job_name>manual</JB_job_name>'
                       f'<JB_submission_time>1700000000</JB_submission_time>{marker}'
                       '</element></djob_info><messages/></detailed_job_info>').encode()
            else:
                pytest.fail(str(args))
            return DispatchOutcome('PROCESS_STARTED',0,stdout=raw)
    if issue:
        with pytest.raises(InputError,match=issue):
            snapshot(p,Probe(),bundle)
    else:
        snap = snapshot(p,Probe(),bundle)
        assert snap.jobs[0]['ar_status'] == 'non_ar'
        assert snap.jobs[0]['slots'] == 32
        assert snap.raw[-1][0] == 'qmaster_ar_1001'
    assert calls[-1] == ('-xml','-j','1001')
