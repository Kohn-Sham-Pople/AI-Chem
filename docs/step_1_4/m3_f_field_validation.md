# M3-F1 읽기 전용 관측과 M3-F2 현장 검증

이 문서의 F2-01~12는 모두 **NOT_RUN**에서 시작한다. Step 1-3 종료와 M3-A~E 판정은 유지한다.
M3-F1의 합성 시험 통과로 M3-F2나 M3 전체를 인수할 수 없다. 과학적 승인은 PENDING이다.

## 실행 경계와 자료 계약

* `python -B -m ai_chem_input.monitoring`의 `check`는 기존 오프라인 config 또는 draft에서
  계정, qmaster, 클라이언트, 대상 런타임, 검토된 RQS·Dialect 원본과 해시를 검사한다.
  기존 `live_enabled=false`와 AR 금지를 유지한다. 이 검사에서 Scheduler 명령은 실행하지 않는다.
* `capture --field`만 `BoundedRunner.query`로 조회한다. 허용 범위는
  `qstat -xml -s a -u OWNER` 앞뒤 두 번, 그 사이 시작 목록의 활성 ID별 `qstat -j ID`,
  AR 표지 누락 시 `qstat -xml -j ID`, 지정한 기존 ID 또는 제출 증거에서 유도한
  전체 이름에 대한 `qacct -o OWNER -j ID_OR_NAME`이다. 추가 명령·임의 인자·shell·polling·재시도는 없다.
  프로필의 조회 수, 단건 시간, 전체 worker 시간, snapshot 수명과 기본 옵션 검사를 적용한다.
  각 스트림은 8 MiB로 제한한다. 누적 32 MiB부터 추가 조회를 금지한다. 마지막 응답까지 최대 48 MiB다.
  timeout과 초과는 로컬 조회 프로세스만 종료한다. 실패·잘림·stderr를 정상 빈 목록으로 바꾸지 않는다.
* `capture.json` v1의 `source`는 `field_sge` 또는 `synthetic_capture`다. `policy_version=m3-f1-v1`,
  `replay_version=m3-a-v1`, `profile_id`, `profile_sha256`, 원 프로필, `scope`의 cluster_id,
  cluster_epoch, owner, revision, timezone, 시작·끝과 `as_of`(Unix 초), 기본 옵션, 요청 ID,
  정책, 원장, 메타데이터, issues를 보존한다. `observation_id`는 본 필드를 제외한 정규 JSON의 SHA256이다.
  `queries`는 순서대로 역할·선택자·명령 종류·인자·명령 해시·시각·spawn 상태·반환 코드·timeout·
  truncation·성공과 응답 완전성·양쪽 스트림의 Base64와 원 바이트 SHA256을 담는다.
  `complete`는 전송 결과에 대한 값이며 내용·범위 판정은 `measured.json`의 `quality`와 `inventory`에서 확인한다.
  순차 관측이다. 양 끝의 작업 출현·소실·상태 변경은 충돌이며 중간에만 일어난 변화는 놓칠 수 있다.
  digest는 변경 탐지용이다. 같은 계정에서 원본과 해시를 함께 교체하는 공격은 방어하지 않는다.
* `assessment.to_replay_cases(capture)`는 유효한 관측을 의도별 [M3-A v1](m3_a_replay.md)
  `observations`에 붙인다. `monitoring.replay(case)`의 제출·Scheduler·실행·출력·SCF·collector·
  과학 판정, release 자격, 미해결 사유를 `linked`에 둔다. ID 단독 회계에는 `ACCOUNTING_ONLY`를 쓴다.
  `compare`는 동일 정책·`as_of`로 재생하고 이러한 축, 자원, 이상 징후, 사유를 포함한 모든 필드의
  차이 경로와 두 해시를 기록한다. `SAME_PARSER_DETERMINISM`은 실제 Scheduler의 정확성을 입증하지 않는다.
  F2-07과 F2-09에서 별도 근거를 확인한다.
* `queue.preview(queue.observed.observation_case(capture))`는 [기존 자원 계산](m3_bcd_preview.md)을
  읽기 전용으로 투영한다. `RESOURCE_WINDOW_ONLY`도 자원 여유에 한정한다. `HOLD` 사유와
  바인딩을 보존한다. 승인, 전달 파일, 실행 후보나 [M3-E 모의 permit](m3_e_recovery.md)을 연결하지 않는다.
  종료 근거에 따른 `release_eligible`은 증거 판독 값이다. 예약 해제·제출·상태 변경·승인·재시작·
  자식 전환은 모두 0건이며 `live_dispatch_allowed=false`다.

|CLI 코드|판정|
|---|---|
|0|요청한 보고서 생성 또는 일치. 빈 목록, 미요청 원장, 경고, 회계 대기도 가능하다. 계산 성공 판정과 별개다.|
|2|입력, 설정, 바인딩 형식, 대상 런타임, 파일 무결성 또는 저장 실패. 인자 오류는 argparse가 stderr에 출력한다.|
|3|조회 실패, 접근·인증 오류, 시간 초과, 잘림, 조회 I/O 실패 등. 원문을 보존한다.|
|4|부분 관측, 범위·한도·시각·형식·AR·동일성 문제, 충돌 등. 권한 해제 근거로 쓰지 않는다.|
|5|측정과 재생 불일치. 비교 경로를 확인하고 인수를 중단한다.|

`replay`는 기존 v1 사례도 읽는다. F1의 `replay`, `inspect`와 일치한 `compare`는 3·4도 그대로 반환한다.
신규 디렉터리의 `capture.json`, `measured.json`, `digests.json`이 모두 존재하는지 확인한다.
파일이 누락된 중단이나 코드 2·5에서는 원본을 그대로 두고 멈춘다.

## F2 공통 실행 규칙

일반 사용자로 별도 Bash 4.1 세션을 열고 아래 블록을 **같은 세션에서 한 단계씩** 실행한다.
목표 커밋의 최종 보고에 있는 `export M3F_SHA=...` 한 줄을 먼저 실행한다.
`set -e`로 예상 밖 오류 시 해당 세션이 종료된다. 원인을 보존하고 자동 재실행하지 않는다.
명시된 경우에만 3·4를 기록하고 오프라인 분석을 계속한다. 접근 불가·자료 부재는 해당 항목 NOT_RUN,
불일치나 불완전한 판독은 FAIL 또는 원인 확인 전 보류다. 부작용이 발견되면 즉시 중단한다.

모든 파일은 새 `$EV` 아래에만 보존한다. 해당 경로 자체도 비공개다. 원문·경로·소유자·호스트·
환경변수·토큰·DB·연구 파일·원장·pytest 로그를 공유하거나 Git에 추가하지 않는다.
외부 보고는 각 단계에서 명시한 상태, 건수, 코드와 공개 코드 SHA로 제한한다.
기존 템플릿, 운영 상태, 제출 기록과 영구 fence에 쓰지 않는다.

### F2-01 — 원본과 대상 SHA 확인

기존 checkout과 별개로 고정한 원격 커밋을 가져온다. Git 1.7.1에서도 동작하도록 `git -C`를 쓰지 않는다.

```bash
set -eu
set -o pipefail
set -C
umask 077
: "${M3F_SHA:?set M3F_SHA from the F1 release report}"
export BASE="$HOME/AI-Chem-code"
cd "$BASE"
test -z "$(git status --porcelain)"
URL=$(git config --get remote.origin.url)
EV=$(mktemp -d "$HOME/AI-Chem-runtime/evidence/m3-f2.XXXXXXXX")
export EV
printf 'Private evidence directory %s\n' "$EV"
git rev-parse HEAD > "$EV/base.sha"
mkdir "$EV/code"
cd "$EV/code"
git init -q
git fetch -q --depth=1 "$URL" refs/heads/codex/step1-4-m3-f
unset URL
test "$(git rev-parse FETCH_HEAD)" = "$M3F_SHA"
git checkout -q FETCH_HEAD
test "$(git rev-parse HEAD)" = "$M3F_SHA"
test -z "$(git status --porcelain)"
export M3_TEST_SHA="$M3F_SHA"
git rev-parse HEAD | tee "$EV/release.sha"
```

`base.sha`와 `release.sha`를 남긴다. 양쪽 clean과 대상 SHA 일치 때만 F2-02로 간다.
일치하지 않으면 checkout을 강제로 변경하지 않는다. 대상 SHA만 공유한다.

### F2-02 — 대상 런타임 확인

```bash
export PY="$HOME/apps/python39/bin/python3.9"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
unset LIBRARY_PATH PYTHONOPTIMIZE
"$PY" -B - <<'PY' | tee "$EV/runtime.txt"
import os, platform, sqlite3
from ai_chem_input.submission.runner import validate_target_runtime
validate_target_runtime()
assert os.confstr("CS_GNU_LIBC_VERSION") == "glibc 2.12"
print("CentOS 6.9", platform.python_version(), sqlite3.sqlite_version, "glibc 2.12")
PY
```

`runtime.txt`에 CentOS 6.9, Python 3.9.19, SQLite 3.46.1, glibc 2.12가 확인되면 F2-03으로 간다.
다른 버전이나 import 실패는 중단한다. 버전만 공유한다. DB 연결이나 정적 빌드가 필요 없다.

### F2-03 — 분리된 합성 회귀와 공개 표본

```bash
(
  unset SGE_ROOT SGE_CELL
  export PYTHONPATH="$PWD/src:$PWD/tests:$HOME/apps/phase1_pyext:$HOME/apps/phase1_test_deps"
  m3f_group() {
    label=$1
    shift
    TMPDIR="$EV/$label"
    mkdir "$TMPDIR"
    export TMPDIR
    "$PY" -B -m pytest -q --tb=short -p no:cacheprovider -p queue_evidence \
      -o enable_assertion_pass_hook=true "$@" > "$TMPDIR/run.log" 2>&1
    tail -1 "$TMPDIR/run.log"
  }
  m3f_group f1 tests/integration/observation
  m3f_group e tests/integration/simulation
  m3f_group abcd tests/unit/queue tests/integration/queue tests/unit/monitoring tests/integration/monitoring \
    tests/unit/submission/test_{contracts,oge62,rqs_admission}.py \
    tests/integration/submission/test_{service,oge62_service,admission_inventory,dialect_ar_policy,rqs_service,queue_scoped_rqs}.py
  m3f_group prior tests/integration/submission/test_{safety,runner,hpc_acceptance}.py
)
"$PY" -B - <<'PY' | tee "$EV/counts.txt"
import json, os, pathlib
ids = set()
for group, n in [('f1',130),('e',115),('abcd',701),('prior',92)]:
    path = pathlib.Path(os.environ['EV']) / group / 'm3-tests.jsonl'
    with path.open() as f:
        rows = [json.loads(line) for line in f]
    assert len(rows) == n
    for r in rows:
        assert r['environment']['code_sha'] == os.environ['M3_TEST_SHA']
        assert r['status'] == 'PASS' and r['test'] not in ids
        ids.add(r['test'])
    print(group, n)
print("unique",len(ids))
PY
m3f_monitor() { "$PY" -B -m ai_chem_input.monitoring "$@"; }
m3f_monitor replay --case tests/fixtures/observation/capture.json > "$EV/synthetic.json"
m3f_monitor compare --case tests/fixtures/observation/capture.json \
  --report tests/fixtures/observation/measured.json > "$EV/synthetic-compare.json"
```

4회 pytest의 `run.log`·`m3-tests.jsonl`, `counts.txt`, 합성 JSON 두 개를 남긴다.
기존 908건과 신규 130건의 고유 ID 1038개 전부 PASS, 공개 표본 비교 코드 0에서만 F2-04로 간다.
`fake_calls.monitor_qstat`·`monitor_qacct`는 합성 관측 응답 수, `cited_summaries`는 재생한 공개 요약 출처다.
실제 조회 횟수는 F2-12에서 별도로 확인한다. 중복·누락·실패가 있으면 중단한다. 시험용 로컬 Python client만 실행하며 외부 보고는 건수만 허용한다.

### F2-04 — 조회 구성과 원본 검토 근거 확인

```bash
export SUBMIT_CONFIG="$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1/config.admission-reviewed.json"
test -r "$SUBMIT_CONFIG"
sha256sum "$SUBMIT_CONFIG" > "$EV/config.sha256"
m3f_monitor check --config "$SUBMIT_CONFIG" > "$EV/profile.json"
"$PY" -B - <<'PY'
import json, os
p=json.load(open(os.environ['SUBMIT_CONFIG']))['profile']
r=json.load(open(os.environ['EV']+'/profile.json'))
assert r['status']=='READ_ONLY_PROFILE_VERIFIED' and r['live_dispatch_allowed'] is False
assert (p['queue'],p['pe'],p['slots'],p['user_quota_slots'])==('all.q','mpi_32',32,320)
assert all(p[k+'_path']=='/opt/sge/bin/lx24-amd64/'+k for k in ['qstat','qacct'])
print(r['status'],r['max_queries'])
PY
```

`profile.json`과 `config.sha256`은 비공개로 두고 확인 상태만 공유한다.
`READ_ONLY_PROFILE_VERIFIED` 및 현재 대상과 일치하면 F2-05로 간다.
접근 불가 시 현장 항목 NOT_RUN, 해시·범위 충돌 시 중단한다. config나 기존 승인 자료를 수정하지 않는다.

### F2-05 — 사용자 전체 목록을 한 주기만 수집

기본 명령은 기존 40093의 회계도 요청한다. 보존 기간 만료가 이미 확인되었다면 **수집 전에**
`M3_HISTORY=no`를 설정하고 F2-07을 NOT_RUN으로 남긴다. 활성 작업이나 회계 조회를 만들기 위해 제출하지 않는다.

기본값은 원장·메타데이터·임계값 없이 동작한다. 아래 세 선택 변수는 사전에 검증한 해당 자료가 있을 때만 설정한다.

* `M3_LEDGER`는 별도 보관한 읽기 전용 JSON 경로다. 운영 DB를 읽지 않는다. 정확히
  `schema_version=1`, `source=field_sge`, `profile_sha256`(F2-04), `observed_at`(Unix 초),
  `complete`(실제 완전성), `cases`와 `pending` 배열이다. cases는 같은 프로필과
  `source=archived_sge`의 M3-A v1 제출·fence·영수증·binding 사례다. 첫 관측 전 `observations=[]`도 가능하다.
  `as_of`는 내보낸 시각 이하여야 한다. pending은 `state=SUBMIT_PENDING`, `dispatch_fence=0`,
  `intent` 원본 세 필드다. 불완전하거나 오래됐으면 HOLD다. 빈 원장이나 현재 시각을 지어내지 않는다.
* `M3_RUN`은 위 원장에 있는 한 건의 `run_instance_id`다. 해당 binding이 현재 RUNNING 또는 TERMINAL의
  강한 관측과 일치하고 해당 config의 `bundle_refs`와 `roots.output` 아래 경로가 일치해야 한다.
  과거 Job 번호만으로는 지정할 수 없다. 사용자 입력 경로를 메타데이터 대상으로 받지 않는다.
* `M3_POLICY`는 명시적으로 지정한 비공개 JSON 경로다. 선택 키는 `expected_hosts`(Job ID 문자열별
  허용 호스트 배열), 0 이상 정수인 `max_elapsed_seconds`, `max_output_age_seconds`,
  `max_accounting_delay_seconds`, `min_free_bytes`다. 없는 값은 미판정이다.

```bash
export CAP="$EV/owner"
m3f_capture_once() {
  set -- capture --field --config "$SUBMIT_CONFIG" --out "$CAP"
  case "${M3_HISTORY:-yes}" in
    yes) set -- "$@" --job-id 40093 ;;
    no) ;;
    *) return 2 ;;
  esac
  if test -n "${M3_LEDGER:-}"; then set -- "$@" --ledger "$M3_LEDGER"; fi
  if test -n "${M3_POLICY:-}"; then set -- "$@" --policy "$M3_POLICY"; fi
  if test -n "${M3_RUN:-}"; then
    test -n "${M3_LEDGER:-}" || return 2
    set -- "$@" --metadata-run "$M3_RUN"
  fi
  m3f_monitor "$@"
}
test ! -e "$CAP"
RC=0
m3f_capture_once > "$EV/cycle.json" 2> "$EV/cycle.err" || RC=$?
export RC
printf '%s\n' "$RC" | tee "$EV/cycle.rc"
case "$RC" in 0|3|4) test -s "$CAP/digests.json" ;; *) exit "$RC" ;; esac
```

정상은 0이다. `cycle.*` 및 `owner/{capture,measured,digests}.json`을 비공개 보존한다.
권한 오류는 접근 불가, 정상 빈 XML은 활성 0건이다. 코드 3·4는 현장 PASS가 될 수 없다.
세 파일이 있으면 실패를 분석하기 위해 F2-06 이후의 **오프라인 단계만** 진행한다. 코드만 공유한다.

### F2-06 — 활성 작업 상세와 AR 표지 대조

```bash
"$PY" -B - <<'PY' | tee "$EV/detail-counts.txt"
import json, os
c,r=[json.load(open(os.environ['CAP']+'/'+s+'.json')) for s in ('capture','measured')]
detail=[q for q in c['queries'] if q['role']=='detail']
print('inventory',r['inventory'],'details',len(detail),'AR queries',sum(q['role']=='ar' for q in c['queries']))
print('quality',r['quality'])
if r['inventory']=='VERIFIED':
    assert set(r['jobs'])=={q['selector'] for q in detail if q['complete']}
    assert all(j['ar_status']=='non_ar' for j in r['jobs'].values())
    print('detail', 'MATCH' if detail else 'NOT_RUN')
else:
    print('detail UNVERIFIED')
PY
```

`detail-counts.txt`에는 건수와 사유만 남긴다. 정상은 VERIFIED 및 활성 ID마다 상세 1건이다.
표지 없는 상세는 qmaster의 명시적 `JB_ar` 검증이 필요하다. 활성 0건은 상세 NOT_RUN이다.
불일치는 중단하고, UNVERIFIED는 보류한 채 F2-07에서 별개 회계 가용성만 확인한다.

### F2-07 — 보관된 40093 회계와 독립 대조

[기존 종료 보고](../step_1_3/job_40093_closure.md)의 범위와 값을 기준으로 저장된 qacct 원문을 직접 확인한다.
오래된 번호를 재사용한 다른 작업을 식별하려면 기존 비공개 원본의 jobname·qsub_time도 직접 대조한다.

```bash
"$PY" -B - <<'PY' | tee "$EV/history.txt"
import base64, hashlib, json, os, re
c,r=[json.load(open(os.environ['CAP']+'/'+s+'.json')) for s in ('capture','measured')]
a=r['accounting'].get('40093')
if not a or a['state']=='AWAITING_ACCOUNTING':
    print('NOT_RUN no requested or available historical row')
elif a['state']!='TERMINAL':
    print('UNVERIFIED',a.get('reason'),r['quality'])
else:
    assert a['scope']=='ACCOUNTING_ONLY' and a['execution']=='UNKNOWN' and not a['identity_verified']
    q,=[v for v in c['queries'] if v['role']=='accounting' and v['selector']=='40093']
    raw=base64.b64decode(q['stdout_b64'],validate=True)
    assert hashlib.sha256(raw).hexdigest()==q['stdout_sha256']
    masters=[]
    for part in re.split(r'(?m)^=+\s*$',raw.decode()):
        if not part.strip(): continue
        row=dict(line.strip().split(None,1) for line in part.splitlines() if len(line.split())>=2)
        if row.get('pe_taskid','NONE') in ('NONE','undefined','0'): masters.append(row)
    assert masters and all(m==masters[0] for m in masters)
    m=masters[0]
    assert m['owner']==c['scope']['owner'] and m['jobnumber']=='40093'
    assert (m['granted_pe'],int(m['slots']),m['hostname'].split('.')[0])==('mpi_32',32,'node134')
    assert int(m['failed'])==a['failed']==0 and int(m['exit_status'])==a['exit_status']==0
    print('ACCOUNTING_ONLY recorded fields match')
PY
```

`history.txt`의 범위와 일치 여부만 공유한다. 번호·값 일치만으로 실행이나 신원을 복구하지 않는다.
불일치는 중단한다. 조회 오류와 보존 기간 만료는 구분한다. 진짜 기록 부재는 NOT_RUN,
불확실하거나 손상된 기록은 미검증으로 유지하고 F2-08에서 재현성을 확인한다.

### F2-08 — 바이트 무결성과 결정론적 재생

```bash
m3f_offline() {
  output=$1
  shift
  status=0
  m3f_monitor "$@" > "$EV/$output.json" || status=$?
  test "$status" = "$RC"
}
m3f_offline replay replay --case "$CAP/capture.json"
m3f_offline compare compare --case "$CAP/capture.json" --report "$CAP/measured.json"
"$PY" -B - <<'PY'
import json, hashlib, os, pathlib
ev=pathlib.Path(os.environ['EV'])
cap=ev/'owner'
d=json.loads((cap/'digests.json').read_bytes())
for k in ('capture.json','measured.json'):
    assert d[k]==hashlib.sha256((cap/k).read_bytes()).hexdigest()
x=json.loads((ev/'compare.json').read_bytes())
assert x['matched'] and not x['differences'] and x['scope']=='SAME_PARSER_DETERMINISM'
assert x['replay_sha256']==x['measured_sha256']==d['measured.json']
assert (ev/'cycle.json').read_bytes()==(ev/'replay.json').read_bytes()==(cap/'measured.json').read_bytes()+b'\n'
print(x['scope'],x['matched'])
PY
```

`replay.json`, `compare.json`을 보존한다. 일치 여부만 공유한다.
해시·코드·내용이 일치해야 F2-09로 간다. 3·4의 일치도 관측 실패를 재현한 것에 한정한다.
다르면 `differences`와 양쪽 digest를 현장에서 확인하고 중단한다.

### F2-09 — 슬롯 수와 예약을 독립 계산

아래는 앱을 import하지 않는 별도 산술 대조다. 검증된 형식에서 앞뒤 원문과 상세의 PE 범위를 대조한다.
완전한 원장이 있으면 기존 바인딩·종료 판정의 범위를 유지하고, 원문의 활성 토큰에 없는 예약을 센다.

```bash
"$PY" -B - <<'PY' | tee "$EV/slots.txt"
import base64, hashlib, json, os, re, xml.etree.ElementTree as ET
c,r=[json.load(open(os.environ['CAP']+'/'+s+'.json')) for s in ('capture','measured')]
s=r['resources']
if r['inventory']!='VERIFIED' or not s:
    print('UNVERIFIED inventory')
    raise SystemExit
def raw(q):
    data=base64.b64decode(q['stdout_b64'],validate=True)
    assert q['complete'] and hashlib.sha256(data).hexdigest()==q['stdout_sha256']
    return data.decode()
def upper(value):
    assert re.fullmatch(r'[1-9]\d*(-[1-9]\d*)?',value)
    return int(value.split('-')[-1])
def rows(q):
    text=raw(q)
    assert not re.search(r'<!\s*(DOCTYPE|ENTITY)',text,re.I)
    out={}
    for j in ET.fromstring(text).iter('job_list'):
        if j.get('state') in ('finished','zombie'): continue
        assert j.findtext('JB_owner')==c['scope']['owner']
        k=j.findtext('JB_job_number')
        n=max(upper(j.findtext(t)) for t in ('slots','requested_pe','pe_range') if j.find(t) is not None)
        value=(j.findtext('JB_name'),j.findtext('state'),n)
        assert out.setdefault(k,value)==value
    return out
qs=c['queries']
live=rows(qs[0])
assert live==rows(qs[-1]) and set(live)==set(r['jobs'])
seen=0
tokens=set()
for q in qs:
    if q['role']!='detail': continue
    d=dict(re.findall(r'(?m)^[ \t]*([a-z_ ]+):[ \t]*(.*)$',raw(q)))
    k=q['selector']
    assert d['job_number']==k and d['job_name']==live[k][0] and d['owner']==c['scope']['owner']
    pe,span=re.fullmatch(r'(\S+)\s+range:\s*(\S+)',d['parallel environment']).groups()
    assert pe==c['profile']['pe']
    count=max(live[k][2],upper(span))
    assert count==r['jobs'][k]['slots']
    seen+=count
    for v in d['env_list'].split(','):
        if v.startswith('AI_CHEM_RUN_TOKEN='): tokens.add(v.split('=',1)[1])
assert seen==s['S_seen']
print('S_seen',seen)
if s['S_unseen'] is None:
    print('S_unseen UNKNOWN',s['reasons'])
else:
    export=c['ledger']
    assert export['complete']
    reserved=len(export['pending'])
    for case in export['cases']:
        row=case['submission']['intent']
        item=r['linked'][row['intent_id']]
        if item['release_eligible'] or item['axes']['submission']['state']=='NOT_DISPATCHED': continue
        reserved+=int(row['token'] not in tokens)
    slots=c['profile']['slots']
    assert reserved*slots==s['S_unseen'] and s['S_requested']==slots
    assert seen+reserved*slots+slots==s['total'] and s['cap']==c['profile']['user_quota_slots']
    assert (s['total']>s['cap'])==('QUOTA_EXCEEDED' in s['reasons'])
    print('S_unseen',s['S_unseen'],'total',s['total'],'cap',s['cap'])
PY
```

`slots.txt` 공유는 합계와 판정만 허용한다. held·error·pending에도 요청 상한을 적용하고 같은 PE 행은
한 번만 센다. RQS 자체의 non-AR running 한도와 Controller의 보수적 합산을 구분한다.
이 산술 검사는 신원·종료 판정을 독립 인증하지 않는다. 원장 미제공 시 `S_unseen UNKNOWN`과 HOLD가 정상이며
미관측 예약의 현장 대조는 NOT_RUN이다. 불일치하면 중단한다. 미확인 범위를 표시한 뒤 F2-10으로 간다.

### F2-10 — 이상 징후와 제한된 메타데이터 확인

```bash
m3f_offline inspect inspect --case "$CAP/capture.json"
"$PY" -B - <<'PY' | tee "$EV/anomaly-counts.txt"
import json, os
ev=os.environ['EV']
r=json.load(open(ev+'/inspect.json'))
m=json.load(open(ev+'/owner/capture.json'))['metadata']
a=r['anomalies']
print('flags',len(a['flags']),'not_evaluated',len(a['not_evaluated']),'queue',r['queue']['eligibility'])
if m is None:
    assert 'METADATA_NOT_REQUESTED' in a['not_evaluated']
    print('metadata NOT_RUN')
elif m['issues'] or r['quality']:
    print('metadata UNVERIFIED')
else:
    assert set(m['files'])=={'OSZICAR','OUTCAR','vasprun.xml'}
    assert 0<=m['storage']['available_bytes']<=m['storage']['total_bytes']
    assert m['storage']==a['storage']
    print('observed files',len(a['files']),'storage measured')
PY
```

`inspect.json`의 `anomalies.flags`, `not_evaluated`, `jobs`, `files`, `storage`를 현장에서 검토한다.
`anomaly-counts.txt`의 집계만 공유한다. 파일은 경로 각 단계의 링크를 차단하고 stat만 한다.
제한된 이름마다 존재·종류·크기·mtime·관측 시각을 구분한다. 경로 부재나 권한 오류는 파일 부재와 다르다.
공간은 해당 디렉터리의 파일시스템 가용량이며 개인 quota를 보장하지 않는다.
호스트 허용 집합 안의 분산 PE, 슬롯 불일치, 지연·누락, 저장 공간, 종료값 충돌을 분리한다.
임계값 부재는 `NO_THRESHOLD_*`, 시각이나 호스트 정보 부족은 미판정이다. 갱신 지연은 계산 정지의 증명이 아니다.
경로·신원 충돌 시 메타데이터 인수를 중단한다. 자료 부재나 경고를 남기고 F2-11 합성 대조로 간다.

### F2-11 — 기존 네 판정의 보존 확인

```bash
for j in 39682 40052 40058 40093; do
  m3f_monitor replay --case "tests/fixtures/monitoring/$j.json" > "$EV/summary-$j.json"
done
"$PY" -B - <<'PY' | tee "$EV/dispositions.txt"
import os, json
for j,x in [('39682','ACCOUNTING_DISAGREEMENT'),('40052','REJECTED'),('40058','REJECTED'),('40093','PASS')]:
    r=json.load(open(os.environ['EV']+'/summary-'+j+'.json'))
    a=r['axes']
    assert r['source']=='synthetic_summary' and a['execution']['state']==x
    assert not any(r[k] for k in ('dispatch_allowed','reference_eligible','release_eligible','child_eligible'))
    if j=='39682': assert a['execution']['exit_status']==73 and a['scheduler']['exit_status']==0
    if j=='40052': assert {'FORCED_CLEANUP','TIMEOUT'}<=set(a['execution']['reasons'])
    if j in ('40058','40093'):
        assert [a[k]['state'] for k in ('output','collector','scientific_gate')]==['VERIFIED','HELD','PENDING']
    if j=='40093':
        assert a['scf']['state']=='VERIFIED' and a['execution']['mapping_coverage']=='SNAPSHOTS_ONLY'
        assert a['execution']['supervisor_exit']=='NOT_INDEPENDENTLY_OBSERVED'
    print(j,x)
PY
```

`summary-*.json`과 `dispositions.txt`는 합성 재생이다. 순서대로 불일치·거절·거절·실행 PASS일 때만
F2-12로 간다. 판정이 다르면 중단한다. 공개 fixture의 요약만 공유한다. 40058은 독립 기준으로 승격되지 않는다.

### F2-12 — 운영 경계와 통합 판정 확인

```bash
test -z "$(git status --porcelain)"
test "$(git rev-parse HEAD)" = "$M3_TEST_SHA"
(
  cd "$BASE"
  test -z "$(git status --porcelain)"
  test "$(git rev-parse HEAD)" = "$(cat "$EV/base.sha")"
)
sha256sum -c "$EV/config.sha256" > "$EV/config-check.txt"
"$PY" -B - <<'PY' | tee "$EV/guard-summary.txt"
import json, os, pathlib
e=pathlib.Path(os.environ['EV'])
d=e/'owner'
for path in [e,d,d/'capture.json',d/'measured.json',d/'digests.json']:
    st=path.lstat()
    assert not path.is_symlink() and st.st_uid==os.getuid() and not st.st_mode & 0o077
r=json.loads((d/'measured.json').read_bytes())
c=json.loads((d/'capture.json').read_bytes())
i=json.loads((e/'inspect.json').read_bytes())['queue']
assert c['source']=='field_sge' and c['profile']['live_enabled'] is False
assert c['profile_sha256']==json.loads((e/'profile.json').read_bytes())['profile_sha256']
assert all(q['kind'] in ('qstat','qacct') for q in c['queries'])
assert not r['live_dispatch_allowed'] and not r['reference_eligible'] and r['scientific_gate']=='PENDING'
for x in (r,i):
    assert x['reservation_releases']==0 and not x['child_eligible'] and not x['live_dispatch_allowed']
assert i['selected_request_id'] is None and not i['ranked_candidates']
if r['quality'] or not r['resources'] or r['resources']['S_unseen'] is None:
    assert i['eligibility']=='HOLD'
print('queries',len(c['queries']),'cycle',r['exit_code'],'quality issues',len(r['quality']))
print('read-only report checks complete, acceptance requires field review')
PY
```

`config-check.txt` 포함 모든 파일을 현장에만 둔다. `guard-summary.txt`의 총수와 코드만 공유한다.
깨끗한 두 트리·설정 불변·조회 명령 한정·선택 없음·실제 해제 0을 확인한다.
하나라도 다르면 중단한다. 테스트의 audit hook과 호출 차단, 현장 기록의 검토는 시스템 전체의 부작용 감사와
범위가 다르다. DB나 fence를 열어 추가 증거를 만들지 않는다.

각 단계에 대해 증거 파일과 함께 PASS / FAIL / NOT_RUN 및 사유를 비공개 기록한다.
정상 빈 목록, 이력 없음, 권한 부족, 미제공 원장, 메타데이터 미요청, 미설정 임계값을 서로 구분한다.
불완전·충돌·비교 불일치를 지우거나 필수 범위 미실행을 PASS로 합산하지 않는다.
여기서 멈춘다. 이 절차는 신규 계산, Cron, 실운영 승인이나 M3 전체 인수를 자동으로 진행하지 않는다.
