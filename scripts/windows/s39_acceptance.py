"""Non-authorizing Windows acceptance. No old file writes, secrets or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import boundary_check, check, persistence, security, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_agent.smoke_wire import wire
from ai_chem_input.config import loads
import campaign_offline
import s3_cli
import s3_engine
import s39_engine as engine
import s39_policy as p

STEPS = ('S3IncidentReview','S3CompatibilityCheck','S3FollowupPreflight',
         'ExportS3IncidentReport','VerifyS3Receipt')


class Replica(s3_engine.Memory):
    """Independently authored FunctionTool fixture, not an echo of the request."""
    def __init__(self,fault=None):
        super().__init__()
        self.fault = fault

    def send(self,path,body,cancelled):
        response = super().send(path,body,cancelled)
        if path==transport.COUNT:
            return response
        data = loads(response.raw)
        if len(self.sent)==2:
            data.update(tool_choice='required',tools=[dict(
                type='function',name='get_available_resources',strict=True,defer_loading=False,
                description='저장한 사용자 집계에서 관측 수요와 미관측 예약, 관측 차액 및 산출 한계를 읽는다. 제출 권한을 부여하지 않는다.',
                parameters=dict(type='object',properties={},required=[],additionalProperties=False))])
            if self.fault=='choice':
                data['tool_choice'] = 'auto'
            if self.fault=='hosted':
                data['tools'].append(dict(type='web_search'))
        else:
            data.update(tool_choice='none',tools=[])
        return transport.Reply(200,wire(data),response.request_id)


def practice(root,binding,fault):
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        lane = Path(temp)/'private'
        security.create_private(lane)
        clock = SimpleNamespace(now=lambda:1802649600)
        fake = dict(binding,lane='memory',installation=persistence.identity(lane,True))
        book = engine.Followup(lane,fake,lambda:None,clock)
        def agree(name,token):
            return name in (*p.DECISIONS,'review','practice','claim','final') and len(token)==64
        book.refresh(p.observation(clock.now(),dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE',
                                  'NOT_VISIBLE','ENFORCED 202702 0.50 NOT_DISPLAYED'))
        book.step('review',agree)
        book.step('practice',agree)
        book.issue(agree)
        peer = Replica(fault)
        result = engine.run(book,agree,peer)
        check(result==engine.reconcile(engine.Followup(lane,fake,lambda:None,clock))
              and len(peer.sent)==result['http_attempts'],'FOLLOWUP_REPLAY')
        return [result['http_attempts'],result['tools'],result['settled_nusd'],
                result['unresolved_nusd'],result['stop']['reason'] if result['stop'] else 'COMPLETE']


def records(binding):
    ref = digest(binding)
    history = dict(release=ref,incident=binding['prior']['s3'],s2=binding['prior']['history'],
                   legacy_detail='UNKNOWN',sol='UNAVAILABLE',astra='NOT_SENT',live_dispatch='HOLD')
    compatibility = dict(release=ref,rule=p.RULE,scope='MEMORY_ONLY',
                         echo=[2,0,21504000,0,'TOOL_ECHO_CHOICE_MISMATCH'],
                         unknown=[2,0,0,81920000,'TOOL_CHARGE_UNKNOWN'])
    preflight = dict(release=ref,simulation=[4,1,43008000,0,'COMPLETE'],policy=p.PIN,
                     budget=p.comparisons(),real_calls=0,operational_budget=0,live_dispatch='HOLD')
    receipt = dict(release=ref,incident=digest(history),compatibility=digest(compatibility),
                   preflight=digest(preflight),offline='PASS',live_dispatch='HOLD')
    return [('incident.json',history),('compatibility.json',compatibility),
            ('preflight.json',preflight),('offline.json',receipt)]


def verify(root,binding,guard):
    guard()
    for name,body in records(binding):
        s3_cli.verify_file(root/name,body)


def accept(root,binding,guard,action):
    guard()
    index = STEPS.index(action)
    files = records(binding)
    def stable():
        guard()
        for name,body in files[:index]:
            s3_cli.verify_file(root/name,body)
    stable()
    if index==1:
        check(practice(root,binding,'choice')==files[1][1]['echo'] and
              practice(root,binding,'hosted')==files[1][1]['unknown'],'COMPATIBILITY')
    if index==2:
        check(practice(root,binding,None)==files[2][1]['simulation'] and
              list(p.comparisons().values())==[284160000,20480000,204800000,163840000,40960000,
                      509440000,9440000,468480000,31520000,652800000,152800000],'PREFLIGHT')
    if index<len(files):
        name,body = files[index]
        stable()
        campaign_offline.publish(root/name,body,stable)
        stable()
    else:
        verify(root,binding,guard)
    print(('기존 Sol 사고 대조 PASS · 세부 원인 미상 · 보류 유지',
           '도구 호환성·과금 분리 모의 검증 PASS',
           'Astra 모의 HTTP 4 · 도구 1 · 정산 43008000 nUSD · 실제 호출 0',
           '비식별 검토 결과와 오프라인 영수증 저장 완료',
           '오프라인 인수 PASS · 실전 HOLD · 다음은 결과 검토만 진행')[index])
