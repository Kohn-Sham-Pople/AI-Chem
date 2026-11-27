"""The local evidence check must stay file-only and must not issue approval."""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from submission_support import make_case
from support import tree
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical,sha256


@pytest.mark.parametrize('mode,issue',[
    ('v2',None),('legacy','RQS_MIGRATION_REQUIRED'),
    ('missing','RQS_UNVERIFIED'),('missing_policy','ADMISSION_POLICY_UNVERIFIED'),
    ('live','LIVE_MUST_REMAIN_DISABLED'),('unreviewed','RQS_EVIDENCE_INVALID'),
])
def test_s13_16_documented_rqs_revalidation_is_read_only(tmp_path,monkeypatch,capsys,mode,issue):
    _,path,c,_=make_case(tmp_path,live=False); p=c['profile']
    if mode=='legacy':
        pin=p['scheduler_rqs_evidence']; evidence_path=Path(pin['path']); value=loads(evidence_path.read_bytes())
        value={k:value[k] for k in ('schema_version','kind','cluster_id','cluster_epoch','owner','approval','hard_cap')}
        value.update(schema_version=1,pending_included=True)
        evidence_path.write_bytes(canonical(value)); pin['sha256']=sha256(evidence_path.read_bytes())
    elif mode=='missing': p['scheduler_rqs_evidence']=None
    elif mode=='missing_policy': p.pop('controller_admission_policy')
    elif mode=='live': p['live_enabled']=True
    elif mode=='unreviewed':
        pin=p['scheduler_rqs_evidence']; evidence_path=Path(pin['path']); value=loads(evidence_path.read_bytes())
        value['coverage_reviewed']=False
        evidence_path.write_bytes(canonical(value)); pin['sha256']=sha256(evidence_path.read_bytes())
    path.write_bytes(canonical(c))
    command=Path('docs/step_1_3/rqs_admission_migration.md').read_text().split("<<'PY'\n",1)[1].split('\nPY\n',1)[0]
    before=tree(tmp_path)
    def forbidden(*args,**kwargs): raise AssertionError('File-only validation cannot spawn or open state')
    monkeypatch.setattr(subprocess,'Popen',forbidden)
    monkeypatch.setattr(sqlite3,'connect',forbidden)
    monkeypatch.setattr(sys,'argv',['rqs-check',str(path)])
    with pytest.raises(SystemExit) as exc: exec(compile(command,'<documented-rqs-check>','exec'),{})
    assert exc.value.code==(0 if issue is None else 4)
    output=capsys.readouterr().out; report=loads(output)
    assert report['rqs_evidence_validation']==('PASS' if issue is None else 'FAIL')
    assert report.get('issue_code')==issue and report['dispatch_allowed'] is False
    assert report['controller_admission']=='NOT_CHECKED'
    assert report['live_enabled']==(mode=='live')
    assert str(tmp_path) not in output and 'synthetic_cluster' not in output
    assert tree(tmp_path)==before
