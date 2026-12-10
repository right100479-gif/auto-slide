#!/usr/bin/env python3
"""합성 5종 + 실제 찬양 1곡을 한 번에 평가해 표로 출력하고 results_python.json 에 저장."""
import json
import os
import sys

import numpy as np

import beat_eval as be

HERE = os.path.dirname(os.path.abspath(__file__))
# 실제 음원은 저장소에 넣지 않습니다. REAL_AUDIO 환경변수로 경로를 주면 함께 평가합니다.
REAL = os.environ.get('REAL_AUDIO', '')

CASES = [
    ('metronome_90bpm.wav', 90.0, '메트로놈 90 BPM'),
    ('loop_120bpm.wav', 120.0, '드럼 루프 120 BPM'),
    ('drift_100to112.wav', None, '템포 변주 100→112 BPM'),
    ('music_quiet_music.wav', 96.0, '96 BPM → 3초 무음 → 곡'),
    ('noise_only.wav', None, '박자 없는 잡음'),
]
if REAL and os.path.exists(REAL):
    CASES.append((REAL, None, '실제 찬양 "' + os.path.splitext(os.path.basename(REAL))[0].split('-')[0] + '"'))


def evaluate(path, truth):
    x = be.decode_audio(path)
    times, rms, flux = be.analyser_features(x)
    rows, onsets = be.simulate(times, rms, flux)
    bpm = np.array([r['bpm'] for r in rows if r['t'] > 5 and r['bpm'] > 0])
    out = dict(
        bpm_median=round(float(np.median(bpm)), 1) if len(bpm) else 0,
        bpm_std=round(float(bpm.std()), 2) if len(bpm) else 0,
        bpm_p10_p90=[round(float(np.percentile(bpm, 10)), 1), round(float(np.percentile(bpm, 90)), 1)] if len(bpm) else [0, 0],
        onsets=len(onsets),
        duration=round(len(x) / 48000.0, 2),
    )
    if truth and len(bpm):
        out['bpm_error'] = round(abs(float(np.median(bpm)) - truth), 2)
    out.update(be.snap_stats(rows, onsets))
    # 조용한 구간(rms<0.01)에서 스냅이 꺼졌는지
    quiet = [r for r in rows if r['rms'] < 0.01 and r['t'] > 1]
    out['quiet_frames'] = len(quiet)
    out['quiet_available'] = round(float(np.mean([r['available'] for r in quiet])), 3) if quiet else None
    out['acf_bpm'] = (be.acf_tempo(flux) or {}).get('bpm')
    return out


def main():
    results = []
    for name, truth, label in CASES:
        path = name if os.path.isabs(name) else os.path.join(HERE, 'audio', name)
        res = evaluate(path, truth)
        res.update(label=label, file=os.path.basename(name), truth_bpm=truth)
        results.append(res)
        print(f"{label:26s} bpm={res['bpm_median']:>6} (err {res.get('bpm_error', '-')}) "
              f"std={res['bpm_std']:>5} snap가용={res['snap_ratio']:.2f} 스냅={res['snap_count']:>4}회 "
              f"대기중앙={res['wait_median_ms']}ms 음과의오차={res['onset_offset_median_ms']}ms "
              f"조용구간가용={res['quiet_available']}")
    with open(os.path.join(HERE, 'results_python.json'), 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print('\n저장: results_python.json')


if __name__ == '__main__':
    main()
