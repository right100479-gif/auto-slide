#!/usr/bin/env python3
"""v7.8 사용자 시나리오 검증 — '가사를 다 부르기 전에 넘어감' · 후렴 반복 점프 수정 확인.

`index.html` 의 실제 자바스크립트를 QuickJS(headless_sim) 위에서 그대로 돌려,
사용자가 예배 중 겪은 세 가지 상황을 직접 재현합니다.

  시나리오 1: 가사 30~60%만 불렸는데 박자(4박/8박)가 지나가도 넘어가지 않음
  시나리오 2: 가사 70% 이상 인식 후 리듬을 기억하다가 끝가사가 들어오는 시점에
              '끝가사 직후 다음 박자'에 정확히 다음 장으로 넘어감 (+ 박자 잠금이 잠깐 풀려도 기억한 리듬 사용)
  시나리오 3: 후렴구/다른 절에서 다른 슬라이드의 첫 가사를 부르면 그 슬라이드로 정확히 점프
              (뒤쪽·앞쪽 모두, 강한 발성 없이도, THE STUDIO onSlideChange 호환)

    python3 user_scenarios_test.py
"""
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import headless_sim as hs  # noqa: E402
import nav_eval as nv  # noqa: E402

RESULTS = []
FAILS = []


def check(name, ok, detail):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail))
    if not ok:
        FAILS.append(name)
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False)[:900])


# ------------------------------------------------------------------ 공통 준비
# 실제 음성인식(SpeechRecognition)을 흉내 낼 수 있게 가짜 생성자를 끼워 넣습니다.
FAKE_SR = r'''
globalThis.__sr = { last: null };
function FakeSpeechRecognition() {
    this.continuous = false; this.interimResults = false; this.lang = '';
    __sr.last = this;
}
FakeSpeechRecognition.prototype.start = function () { if (this.onstart) this.onstart(); };
FakeSpeechRecognition.prototype.stop = function () { if (this.onend) this.onend(); };
__sr.feed = function (text, isFinal) {
    const item = [{ transcript: text }];
    item.isFinal = !!isFinal;
    const list = [item];
    __sr.last.onresult({ resultIndex: 0, results: list });
};
__sr.feedResult = function (text, isFinal) { __sr.feed(text, isFinal); return __feedOut(); };
function __feedOut() {
    return {
        progress: currentProgress,
        listening: isListening,
        buffer: progressBuffer,
        ending: endingBuffer,
        jump: jumpBuffer
    };
}
'''

LOAD_SLIDES = r'''
globalThis.__resetSim = function () {
    __sim.clock = 0; __sim.frameIndex = 0; __sim.timers = []; __sim.rafCb = null;
    __sim.marks = []; __sim.lockedFrames = 0; __sim.totalFrames = 0; __sim.pendingMark = null;
    __sim.lastIndex = 0; __sim.bpmSamples = []; __sim.nextBpmSample = 0; __sim.onStep = null;
    __sim.errors.length = 0;
};
globalThis.__marks = function () { return __sim.marks.map(m => ({ t: Math.round(m.t), from: m.from, to: m.to })); };
globalThis.__getMem = function () {
    return beatMemory ? { period: beatMemory.period, phase: beatMemory.phase, bpm: beatMemory.bpm,
                          confidence: beatMemory.confidence, atMs: beatMemory.atMs } : null;
};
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
globalThis.__startLive = function () {
    __app.liveDisplay = 'flex';
    __app.beatSettings.snapEnabled = true;
    __app.beatSettings.beatOnly = true;
    startBeatDetection();
    initSTT();
    return isListening;
};
'''

# 시나리오 1·2에서 쓰는 슬라이드 (정규화 22자 → 2글자 조각 21개)
SCENE12 = [
    {"title": "곡A", "verse": "1절", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "2절", "text": "연약한 내 손을 붙드시네\n주의 은혜로 나를 이끄시네"},
    {"title": "곡A", "verse": "후렴", "text": "주님의 사랑이 나를 감싸네\n영원토록 주를 찬양하리라"},
]


def new_ctx(seconds, audio='metronome_90bpm.wav', beats=8):
    ctx = hs.new_context()
    ctx.eval(FAKE_SR)
    ctx.eval('globalThis.SpeechRecognition = FakeSpeechRecognition; globalThis.webkitSpeechRecognition = undefined;')
    ctx.eval(LOAD_SLIDES)
    feats = nv.features_of(os.path.join(HERE, 'audio', audio), seconds=seconds, tile=True)
    ctx.eval('__sim.features = ' + json.dumps(feats) + ';')
    ctx.eval('__resetSim();')
    ctx.eval('__load(' + json.dumps(SCENE12, ensure_ascii=False) + ');')
    ctx.eval('__app.beatSettings.beatOnly = true; __app.beatSettings.beatsPerSlide = %d;' % beats)
    return ctx


def step(ctx, seconds):
    ctx.eval('__sim.step(' + str(int(seconds * 60)) + ')')


# ------------------------------------------------------------------ 시나리오 1
def scenario1_partial_lyrics():
    # 1-1) 8박/90BPM · 가사 30~60%만 인식(계속 부르는 중) → 30초 동안 박자가 돌아도 넘어가지 않음
    ctx = new_ctx(32, 'metronome_90bpm.wav', beats=8)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    globalThis.__s1 = { samples: [], nextInterim: 0 };
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 500 && !__s1.fed1) { __s1.fed1 = true; __sr.feed('나의 모든 발걸음 인도', true); }
        if (t >= 12000 && !__s1.fed2) { __s1.fed2 = true; __sr.feed('하시', true); }
        // 부르는 중: 끝나지 않은 가사를 계속 중간 결과로 보내 음성 인식이 살아 있게 합니다.
        if (t >= 500 && t < 30000 && t >= __s1.nextInterim) {
            __s1.nextInterim = t + 400;
            __sr.feed(t < 12000 ? '나의 모든 발걸음 인도' : '나의 모든 발걸음 인도하시', false);
        }
        if (Math.abs(t % 5000) < 20) {
            __s1.samples.push({ t: Math.round(t), progress: currentProgress, beats: beatAdvanceState.beats,
                                filled: !!beatAdvanceState.ready, lyric: isSttLyricsActive() });
        }
    };
    ''')
    step(ctx, 30)
    out = json.loads(ctx.eval(r'''JSON.stringify({
      marks: __marks(), progress: currentProgress, beats: beatAdvanceState.beats,
      lockedRatio: Math.round(__sim.lockedFrames / Math.max(1, __sim.totalFrames) * 100) / 100,
      bpm: __app.beatState.bpm, samples: __s1.samples, finalIndex: __app.currentIndex,
      lyricActive: isSttLyricsActive(), threshold: AUTO_ADVANCE_PROGRESS_THRESHOLD,
      counter: document.getElementById('beat-count').textContent
    })'''))
    prog = out['progress']
    check('1-1 8박(90BPM) · 가사 30~60%만 불렸을 때 30초 동안 넘어가지 않음 (구간별 진행률)',
          out['threshold'] == 70 and out['marks'] == [] and out['finalIndex'] == 0
          and out['lockedRatio'] >= 0.4 and 30 <= prog <= 60
          and out['samples'] and all(30 <= s['progress'] <= 60 for s in out['samples'] if s['t'] >= 500)
          and all(s['lyric'] for s in out['samples'] if s['t'] >= 500),
          dict(marks=out['marks'], progress=prog, threshold=out['threshold'], bpm=out['bpm'],
               lockedRatio=out['lockedRatio'], beats=out['beats'], finalIndex=out['finalIndex'],
               counter=out['counter'], samples=out['samples'][:8]))

    # 1-2) 4박/120BPM · 57% 인식 후 음성 인식 결과가 15초 끊겨도(예전에는 5초 뒤 풀림) 넘어가지 않음
    ctx = new_ctx(30, 'loop_120bpm.wav', beats=4)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 500 && !__s.fed) { __s.fed = true; __sr.feed('나의 모든 발걸음 인도하시네', true); }
    };
    globalThis.__s = {};
    ''')
    step(ctx, 25)
    out = json.loads(ctx.eval(r'''JSON.stringify({
      marks: __marks(), progress: currentProgress, finalIndex: __app.currentIndex,
      lockedRatio: Math.round(__sim.lockedFrames / Math.max(1, __sim.totalFrames) * 100) / 100,
      sinceLastSpeechMs: Math.round(Date.now() - lastSpeechResultTime), lyric: isSttLyricsActive(),
      beats: beatAdvanceState.beats
    })'''))
    check('1-2 4박(120BPM) · 57% 인식 후 15초 이상 STT가 조용해도 넘어가지 않음 (예전 5초 유예 버그)',
          out['marks'] == [] and out['finalIndex'] == 0 and out['lyric']
          and 50 <= out['progress'] <= 60 and out['lockedRatio'] >= 0.4,
          dict(marks=out['marks'], progress=out['progress'], lockedRatio=out['lockedRatio'],
               sinceLastSpeechMs=out['sinceLastSpeechMs'], beats=out['beats'], finalIndex=out['finalIndex']))

    # 1-3) 70% 미만인데 끝가사 문구만 불렀을 때(진행률 43% + 끝가사 일치) → 끝가사 규칙·박자 모두 넘기지 않음
    ctx = new_ctx(26, 'metronome_90bpm.wav', beats=8)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    globalThis.__s3 = {};
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 500 && !__s3.fed) { __s3.fed = true; __sr.feed('주님만 예배하게 하소서', true); }
    };
    ''')
    step(ctx, 22)
    out = json.loads(ctx.eval(r'''JSON.stringify({
      marks: __marks(), progress: currentProgress, finalIndex: __app.currentIndex,
      lastMatched: slidesData[0].endingTriggers.some(tr => endingBuffer.includes(tr)),
      threshold: AUTO_ADVANCE_PROGRESS_THRESHOLD
    })'''))
    check('1-3 70% 미만(끝가사만 먼저 부름 · 진행률 43%) → 끝가사 문구가 있어도 넘어가지 않음',
          out['marks'] == [] and out['finalIndex'] == 0 and out['progress'] < 70
          and out['lastMatched'] is True,
          out)

    # 1-4) 박자만 켜고 음성인식이 전혀 없을 때(순수 반주) → 설정한 박자(8박)마다 정상적으로 넘어감
    ctx = new_ctx(16, 'metronome_90bpm.wav', beats=8)
    ctx.eval('__startLive();'); hs.flush(ctx)
    step(ctx, 16)
    out = json.loads(ctx.eval(r'''JSON.stringify({
      marks: __marks(), progress: currentProgress, finalIndex: __app.currentIndex
    })'''))
    intervals = [out['marks'][i + 1]['t'] - out['marks'][i]['t'] for i in range(len(out['marks']) - 1)]
    check('1-4 순수 반주(음성 인식 결과 0 · STT만 켜져 있음) → 박자만으로 정상 넘김',
          len(out['marks']) >= 2 and out['progress'] == 0,
          dict(marks=out['marks'], intervals_ms=intervals))

    # 1-5) 가사 매칭은 아직 0이지만 '음성 인식 1글자라도 들어오는 중' → 박자 카운터가 넘기지 않음
    ctx = new_ctx(32, 'loop_120bpm.wav', beats=4)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    globalThis.__s5 = { nextInterim: 0, samples: [] };
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 300 && t < 15000 && t >= __s5.nextInterim) {
            __s5.nextInterim = t + 400;
            __sr.feed('안녕하세요 오늘도 좋은 하루입니다', false);   // 가사와 무관하지만 음성 인식은 살아 있음
        }
        if (Math.abs(t % 4000) < 20) __s5.samples.push({ t: Math.round(t), progress: currentProgress, lyric: isSttLyricsActive() });
    };
    ''')
    step(ctx, 14)
    held = json.loads(ctx.eval('JSON.stringify({marks: __marks(), progress: currentProgress, samples: __s5.samples, lyric: isSttLyricsActive(), idx: __app.currentIndex})'))
    check('1-5 가사 매칭 전(진행률 0%)이라도 음성 인식이 들어오는 중이면 박자 카운터 정지',
          held['marks'] == [] and held['progress'] == 0 and held['lyric'] is True and held['idx'] == 0,
          held)

    # 1-6) 음성 인식이 완전히 끊기면(8초 유예 후) 박자만으로 다시 넘어감
    ctx.eval('__sim.onStep = null;')
    step(ctx, 12)
    resumed = json.loads(ctx.eval('JSON.stringify({marks: __marks(), idx: __app.currentIndex, lyric: isSttLyricsActive()})'))
    check('1-6 음성 인식이 완전히 끊기면 유예 후 박자만으로 다시 넘어감 (반주 구간 복귀)',
          len(resumed['marks']) >= 1 and resumed['idx'] >= 1 and resumed['lyric'] is False,
          dict(marks=resumed['marks'][:4], idx=resumed['idx'], lyric=resumed['lyric']))


# ------------------------------------------------------------------ 시나리오 2
def scenario2_70pct_ending():
    # 2-1) 70% 이상 인식 → 리듬 유지(박자 잠금 살아 있음) → 12초 넘게 끝가사 없이 기다려도 넘어가지 않음
    #      → 끝가사가 들어오면 '끝가사 직후 다음 박자'에 정확히 다음 장으로 넘어감
    ctx = new_ctx(30, 'metronome_90bpm.wav', beats=8)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    globalThis.__s2 = { nextInterim: 0, tEnd: 0, cap: null, marksAt: [], pendingSeen: 0, samples: [] };
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 600 && !__s2.fed1) {
            __s2.fed1 = true;
            __sr.feed('나의 모든 발걸음 인도하시네 주님만 예', true);   // 진행률 71% (70% 이상)
        }
        if (t >= 600 && t < 20000 && t >= __s2.nextInterim) {
            __s2.nextInterim = t + 500;
            __sr.feed('나의 모든 발걸음 인도하시네 주님만 예', false);
        }
        if (t >= 20000 && !__s2.fedEnd) {
            __s2.fedEnd = true; __s2.tEnd = t;
            __sr.feed('주님만 예배하게 하소서', true);   // 끝가사
        }
        if (Math.abs(t % 3000) < 20) {
            __s2.samples.push({ t: Math.round(t), progress: currentProgress, beats: beatAdvanceState.beats,
                                locked: isBeatLocked(), marks: __marks().length });
        }
        if (__app.pendingAdvance && !__s2.cap) {
            const info = getBeatInfoNow();
            const mem = __getMem();
            __s2.cap = { at: __sim.clock, waitMs: __app.pendingAdvance.waitMs,
                         reason: __app.pendingAdvance.reason, info: info,
                         grid: info && info.source === 'memory' && mem
                             ? { period: mem.period, phase: mem.phase, bpm: mem.bpm, confidence: mem.confidence }
                             : (beatTempo ? { period: beatTempo.period, phase: beatTempo.phase, bpm: beatTempo.bpm } : null) };
        }
    };
    ''')
    step(ctx, 25)
    out = json.loads(ctx.eval(r'''JSON.stringify({
      marks: __sim.marks.map(m => ({ t: m.t, from: m.from, to: m.to, planned: m.planned })),
      tEnd: __s2.tEnd, cap: __s2.cap, samples: __s2.samples,
      finalIndex: __app.currentIndex, progress: currentProgress, lockedRatio:
        Math.round(__sim.lockedFrames / Math.max(1, __sim.totalFrames) * 100) / 100,
      lastTrigger: lastTriggerTime
    })'''))
    cap = out['cap']
    marks = out['marks']
    align = None
    if cap and cap.get('grid'):
        period = cap['grid']['period']; phase = cap['grid']['phase']
        targetSec = (cap['at'] + cap['waitMs']) / 1000.0
        align = abs(((targetSec - phase) / period) - round((targetSec - phase) / period)) * period * 1000.0
    pre = [s for s in out['samples'] if 3000 <= s['t'] < 20000]
    post = [s for s in out['samples'] if s['t'] >= 20000]
    check('2-1 70% 이상 인식 후 끝가사 전까지(약 19초) 박자가 돌아도 넘어가지 않음 · 박자 잠금 유지',
          len(pre) >= 4 and all(s['progress'] >= 70 for s in pre)
          and all(s['marks'] == 0 for s in pre)
          and any(s['locked'] for s in pre) and all(s['beats'] == 0 for s in pre),
          dict(preProgress=[s['progress'] for s in pre], preSamples=pre, lockedRatio=out['lockedRatio']))
    check('2-2 끝가사 인식 → 다음 장으로 1회 전환 · 박자 스냅 예약(planned)',
          len(marks) == 1 and marks[0]['from'] == 0 and marks[0]['to'] == 1
          and marks[0]['planned'] is not None and out['finalIndex'] == 1
          and cap and cap['reason'] == '끝가사 확인' and cap['info'] and cap['info']['source'] == 'live',
          dict(marks=marks, tEnd=out['tEnd'], cap=cap, finalIndex=out['finalIndex']))
    check('2-3 끝가사 시점 이후 첫 박자에 정확히 커밋 (다음 박자 위상 일치 · 타이머 오차 ≤ 40ms)',
          cap is not None and align is not None and align <= 20
          and marks and abs(marks[0]['t'] - (cap['at'] + cap['waitMs'])) <= 40
          and 0 < cap['waitMs'] <= round(cap['grid']['period'] * 1000) + 5
          and marks[0]['t'] >= out['tEnd']
          and marks[0]['t'] - out['tEnd'] <= round(cap['grid']['period'] * 1000) + 70,
          dict(align_ms=round(align, 2) if align is not None else None,
               waitMs=cap['waitMs'] if cap else None,
               period_ms=round(cap['grid']['period'] * 1000) if cap and cap.get('grid') else None,
               markAfterEndMs=round(marks[0]['t'] - out['tEnd']) if marks else None,
               commitLagMs=round(marks[0]['t'] - (cap['at'] + cap['waitMs']), 2) if cap and marks else None))

    # 2-4) 70% 도달 뒤 박자 잠금이 잠깐 풀려도 '기억한 리듬'(beatMemory)으로 다음 박자에 맞춰 넘김
    ctx = new_ctx(24, 'metronome_90bpm.wav', beats=8)
    ctx.eval('__startLive();'); hs.flush(ctx)
    ctx.eval(r'''
    globalThis.__s4 = { nextInterim: 0, cap: null, memoryAtLoss: null, lockedAtLoss: null, tEnd: 0 };
    __sim.onStep = function () {
        const t = __sim.clock;
        if (t >= 600 && !__s4.fed1) {
            __s4.fed1 = true;
            __sr.feed('나의 모든 발걸음 인도하시네 주님만 예', true);
        }
        if (t >= 600 && t < 10000 && t >= __s4.nextInterim) {
            __s4.nextInterim = t + 500;
            __sr.feed('나의 모든 발걸음 인도하시네 주님만 예', false);
        }
        if (t >= 10000) {
            if (!__s4.lost) {
                __s4.lost = true;
                const m = __getMem();
                __s4.memoryAtLoss = m ? { period: m.period, phase: m.phase, bpm: m.bpm, confidence: m.confidence } : null;
            }
            // 박자 잠금이 잠깐 풀린 상황을 흉내: 현재 템포 신뢰도 0 · 갱신 시각 오래됨
            if (beatTempo) beatTempo.confidence = 0;
            beatState.tempoUpdatedMs = 0;
            __s4.lockedAtLoss = isBeatLocked();
        }
        if (t >= 12000 && !__s4.fedEnd) {
            __s4.fedEnd = true; __s4.tEnd = t;
            __sr.feed('주님만 예배하게 하소서', true);
        }
        if (__app.pendingAdvance && !__s4.cap) {
            const info = getBeatInfoNow();
            const mem = __getMem();
            __s4.cap = { at: __sim.clock, waitMs: __app.pendingAdvance.waitMs, info: info,
                         grid: mem ? { period: mem.period, phase: mem.phase } : null };
        }
    };
    ''')
    step(ctx, 16)
    out = json.loads(ctx.eval(r'''JSON.stringify({
      marks: __sim.marks.map(m => ({ t: m.t, from: m.from, to: m.to, planned: m.planned })),
      cap: __s4.cap, memoryAtLoss: __s4.memoryAtLoss, lockedAtLoss: __s4.lockedAtLoss,
      tEnd: __s4.tEnd, finalIndex: __app.currentIndex
    })'''))
    cap = out['cap']
    marks = out.pop('marks')
    align = None
    if cap and cap.get('grid') and cap.get('info'):
        period = cap['grid']['period']; phase = cap['grid']['phase']
        targetSec = (cap['at'] + cap['waitMs']) / 1000.0
        align = abs(((targetSec - phase) / period) - round((targetSec - phase) / period)) * period * 1000.0
    check('2-4 70% 이상 후 박자 잠금이 풀려도 기억한 리듬으로 다음 박자(기억한 위상)에 정확히 넘김',
          out['lockedAtLoss'] is False and out['memoryAtLoss'] is not None
          and len(marks) == 1 and marks[0]['to'] == 1 and marks[0]['planned'] is not None
          and cap is not None and cap['info'] is not None and cap['info']['source'] == 'memory'
          and align is not None and align <= 25
          and abs(marks[0]['t'] - (cap['at'] + cap['waitMs'])) <= 40
          and out['finalIndex'] == 1,
          dict(marks=marks, lockedAtLoss=out['lockedAtLoss'], memoryAtLoss=out['memoryAtLoss'],
               cap=cap, align_ms=round(align, 2) if align is not None else None,
               commitLagMs=round(marks[0]['t'] - (cap['at'] + cap['waitMs']), 2) if cap and marks else None,
               finalIndex=out['finalIndex']))


# ------------------------------------------------------------------ 시나리오 3
SPEC_JUMP = [
    {"title": "곡A", "verse": "1절", "text": "내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네"},
    {"title": "곡A", "verse": "2절", "text": "이 작은 나의 마음 알아주시고\n한없는 사랑으로 감싸주시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "브릿지", "text": "내가 주를 찬양하리 영원히\n주의 이름 높이 들리리라"},
    {"title": "곡B", "verse": "1절", "text": "이곳에 생명 샘 솟아나네\n눈물 골짝 지나갈 때에"},
    {"title": "곡B", "verse": "후렴", "text": "꽃들도 구름도 바람도 넓은 바다도\n찬양하라 찬양하라 예수를"},
]

# 후렴이 두 장에 똑같이 적힌 세트리스트 (후렴 반복)
SPEC_REPEAT = [
    {"title": "곡A", "verse": "1절", "text": "내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "2절", "text": "이 작은 나의 마음 알아주시고\n한없는 사랑으로 감싸주시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "브릿지", "text": "내가 주를 찬양하리 영원히\n주의 이름 높이 들리리라"},
]


def load_jump_ctx(spec):
    ctx = hs.new_context()
    ctx.eval(FAKE_SR)
    ctx.eval('globalThis.SpeechRecognition = FakeSpeechRecognition; globalThis.webkitSpeechRecognition = undefined;')
    ctx.eval(LOAD_SLIDES)
    ctx.eval('__load(' + json.dumps(spec, ensure_ascii=False) + ');')
    return ctx


def scenario3_chorus_jump():
    ctx = load_jump_ctx(SPEC_JUMP)
    core = json.loads(ctx.eval(r'''
    (function () {
      const out = {};
      const jump = (index, speech, strong, extra) => detectSpeechJump(Object.assign({
        slides: slidesData, index: index, speech: speech, strong: !!strong, nowMs: 10000, lastJump: null
      }, extra || {}));
      // 뒤쪽(지나온 후렴)으로: 브릿지(3)에서 후렴 첫 가사 → 2 (강한 발성 아님)
      out.backChorus = jump(3, '나의모든발걸음인도하시네', false);
      // 앞쪽으로: 2절(1)에서 후렴 첫 가사 → 2 (강한 발성 아님)
      out.fwdChorus = jump(1, '나의모든발걸음인도하시네', false);
      // 뒤쪽으로: 브릿지(3)에서 1절 첫 가사 → 0
      out.backVerse = jump(3, '내모습이대로사랑하시네', false);
      // 첫 가사 일부 생략(STT 누락 1음절) → 그래도 후렴(2)으로 (v7.9: 첫 가사 '추정' 이동은 현재 장 70% 이상일 때만)
      out.tolerant = jump(3, '나의모든발걸음인도하시', false, { progress: 100 });
      // v7.9: 같은 발화라도 현재 장 진행률이 70% 미만이면 추정 점프를 막아야 함
      out.tolerantEarly = jump(3, '나의모든발걸음인도하시', false, { progress: 30 });
      // 지금 장(후렴 2)의 자기 가사 반복 → 점프 없음
      out.selfRepeat = jump(2, '나의모든발걸음인도하시네', false);
      // 지금 장의 첫 가사 일부만(7/13자) → 약한 발성에서는 점프 없음(기존 안전장치 유지)
      out.partial = jump(3, '나의모든발걸음', false);
      // 다음 곡 첫 가사 → 다음 곡으로 (강한 발성 아님)
      out.nextLine = jump(3, '꽃들도구름도바람도넓은바다도', false);
      // 잡음/추임새 → 없음
      out.noise = jump(3, '아멘할렐루야주님감사합니다', true);
      // 같은 후렴이 뒤·앞 양쪽에 있는 경우(SPEC_REPEAT 별도)
      return JSON.stringify(out);
    })()
    '''))
    check('3-1 [뒤쪽] 브릿지(3)에서 후렴 첫 가사 → 후렴(2)으로 점프 (강한 발성 없이)',
          core['backChorus'] and core['backChorus']['index'] == 2 and core['backChorus']['scope'] == 'current'
          and core['backChorus']['forward'] is False,
          core['backChorus'])
    check('3-2 [앞쪽] 2절(1)에서 후렴 첫 가사 → 후렴(2)으로 점프 (강한 발성 없이)',
          core['fwdChorus'] and core['fwdChorus']['index'] == 2 and core['fwdChorus']['forward'] is True,
          core['fwdChorus'])
    check('3-3 [뒤쪽] 브릿지(3)에서 1절 첫 가사 → 1절(0)로 점프', 
          core['backVerse'] and core['backVerse']['index'] == 0 and core['backVerse']['forward'] is False,
          core['backVerse'])
    check('3-4 첫 가사 일부 생략(STT 1음절 누락)도 현재 장 70% 이상이면 후렴(2)으로 점프',
          core['tolerant'] and core['tolerant']['index'] == 2,
          core['tolerant'])
    check('3-4b v7.9: 첫 가사 추정 점프는 현재 장 진행률 70% 미만에서 차단',
          core['tolerantEarly'] is None,
          core['tolerantEarly'])
    check('3-5 지금 장의 가사 반복은 점프하지 않음', core['selfRepeat'] is None, core['selfRepeat'])
    check('3-6 첫 가사 일부(약 54%)만 말한 약한 발성은 점프하지 않음', core['partial'] is None, core['partial'])
    check('3-7 다음 곡 첫 가사(강한 발성 아님) → 다음 곡 후렴(5)으로 점프',
          core['nextLine'] and core['nextLine']['index'] == 5 and core['nextLine']['scope'] == 'next',
          core['nextLine'])
    check('3-8 잡음·추임새는 점프하지 않음', core['noise'] is None, core['noise'])

    # 후렴이 똑같이 두 장에 있는 경우: 가장 가까운 장, 같은 거리면 앞쪽
    ctx2 = load_jump_ctx(SPEC_REPEAT)
    dup = json.loads(ctx2.eval(r'''
    (function () {
      const jump = (index, speech) => detectSpeechJump({
        slides: slidesData, index: index, speech: speech, strong: false, nowMs: 10000, lastJump: null
      });
      return JSON.stringify({
        fromVerse2: jump(2, '나의모든발걸음인도하시네'),   // 양옆 한 장씩 → 앞쪽(3)
        fromBridge: jump(4, '나의모든발걸음인도하시네'),   // 뒤쪽 한 장(3) → 3
        fromVerse1: jump(0, '나의모든발걸음인도하시네')    // 가장 가까운 앞쪽 → 1
      });
    })()
    '''))
    check('3-9 후렴이 두 장에 있을 때 가장 가까운 후렴 장 선택 (같은 거리면 앞쪽)',
          dup['fromVerse2'] and dup['fromVerse2']['index'] == 3
          and dup['fromBridge'] and dup['fromBridge']['index'] == 3
          and dup['fromVerse1'] and dup['fromVerse1']['index'] == 1,
          dup)

    # 실제 음성 경로 + THE STUDIO onSlideChange 호환 (updateSlide → AutoSlideV8.onSlideChange → 브리지 goto)
    ctx3 = load_jump_ctx(SPEC_JUMP)
    lived = json.loads(ctx3.eval(r'''
    (function () {
      const out = {};
      globalThis.__v8calls = [];
      window.AutoSlideV8 = { onSlideChange: function (index) { __v8calls.push(index); } };
      __sim.clock = 5000;
      __app.liveDisplay = 'flex'; __app.isListening = true;
      beatState.running = true; beatState.voiceStrong = false;     // 강한 발성 표시 없음
      updateSlide(3); __v8calls.length = 0;
      jumpBuffer = '나의모든발걸음인도하시네';                      // 브릿지(3)에서 후렴 첫 가사
      checkSpeechMatch();
      out.backIndex = currentIndex;
      out.backV8 = __v8calls.slice();
      out.backProgress = currentProgress;

      __sim.clock = 10000;                                          // 반복 방지(4초)·쿨다운 지난 뒤
      updateSlide(1); __v8calls.length = 0;
      jumpBuffer = '나의모든발걸음인도하시네';                      // 2절(1)에서 후렴 첫 가사
      checkSpeechMatch();
      out.fwdIndex = currentIndex;
      out.fwdV8 = __v8calls.slice();

      __sim.clock = 15000;
      updateSlide(3); __v8calls.length = 0;
      jumpBuffer = '내모습이대로사랑하시네';                        // 브릿지(3)에서 1절 첫 가사
      checkSpeechMatch();
      out.backVerseIndex = currentIndex;
      out.backVerseV8 = __v8calls.slice();
      return JSON.stringify(out);
    })()
    '''))
    check('3-10 실제 음성 경로: 뒤쪽 후렴 반복 → 2번 장으로 점프 + onSlideChange(2) 호출',
          lived['backIndex'] == 2 and lived['backV8'] == [2], lived)
    check('3-11 실제 음성 경로: 앞쪽 후렴 → 2번 장으로 점프 + onSlideChange(2) 호출',
          lived['fwdIndex'] == 2 and lived['fwdV8'] == [2], lived)
    check('3-12 실제 음성 경로: 뒤쪽 1절 첫 가사 → 0번 장으로 점프 + onSlideChange(0) 호출',
          lived['backVerseIndex'] == 0 and lived['backVerseV8'] == [0], lived)

    # 점프 후 슬라이드 상태 초기화(진행률·버퍼·박자 카운터) 확인
    reset_ok = json.loads(ctx3.eval(r'''JSON.stringify({
      progress: currentProgress, progressBuffer: progressBuffer, jumpBuffer: jumpBuffer,
      endingBuffer: endingBuffer, beats: beatAdvanceState.beats, ready: beatAdvanceState.ready
    })'''))
    check('3-13 점프 후 진행률·버퍼·박자 카운터 초기화', 
          reset_ok['progress'] == 0 and reset_ok['progressBuffer'] == '' and reset_ok['jumpBuffer'] == ''
          and reset_ok['endingBuffer'] == '' and reset_ok['beats'] == 0 and reset_ok['ready'] is False,
          reset_ok)


def main():
    # 문법 확인
    html = open(hs.INDEX, encoding='utf-8').read()
    blocks = hs.extract_scripts(html)
    import quickjs
    for block in blocks:
        quickjs.Context().eval('(function(){' + block + '\n})')
    for fn in (scenario1_partial_lyrics, scenario2_70pct_ending, scenario3_chorus_jump):
        try:
            fn()
        except Exception:
            traceback.print_exc()
            check(fn.__name__ + ' 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))

    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, results=RESULTS)
    with open(os.path.join(HERE, 'results_user_scenarios.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS ===' % (summary['passed'], summary['total']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
