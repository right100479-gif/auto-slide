#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-26 정밀 점검 Top 5 안전 수정 — 회귀 검증.

`index.html` 실제 자바스크립트(QuickJS · headless_sim 가짜 DOM/오디오/타이머)와
`js/v8/bridge.js`(QuickJS · 가짜 fetch/브리지)를 그대로 실행해 다음을 확인합니다.

  2) 가져오기 후 라이브 첫 장 이동 버그 — studioIndex 소실 시 updateSlide(0)/goto 미전송 · 재선택 안내
  3) 0.80 첫 가사 점프의 70% 가드 우회 차단 — 진행률 가드 · 발화 신선도 · margin · 순서/반복 검증
  4) 가사 인식 끊김(stale) 시 박자 자동 넘김 복구 · 70% 미만 가드 유지
  5) STT 재시작 타이머·세션 정리, 오류별 재시도 상한/백오프, 마이크 UI 일관성

    python3 audit_top5_test.py
"""
import io
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

import quickjs  # noqa: E402
import headless_sim as hs  # noqa: E402
import nav_eval as nv  # noqa: E402

BRIDGE_JS = os.path.join(ROOT, 'js', 'v8', 'bridge.js')
V8_DIR = os.path.join(ROOT, 'js', 'v8')

RESULTS = []
FAILS = []


def check(name, ok, detail=None):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail))
    if not ok:
        FAILS.append(name)
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False)[:900])


def flush(ctx, rounds=4):
    for _ in range(rounds):
        try:
            for _ in range(300):
                ctx.execute_pending_job()
        except Exception:
            pass


def js(ctx, expr):
    return json.loads(ctx.eval('JSON.stringify((function(){ return (' + expr + '); })())'))


# ===========================================================================
# 0. 문법
# ===========================================================================
def test_syntax():
    html = io.open(hs.INDEX, encoding='utf-8').read()
    blocks = hs.extract_scripts(html)
    ok = True
    detail = {}
    for idx, b in enumerate(blocks):
        try:
            quickjs.Context().eval('(function(){' + b + '\n})')
        except Exception as exc:  # noqa: BLE001
            ok = False
            detail['inline[%d]' % idx] = str(exc)
    check('0-1 index.html 인라인 스크립트 문법', ok, detail)
    bad = {}
    for name in sorted(os.listdir(V8_DIR)):
        if not name.endswith('.js'):
            continue
        try:
            quickjs.Context().eval('(function(){' + io.open(os.path.join(V8_DIR, name), encoding='utf-8').read() + '\n})')
        except Exception as exc:  # noqa: BLE001
            bad[name] = str(exc)
    check('0-2 js/v8/*.js 문법', not bad, bad)


# ===========================================================================
# 2. bridge.js — applyImportedSlides / 세션 토큰
# ===========================================================================
BRIDGE_STUB = r'''
globalThis.__log = { reqs: [], notes: [], updates: [], refresh: 0, emits: 0, cancels: 0 };
globalThis.__notes = [];
function El(id){ this.id=id||''; this.textContent=''; this.className=''; this.innerHTML=''; this.value=''; this.checked=false; this.disabled=false; this.style={}; this._cls={};
  this.classList={ toggle:(c,f)=>{ this._cls[c]=!!f; }, contains:(c)=>!!this._cls[c], add:(c)=>{this._cls[c]=true;}, remove:(c)=>{this._cls[c]=false;} }; }
El.prototype.addEventListener=function(){};
const __els={};
globalThis.document = {
  readyState: 'loading',
  getElementById(id){ if(!__els[id]) __els[id]=new El(id); return __els[id]; },
  createElement(tag){ return new El(tag); },
  addEventListener(){}, body: new El('body')
};
globalThis.window = globalThis;
globalThis.URL = function(u){ const m=/^(https?):\/\/([^\/:?#]+)(?::(\d+))?/.exec(String(u)); if(!m) throw new Error('bad url'); this.protocol=m[1]+':'; this.hostname=m[2].toLowerCase(); this.port=m[3]||''; };
const __store={};
globalThis.localStorage={ getItem:k=>(k in __store?__store[k]:null), setItem:(k,v)=>{__store[k]=String(v);}, removeItem:k=>{delete __store[k];} };
globalThis.sessionStorage={ getItem:()=>null, setItem:()=>{}, removeItem:()=>{} };
globalThis.console={ log(){}, warn(){}, error(){} };
globalThis.AbortController=function(){ this.signal={}; this.abort=function(){}; };
globalThis.__timers=[]; var __tid=1;
globalThis.setTimeout=function(fn,ms){ var id=__tid++; __timers.push({id:id, fn:fn, at:(Date.now()||0)+(ms||0)}); return id; };
globalThis.clearTimeout=function(id){ __timers=__timers.filter(function(t){return t.id!==id;}); };
globalThis.setInterval=function(fn,ms){ var id=__tid++; return id; };
globalThis.clearInterval=function(){};
globalThis.slidesData = [];
globalThis.currentIndex = 0;
globalThis.liveScreen = { style: { display: 'flex' } };
globalThis.showNotification = function(m,t){ __notes.push([String(m), String(t||'')]); };
globalThis.drawTextSlide = function(a,b,c){ return 'data:image/png;base64,AAAA'; };
globalThis.toggleCompactDropzone = function(){};
globalThis.rebuildReviewArea = function(){};
globalThis.checkAndClassifySlides = function(){};
globalThis.updateSlide = function(i){ __log.updates.push(i); currentIndex = i; };
globalThis.cancelPendingAdvance = function(){ __log.cancels++; };
globalThis.AutoSlideV8 = { refresh: function(){ __log.refresh++; } };
globalThis.AutoSlideV8State = { emit: function(){ __log.emits++; } };

globalThis.__mock = { sessionToken: 'tok-1', workspace: null, requireReauth: false, failSession: false, force401Once: false,
  status: { ok: true, version: '1.0.0', studio: { running: true, api: true }, remote: { connected: true, port: 47616 }, workspace: {} } };
function jsonRes(status, obj){ return Promise.resolve({ ok: status>=200 && status<300, status: status, text: function(){ return Promise.resolve(JSON.stringify(obj)); } }); }
globalThis.fetch = function(url, init){
  init = init || {}; var method = init.method || 'GET'; var headers = init.headers || {};
  var path = String(url).replace(/^https?:\/\/[^\/]+/, '');
  var token = headers['X-Bridge-Token'] || '';
  __log.reqs.push({ path: path, method: method, token: token });
  if (path === '/session') {
    if (__mock.failSession) return jsonRes(403, { ok:false, error:'origin_not_allowed' });
    __mock.requireReauth = false;
    return jsonRes(200, { ok: true, token: __mock.sessionToken });
  }
  if (__mock.requireReauth && token !== __mock.sessionToken) {
    return jsonRes(401, { ok:false, error:'session_required' });
  }
  if (__mock.force401Once && token !== __mock.sessionToken) {
    return jsonRes(401, { ok:false, error:'session_required' });
  }
  if (path.indexOf('/status') === 0) return jsonRes(200, __mock.status);
  if (path.indexOf('/workspace') === 0) return jsonRes(200, __mock.workspace);
  if (path.indexOf('/remote/command') === 0) return jsonRes(200, { ok:true, forwarded:true, app:true });
  if (path.indexOf('/remote/connect') === 0) return jsonRes(200, { ok:true, connected:true, port:47616 });
  return jsonRes(404, { ok:false, error:'not_found' });
};
globalThis.__setSlides = function(arr, idx){ slidesData.length = 0; arr.forEach(s=>slidesData.push(s)); currentIndex = idx; };
globalThis.__workspace = function(list){
  var slides = list.map(function(s){ return { index: s.studioIndex, songTitle: s.songTitle || '곡', verseLabel: s.verseLabel || '1절', text: s.text, kind: 'lyric', hasText: true }; });
  return { ok: true, signature: 'sig-' + list.map(function(s){return s.studioIndex;}).join('-'), service: { name: '주일예배' }, songs: [{ title: '곡' }], slides: slides, totalSlides: slides.length };
};
globalThis.__run = function(fn){ globalThis.__out = null; globalThis.__err = null; try { Promise.resolve(fn()).then(function(r){ __out = r; }, function(e){ __err = String(e); }); } catch (e) { __err = String(e); } };
'''


def new_bridge_ctx():
    ctx = quickjs.Context()
    ctx.set_time_limit(60)
    ctx.eval(BRIDGE_STUB)
    ctx.eval(io.open(BRIDGE_JS, encoding='utf-8').read())
    return ctx


def test_bridge_import():
    # ---- 2-A: 보던 장이 새 목록에 없음 → 첫 장 이동/ goto 없음 · 재선택 안내 ----
    ctx = new_bridge_ctx()
    ctx.eval("""
    __setSlides([{index:0, studioIndex:10, rawText:'가사 A'},{index:1, studioIndex:11, rawText:'가사 B'},{index:2, studioIndex:12, rawText:'가사 C'}], 1);
    __mock.workspace = __workspace([{studioIndex:20, text:'새 가사 X', songTitle:'새곡'},{studioIndex:21, text:'새 가사 Y', songTitle:'새곡'}]);
    AutoSlideV8Bridge.getState().remote = true; AutoSlideV8Bridge.getState().output = true; AutoSlideV8Bridge.getState().remotePort = 47616;
    __run(function(){ return AutoSlideV8Bridge.importWorkspace('auto'); });
    """)
    flush(ctx)
    out = js(ctx, r"""{
      res: __out,
      updates: __log.updates,
      cmds: __log.reqs.filter(function(r){ return r.path.indexOf('/remote/command') === 0; }).length,
      slides: slidesData.map(function(s){ return [s.studioIndex, s.rawText]; }),
      idx: currentIndex,
      unmatched: AutoSlideV8Bridge.getState().importUnmatched,
      note: __notes.length ? __notes[__notes.length - 1] : null,
      statusText: document.getElementById('v8-bridge-status').textContent,
      badge: document.getElementById('v8-bridge-badge').textContent,
      refresh: __log.refresh
    }""")
    check('2-1 [unmatched] studioIndex 소실 → updateSlide(0) 미호출 · 원격 goto 미전송 · 슬라이드 목록은 새로 반영',
          out['res'] and out['res'].get('ok') is True and out['updates'] == [] and out['cmds'] == 0
          and out['slides'] == [[20, '새 가사 X'], [21, '새 가사 Y']] and out['idx'] == 1
          and out['unmatched'] is True and out['refresh'] == 0,
          out)
    check('2-2 [unmatched] 운영자에게 재선택 안내(토스트 warning · 상태문 · 배지)',
          out['note'] is not None and out['note'][1] == 'warning'
          and '직접 선택' in out['note'][0] and '유지' in out['note'][0]
          and '직접 선택' in out['statusText'] and '재선택 필요' in out['badge'],
          dict(note=out['note'], status=out['statusText'], badge=out['badge']))

    # 운영자가 새 목록에서 장을 다시 고르면 상태가 풀리고 그 장으로 goto
    ctx.eval("""
    currentIndex = 0;
    __run(function(){ AutoSlideV8Bridge.onSlideChange(0); });
    """)
    flush(ctx)
    out2 = js(ctx, r"""{
      unmatched: AutoSlideV8Bridge.getState().importUnmatched,
      statusText: document.getElementById('v8-bridge-status').textContent,
      badge: document.getElementById('v8-bridge-badge').textContent,
      goto: __log.reqs.filter(function(r){ return r.path.indexOf('/remote/command') === 0; }).length,
      lastCmd: document.getElementById('v8-bridge-lastcmd').textContent
    }""")
    check('2-3 [unmatched→재선택] onSlideChange로 장을 고르면 재선택 상태 해제 · 새 장 goto 전송',
          out2['unmatched'] is False and '직접 선택' not in out2['statusText']
          and '재선택 필요' not in out2['badge'] and out2['goto'] == 1,
          out2)

    # ---- 2-B: studioIndex는 바뀌었지만 같은 가사가 있음 → 텍스트 대조 fallback ----
    ctx = new_bridge_ctx()
    ctx.eval("""
    __setSlides([{index:0, studioIndex:10, rawText:'가사 A'},{index:1, studioIndex:11, rawText:'가사 B'},{index:2, studioIndex:12, rawText:'가사 C'}], 1);
    __mock.workspace = __workspace([{studioIndex:30, text:'앞에 끼어든 새 가사'},{studioIndex:31, text:'가사 B'},{studioIndex:32, text:'가사 C'}]);
    AutoSlideV8Bridge.getState().remote = true; AutoSlideV8Bridge.getState().output = true; AutoSlideV8Bridge.getState().remotePort = 47616;
    __run(function(){ return AutoSlideV8Bridge.importWorkspace('auto'); });
    """)
    flush(ctx)
    out3 = js(ctx, r"""{
      res: __out, updates: __log.updates, unmatched: AutoSlideV8Bridge.getState().importUnmatched,
      cmds: __log.reqs.filter(function(r){ return r.path === '/remote/command'; }).length,
      lastBody: 'n/a'
    }""")
    check('2-4 [텍스트 대조 fallback] studioIndex 소실 뒤 같은 가사 장을 찾아 그 장으로 이동 · 재선택 안내 없음',
          out3['updates'] == [1] and out3['unmatched'] is False and out3['cmds'] == 1,
          out3)

    # ---- 2-C: 같은 studioIndex 가 있으면 그대로 유지 + goto 1회 ----
    ctx = new_bridge_ctx()
    ctx.eval("""
    __setSlides([{index:0, studioIndex:10, rawText:'가사 A'},{index:1, studioIndex:11, rawText:'가사 B'},{index:2, studioIndex:12, rawText:'가사 C'}], 1);
    __mock.workspace = __workspace([{studioIndex:30, text:'앞에 끼어든 새 가사'},{studioIndex:11, text:'가사 B (수정)'},{studioIndex:12, text:'가사 C'}]);
    AutoSlideV8Bridge.getState().remote = true; AutoSlideV8Bridge.getState().output = true; AutoSlideV8Bridge.getState().remotePort = 47616;
    __run(function(){ return AutoSlideV8Bridge.importWorkspace('auto'); });
    """)
    flush(ctx)
    out4 = js(ctx, r"""{
      updates: __log.updates, unmatched: AutoSlideV8Bridge.getState().importUnmatched,
      cmds: __log.reqs.filter(function(r){ return r.path === '/remote/command'; }).length
    }""")
    check('2-5 [같은 studioIndex] 그대로 그 장 유지 · 정렬용 goto 1회 (기존 동작 유지)',
          out4['updates'] == [1] and out4['unmatched'] is False and out4['cmds'] == 1, out4)

    # ---- 2-D: 세션 토큰 자동 발급 · 401 재발급 재시도 ----
    ctx = new_bridge_ctx()
    ctx.eval("""
    __mock.sessionToken = 'tok-A';
    __run(function(){ return AutoSlideV8Bridge.refreshStatus(); });
    """)
    flush(ctx)
    out5 = js(ctx, r"""{
      reqs: __log.reqs.map(function(r){ return r.path + ':' + r.method + ':' + r.token; }),
      token: AutoSlideV8Bridge.getState().sessionToken,
      bridgeOk: AutoSlideV8Bridge.getState().bridgeOk
    }""")
    check('2-6 브리지 호출 시 POST /session으로 토큰을 먼저 받고 X-Bridge-Token 헤더로 전송',
          out5['token'] == 'tok-A' and out5['bridgeOk'] is True
          and out5['reqs'][0] == '/session:POST:' and out5['reqs'][1] == '/status:GET:tok-A',
          out5)

    # 브리지 재시작으로 토큰이 바뀐 상황(401 session_required) → 새 토큰 자동 재발급 후 1회 재시도
    ctx.eval("""
    __mock.sessionToken = 'tok-B';
    __mock.requireReauth = true;
    __run(function(){ return AutoSlideV8Bridge.refreshStatus(); });
    """)
    flush(ctx)
    out6 = js(ctx, r"""{
      reqs: __log.reqs.slice(2).map(function(r){ return r.path + ':' + r.token; }),
      token: AutoSlideV8Bridge.getState().sessionToken,
      bridgeOk: AutoSlideV8Bridge.getState().bridgeOk
    }""")
    check('2-7 세션 만료(401 session_required) → /session 재발급 받아 원래 요청 1회 재시도',
          out6['token'] == 'tok-B' and out6['bridgeOk'] is True
          and out6['reqs'] == ['/status:tok-A', '/session:', '/status:tok-B'],
          out6)

    # 허용되지 않은 Origin(403) → 토큰 없이 실패, 무한 재시도 없음
    ctx = new_bridge_ctx()
    ctx.eval("""
    __mock.failSession = true;
    __run(function(){ return AutoSlideV8Bridge.refreshStatus(); });
    """)
    flush(ctx)
    out7 = js(ctx, r"""{
      reqs: __log.reqs.map(function(r){ return r.path + ':' + r.token; }),
      token: AutoSlideV8Bridge.getState().sessionToken
    }""")
    check('2-8 Origin 거부(세션 403) → 토큰 없음 · 재시도 폭주 없음(1회 발급 시도 후 종료)',
          out7['token'] == '' and out7['reqs'].count('/session:') == 1, out7)


# ===========================================================================
# 3. 가사 점프 정책 (index.html)
# ===========================================================================
LOAD_SLIDES = r'''
globalThis.__load = function (spec) {
    __app.slides.length = 0;
    spec.forEach((s, i) => __app.slides.push({
        index: i, fileUrl: 'data:image/png;base64,AAAA', rawText: s.text,
        songTitle: s.title, verseLabel: s.verse || '1절', isManual: true,
        keywordsSet: buildNgramKeywordSet(s.text, 2),
        endingTriggers: buildEndingTriggers(normalizeKoreanText(s.text)),
        firstWord: normalizeKoreanText(s.text).substring(0, 8),
        lastWord: (buildEndingTriggers(normalizeKoreanText(s.text))[0] || '')
    }));
    __app.updateSlide(0);
};
globalThis.__setProgress = function (p) { updateProgressBar(p); };
'''

SPEC_JUMP = [
    {"title": "곡A", "verse": "1절", "text": "내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네"},
    {"title": "곡A", "verse": "2절", "text": "이 작은 나의 마음 알아주시고\n한없는 사랑으로 감싸주시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "브릿지", "text": "내가 주를 찬양하리 영원히\n주의 이름 높이 들리리라"},
    {"title": "곡B", "verse": "1절", "text": "이곳에 생명 샘 솟아나네\n눈물 골짝 지나갈 때에"},
]

SPEC_REPEAT_CHORUS = [
    {"title": "곡A", "verse": "1절", "text": "내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네"},
    {"title": "곡A", "verse": "후렴", "text": "찬양하라 찬양하라 예수를\n온 땅 위에 주의 이름"},
    {"title": "곡A", "verse": "2절", "text": "이 작은 나의 마음 알아주시고\n한없는 사랑으로 감싸주시네"},
    {"title": "곡A", "verse": "후렴", "text": "찬양하라 찬양하라 예수를\n온 땅 위에 주의 이름"},
]

SPEC_CLOSE = [
    {"title": "곡A", "verse": "1절", "text": "내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "브릿지", "text": "나의 모든 발걸음 인도하시며\n주의 길로 이끄시네"},
]


def jump_ctx(spec):
    ctx = hs.new_context()
    ctx.eval(LOAD_SLIDES)
    ctx.eval('__load(' + json.dumps(spec, ensure_ascii=False) + ');')
    return ctx


def test_jump_policy():
    # ---- 3-1: 70% 미만 진행률 가드 (첫 가사 추정 이동 차단) ----
    ctx = jump_ctx(SPEC_JUMP)
    out = js(ctx, r"""
    (function(){
      const slides = slidesData;
      const base = { slides: slides, index: 3, speech: '나의모든발걸음인도하시', strong: false, nowMs: 10000, lastJump: null };
      const mk = function (extra) { return detectSpeechJump(Object.assign({}, base, extra)); };
      return {
        p0: mk({ progress: 0 }),
        p40: mk({ progress: 40 }),
        p69: mk({ progress: 69 }),
        p70: mk({ progress: 70 }),
        p100: mk({ progress: 100 }),
        noProgress: detectSpeechJump({ slides: slides, index: 3, speech: '나의모든발걸음인도하시', strong: false, nowMs: 10000, lastJump: null })
      };
    })()
    """)
    check('3-1 첫 가사 추정 점프: 진행률 70% 미만(0·40·69)·progress 미지정 → 차단',
          out['p0'] is None and out['p40'] is None and out['p69'] is None and out['noProgress'] is None, out)
    check('3-2 첫 가사 추정 점프: 진행률 70% 이상(70·100) → 후렴(2)으로 점프 (생략 1음절 포함)',
          out['p70'] is not None and out['p70']['index'] == 2 and out['p70']['inferred'] is True
          and out['p100'] is not None and out['p100']['index'] == 2, out)

    # ---- 3-3: checkSpeechMatch 실제 경로가 progress·발화 시각을 넘기는지 ----
    ctx = jump_ctx(SPEC_JUMP)
    out2 = js(ctx, r"""
    (function(){
      __sim.clock = 10000;
      __app.liveDisplay = 'flex'; __app.isListening = true; beatState.running = true; beatState.voiceStrong = false;
      updateSlide(3);
      const run = function (progress, speechAt, speech) {
        lastTriggerTime = 0; lastJumpAt = 0; lastJumpInfo = null;
        __setProgress(progress);
        lastSpeechResultTime = speechAt;
        jumpBuffer = speech;
        checkSpeechMatch();
        return currentIndex;
      };
      const low = run(40, 10000, '나의모든발걸음인도하시');       // 40% → 차단
      const high = run(80, 10000, '나의모든발걸음인도하시');      // 80% + 방금 발화 → 점프
      updateSlide(3);
      const stale = run(80, 7000, '나의모든발걸음인도하시');     // 80%지만 3초 전 발화 → 차단
      return { low: low, high: high, stale: stale };
    })()
    """)
    check('3-3 실제 음성 경로: 40% 발화 → 점프 없음 · 80%+방금 발화 → 점프(2) · 80%지만 3초 지난 발화 → 차단',
          out2['low'] == 3 and out2['high'] == 2 and out2['stale'] == 3, out2)

    # ---- 3-4: 발화 신선도(JUMP_SPEECH_FRESH_MS) ----
    out3 = js(ctx, r"""
    (function(){
      const base = { slides: slidesData, index: 3, speech: '나의모든발걸음인도하시', strong: false, nowMs: 10000, lastJump: null, progress: 100 };
      return {
        fresh: detectSpeechJump(Object.assign({}, base, { lastSpeechAt: 9500 })),
        edge: detectSpeechJump(Object.assign({}, base, { lastSpeechAt: 8500 })),
        stale: detectSpeechJump(Object.assign({}, base, { lastSpeechAt: 7000 }))
      };
    })()
    """)
    check('3-4 첫 가사 추정 점프: 최근 1.5초 안 발화(lastSpeechAt)만 허용',
          out3['fresh'] is not None and out3['fresh']['index'] == 2
          and out3['edge'] is not None and out3['edge']['index'] == 2
          and out3['stale'] is None, out3)

    # ---- 3-5: 반복 후렴 — 같은 후렴이 두 장에 있어도 반복 횟수를 못 채운 발화로는 점프하지 않음 ----
    ctx = jump_ctx(SPEC_REPEAT_CHORUS)
    out4 = js(ctx, r"""
    (function(){
      const base = { slides: slidesData, index: 2, strong: false, nowMs: 10000, lastJump: null, progress: 100, lastSpeechAt: 10000 };
      const mk = function (speech, extra) { return detectSpeechJump(Object.assign({}, base, { speech: speech }, extra || {})); };
      return {
        // '찬양하라' 한 번 + 딴 말: 예전 포함률 계산은 6/7=0.857 로 통과했지만 반복 횟수(두 번)를 못 채움 → 차단
        halfRepeat: mk('찬양하라주님'),
        repeatOnce: mk('찬양하라찬양하라'),
        repeatTwice: mk('찬양하라찬양하라예수를'),
        // 지금 후렴 장(1·3) 위에서 같은 후렴을 다시 부름(자기 가사) → 점프 없음
        selfChorus1: detectSpeechJump(Object.assign({}, base, { index: 1, speech: '찬양하라찬양하라예수를' })),
        selfChorus3: detectSpeechJump(Object.assign({}, base, { index: 3, speech: '찬양하라찬양하라예수를' })),
        // 2절(2)에서 후렴을 부르면 가장 가까운 후렴(같은 거리면 앞쪽=3)으로
        fromVerse: detectSpeechJump(Object.assign({}, base, { index: 2, speech: '찬양하라찬양하라예수를' })),
        ordered: orderedBigramCoverage(normalizeKoreanText('찬양하라주님'), normalizeKoreanText('찬양하라찬양하라예수를'))
      };
    })()
    """)
    check('3-5 반복 후렴: "찬양하라"를 한 번만 부르면 반복 횟수 부족으로 점프 차단 (순서·반복 검증)',
          out4['halfRepeat'] is None and out4['ordered'] < 0.8, out4)
    check('3-6 반복 후렴: 두 번 다 부르면 가장 가까운 후렴 장(3)으로 점프 · 후렴 장 위에서 다시 불러도 이동 없음',
          out4['repeatTwice'] is not None and out4['repeatTwice']['index'] == 3
          and out4['fromVerse'] is not None and out4['fromVerse']['index'] == 3
          and out4['selfChorus1'] is None and out4['selfChorus3'] is None, out4)

    # ---- 3-7: 반복 후렴의 첫 가사를 '부분'만 부른 추정 이동(70% 이상)은 반복이 완성된 것으로 봐 허용 ----
    out5 = js(ctx, r"""
    (function(){
      const base = { slides: slidesData, index: 2, strong: false, nowMs: 10000, lastJump: null, progress: 100, lastSpeechAt: 10000 };
      return {
        partial: detectSpeechJump(Object.assign({}, base, { speech: '찬양하라찬양하라예수' })),
        short: detectSpeechJump(Object.assign({}, base, { speech: '찬양하라찬양하라' }))
      };
    })()
    """)
    check('3-7 반복 후렴 첫 가사 대부분(반복 2회 포함) 발화 → 점프 · 반복 1회만 → 차단',
          out5['partial'] is not None and out5['partial']['index'] == 3 and out5['short'] is None, out5)

    # ---- 3-8: 차순위 후보와 점수 차이(margin) ----
    ctx = jump_ctx(SPEC_CLOSE)
    out6 = js(ctx, r"""
    (function(){
      const base = { slides: slidesData, index: 0, strong: false, nowMs: 10000, lastJump: null, progress: 100, lastSpeechAt: 10000 };
      return {
        ambiguous: detectSpeechJump(Object.assign({}, base, { speech: '나의모든발걸음인도하시' })),
        clear: detectSpeechJump(Object.assign({}, base, { speech: '나의모든발걸음인도하시네' }))
      };
    })()
    """)
    check('3-8 첫 가사 추정 점프: 비슷한 첫 가사 두 장이 비등하면(차순위와 margin 부족) 점프하지 않음',
          out6['ambiguous'] is None, out6)
    check('3-9 첫 가사 추정 점프: 한 장의 가사를 뚜렷하게 부르면(차순위와 차이 충분) 그 장으로 점프',
          out6['clear'] is not None and out6['clear']['index'] == 1, out6)
    # 차순위는 있지만 margin 이 충분한 경우(다른 가사 후보가 낮음)는 통과해야 함
    out6b = js(ctx, r"""
    (function(){
      // index 0(1절)을 부르는 중, 1절 첫 가사를 부르면 자기 가사 → 점프 없음
      const self = detectSpeechJump({ slides: slidesData, index: 0, speech: '내모습이대로사랑하시네', strong: false, nowMs: 10000, lastJump: null, progress: 100, lastSpeechAt: 10000 });
      // 브릿지(2)에서 1절 첫 가사 일부(추정) → 차순위는 1절... 실제 '내 모습...' 과 겹치는 후보가 0 하나뿐이라 margin 충분
      const fromBridge = detectSpeechJump({ slides: slidesData, index: 2, speech: '내모습이대로사랑하시', strong: false, nowMs: 10000, lastJump: null, progress: 100, lastSpeechAt: 10000 });
      return { self: self, fromBridge: fromBridge };
    })()
    """)
    check('3-10 현재 장 자기 첫 가사 반복 → 점프 없음 · 다른 장에서 1절 첫 가사(부분) → 차순위 없이 통과해 0번으로 점프',
          out6b['self'] is None and out6b['fromBridge'] is not None and out6b['fromBridge']['index'] == 0, out6b)

    # ---- 3-11: 현재 장 중간 가사(진행 중)에서 다른 장으로의 의도치 않은 조기 점프 차단 ----
    ctx = jump_ctx(SPEC_REPEAT_CHORUS)
    out7 = js(ctx, r"""
    (function(){
      // 겉 2절(2)을 부르는 중 — 중간 가사(둘째 줄)를 부르다 첫 줄 끝 일부만 인식된 경우
      __sim.clock = 10000;
      __app.liveDisplay = 'flex'; __app.isListening = true; beatState.running = true; beatState.voiceStrong = false;
      updateSlide(2);
      __setProgress(45);
      lastSpeechResultTime = 10000;
      jumpBuffer = '찬양하라주님';   // 현재 장 중간 가사가 아니라 딴 후렴 조각(예전에는 86%로 점프했음)
      checkSpeechMatch();
      const mid = currentIndex;
      // 현재 장 둘째 줄(중간 가사)을 부르는 중 — 자기 가사는 자기 장이므로 점프하지 않아야 함
      updateSlide(2); __setProgress(45); lastSpeechResultTime = 10000; lastJumpAt = 0; lastTriggerTime = 0;
      jumpBuffer = '한없는사랑으로감싸주시네';
      checkSpeechMatch();
      return { mid: mid, ownMiddle: currentIndex };
    })()
    """)
    check('3-11 현재 장을 45% 부른 중간 가사 상태: 반복 후렴 조각·자기 중간 가사로 조기 점프 없음',
          out7['mid'] == 2 and out7['ownMiddle'] == 2, out7)

    # ---- 3-12: 명시적 절 지시는 정책 분리 — 진행률과 무관하게 지금 곡 안에서 이동 ----
    ctx = jump_ctx(SPEC_JUMP)
    out8 = js(ctx, r"""
    (function(){
      __sim.clock = 10000;
      __app.liveDisplay = 'flex'; __app.isListening = true;
      updateSlide(3);
      __setProgress(10);
      lastSpeechResultTime = 9000;    // 신선도도 낮음
      lastJumpAt = 0; lastTriggerTime = 0;
      jumpBuffer = '후렴';
      checkSpeechMatch();
      return { idx: currentIndex, verse: slidesData[currentIndex].verseLabel, song: slidesData[currentIndex].songTitle, progress: currentProgress };
    })()
    """)
    check('3-12 명시적 절 지시("후렴")는 진행률·신선도와 무관하게 지금 곡 안에서 즉시 이동 (정책 분리)',
          out8['idx'] == 2 and out8['song'] == '곡A' and out8['verse'] == '후렴', out8)

    # ---- 3-13: 강한 발성·가사 한 줄 그대로(뚜렷한 신호)는 진행률과 무관하게 허용 ----
    out9 = js(ctx, r"""
    (function(){
      const slides = slidesData;
      const strongLow = detectSpeechJump({ slides: slides, index: 3, speech: '이작은나의마음알아주시고', strong: true, nowMs: 10000, lastJump: null, progress: 10, lastSpeechAt: 10000 });
      const exactLow = detectSpeechJump({ slides: slides, index: 3, speech: '이작은나의마음알아주시고', strong: false, nowMs: 10000, lastJump: null, progress: 10, lastSpeechAt: 10000 });
      const strongStale = detectSpeechJump({ slides: slides, index: 3, speech: '이작은나의마음알아주시고', strong: true, nowMs: 10000, lastJump: null, progress: 10, lastSpeechAt: 5000 });
      return { strongLow: strongLow, exactLow: exactLow, strongStale: strongStale };
    })()
    """)
    check('3-13 강한 발성·가사 한 줄 그대로(97%+)의 뚜렷한 신호는 진행률과 무관하게 점프(기존 동작 유지)',
          out9['strongLow'] is not None and out9['strongLow']['index'] == 1
          and out9['exactLow'] is not None and out9['exactLow']['index'] == 1
          and out9['strongStale'] is not None, out9)


# ===========================================================================
# 4. 가사 인식 끊김(stale) · 70% 가드 유지
# ===========================================================================
FAKE_SR_CTL = r'''
globalThis.__sr = { last: null, starts: [], stops: 0 };
function FakeSpeechRecognition() {
    this.continuous = false; this.interimResults = false; this.lang = '';
    this.throwOnStart = false;
    __sr.last = this;
}
FakeSpeechRecognition.prototype.start = function () {
    __sr.starts.push(__sim.clock);
    if (this.throwOnStart) throw new Error('InvalidStateError');
    if (this.onstart) this.onstart();
};
FakeSpeechRecognition.prototype.stop = function () { __sr.stops += 1; if (this.onend) this.onend(); };
__sr.feed = function (text, isFinal) {
    const item = [{ transcript: text }]; item.isFinal = !!isFinal;
    __sr.last.onresult({ resultIndex: 0, results: [item] });
};
__sr.error = function (code) { __sr.last.onerror({ error: code }); };
__sr.end = function () { __sr.last.onend(); };
globalThis.__resetSimForAudit = function () {
    __sim.clock = 0; __sim.frameIndex = 0; __sim.timers = []; __sim.rafCb = null;
    __sim.marks = []; __sim.lockedFrames = 0; __sim.totalFrames = 0; __sim.pendingMark = null;
    __sim.lastIndex = 0; __sim.bpmSamples = []; __sim.nextBpmSample = 0; __sim.onStep = null;
};
globalThis.__startLive = function () {
    __app.liveDisplay = 'flex';
    __app.beatSettings.snapEnabled = true;
    __app.beatSettings.beatOnly = true;
    startBeatDetection();
    initSTT();
    return isListening;
};
'''

SCENE_STALE = [
    {"title": "곡A", "verse": "1절", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "2절", "text": "연약한 내 손을 붙드시네\n주의 은혜로 나를 이끄시네"},
]


def live_ctx(seconds, audio='metronome_90bpm.wav', beats=4):
    ctx = hs.new_context()
    ctx.eval(FAKE_SR_CTL)
    ctx.eval('globalThis.SpeechRecognition = FakeSpeechRecognition; globalThis.webkitSpeechRecognition = undefined;')
    ctx.eval(LOAD_SLIDES)
    feats = nv.features_of(os.path.join(HERE, 'audio', audio), seconds=seconds, tile=True)
    ctx.eval('__sim.features = ' + json.dumps(feats) + ';')
    ctx.eval('__resetSimForAudit();')
    ctx.eval('__load(' + json.dumps(SCENE_STALE, ensure_ascii=False) + ');')
    ctx.eval('__app.beatSettings.beatOnly = true; __app.beatSettings.beatsPerSlide = %d;' % beats)
    return ctx


def test_stale_recovery():
    # ---- 4-A: 70% 이상 후 끝가사가 인식되지 않아 STT가 끊김 → stale → 박자 자동 넘김 재개 ----
    ctx = live_ctx(36, 'metronome_90bpm.wav', beats=4)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    globalThis.__st = { nextInterim: 0, at10: null, at21: null, at22: null, notesBefore: 0 };
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 600 && !__st.fed1) {
            __st.fed1 = true;
            __sr.feed('나의 모든 발걸음 인도하시네 주님만 예', true);   // 진행률 71% (70% 이상)
        }
        if (t >= 600 && t < 10000 && t >= __st.nextInterim) {
            __st.nextInterim = t + 500;
            __sr.feed('나의 모든 발걸음 인도하시네 주님만 예', false);     // 부르는 중에는 계속 발화
        }
        if (t < 10000) { /* 10초까지만 발화 → 이후 STT 끊김 */ }
        if (!__st.at10 && t >= 10000) {
            __st.at10 = { t: Math.round(t), progress: currentProgress, active: isSttLyricsActive(), stale: isSttLyricsStale(),
                          marks: __sim.marks.length, beats: beatAdvanceState.beats, since: Math.round(Date.now() - lastSpeechResultTime) };
        }
        if (!__st.at21 && t >= 22500) {
            __st.at21 = { t: Math.round(t), progress: currentProgress, active: isSttLyricsActive(), stale: isSttLyricsStale(),
                          since: Math.round(Date.now() - lastSpeechResultTime), marks: __sim.marks.length };
        }
    };
    ''')
    ctx.eval('__sim.step(' + str(int(34 * 60)) + ')')
    out = js(ctx, r"""{
      at10: __st.at10, at21: __st.at21,
      marks: __sim.marks.map(function(m){ return { t: Math.round(m.t), from: m.from, to: m.to }; }),
      finalIndex: __app.currentIndex,
      staleNotif: document.body.children.some(function(c){ return String(c.innerHTML || '').indexOf('박자 자동 넘김으로 이어') >= 0; })
    }""")
    marks = out['marks']
    check('4-1 70% 이상 진행 + 계속 발화 중(10초) → stale 아님 · 활성 유지 · 박자 넘김 없음',
          out['at10'] and out['at10']['progress'] >= 70 and out['at10']['active'] is True and out['at10']['stale'] is False
          and out['at10']['marks'] == 0 and out['at10']['beats'] == 0, out['at10'])
    check('4-2 70% 이상 진행 뒤 발화가 12초 넘게 끊김 → stale · isSttLyricsActive 해제',
          out['at21'] and out['at21']['stale'] is True and out['at21']['active'] is False
          and out['at21']['since'] >= 12000 and out['at21']['marks'] == 0, out['at21'])
    check('4-3 stale 후 끝가사가 오지 않아도 박자 자동 넘김이 이어져 다음 장으로 진행',
          len(marks) >= 1 and marks[0]['from'] == 0 and marks[0]['to'] == 1 and out['finalIndex'] >= 1, marks[:4])
    check('4-4 stale로 박자 자동 넘김 재개 시 운영자에게 안내 1회 표시',
          out['staleNotif'] is True, dict(staleNotif=out['staleNotif']))

    # ---- 4-B: 70% 미만(57%)에서는 30초가 지나도 70% 가드 유지 — stale 표시만 하고 넘기지 않음 ----
    ctx2 = live_ctx(34, 'loop_120bpm.wav', beats=4)
    ctx2.eval('__startLive();')
    hs.flush(ctx2)
    ctx2.eval(r'''
    globalThis.__st2 = {};
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 500 && !__st2.fed) { __st2.fed = true; __sr.feed('나의 모든 발걸음 인도하시네', true); }   // 진행률 57% (70% 미만)
        if (!__st2.at25 && t >= 25000) {
            __st2.at25 = { t: Math.round(t), progress: currentProgress, active: isSttLyricsActive(), stale: isSttLyricsStale(),
                           marks: __sim.marks.length, counter: document.getElementById('beat-count').textContent,
                           beats: beatAdvanceState.beats };
        }
    };
    ''')
    ctx2.eval('__sim.step(' + str(int(32 * 60)) + ')')
    out2 = js(ctx2, r"""{
      at25: __st2.at25,
      marks: __sim.marks.map(function(m){ return { t: Math.round(m.t), from: m.from, to: m.to }; }),
      finalIndex: __app.currentIndex
    }""")
    check('4-5 70% 미만(약 52%)에서는 25초 이상 끊겨도 70% 가드 유지 — stale 표시 · 넘기지 않음',
          out2['at25'] and 50 <= out2['at25']['progress'] <= 60 and out2['at25']['stale'] is True
          and out2['at25']['active'] is True and out2['at25']['marks'] == 0 and out2['finalIndex'] == 0
          and '인식 끊김' in out2['at25']['counter'],
          dict(at25=out2['at25'], marks=out2['marks'][:3], finalIndex=out2['finalIndex']))
    check('4-6 70% 미만에서는 박자 카운터가 0으로 묶여 계속 대기',
          out2['at25'] and out2['at25']['beats'] == 0, out2['at25'])


# ===========================================================================
# 5. STT 재시작 · 오류별 재시도 · UI 일관성
# ===========================================================================
def stt_ctx():
    ctx = hs.new_context()
    ctx.eval(FAKE_SR_CTL)
    ctx.eval('globalThis.SpeechRecognition = FakeSpeechRecognition; globalThis.webkitSpeechRecognition = undefined;')
    ctx.eval(LOAD_SLIDES)
    ctx.eval('__load(' + json.dumps(SCENE_STALE, ensure_ascii=False) + ');')
    ctx.eval(r'''
    globalThis.__ui = function () {
      const ms = document.getElementById('mic-status');
      const btn = document.getElementById('btn-mic-toggle');
      return { listening: isListening, on: String(ms.innerHTML).indexOf('> ON<') >= 0 || String(ms.innerHTML).endsWith('ON'),
               danger: String(ms.className).indexOf('text-danger') >= 0, success: String(ms.className).indexOf('text-success') >= 0,
               btnText: btn.innerHTML, btnDanger: String(btn.className).indexOf('bg-danger') >= 0,
               btnAccent: String(btn.className).indexOf('bg-accent') >= 0,
               restartPending: sttRestartTimer !== null, sessionId: sttSessionId, retry: sttRetryCount };
    };
    globalThis.__advance = function (ms) { __sim.clock += ms; const due = __sim.timers.filter(t => t.at <= __sim.clock); __sim.timers = __sim.timers.filter(t => t.at > __sim.clock); due.forEach(t => t.fn()); };
    ''')
    return ctx


def ui_consistent(u):
    return (u['listening'] and u['on'] and u['success'] and (not u['danger']) and u['btnDanger']
            and '인식 중지' in u['btnText'] and not u['btnAccent']) or \
           ((not u['listening']) and (not u['on']) and u['danger'] and (not u['success'])
            and u['btnAccent'] and (not u['btnDanger']) and '음성 인식 시작' in u['btnText'])


def test_stt_lifecycle():
    # ---- 5-A: 정상 시작 → onend 재시작 타이머 → stop 시 타이머 취소 · UI 일치 ----
    ctx = stt_ctx()
    ctx.eval('__app.liveDisplay = "flex"; initSTT();')
    u0 = js(ctx, '__ui()')
    check('5-1 initSTT 시작 직후: isListening·마이크 ON·버튼 "인식 중지" 일치 · 타이머 없음',
          u0['listening'] is True and ui_consistent(u0) and u0['restartPending'] is False
          and js(ctx, '__sr.starts.length') == 1, u0)

    # onend → 300ms 뒤 재시작 타이머가 보관됨
    ctx.eval('__sr.end();')
    u1 = js(ctx, '__ui()')
    check('5-2 onend 뒤 재시작 타이머가 sttRestartTimer에 보관됨 (예전: 익명 setTimeout)',
          u1['restartPending'] is True and u1['listening'] is True and ui_consistent(u1), u1)
    ctx.eval('__advance(320);')
    u2 = js(ctx, '__ui()')
    check('5-3 300ms 뒤 자동 재시작 1회',
          js(ctx, '__sr.starts.length') == 2 and u2['restartPending'] is False and ui_consistent(u2), u2)

    # 재시작 예약 직후 사용자가 중지 → 타이머 즉시 취소 + 늦은 시작 없음 + UI OFF 일치
    ctx.eval('__sr.end();')
    ctx.eval('stopSttListening();')
    u3 = js(ctx, '__ui()')
    ctx.eval('__advance(2000);')
    u4 = js(ctx, '__ui()')
    check('5-4 중지 시 예약된 재시작 타이머 즉시 취소 · 이후 start 호출 없음 · OFF UI 일치',
          u3['restartPending'] is False and u4['listening'] is False and ui_consistent(u4)
          and js(ctx, '__sr.starts.length') == 2 and u4['restartPending'] is False,
          dict(after_stop=u3, after_2s=u4, starts=js(ctx, '__sr.starts.length')))

    # 세션 번호가 다른(이미 지난) 예약 콜백은 무시
    ctx.eval('startSttListening();')
    before_starts = js(ctx, '__sr.starts.length')
    ctx.eval('scheduleSttRestart(sttSessionId - 1, 100);')
    ctx.eval('__advance(500);')
    after_stale = js(ctx, '__sr.starts.length')
    check('5-5 이전 세션의 늦은 재시작 콜백은 무시(세션 번호 불일치)',
          after_stale == before_starts, dict(before=before_starts, after=after_stale))

    # ---- 5-B: start() 예외 반복 → 백오프 + 상한 후 중지 · UI 일치 ----
    ctx = stt_ctx()
    ctx.eval('__app.liveDisplay = "flex"; initSTT();')      # 1번째 start 성공
    ctx.eval('__sr.last.throwOnStart = true; __sr.end();')  # onend → 타이머(300ms, retry 0)
    ctx.eval('__advance(320);')                             # retry 1: 예외 → 500ms 타이머
    u = js(ctx, '__ui()')
    check('5-6 재시작 start() 예외(1회) → 아직 중지 아님 · 재시도 타이머 예약(백오프 500ms) · UI 유지',
          u['listening'] is True and u['restartPending'] is True and u['retry'] == 1 and ui_consistent(u)
          and js(ctx, '__sim.timers.length') == 1, u)
    ctx.eval('__advance(520);')                             # retry 2: 예외 → 1000ms
    u = js(ctx, '__ui()')
    check('5-7 재시도 백오프 증가(2회 → 1000ms)',
          u['retry'] == 2 and u['restartPending'] is True and ui_consistent(u), u)
    ctx.eval('__advance(1020);')                            # retry 3 → 2000ms
    ctx.eval('__advance(2020);')                            # retry 4 → 4000ms
    u3 = js(ctx, '__ui()')
    check('5-8 재시도 4회까지 백오프(2000ms·4000ms)로 계속 시도',
          u3['retry'] == 4 and u3['restartPending'] is True and u3['listening'] is True and ui_consistent(u3), u3)
    ctx.eval('__advance(4020);')                            # retry 5 > STT_RETRY_MAX(4) → 중지
    u4 = js(ctx, '__ui()')
    ctx.eval('__advance(10000);')
    u5 = js(ctx, '__ui()')
    check('5-9 재시도 상한(4회) 초과 → 무한 재시도 없이 중지 · OFF UI 일치 · 이후 호출 없음',
          u4['listening'] is False and ui_consistent(u4) and u4['restartPending'] is False
          and u5['listening'] is False and ui_consistent(u5)
          and js(ctx, '__sr.starts.length') == 6,   # 최초 1 + 재시도 5
          dict(u4=u4, u5=u5, starts=js(ctx, '__sr.starts.length')))

    # ---- 5-C: 치명적 오류(not-allowed·audio-capture)는 즉시 중지 · 재시도 없음 · UI 일치 ----
    for code, label in (('not-allowed', '권한 거부'), ('audio-capture', '마이크 없음')):
        ctx = stt_ctx()
        ctx.eval('__app.liveDisplay = "flex"; initSTT();')
        starts_before = js(ctx, '__sr.starts.length')
        ctx.eval('__sr.error(' + json.dumps(code) + ');')
        u_err = js(ctx, '__ui()')
        ctx.eval('__advance(5000);')
        u_after = js(ctx, '__ui()')
        check('5-10 [%s:%s] 즉시 중지 · 재시도 타이머 없음 · OFF UI 일치' % (code, label),
              u_err['listening'] is False and ui_consistent(u_err) and u_err['restartPending'] is False
              and u_after['listening'] is False and ui_consistent(u_after)
              and js(ctx, '__sr.starts.length') == starts_before,
              dict(err=u_err, after=u_after))

    # ---- 5-D: 네트워크 오류는 백오프 제한 재시도, 발화가 다시 들어오면 재시도 횟수 초기화 ----
    ctx = stt_ctx()
    ctx.eval('__app.liveDisplay = "flex"; initSTT();')
    # network 오류 1회 + onend → 재시도 1 (500ms)
    ctx.eval('__sr.error("network"); __sr.end();')
    u = js(ctx, '__ui()')
    check('5-11 network 오류 → 즉시 중지하지 않고 백오프 재시도 예약',
          u['listening'] is True and u['restartPending'] is True and u['retry'] == 1 and ui_consistent(u), u)
    ctx.eval('__advance(520);')
    # 재시작 성공 뒤 발화 1회 → retry 0으로 초기화
    ctx.eval('__sr.feed("나의 모든 발걸음 인도", false);')
    u2 = js(ctx, '__ui()')
    check('5-12 발화가 다시 들어오면 연속 오류 횟수 초기화',
          u2['retry'] == 0 and u2['listening'] is True and ui_consistent(u2), u2)
    # network 오류가 연속으로 5회(>4) 누적되면 중지
    for _ in range(5):
        ctx.eval('__sr.error("network"); __sr.end();')
        ctx.eval('__advance(6000);')
    u3 = js(ctx, '__ui()')
    check('5-13 network 오류가 연속 상한을 넘으면(발화 없이 5회) 중지 · OFF UI 일치',
          u3['listening'] is False and ui_consistent(u3) and u3['restartPending'] is False, u3)

    # ---- 5-E: 정상 onend(no-speech 등)는 재시도 횟수에 쌓이지 않고 계속 재시작 ----
    ctx = stt_ctx()
    ctx.eval('__app.liveDisplay = "flex"; initSTT();')
    for _ in range(6):
        ctx.eval('__sr.error("no-speech"); __sr.end();')
        ctx.eval('__advance(320);')
    u4 = js(ctx, '__ui()')
    check('5-14 무음(no-speech) 종료는 정상 재시작 — 반복해도 중지되지 않고 UI 유지',
          u4['listening'] is True and ui_consistent(u4) and u4['retry'] == 0
          and js(ctx, '__sr.starts.length') == 7, dict(u4=u4, starts=js(ctx, '__sr.starts.length')))


def main():
    tests = [test_syntax, test_bridge_import, test_jump_policy, test_stale_recovery, test_stt_lifecycle]
    for fn in tests:
        try:
            fn()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            check(fn.__name__ + ' 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))

    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, results=RESULTS)
    with io.open(os.path.join(HERE, 'results_audit_top5.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS ===' % (summary['passed'], summary['total']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
