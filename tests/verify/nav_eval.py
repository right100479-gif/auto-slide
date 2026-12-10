#!/usr/bin/env python3
"""v7.7 검증 — 박자만으로 자동 넘김 · 곡 범위 가사 점프 · 다음 곡 전환.

`index.html` 의 실제 자바스크립트를 QuickJS(headless_sim 의 가짜 DOM/오디오)로 그대로 실행합니다.
제품 코드는 이 폴더를 참조하지 않습니다(테스트 전용).

    python3 nav_eval.py [--real /path/to/song.mp3]

시나리오
 ① 음성인식 없이 박자만으로 다음 장 자동 넘김 (8박/90BPM, 4박/120BPM)
 ② 현재 곡 안에서만 점프 · 다른 곡 오점프 차단
 ③ 곡 마지막 장 → 준비된 다음 곡 첫 장 전환
 ④ 인도자가 다음 곡 가사를 부르면 다음 곡 해당 장으로 이동
 ⑤ 강한 발성/특정 가사 점프 + 잡음·회중 합창·반복 오작동 차단
 ⑥ 실제 음원 「우리 죄로 인해」 + v7.6 회귀(가사 인식 자동 넘김·박자 스냅)
"""
import argparse
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import headless_sim as hs  # noqa: E402
import beat_eval as be  # noqa: E402

DEFAULT_REAL = os.environ.get('REAL_AUDIO', '')

RESULTS = []
FAILS = []


def check(name, ok, detail):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail))
    if not ok:
        FAILS.append(name)
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False))


def features_of(path, seconds=None, tile=False):
    x = be.decode_audio(path)
    if seconds:
        x = x[:int(seconds * 48000)]
    times, rms, flux = be.analyser_features(x)
    acc, out = 0, []
    for f in flux:
        acc += float(f)
        if acc > 250:
            acc = 0
        out.append(int(round(min(255, max(0, acc)))))
    rms = [round(float(v), 5) for v in rms]
    if tile and seconds and len(rms):
        reps = int(seconds * 60 // len(rms)) + 1
        rms = (rms * reps)[:int(seconds * 60)]
        out = (out * reps)[:int(seconds * 60)]
    return dict(rms=rms, bytes=out, n=len(rms))


SETUP = r'''
globalThis.__nav = {
  load(spec) {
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
  },
  resetSim() {
    __sim.clock = 0; __sim.frameIndex = 0; __sim.timers = []; __sim.rafCb = null;
    __sim.marks = []; __sim.lockedFrames = 0; __sim.totalFrames = 0; __sim.pendingMark = null;
    __sim.lastIndex = 0; __sim.bpmSamples = []; __sim.nextBpmSample = 0; __sim.onStep = null;
  },
  marks() { return __sim.marks.map(m => ({ t: Math.round(m.t), from: m.from, to: m.to })); }
};
'''

SPEC_AB = [
    {"title": "곡A", "verse": "1절", "text": "내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡A", "verse": "2절", "text": "이 작은 나의 마음 알아주시고\n한없는 사랑으로 감싸주시네"},
    {"title": "곡A", "verse": "후렴", "text": "나의 모든 발걸음 인도하시네\n주님만 예배하게 하소서"},
    {"title": "곡B", "verse": "1절", "text": "이곳에 생명 샘 솟아나네\n눈물 골짝 지나갈 때에"},
    {"title": "곡B", "verse": "후렴", "text": "꽃들도 구름도 바람도 넓은 바다도\n찬양하라 찬양하라 예수를"},
    {"title": "곡B", "verse": "2절", "text": "메마른 땅에 단비 내리네\n새 노래로 주를 찬양하네"},
    {"title": "곡C", "verse": "1절", "text": "시간을 뚫고 이 땅에 오신\n우리 없는 하늘 원치 않아"},
]

SPEC_12 = [{"title": "곡A", "text": "가사 한 줄입니다 %d\n두 번째 줄입니다 %d" % (i, i)} for i in range(12)]
SPEC_AB3 = [{"title": "곡A", "text": "가사 A%d\n두 줄 A%d" % (i, i)} for i in range(3)] + \
           [{"title": "곡B", "text": "가사 B%d\n두 줄 B%d" % (i, i)} for i in range(3)]


def new_ctx():
    ctx = hs.new_context()
    ctx.eval(SETUP)
    return ctx


def run_beat(path, seconds, beats, spec, listening=False, beat_only=True, tile=True, trace=False):
    ctx = new_ctx()
    feats = features_of(path, seconds=seconds, tile=tile)
    ctx.eval('__sim.features = ' + json.dumps(feats) + ';')
    ctx.eval('__nav.resetSim();')
    ctx.eval('__nav.load(' + json.dumps(spec, ensure_ascii=False) + ');')
    ctx.eval(
        '__app.beatSettings.beatOnly = ' + ('true' if beat_only else 'false') + ';\n'
        '__app.beatSettings.beatsPerSlide = ' + str(beats) + ';\n'
        "__app.liveDisplay = 'flex';\n"
        '__app.isListening = ' + ('true' if listening else 'false') + ';\n'
    )
    if trace:
        ctx.eval('''
        __sim.trace = [];
        __sim.onStep = function () {
          __sim.trace.push([Math.round(__sim.clock), __app.isBeatLocked() ? 1 : 0, beatState.voiceStrong ? 1 : 0]);
        };
        ''')
    ctx.eval('__app.startBeatDetection();')
    hs.flush(ctx)
    ctx.eval('__sim.step(' + str(int(seconds * 60)) + ')')
    out = json.loads(ctx.eval(r'''
    (function(){
      return JSON.stringify({
        bpm: __app.beatState.bpm,
        lockedRatio: Math.round(__sim.lockedFrames / Math.max(1, __sim.totalFrames) * 100) / 100,
        marks: __nav.marks(),
        finalIndex: __app.currentIndex,
        song: __app.slides[__app.currentIndex] ? __app.slides[__app.currentIndex].songTitle : null,
        beats: beatAdvanceState.beats,
        counterText: document.getElementById('beat-count').textContent,
        nextSongText: document.getElementById('next-song-title').innerText,
        errors: __sim.errors.slice(0, 3),
        traceStats: (function () {
          if (!__sim.trace) return null;
          const tr = __sim.trace, ms = __nav.marks(), intervals = [];
          for (let i = 1; i < ms.length; i++) {
            const a = ms[i - 1].t, b = ms[i].t;
            const slice = tr.filter(x => x[0] >= a && x[0] <= b);
            const lock = slice.length ? slice.reduce((s, x) => s + x[1], 0) / slice.length : 0;
            intervals.push({ from: ms[i - 1].to, to: ms[i].to, ms: b - a, lock: Math.round(lock * 100) / 100 });
          }
          const all = Math.max(1, tr.length);
          return {
            frames: tr.length,
            lockRatio: Math.round(tr.reduce((s, x) => s + x[1], 0) / all * 100) / 100,
            strongRatio: Math.round(tr.reduce((s, x) => s + x[2], 0) / all * 100) / 100,
            intervals: intervals
          };
        })()
      });
    })()
    '''))
    return ctx, out


# ---------------------------------------------------------------- ① 박자만으로 넘김
def scenario_beat_only():
    path = os.path.join(HERE, 'audio/metronome_90bpm.wav')
    ctx, out = run_beat(path, 40, 8, SPEC_12, listening=False)
    marks = out['marks']
    intervals = [marks[i + 1]['t'] - marks[i]['t'] for i in range(len(marks) - 1)]
    expected = 8 * 60 / 90 * 1000
    err = max(abs(v - expected) for v in intervals) if intervals else 1e9
    check('①-1 음성인식 OFF · 8박(90BPM) 자동 넘김', len(marks) >= 5 and err <= 120,
          dict(advances=len(marks), intervals_ms=intervals, expected_ms=round(expected), max_err_ms=round(err),
               bpm=out['bpm'], lockedRatio=out['lockedRatio'], finalIndex=out['finalIndex'],
               counter=out['counterText']))
    check('①-2 라이브 카운터 표시(몇 박째/남은 박)', '/' in out['counterText'] and '박' in out['counterText'],
          dict(counter=out['counterText'], beats=out['beats']))

    path = os.path.join(HERE, 'audio/loop_120bpm.wav')
    ctx, out = run_beat(path, 14, 4, SPEC_12, listening=False)
    marks = out['marks']
    intervals = [marks[i + 1]['t'] - marks[i]['t'] for i in range(len(marks) - 1)]
    expected = 4 * 60 / 120 * 1000
    err = max(abs(v - expected) for v in intervals) if intervals else 1e9
    check('①-3 4박(120BPM) 자동 넘김', len(marks) >= 4 and err <= 120,
          dict(advances=len(marks), intervals_ms=intervals, expected_ms=round(expected), max_err_ms=round(err)))

    # 가사 인식이 살아 있는 동안에는 박자가 앞서 나가도 기다린다(이중 넘김 방지)
    ctx = new_ctx()
    feats = features_of(os.path.join(HERE, 'audio/loop_120bpm.wav'), seconds=26, tile=True)
    ctx.eval('__sim.features = ' + json.dumps(feats) + ';')
    ctx.eval('__nav.resetSim();')
    ctx.eval('__nav.load(' + json.dumps(SPEC_12, ensure_ascii=False) + ');')
    ctx.eval('''
    __app.beatSettings.beatOnly = true; __app.beatSettings.beatsPerSlide = 4;
    __app.liveDisplay = 'flex'; __app.isListening = true;
    __sim.onStep = function () { lastSpeechResultTime = Date.now(); __app.setProgress(100); };
    ''')
    ctx.eval('__app.startBeatDetection();')
    hs.flush(ctx)
    ctx.eval('__sim.step(' + str(int(20 * 60)) + ')')
    held = json.loads(ctx.eval('JSON.stringify({marks: __nav.marks(), beats: beatAdvanceState.beats, ready: beatAdvanceState.ready})'))
    # 이제 가사 인식을 끊고 5초 더
    ctx.eval('__sim.onStep = null; lastSpeechResultTime = -100000; __app.setProgress(0);')
    ctx.eval('__sim.step(' + str(int(5 * 60)) + ')')
    released = json.loads(ctx.eval('JSON.stringify({marks: __nav.marks(), beats: beatAdvanceState.beats, index: __app.currentIndex})'))
    check('①-4 가사 인식 중에는 박자 넘김을 멈추고, 끊기면 다시 넘김',
          len(held['marks']) <= 1 and len(released['marks']) >= 1,
          dict(held_advances=len(held['marks']), held_beats=held['beats'], held_ready=held['ready'],
               after_release_advances=len(released['marks']), after_release_index=released['index']))


# ---------------------------------------------------------------- ②③④⑤ 가사 점프
def scenario_jump():
    ctx = new_ctx()
    ctx.eval('__nav.load(' + json.dumps(SPEC_AB, ensure_ascii=False) + ');')
    core = json.loads(ctx.eval(r'''
    (function () {
      const out = {};
      const at = (i) => getSongContext(slidesData, i);
      out.ctx = [at(0).current, at(0).next, at(3).next, at(7).next];
      out.sameSong = detectSpeechJump({ slides: slidesData, index: 0, speech: '이작은나의마음알아주시고', strong: true, nowMs: 10000, lastJump: null });
      out.farSong = detectSpeechJump({ slides: slidesData, index: 0, speech: '시간을뚫고이땅에오신우리없는하늘원치않아', strong: true, nowMs: 10000, lastJump: null });
      out.selfRepeat = detectSpeechJump({ slides: slidesData, index: 0, speech: '내모습이대로사랑하시네', strong: true, nowMs: 10000, lastJump: null });
      out.weakPartial = detectSpeechJump({ slides: slidesData, index: 0, speech: '이작은나의마음', strong: false, nowMs: 10000, lastJump: null });
      out.weakExact = detectSpeechJump({ slides: slidesData, index: 0, speech: '이작은나의마음알아주시고', strong: false, nowMs: 10000, lastJump: null });
      out.nextSong = detectSpeechJump({ slides: slidesData, index: 3, speech: '꽃들도구름도바람도넓은바다도', strong: true, nowMs: 10000, lastJump: null });
      out.nextSongFar = detectSpeechJump({ slides: slidesData, index: 3, speech: '메마른땅에단비내리네', strong: true, nowMs: 10000, lastJump: { index: 6, at: 8000, segment: '메마른땅에단비내리네', scope: 'next' } });
      out.cooldown = detectSpeechJump({ slides: slidesData, index: 0, speech: '이작은나의마음알아주시고', strong: true, nowMs: 10500, lastJump: { index: 2, at: 10000, segment: 'x', scope: 'current' } });
      out.afterCooldown = detectSpeechJump({ slides: slidesData, index: 0, speech: '이작은나의마음알아주시고', strong: true, nowMs: 12000, lastJump: { index: 2, at: 10000, segment: 'x', scope: 'current' } });
      out.noise = detectSpeechJump({ slides: slidesData, index: 0, speech: '아멘할렐루야주님감사합니다', strong: true, nowMs: 20000, lastJump: null });
      return JSON.stringify(out);
    })()
    '''))
    check('②-1 곡 구간 인식(현재 곡/다음 곡)', core['ctx'][0]['title'] == '곡A' and core['ctx'][0]['end'] == 3
          and core['ctx'][1]['title'] == '곡B' and core['ctx'][2]['title'] == '곡B' and core['ctx'][3] is None,
          dict(contexts=core['ctx']))
    check('②-2 같은 곡 안 강한 발성 → 해당 장으로 점프',
          core['sameSong'] and core['sameSong']['index'] == 2 and core['sameSong']['scope'] == 'current',
          dict(result=core['sameSong']))
    check('②-3 다른 곡(C) 가사는 무시 (오점프 차단)', core['farSong'] is None, dict(result=core['farSong']))
    check('②-4 지금 부르는 장의 가사 반복은 점프하지 않음', core['selfRepeat'] is None, dict(result=core['selfRepeat']))
    check('③-1 곡A 마지막 장의 다음 곡 = 곡B', core['ctx'][2]['title'] == '곡B', dict(next=core['ctx'][2]))
    check('④-1 다음 곡 가사 발성 → 다음 곡 해당 장으로',
          core['nextSong'] and core['nextSong']['index'] == 5 and core['nextSong']['scope'] == 'next',
          dict(result=core['nextSong']))
    check('④-2 다음 곡에서도 같은 가사 반복(4초)은 막음', core['nextSongFar'] is None, dict(result=core['nextSongFar']))
    check('⑤-1 약한 발성 + 일부만 말함 → 점프 없음', core['weakPartial'] is None, dict(result=core['weakPartial']))
    check('⑤-2 약한 발성이라도 가사 한 줄을 그대로 → 점프', core['weakExact'] and core['weakExact']['index'] == 2,
          dict(result=core['weakExact']))
    check('⑤-3 점프 쿨다운(1.2초) 안에서는 반복 점프 금지', core['cooldown'] is None, dict(result=core['cooldown']))
    check('⑤-4 쿨다운이 지나면 다시 점프', core['afterCooldown'] is not None, dict(result=core['afterCooldown']))
    check('⑤-5 가사와 무관한 잡음/추임새는 점프 없음', core['noise'] is None, dict(result=core['noise']))

    # 실제 checkSpeechMatch 경로(음성인식 결과 → 점프) 검증
    ctx = new_ctx()
    ctx.eval('__nav.load(' + json.dumps(SPEC_AB, ensure_ascii=False) + ');')
    live = json.loads(ctx.eval(r'''
    (function () {
      const out = {};
      __sim.clock = 5000;
      __app.liveDisplay = 'flex'; __app.isListening = true;
      beatState.running = true; beatState.voiceStrong = true;      // 인도자가 강하게 부름
      currentIndex = 0;
      jumpBuffer = '이작은나의마음알아주시고';
      checkSpeechMatch();
      out.jumpIndex = currentIndex;
      out.jumpNote = document.getElementById('voice-preview').textContent;

      __sim.clock = 8000;                                          // 쿨다운 경과
      currentIndex = 3; lastTriggerTime = 0; slideView.src = '';
      jumpBuffer = '꽃들도구름도바람도넓은바다도';                  // 다음 곡(곡B) 첫 장
      checkSpeechMatch();
      out.nextSongIndex = currentIndex;

      __sim.clock = 12000; currentIndex = 0; lastTriggerTime = 0; lastJumpAt = 0;
      jumpBuffer = '시간을뚫고이땅에오신우리없는하늘원치않아';      // 곡C — 범위 밖
      checkSpeechMatch();
      out.farIndex = currentIndex;

      __sim.clock = 16000; currentIndex = 0; lastTriggerTime = 0; lastJumpAt = 0;
      beatState.voiceStrong = false;                               // 약한 발성 + 일부 가사
      jumpBuffer = '이작은나의마음';
      checkSpeechMatch();
      out.weakIndex = currentIndex;
      return JSON.stringify(out);
    })()
    '''))
    check('②-5 실제 음성 경로: 같은 곡 강한 발성 → 점프', live['jumpIndex'] == 2, dict(result=live['jumpIndex']))
    check('④-3 실제 음성 경로: 다음 곡 가사 → 다음 곡 장', live['nextSongIndex'] == 5, dict(result=live['nextSongIndex']))
    check('②-6 실제 음성 경로: 범위 밖 곡 가사 → 그대로', live['farIndex'] == 0, dict(result=live['farIndex']))
    check('⑤-6 실제 음성 경로: 약한 발성/일부 가사 → 그대로', live['weakIndex'] == 0, dict(result=live['weakIndex']))

    # 절수 지시도 곡 안에서만
    ctx = new_ctx()
    ctx.eval('__nav.load(' + json.dumps(SPEC_AB, ensure_ascii=False) + ');')
    verse = json.loads(ctx.eval(r'''
    (function () {
      const out = {};
      __sim.clock = 5000; __app.liveDisplay = 'flex'; __app.isListening = true;
      currentIndex = 4; lastTriggerTime = 0; lastJumpAt = 0;   // 곡B 안
      jumpBuffer = '후렴';
      checkSpeechMatch();
      out.chorusIndex = currentIndex;
      out.chorusSong = slidesData[currentIndex].songTitle;
      out.chorusVerse = slidesData[currentIndex].verseLabel;
      return JSON.stringify(out);
    })()
    '''))
    check('②-7 「후렴」 지시는 지금 곡(곡B) 안에서만 이동',
          verse['chorusIndex'] == 5 and verse['chorusSong'] == '곡B' and verse['chorusVerse'] == '후렴',
          dict(result=verse))


# ---------------------------------------------------------------- ③ 곡 경계 전환
def scenario_song_boundary():
    ctx, out = run_beat(os.path.join(HERE, 'audio/loop_120bpm.wav'), 16, 4, SPEC_AB3, listening=False)
    marks = out['marks']
    boundary = [m for m in marks if m['from'] == 2 and m['to'] == 3]
    ctx2 = new_ctx()
    check('③-2 박자 자동 넘김으로 곡A 마지막 장 → 곡B 첫 장',
          len(boundary) == 1 and out['finalIndex'] >= 4 and out['song'] == '곡B',
          dict(marks=marks, finalIndex=out['finalIndex'], song=out['song'], bpm=out['bpm']))
    # 가사(STT) 자동 넘김 경로에서도 곡 경계를 넘어 다음 곡 첫 장으로
    ctx4 = new_ctx()
    ctx4.eval('__nav.load(' + json.dumps(SPEC_AB3, ensure_ascii=False) + ');')
    stt_cross = json.loads(ctx4.eval(r'''
    (function () {
      __sim.clock = 5000;
      __app.liveDisplay = 'flex'; __app.isListening = true;
      __app.beatSettings.snapEnabled = false;          // 박자 스냅 없이 기존 가사 규칙만
      currentIndex = 2; lastTriggerTime = 0; updateSlide(2);   // 곡A 마지막 장
      requestAdvance('끝가사 확인');
      return JSON.stringify({ index: currentIndex, song: slidesData[currentIndex].songTitle,
                              beats: beatAdvanceState.beats, nextSong: document.getElementById('next-song-title').innerText });
    })()
    '''))
    check('③-4 가사 자동 넘김으로도 곡A 마지막 장 → 곡B 첫 장 · 박자 카운터 0으로 리셋',
          stt_cross['index'] == 3 and stt_cross['song'] == '곡B' and stt_cross['beats'] == 0
          and stt_cross['nextSong'] == '마지막 곡',
          dict(result=stt_cross))

    # 곡 경계에서 다음 곡 표시가 바뀌는지
    ctx3, out3 = run_beat(os.path.join(HERE, 'audio/loop_120bpm.wav'), 12, 4, SPEC_AB3, listening=False)
    info = json.loads(ctx3.eval('JSON.stringify({next: document.getElementById("next-song-title").innerText, song: document.getElementById("current-song-title").innerText})'))
    check('③-3 모니터의 현재 곡/다음 곡 표시', info['song'] == '곡B' and info['next'] == '마지막 곡',
          dict(display=info, finalIndex=out3['finalIndex']))


# ---------------------------------------------------------------- ⑥ 실제 음원
def scenario_real(path):
    if not path or not os.path.exists(path):
        print('SKIP ⑥ 실제 음원 검증 (--real 또는 REAL_AUDIO 로 실제 찬양 파일을 지정하세요)')
        return
    ctx, out = run_beat(path, 70, 8, SPEC_12, listening=False, tile=False, trace=True)
    marks = out['marks']
    period_ms = 60000 / out['bpm'] if out['bpm'] else 0
    expected = 8 * period_ms
    stats = out['traceStats']
    locked_intervals = [iv for iv in stats['intervals'] if iv['lock'] >= 0.9]
    errs = [abs(iv['ms'] - expected) for iv in locked_intervals]
    all_intervals = [iv['ms'] for iv in stats['intervals']]
    check('⑥-1 실제 찬양 · 박자만으로 자동 넘김(8박)',
          130 <= out['bpm'] <= 145 and len(marks) >= 6 and len(locked_intervals) >= 3
          and max(errs) <= 400,
          dict(bpm=out['bpm'], lockedRatio=out['lockedRatio'], advances=len(marks),
               expected_ms=round(expected), all_intervals_ms=all_intervals,
               locked_intervals=[dict(iv, err_ms=round(abs(iv['ms'] - expected))) for iv in locked_intervals],
               max_err_ms=round(max(errs)) if errs else None))
    # v7.6 회귀: 가사 조건 + 박자 스냅은 그대로 (beatOnly=false 로 v7.6 동작만 분리 측정)
    ctx = new_ctx()
    feats = features_of(path, seconds=40, tile=False)
    ctx.eval('__sim.features = ' + json.dumps(feats) + ';')
    ctx.eval('__nav.resetSim();')
    ctx.eval('__nav.load(' + json.dumps(SPEC_12, ensure_ascii=False) + ');')
    ctx.eval('''
    __app.beatSettings.beatOnly = false;
    __app.liveDisplay = 'flex'; __app.isListening = true;
    __sim.onStep = function () {
      const t = __sim.clock / 1000;
      if (t >= 20 && t <= 26) { __app.setProgress(100); __app.setEndingBuffer(slidesData[__app.currentIndex].endingTriggers[0]); }
    };
    ''')
    ctx.eval('__app.startBeatDetection();')
    hs.flush(ctx)
    ctx.eval('__sim.step(' + str(int(30 * 60)) + ')')
    reg = json.loads(ctx.eval('JSON.stringify({marks: __nav.marks(), locked: Math.round(__sim.lockedFrames/Math.max(1,__sim.totalFrames)*100)/100, bpm: __app.beatState.bpm})'))
    check('⑥-2 v7.6 회귀: 가사 끝가사 확인 → 박자 스냅 자동 넘김',
          len(reg['marks']) >= 1 and reg['marks'][0]['to'] == 1,
          dict(marks=reg['marks'], locked=reg['locked'], bpm=reg['bpm']))


def scenario_voice_energy():
    # 마이크 에너지가 최근 평균보다 크게 올라갈 때만 '강한 발성'으로 잡혀야 합니다.
    # 메트로놈(또렷한 타격)은 잡히고, 박자 없는 잔잡음은 거의 잡히지 않아야 합니다.
    _, metro = run_beat(os.path.join(HERE, 'audio/metronome_90bpm.wav'), 15, 8, SPEC_12, listening=False, trace=True)
    _, noise = run_beat(os.path.join(HERE, 'audio/noise_only.wav'), 15, 8, SPEC_12, listening=False, trace=True)
    m, n = metro['traceStats'], noise['traceStats']
    check('⑤-7 강한 발성 감지: 타격음에는 반응, 잔잡음에는 반응하지 않음',
          m['strongRatio'] > 0.05 and n['strongRatio'] < m['strongRatio'] * 0.6,
          dict(metronome_strong=m['strongRatio'], noise_strong=n['strongRatio'],
               metronome_lock=m['lockRatio'], noise_lock=n['lockRatio']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--real', default=DEFAULT_REAL)
    args = ap.parse_args()

    print('inline script syntax/load check ...')
    html = open(hs.INDEX, encoding='utf-8').read()
    blocks = hs.extract_scripts(html)
    import quickjs
    for idx, block in enumerate(blocks):
        quickjs.Context().eval('(function(){' + block + '\n})')
    print('syntax OK, blocks:', [len(b) for b in blocks])
    ctx = new_ctx()
    ui = json.loads(ctx.eval(r'''
    (function () {
      return JSON.stringify({
        beatOnlyToggle: !!document.getElementById('beat-only-toggle'),
        perSlide: !!document.getElementById('beat-per-slide'),
        counter: !!document.getElementById('beat-count'),
        nextSong: !!document.getElementById('next-song-title'),
        beatOnlyButton: !!document.getElementById('btn-beat-only'),
        defaults: JSON.parse(JSON.stringify(__app.beatSettings)),
        options: document.getElementById('beat-per-slide') ? null : null
      });
    })()
    '''))
    check('UI-1 v7.7 설정·모니터 요소 존재', all([ui['beatOnlyToggle'], ui['perSlide'], ui['counter'],
                                              ui['nextSong'], ui['beatOnlyButton']]), dict(ui=ui))
    check('UI-2 기본값: 음성 없이 박자만 넘김 ON · 8박', ui['defaults']['beatOnly'] is True
          and ui['defaults']['beatsPerSlide'] == 8, dict(defaults=ui['defaults']))

    try:
        scenario_beat_only()
    except Exception:
        traceback.print_exc()
        check('① 시나리오 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))
    try:
        scenario_jump()
    except Exception:
        traceback.print_exc()
        check('②④⑤ 시나리오 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))
    try:
        scenario_song_boundary()
    except Exception:
        traceback.print_exc()
        check('③ 시나리오 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))
    try:
        scenario_voice_energy()
    except Exception:
        traceback.print_exc()
        check('⑤ 발성 감지 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))
    try:
        scenario_real(args.real)
    except Exception:
        traceback.print_exc()
        check('⑥ 실제 음원 실행', False, dict(error=traceback.format_exc().splitlines()[-1]))

    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, results=RESULTS)
    with open(os.path.join(HERE, 'results_nav.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS ===' % (summary['passed'], summary['total']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
