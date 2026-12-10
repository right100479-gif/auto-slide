#!/usr/bin/env python3
"""index.html 의 실제 자바스크립트를 QuickJS 로 그대로 실행해 검증한다.

- 인라인 <script> 2개 문법 검사
- 가짜 DOM/오디오/타이머 위에서 페이지 스크립트 로드(초기화 오류 확인)
- 실제 음원에서 뽑은 프레임 특징을 가짜 AnalyserNode 로 흘려
  beatAnalysisLoop → 온셋 → 템포 → 잠금 판단 → 스냅 예약 → updateSlide 까지 실행

v7.7 부터 박자만으로 넘기는 카운터(beatOnly)는 이 파일에서 끄고(v7.6 체인만 분리 측정),
곡 범위·가사 점프·박자 카운터는 nav_eval.py 에서 검증합니다.

    python3 headless_sim.py
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
INDEX = os.path.join(ROOT, 'index.html')
# 실제 음원은 저장소에 넣지 않습니다. 환경변수로 경로를 넘기면 그 곡도 함께 검사합니다.
REAL = os.environ.get('REAL_AUDIO', '')

STUBS = r'''
globalThis.__sim = {
    clock: 0, fps: 60, frameIndex: 0, timers: [], intervals: [], rafCb: null, seq: 1,
    features: { rms: [], flux: [], bytes: [] }, log: [], errors: [],
    marks: [], pendingMark: null, lastIndex: 0, onStep: null, lockedFrames: 0, totalFrames: 0,
    bpmSamples: [], nextBpmSample: 0
};

function Elem(id) {
    this.id = id || ''; this.style = {};
    this.classList = {
        _set: new Set(),
        add: (...c) => c.forEach(x => this.classList._set.add(x)),
        remove: (...c) => c.forEach(x => this.classList._set.delete(x)),
        contains: (c) => this.classList._set.has(c),
        toggle: (c, force) => {
            const on = force === undefined ? !this.classList._set.has(c) : !!force;
            if (on) this.classList._set.add(c); else this.classList._set.delete(c);
            return on;
        }
    };
    this.children = []; this.innerHTML = ''; this.textContent = ''; this.className = '';
    this.value = ''; this.checked = false; this.disabled = false; this.title = '';
    this.src = ''; this.files = []; this.placeholder = ''; this.dataset = {};
    this.width = 1920; this.height = 1080;
}
Elem.prototype.addEventListener = function () {};
Elem.prototype.removeEventListener = function () {};
Elem.prototype.appendChild = function (c) { this.children.push(c); return c; };
Elem.prototype.remove = function () {};
Elem.prototype.scrollIntoView = function () {};
Elem.prototype.setAttribute = function (k, v) { this[k] = v; };
Elem.prototype.focus = function () {};
Elem.prototype.blur = function () {};
Elem.prototype.getContext = function () {
    const noop = () => {};
    return {
        createLinearGradient: () => ({ addColorStop: noop }),
        createRadialGradient: () => ({ addColorStop: noop }),
        measureText: () => ({ width: 40 }),
        fillRect: noop, fillText: noop, beginPath: noop, arc: noop, fill: noop,
        strokeText: noop, save: noop, restore: noop, translate: noop, rotate: noop,
        moveTo: noop, lineTo: noop, stroke: noop, clip: noop, drawImage: noop,
        set fillStyle(v) {}, get fillStyle() { return '#000'; },
        set font(v) {}, get font() { return '16px sans-serif'; },
        set textAlign(v) {}, set textBaseline(v) {}, set shadowColor(v) {}, set shadowBlur(v) {}
    };
};
Elem.prototype.toDataURL = function () { return 'data:image/png;base64,AAAA'; };
Elem.prototype.querySelector = function () { return new Elem('sub'); };
Elem.prototype.querySelectorAll = function () { return []; };

const __elems = {};
globalThis.document = {
    getElementById(id) { if (!__elems[id]) __elems[id] = new Elem(id); return __elems[id]; },
    createElement(tag) { return new Elem(tag); },
    querySelector(sel) { return new Elem(sel); },
    querySelectorAll() { return []; },
    addEventListener() {},
    body: new Elem('body'), documentElement: new Elem('html'),
    write() {}, close() {}
};
globalThis.window = globalThis;
globalThis.navigator = { mediaDevices: { getUserMedia: async () => ({
    getAudioTracks: () => [{ readyState: 'live' }], getTracks: () => [{ stop() {} }] }) } };
const __store = {};
globalThis.localStorage = {
    getItem: (k) => (k in __store ? __store[k] : null),
    setItem: (k, v) => { __store[k] = String(v); },
    removeItem: (k) => { delete __store[k]; }
};
globalThis.console = { log() {}, warn(...a) { __sim.log.push(a.join(' ')); },
    error(...a) { __sim.errors.push(a.join(' ')); } };

const __RealDate = Date;
globalThis.Date = class extends __RealDate {
    constructor(...args) { super(...(args.length ? args : [__sim.clock])); }
    static now() { return __sim.clock; }
    toString() { return new __RealDate(__sim.clock).toString(); }
};
globalThis.performance = { now: () => __sim.clock };

globalThis.setTimeout = function (fn, ms) { const id = __sim.seq++; __sim.timers.push({ id, at: __sim.clock + (ms || 0), fn }); return id; };
globalThis.clearTimeout = function (id) { __sim.timers = __sim.timers.filter(t => t.id !== id); };
globalThis.setInterval = function (fn, ms) { const id = __sim.seq++; __sim.intervals.push({ id, every: ms || 1, next: __sim.clock + (ms || 1), fn }); return id; };
globalThis.clearInterval = function (id) { __sim.intervals = __sim.intervals.filter(t => t.id !== id); };
globalThis.requestAnimationFrame = function (fn) { __sim.rafCb = fn; return 1; };
globalThis.cancelAnimationFrame = function () { __sim.rafCb = null; };
globalThis.alert = function () {};

function FakeAnalyser() {
    this.fftSize = 1024;
    this.frequencyBinCount = 512;
    this.smoothingTimeConstant = 0.45;
    this.sampleRate = 48000;
}
FakeAnalyser.prototype.getFloatTimeDomainData = function (buf) {
    const i = Math.min(__sim.frameIndex, __sim.features.rms.length - 1);
    const v = __sim.features.rms[i] || 0;
    for (let k = 0; k < buf.length; k++) buf[k] = v;
};
FakeAnalyser.prototype.getByteFrequencyData = function (buf) {
    const i = Math.min(__sim.frameIndex, __sim.features.bytes.length - 1);
    const v = __sim.features.bytes[i] || 0;
    buf.fill(0);
    const binHz = this.sampleRate / this.fftSize;
    const lo = Math.max(1, Math.floor(70 / binHz));
    const hi = Math.min(buf.length - 1, Math.floor(3000 / binHz));
    for (let k = lo; k <= hi; k++) buf[k] = v;
    __sim.frameIndex++;
};
globalThis.AudioContext = function () {
    this.sampleRate = 48000;
    this.state = 'running';
    this.destination = {};
    Object.defineProperty(this, 'currentTime', { get: () => __sim.clock / 1000 });
    this.createAnalyser = () => new FakeAnalyser();
    this.createMediaStreamSource = () => ({ connect() {}, disconnect() {} });
    this.resume = async () => {};
    this.close = async () => {};
};
globalThis.webkitAudioContext = globalThis.AudioContext;
globalThis.SpeechRecognition = undefined;
globalThis.webkitSpeechRecognition = undefined;

__sim.step = function (steps) {
    for (let s = 0; s < steps; s++) {
        __sim.clock += 1000 / __sim.fps;
        for (const it of __sim.intervals.slice()) {
            let guard = 0;
            while (__sim.clock >= it.next && guard++ < 10) { it.next += it.every; it.fn(); }
        }
        const due = __sim.timers.filter(t => t.at <= __sim.clock);
        __sim.timers = __sim.timers.filter(t => t.at > __sim.clock);
        for (const t of due) t.fn();
        const cb = __sim.rafCb;
        __sim.rafCb = null;
        if (cb) cb();
        if (__app.beatState.running) {
            __sim.totalFrames++;
            if (__app.isBeatLocked()) __sim.lockedFrames++;
            if (__sim.clock >= __sim.nextBpmSample) {
                __sim.nextBpmSample = __sim.clock + 250;
                __sim.bpmSamples.push([__sim.clock / 1000, __app.beatState.bpm]);
            }
        }
        if (__app.pendingAdvance && !__sim.pendingMark) {
            __sim.pendingMark = { t: __sim.clock, waitMs: __app.pendingAdvance.waitMs, reason: __app.pendingAdvance.reason };
        }
        if (!__app.pendingAdvance) __sim.pendingMark = null;
        if (__app.currentIndex !== __sim.lastIndex) {
            __sim.marks.push({ t: __sim.clock, from: __sim.lastIndex, to: __app.currentIndex,
                planned: __sim.lastPending });
            __sim.lastIndex = __app.currentIndex;
        }
        __sim.lastPending = __sim.pendingMark ? { t: __sim.pendingMark.t, waitMs: __sim.pendingMark.waitMs } : null;
        if (__sim.onStep) __sim.onStep();
    }
};
'''


def extract_scripts(html):
    return re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, flags=re.S)


BRIDGE = r'''
globalThis.__app = {
    get isListening() { return isListening; }, set isListening(v) { isListening = v; },
    get slides() { return slidesData; },
    get currentIndex() { return currentIndex; },
    get liveDisplay() { return liveScreen.style.display; }, set liveDisplay(v) { liveScreen.style.display = v; },
    setProgress(v) { updateProgressBar(v); },
    setEndingBuffer(v) { endingBuffer = v; },
    get beatState() { return beatState; },
    get beatSettings() { return beatSettings; },
    get beatTempo() { return beatTempo; },
    get beatRecentBpms() { return beatRecentBpms; },
    get pendingAdvance() { return pendingAdvance; },
    startBeatDetection, stopBeatDetection,
    isBeatLocked, isTempoStable, getBeatInfoNow,
    planBeatSnap, nextBeatAfter, estimateTempoFromOnsets, createOnsetDetector,
    evaluateAutoAdvance, updateSlide, renderBeatStatus, loadBeatSettings, BEAT_CORE
};
__app.loadBeatSettings();
'''


def new_context():
    import quickjs
    ctx = quickjs.Context()
    ctx.set_time_limit(280)
    html = io.open(INDEX, encoding='utf-8').read()
    blocks = extract_scripts(html)
    ctx.eval(STUBS)
    ctx.eval(blocks[-1])
    ctx.eval(BRIDGE)
    return ctx


def flush(ctx):
    try:
        for _ in range(200):
            ctx.execute_pending_job()
    except Exception:
        pass


def features_of(path):
    import beat_eval as be
    x = be.decode_audio(path)
    times, rms, flux = be.analyser_features(x)
    acc, out = 0, []
    for f in flux:
        acc += float(f)
        if acc > 250:
            acc = 0
        out.append(int(round(min(255, max(0, acc)))))
    return dict(rms=[round(float(v), 5) for v in rms], bytes=out, n=len(times))


def run_case(path, label, truth, condition_at, condition_len=6.0, snap=True, expect_quiet=False):
    ctx = new_context()
    feats = features_of(path)
    ctx.eval('__sim.features = ' + json.dumps(feats) + ';')
    ctx.eval(r'''
    __sim.clock = 0; __sim.frameIndex = 0; __sim.timers = []; __sim.rafCb = null;
    __sim.marks = []; __sim.lockedFrames = 0; __sim.totalFrames = 0; __sim.pendingMark = null; __sim.lastIndex = 0;
    __sim.bpmSamples = []; __sim.nextBpmSample = 0;
    __app.slides.length = 0;
    for (let i = 0; i < 8; i++) {
        __app.slides.push({
            index: i, fileUrl: 'data:image/png;base64,AAAA', rawText: '테스트 가사 ' + (i + 1),
            songTitle: '테스트곡', verseLabel: i === 0 ? '1절' : '후렴', isManual: true,
            keywordsSet: new Set(['테스트']), endingTriggers: ['마지막가사입니다'], firstWord: '테스트가사', lastWord: '마지막가사입니다'
        });
    }
    __app.beatSettings.snapEnabled = ''' + ('true' if snap else 'false') + ''';
    // v7.7: 이 스크립트는 v7.6 박자 스냅 체인만 분리 측정한다(박자만으로 넘김은 nav_eval.py 담당).
    __app.beatSettings.beatOnly = false;
    __app.updateSlide(0);
    __app.liveDisplay = 'flex';
    __app.isListening = true;
    ''')
    ctx.eval('__app.startBeatDetection();')
    flush(ctx)
    ctx.eval(r'''
    __sim.onStep = function () {
        const t = __sim.clock / 1000;
        if (t >= ''' + str(condition_at) + ''' && t <= ''' + str(condition_at + condition_len) + ''') {
            __app.setProgress(100);
            __app.setEndingBuffer('마지막가사입니다');
        }
    };
    ''')
    total_steps = int(feats['n'] / 60.0 * 60) - 4
    ctx.eval('__sim.step(' + str(total_steps) + ')')
    out = json.loads(ctx.eval(r'''
    (function () {
        const tempo = __app.beatTempo;
        return JSON.stringify({
            bpm: __app.beatState.bpm,
            tempo: tempo ? { bpm: tempo.bpm, confidence: Math.round(tempo.confidence * 100) / 100,
                             contrast: Math.round(tempo.contrast * 100) / 100, period: Math.round(tempo.period * 1000) / 1000,
                             phase: Math.round(tempo.phase * 1000) / 1000 } : null,
            status: __app.beatState.status,
            recentBpms: __app.beatRecentBpms.slice(),
            lockedRatio: Math.round(__sim.lockedFrames / Math.max(1, __sim.totalFrames) * 1000) / 1000,
            bpmStats: (function () {
                const v = __sim.bpmSamples.filter(x => x[0] > 5 && x[1] > 0).map(x => x[1]).sort((a, b) => a - b);
                if (!v.length) return null;
                const q = (p) => v[Math.min(v.length - 1, Math.floor(p * v.length))];
                const mean = v.reduce((a, b) => a + b, 0) / v.length;
                const sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) * (b - mean), 0) / v.length);
                return { n: v.length, median: Math.round(q(0.5) * 10) / 10, std: Math.round(sd * 100) / 100,
                         p10: Math.round(q(0.1) * 10) / 10, p90: Math.round(q(0.9) * 10) / 10 };
            })(),
            snapMarks: __sim.marks.filter(m => m.planned).length,
            totalMarks: __sim.marks.length,
            frames: __sim.totalFrames,
            marks: __sim.marks.slice(0, 4).map(m => ({ t: Math.round(m.t), from: m.from, to: m.to, planned: m.planned ? { t: Math.round(m.planned.t), waitMs: m.planned.waitMs } : null })),
            lags: __sim.marks.filter(m => m.planned).map(m => Math.round((m.t - (m.planned.t + m.planned.waitMs)) * 10) / 10),
            finalIndex: __app.currentIndex,
            errors: __sim.errors.slice(0, 3)
        });
    })()
    '''))
    out.update(label=label, truth_bpm=truth, condition_at=condition_at, snap_enabled=snap)
    if out['marks']:
        first = out['marks'][0]
        if first['planned']:
            out['commit_lag_ms'] = round(first['t'] - (first['planned']['t'] + first['planned']['waitMs']), 1)
        else:
            out['commit_lag_ms'] = round(first['t'] - condition_at * 1000, 1)
    return out, ctx


def mic_failure_check():
    """마이크를 못 잡았을 때: 박자 기능만 꺼지고 기존 자동넘김은 즉시 동작해야 한다."""
    ctx = new_context()
    ctx.eval(r'''
    navigator.mediaDevices.getUserMedia = async () => { const e = new Error('denied'); e.name = 'NotAllowedError'; throw e; };
    __sim.clock = 0; __sim.frameIndex = 0;
    __app.slides.length = 0;
    for (let i = 0; i < 4; i++) __app.slides.push({ index: i, fileUrl: 'data:image/png;base64,AAAA',
        rawText: '테스트', songTitle: '곡', verseLabel: '1절', isManual: true,
        keywordsSet: new Set(['테스트']), endingTriggers: ['마지막가사입니다'], firstWord: '테스트', lastWord: '마지막가사입니다' });
    __app.updateSlide(0);
    __app.liveDisplay = 'flex';
    __app.isListening = true;
    __app.startBeatDetection();
    ''')
    flush(ctx)
    out = json.loads(ctx.eval(r'''
    (function () {
        const status = __app.beatState.status;
        const running = __app.beatState.running;
        __app.setProgress(100);
        __app.setEndingBuffer('마지막가사입니다');
        __sim.step(260);
        return JSON.stringify({ status: status, running: running, finalIndex: __app.currentIndex,
                                pending: __app.pendingAdvance ? true : false,
                                hint: __app.beatState.statusText });
    })()
    '''))
    return out


def main():
    html = io.open(INDEX, encoding='utf-8').read()
    blocks = extract_scripts(html)
    print('inline script blocks:', [len(b) for b in blocks])
    import quickjs
    for idx, b in enumerate(blocks):
        try:
            quickjs.Context().eval('(function(){' + b + '\n})')
        except Exception as exc:
            print('SYNTAX ERROR block', idx, exc)
            sys.exit(1)
    print('syntax: OK')
    ctx = new_context()
    print('load: OK (stubbed DOM)')
    checks = json.loads(ctx.eval(r'''
    (function () {
        const out = {};
        out.hasBeatToggle = !!document.getElementById('beat-snap-toggle');
        out.defaults = JSON.parse(JSON.stringify(__app.beatSettings));
        out.lockedWhenIdle = __app.isBeatLocked();
        out.planNear = __app.planBeatSnap({ enabled: true, beat: { confidence: 0.8, nextBeatMs: 1250 }, nowMs: 1000, maxWaitMs: 400 });
        out.planFar = __app.planBeatSnap({ enabled: true, beat: { confidence: 0.8, nextBeatMs: 1600 }, nowMs: 1000, maxWaitMs: 400 });
        out.planOff = __app.planBeatSnap({ enabled: false, beat: { confidence: 0.8, nextBeatMs: 1250 }, nowMs: 1000, maxWaitMs: 400 });
        const onsets = [];
        for (let t = 0.3; t < 9; t += 60 / 122) onsets.push(t);
        const est = __app.estimateTempoFromOnsets(onsets);
        out.tempo122 = { bpm: est.bpm, conf: Math.round(est.confidence * 100) / 100, contrast: Math.round(est.contrast * 100) / 100 };
        const rnd = []; let seed = 7;
        const rndf = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
        let t2 = 0;
        while (t2 < 9) { t2 += 0.1 + rndf() * 0.35; rnd.push(t2); }
        const est2 = __app.estimateTempoFromOnsets(rnd, { bias: 0 });
        out.tempoNoise = est2 ? { bpm: est2.bpm, conf: Math.round(est2.confidence * 100) / 100, contrast: Math.round(est2.contrast * 100) / 100 } : null;
        // 설정 저장/복원
        localStorage.setItem('praise_master_beat_settings_v1', JSON.stringify({ snapEnabled: false, maxWaitMs: 600, sensitivity: 'relaxed' }));
        __app.loadBeatSettings();
        out.persisted = JSON.parse(JSON.stringify(__app.beatSettings));
        out.toggleUiSynced = document.getElementById('beat-snap-toggle').checked === false;
        localStorage.removeItem('praise_master_beat_settings_v1');
        __app.loadBeatSettings();
        out.afterReset = JSON.parse(JSON.stringify(__app.beatSettings));
        // 기존 기능(가사 분류·세트리스트) 회귀 확인
        __app.slides.length = 0;
        const lyrics = [['1절', '내 모습 이대로 사랑하시네'], ['1절', '연약함 그대로 사랑하시네'], ['후렴', '나의 모든 발걸음 인도하시네']];
        lyrics.forEach((row, i) => {
            __app.slides.push({ index: i, fileUrl: 'data:image/png;base64,AAAA', rawText: row[1],
                songTitle: '내 모습 이대로', verseLabel: row[0], isManual: true });
            document.getElementById('sg-' + i).value = '내 모습 이대로';
            document.getElementById('at-' + i).value = row[0];
            document.getElementById('ly-' + i).value = row[1];
        });
        if (typeof checkAndClassifySlides === 'function') checkAndClassifySlides();
        __app.updateSlide(1);
        out.legacy = {
            counter: document.getElementById('page-counter').innerText,
            trigger: __app.slides[2].endingTriggers ? __app.slides[2].endingTriggers[0] : null,
            chorusTag: __app.slides[2].verseLabel,
            keywords: __app.slides[1].keywordsSet ? __app.slides[1].keywordsSet.size : 0,
            setlistItems: document.getElementById('monitor-setlist').children.length
        };
        return JSON.stringify(out);
    })()
    '''))
    print('checks:', json.dumps(checks, ensure_ascii=False))
    print('mic failure:', json.dumps(mic_failure_check(), ensure_ascii=False))

    cases = [
        (os.path.join(HERE, 'audio/metronome_90bpm.wav'), 'metronome_90bpm', 90.0, 5.0, True),
        (os.path.join(HERE, 'audio/loop_120bpm.wav'), 'loop_120bpm', 120.0, 5.0, True),
        (os.path.join(HERE, 'audio/drift_100to112.wav'), 'drift_100to112', None, 6.0, True),
        (os.path.join(HERE, 'audio/music_quiet_music.wav'), 'music_quiet_music', 96.0, 4.6, True),
        (os.path.join(HERE, 'audio/noise_only.wav'), 'noise_only', None, 3.0, True),
    ]
    if REAL and os.path.exists(REAL):
        cases.append((REAL, 'real_song', None, 30.0, True))
        cases.append((REAL, 'real_song_snap_off', None, 30.0, False))
    results = []
    for path, label, truth, at, snap in cases:
        res, _ = run_case(path, label, truth, at, snap=snap)
        results.append(res)
        print(json.dumps({k: res[k] for k in ('label', 'bpm', 'tempo', 'lockedRatio', 'marks', 'commit_lag_ms', 'finalIndex')}, ensure_ascii=False))
    with io.open(os.path.join(HERE, 'results_headless.json'), 'w', encoding='utf-8') as f:
        json.dump(dict(checks=checks, cases=results), f, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
