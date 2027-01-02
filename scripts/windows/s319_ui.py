"""Korean Windows wizard. Tk stays on the main thread. Secrets never go in events."""
import gc
import os
import re
from threading import Thread
import time

from ai_chem_agent import Stop, check
from s319_book import NOTICE, expiry
from s319_flow import Flow, STEPS
import s319_policy as p
import s3_book as ledger

HEADINGS = dict(Refresh='계정·이력 확인',Review='비용 검토',Practice='비밀키 없는 연습',
                Adopt='이번 정책 채택',Risk='잔여 위험 선택',Issue='예약과 일회 선점',Run='최종 유료 발송')
NAMES = dict(organization='조직 공개 ID',project='프로젝트 공개 ID',
             tracking='공개 Tracking ID',key_label='전용 키 표시명')
GUIDE = {'TIME_SHORT':'남은 시간이 부족합니다. 선점 전이라면 다음 유효 시간에 처음부터 확인하세요.',
         'TARGET_CHANGED':'표시명과 기존 계정의 일치 여부를 확인하세요. 비밀키 입력 금지.',
         'BALANCE_CONFLICT':'표시 순액과 기존 관측이 다릅니다. 지연·추가 사용을 확인하세요.',
         'KEY_2_REQUIRED':'월 키 한도 USD 2.00 적용 여부를 확인하세요.',
         'UNSELECTED':'모든 필수 선택을 직접 확인하세요. 미동의 시 취소하세요.',
         'CREDENTIAL':'전용 비밀키가 필요합니다. 취소하면 선점은 소모된 채 유지됩니다.'}


def root():
    import tkinter as tk

    class App(tk.Tk):
        def readprofile(self,*args):
            pass
    return App()


def failure(exc):
    return str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'


def offline_click(book,public):
    """Mount the real first page, exercise a reversible selection, then close. No advance."""
    check(not book.memory,'LANE')
    if ledger.exists(book.anchor) or ledger.exists(book.log) or book.revoked():
        return  # A spent installation is report-only.
    window = Window(lambda:(book,public),None)
    try:
        window.app.withdraw()
        while window.task:
            window.app.update()
            time.sleep(0.01)
        check(window.error is None and window.flow.stage=='Refresh' and not window.secret
              and not any(v.get() for v in window.boxes.values()),'UI_DEFAULT')
        box = next(w for w in window.body.winfo_children() if w.winfo_class()=='Checkbutton')
        box.invoke()
        check(sum(v.get() for v in window.boxes.values())==1,'UI_CLICK')
        box.invoke()
        window.cancel()
        check(window.done and not window.flow.issued and not ledger.exists(book.anchor),'UI_CANCEL')
    finally:
        window.app.destroy()
        # Finalize the offline Tcl interpreter on its owner thread before any new worker.
        if getattr(book,"panel",None) is window.flow and window.flow is not None:
            del book.panel
        window.app.report_callback_exception = None
        window.entries = window.boxes = window.flow = None
        box = window = None
        gc.collect()


def summary(report):
    lines = ['B3.18 Sol S2 유료 1건 HOLD · 1,652,000 nUSD · 실제 인수 UNKNOWN',
             'B3.19 '+report['disposition']+' · 전송권 재사용 불가 · S5와 순위 보류']
    for row in report['sessions']:
        lines.append(f"{row['model']} {row['case']}  {row['execution']}  {row['evaluation']}  "
                     f"HTTP {row['http']}  도구 {row['evidence_verified']}  "
                     f"정산 {row['settled']}  미결 {row['pending']} nUSD  {row.get('unsent','')}")
        if 'diagnostic' in row:
            d = row['diagnostic']
            lines.append(f"  {d['turn']}턴 {d['code']} · {d['path']}  기대 {d['expected']}  관측 {d['observed']}")
    if report['stop']:
        lines.append('중단 '+str(report['stop']))
    lines.append('외부 청구 미검증 · 과거 미결 125,440,000 nUSD 유지 · 자동 재전송 없음')
    return '\n\n'.join(lines)


class Window:
    def __init__(self,open_book,export):
        import tkinter as tk
        self.tk,self.app = tk,root()
        self.app.title('AI-Chem B3.19 · S4 독립 표본')
        self.app.geometry('920x700')
        self.app.protocol('WM_DELETE_WINDOW',self.cancel)
        self.begin = time.monotonic()
        self.flow = self.book = self.secret = self.task = None
        self.open_book,self.export = open_book,export
        self.done = self.closing = False
        self.status = '기존 설치와 원장 읽기 전용 감사'
        self.header = tk.Label(self.app,anchor='w',pady=12)
        self.header.pack(fill='x')
        self.footer = tk.Frame(self.app,pady=10)
        self.footer.pack(side='bottom',fill='x')
        self.message = tk.Label(self.app,wraplength=820,fg='#983112')
        self.message.pack(side='bottom')
        self.canvas = tk.Canvas(self.app,highlightthickness=0)
        bar = tk.Scrollbar(self.app,command=self.canvas.yview)
        bar.pack(side='right',fill='y')
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(fill='both',expand=True)
        self.body = tk.Frame(self.canvas)
        self.canvas.create_window((8,5),window=self.body,anchor='nw')
        self.body.bind('<Configure>',lambda _:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.app.bind('<MouseWheel>',lambda e:self.canvas.yview_scroll(-int(e.delta/120),'units'))
        self.app.report_callback_exception = lambda *_:self.abort('UI_ERROR')
        self.start(self.audit)
        self.tick()

    def audit(self):
        self.book,public = self.open_book()
        if ledger.exists(self.book.anchor) or ledger.exists(self.book.log) or self.book.revoked():
            return self.finish()
        self.flow = Flow(self.book,self,public)

    def finish(self):
        self.status = '정산 대조·보고서 발행·독립 검증'
        try:
            return self.export(self.book)
        except Exception as exc:
            raise Stop('REPORT_'+failure(exc)[:50]) from None

    def start(self,action):
        check(self.task is None,'BUSY')
        self.result = self.error = None
        def worker():
            try:
                self.result = action()
                if self.closing and self.flow and self.flow.issued and not self.result:
                    self.result = self.finish()
            except Exception as exc:
                self.error = failure(exc)
                if self.flow and ledger.exists(self.flow.book.anchor/'grant') and not self.error.startswith('REPORT_'):
                    try:
                        self.result = self.finish()
                    except Stop as err:
                        self.error += ' / '+failure(err)
        self.task = Thread(target=worker)
        self.task.start()

    def tick(self):
        title = self.status+'   ·   경과 %d초'%int(time.monotonic()-self.begin)
        if self.flow and not self.done:
            end = self.flow.opened
            title+=f'   ·   만료 {expiry(end)}   ·   남은 {max(0,end-int(time.time()))}초'
        self.header.config(text=title)
        if self.task and not self.task.is_alive():
            self.task = None
            if self.result or self.error or self.closing:
                self.show_result()
            else:
                self.draw()
        self.app.after(250,self.tick)

    def reset(self):
        self.clear_key()
        self.secret = None
        for area in (self.body,self.footer):
            for widget in area.winfo_children():
                widget.destroy()
        self.canvas.yview_moveto(0)
        self.message.config(text='')

    def text(self,content):
        self.tk.Label(self.body,text=content,justify='left',wraplength=825,pady=6).pack(anchor='w')

    def field(self,name,label,choices=()):
        self.text(label)
        var = self.tk.StringVar(self.app)
        self.entries[name] = var
        if choices:
            for value,text in choices:
                self.tk.Radiobutton(self.body,text=text,value=value,variable=var).pack(anchor='w')
        else:
            self.tk.Entry(self.body,width=50,textvariable=var,exportselection=False).pack(anchor='w')

    def draw(self):
        self.reset()
        f = self.flow
        ticket = f.page()
        stage = f.stage
        self.status = '%d/7  '%(f.index+1)+HEADINGS[stage]
        self.entries,self.boxes = {},{}
        c = f.costs
        self.text('기존 유료 Sol S2는 HOLD · 1,652,000 nUSD 내부 정산. 신규 표본은 별도 과금됩니다.\n'
                  '미결 4건 유지 · 공급자 상한 미검증 · S5와 순위 보류')
        if stage=='Refresh':
            self.text('대조 완료  '+' · '.join(NAMES[k] for k in f.public)+'\n'
                      '아래에서 누락된 공개 항목만 보완하세요. 이 화면에 비밀키를 입력하지 마세요.')
            for key,label in NAMES.items():
                if key not in f.public:
                    self.field(key,label)
            for k,label in [('org','조직'),('project','프로젝트')]:
                self.field(k,label+' Spend 설정 (미확인이면 중단)',
                           [('NOT_VISIBLE','메뉴 미표시'),*([('NO_LIMIT','명시적인 무제한')] if k=='org' else [])])
            self.field('balance',c['prior']['utc_month']+' UTC 월 키 USD 2.00 · 순액 미표시만 NOT_DISPLAYED 또는 REMAINING 금액')
            self.field('wrong',p.CONTINUE,[('STOP','오답 시 전체 중단'),('CONTINUE','위 예외 허용')])
        if stage in ('Review','Adopt','Issue'):
            self.text('한도별 필요액 / 이번 제안 / 부족액 (nUSD)\n'+'\n'.join(
                f"{k}   {v:,} / {c['proposed'][k]:,} / {c['shortfalls'].get(k,0):,}"
                for k,v in c['values'].items())+
                f"\n키 내부 잔여 {c['remaining_internal']:,} · 실제 순액 {c.get('net') if c.get('net') is not None else '미표시'}"
                '\n이전 개정은 만료됨. 부족액은 직접 변경권이 있는 경우에만 일회 채택하세요.')
        if stage=='Practice':
            self.text('Sol S2 → Astra S2 → Sol R1 → Astra R1 · 독립 세션당 최대 3턴, 읽기 도구 2회.\n'
                      '실전은 계수와 생성 합산 최대 24회. 연습은 격리 메모리 요청만 사용합니다.')
        for name in f.names():
            label = p.FACTS[name] if stage=='Refresh' else NOTICE[name]
            if name=='daily':
                label+='  +'+str(c['shortfalls']['daily'])+' nUSD'
            var = self.tk.IntVar(self.app)
            self.boxes[name] = var
            self.tk.Checkbutton(self.body,text=label,variable=var,wraplength=820,
                                justify='left').pack(anchor='w',pady=2)
        if stage=='Run':
            self.text('전용 비밀키 한 번 입력 · 취소하거나 창을 닫으면 재개할 수 없습니다.')
            self.secret = self.tk.Entry(self.body,show='*',exportselection=False,width=55)
            self.secret.pack(anchor='w')
            self.secret.bind('<KeyRelease>',lambda _:self.key_status())
            self.secret.bind('<<Paste>>',lambda _:self.app.after_idle(self.key_status))
            for event in ('<<Copy>>','<<Cut>>'):
                self.secret.bind(event,lambda _:'break')
            self.tk.Button(self.body,text='입력 지우기',command=self.clear_key).pack(anchor='w')
            self.key_status()
        if stage=='Issue':
            self.message.config(text='선점 즉시 영구 소모 · 취소·실패해도 복원되지 않습니다. 최소 잔여 1,344초 필요')
        label = 'Sol·Astra 4세션 · 최대 내부 예약 691,200,000 nUSD · 실제 초과 가능 · 유료 전송'
        self.tk.Button(self.footer,text=label if stage=='Run' else HEADINGS[stage],
                       command=lambda:self.submit(ticket)).pack(side='right')
        self.tk.Button(self.footer,text='취소·중단',command=self.cancel).pack(side='left')
        if stage!='Run':
            self.tk.Button(self.footer,text='뒤로 · 선택 초기화',command=self.back).pack(side='left')

    def back(self):
        if not self.task:
            self.flow.stop()
            self.reset()
            self.start(self.audit)

    def clear_key(self):
        if self.secret is not None:
            self.secret.delete(0,'end')
            self.key_status()

    def key_status(self):
        if self.secret is not None:
            self.message.config(text='입력 있음' if self.secret.get() else '입력 없음')

    def submit(self,ticket):
        if self.export is None or self.task or self.done:
            return
        try:
            self.flow.capture(self,ticket)
        except Stop as exc:
            code = failure(exc)
            if code in ('UNSELECTED','CREDENTIAL'):
                self.message.config(text=GUIDE[code])
                return
            self.abort(code)
            return
        self.reset()
        self.tk.Button(self.footer,text='중단 요청',command=self.cancel).pack(side='left')
        def advance():
            result = self.flow.advance()
            if result:
                return self.finish()
        self.start(advance)

    def abort(self,code):
        self.error = code
        self.cancel()

    def cancel(self):
        if self.done:
            self.app.destroy()
            return
        self.closing = True
        self.clear_key()
        if self.flow:
            self.flow.stop()
        if not self.task:
            if self.flow and self.flow.issued:
                self.start(self.finish)
            else:
                self.show_result()

    def show_result(self):
        self.done = True
        self.reset()
        self.status = '종료 · 자동 재전송 없음'
        if self.result:
            self.text(summary(self.result))
        if self.error:
            self.text('중단 '+self.error+' · '+GUIDE.get(self.error,
                      '설치와 원장을 보존하세요. 보고서 오류는 전송 오류와 별개입니다. 선점 후 재시작은 조회 전용입니다.'))
        elif not self.result:
            self.text('취소되었습니다. 선점 기록이 있으면 영구 소모 상태입니다.')
        if self.book:
            self.tk.Button(self.footer,text='결과 폴더 열기',command=lambda:os.startfile(self.book.root)).pack(side='left')
        self.tk.Button(self.footer,text='닫기',command=self.cancel).pack(side='right')
