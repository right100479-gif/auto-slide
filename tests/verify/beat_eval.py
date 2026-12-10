#!/usr/bin/env python3
"""박자 감지 로직 레퍼런스 구현 + 평가 도구.

index.html 의 `BEAT-CORE-START/END` 블록(온셋 감지·템포 추정·스냅 판단)과
`4-B 박자 감지 엔진`(안정성 게이트)을 파이썬으로 1:1 옮긴 것입니다.
크롬 AnalyserNode 와 같은 방식(fftSize 1024, Blackman, smoothing 0.45,
minDecibels -100 / maxDecibels -30)으로 음원을 프레임 특징으로 바꾼 뒤,
앱의 루프와 같은 순서로 돌려 BPM 오차·스냅 오차·조용한 구간 해제를 냅니다.

    python3 beat_eval.py <audio> [--truth-bpm 90] [--json out.json]
"""
import argparse
import json
import math
import subprocess

import numpy as np

# ---------------------------------------------------------------- BEAT_CORE (index.html 미러)
BEAT_CORE = dict(
    MIN_BPM=60.0,
    MAX_BPM=180.0,
    PRIOR_CENTER_BPM=105.0,
    PRIOR_SIGMA_LOG=0.45,
    CONFIDENCE_TO_SNAP=0.34,
    CONTRAST_TO_SNAP=1.45,      # 템포 후보 점수가 배경 대비 얼마나 뾰족한지(잡음 오검출 방지)
    TEMPO_STABILITY_RATIO=0.06,  # 최근 BPM 추정치 흔들림 허용치(6%)
    TEMPO_STABILITY_MIN_BPM=4.0,
    TEMPO_HYSTERESIS=0.5,        # 직전 템포로 살짝 끌어당겨 92↔138 같은 옥타브 점프 방지
    MIN_ONSETS=4,
    MIN_ONSET_INTERVAL_SEC=0.12,
    AUDIBLE_GRACE_SEC=0.8,
    ONSET_WINDOW_SEC=1.0,
    ONSET_HISTORY_SEC=10.0,
    TEMPO_REFRESH_SEC=0.5,
    MIN_SNAP_WAIT_MS=40,
)
BEAT_MIN_RMS = {'sensitive': 0.004, 'normal': 0.006, 'relaxed': 0.009}


def create_onset_detector(sensitivity='normal'):
    factor = 0.82 if sensitivity == 'sensitive' else (1.3 if sensitivity == 'relaxed' else 1.0)
    min_interval = 0.10 if sensitivity == 'sensitive' else (0.16 if sensitivity == 'relaxed' else BEAT_CORE['MIN_ONSET_INTERVAL_SEC'])
    flux_log = []
    onsets = []
    state = dict(last_onset=-1e9, last_flux=0.0)

    def push(flux, t):
        flux_log.append((t, flux))
        while flux_log and t - flux_log[0][0] > BEAT_CORE['ONSET_WINDOW_SEC']:
            flux_log.pop(0)
        vals = [f for _, f in flux_log]
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / len(vals)
        std = math.sqrt(var)
        threshold = mean + max(std * 1.15, abs(mean) * 0.18) * factor
        rising = flux >= state['last_flux']
        state['last_flux'] = flux
        if not rising or flux <= threshold:
            return False
        if t - state['last_onset'] < min_interval:
            return False
        state['last_onset'] = t
        onsets.append(t)
        while onsets and t - onsets[0] > BEAT_CORE['ONSET_HISTORY_SEC']:
            onsets.pop(0)
        return True

    return dict(onsets=onsets, push=push, sensitivity=sensitivity)


def estimate_tempo(onsets, prev_bpm=None, min_bpm=BEAT_CORE['MIN_BPM'], max_bpm=BEAT_CORE['MAX_BPM'],
                   max_horizon=3.0, bias=BEAT_CORE['TEMPO_HYSTERESIS']):
    lst = sorted(float(t) for t in onsets)
    if len(lst) < BEAT_CORE['MIN_ONSETS'] or lst[-1] - lst[0] < 1.0:
        return None

    steps = 84
    log_min, log_max = math.log(min_bpm), math.log(max_bpm)
    cands = []
    for i in range(steps + 1):
        bpm = math.exp(log_min + (log_max - log_min) * i / steps)
        cands.append(dict(bpm=bpm, period=60.0 / bpm, score=0.0, biased=0.0))

    prior_center = math.log(BEAT_CORE['PRIOR_CENTER_BPM'])
    prior_sigma = BEAT_CORE['PRIOR_SIGMA_LOG']

    for cand in cands:
        period = cand['period']
        tol = min(period * 0.14, 0.075)
        k_max = max(1, int(max_horizon / period))
        score = 0.0
        for i, onset in enumerate(lst):
            for k in range(1, k_max + 1):
                target = onset + k * period
                best = float('inf')
                for other in lst[i + 1:]:
                    if other < target - tol:
                        continue
                    if other > target + tol:
                        break
                    d = abs(other - target)
                    if d < best:
                        best = d
                if best <= tol:
                    score += (0.62 ** (k - 1)) * (1 - best / (tol * 2))
        score /= len(lst)
        prior = math.exp(-0.5 * ((math.log(cand['bpm']) - prior_center) / prior_sigma) ** 2)
        cand['score'] = score * (0.7 + 0.3 * prior)
        cand['biased'] = cand['score']

    scores = np.array([c['score'] for c in cands])
    best = float(scores.max())
    if not best > 0.05:
        return None
    median = float(np.median(scores))
    contrast = best / median if median > 0 else 0.0

    if prev_bpm and bias:
        for cand in cands:
            cand['biased'] = cand['score'] * (1 + bias * math.exp(
                -0.5 * ((math.log(cand['bpm']) - math.log(prev_bpm)) / 0.08) ** 2))
        scores = np.array([c['biased'] for c in cands])
        best = float(scores.max())

    best_idx = int(np.argmax(scores))
    period = cands[best_idx]['period']
    if 0 < best_idx < len(cands) - 1:
        y0, y1, y2 = scores[best_idx - 1], scores[best_idx], scores[best_idx + 1]
        denom = y0 - 2 * y1 + y2
        if abs(denom) > 1e-9:
            shift = 0.5 * (y0 - y2) / denom
            log_step = (log_max - log_min) / steps
            refined = math.exp(math.log(cands[best_idx]['bpm']) + shift * log_step)
            if min_bpm <= refined <= max_bpm:
                period = 60.0 / refined

    # 위상: 최근 온셋에 무게를 두고 원형 평균
    recent = lst[-12:]
    last = lst[-1]
    sx = sy = wsum = 0.0
    for t in recent:
        w = math.exp(-(last - t) / 2.5) + 0.15
        angle = 2 * math.pi * ((t / period) % 1)
        sx += math.cos(angle) * w
        sy += math.sin(angle) * w
        wsum += w
    mean_angle = math.atan2(sy / wsum, sx / wsum)
    if mean_angle < 0:
        mean_angle += 2 * math.pi
    anchor = (mean_angle / (2 * math.pi)) * period
    anchor += period * round((last - anchor) / period)

    tol_phase = max(0.07, period * 0.18)
    inliers = sum(1 for t in lst if abs(anchor + round((t - anchor) / period) * period - t) <= tol_phase)
    fit_ratio = inliers / len(lst)
    density = min(1.0, len(lst) / 10.0)
    confidence = max(0.0, min(1.0, fit_ratio * (0.6 + 0.4 * density)))

    return dict(bpm=round((60.0 / period) * 10) / 10, period=period, phase=anchor,
                confidence=confidence, contrast=contrast, fit_ratio=fit_ratio,
                score=best, onset_count=len(lst))


def next_beat_after(tempo, now):
    if not tempo or not tempo.get('period'):
        return None
    period, phase = tempo['period'], tempo.get('phase', 0.0)
    k = math.ceil((now - phase) / period - 1e-6)
    t = phase + k * period
    guard = 0
    while t <= now and guard < 4:
        k += 1
        t = phase + k * period
        guard += 1
    return t


def plan_beat_snap(enabled, beat, now_ms, max_wait_ms):
    result = dict(wait_ms=0, snapped=False, reason='immediate')
    if not enabled:
        result['reason'] = 'disabled'
        return result
    if not beat or beat.get('next_beat_ms') is None:
        result['reason'] = 'no-beat'
        return result
    if not (beat['confidence'] >= BEAT_CORE['CONFIDENCE_TO_SNAP']):
        result['reason'] = 'low-confidence'
        return result
    wait = round(beat['next_beat_ms'] - now_ms)
    if wait <= BEAT_CORE['MIN_SNAP_WAIT_MS']:
        result['reason'] = 'already-on-beat'
        return result
    if wait > max_wait_ms:
        result['reason'] = 'beat-too-far'
        return result
    result.update(wait_ms=wait, snapped=True, reason='snap')
    return result


# ---------------------------------------------------------------- 크롬 AnalyserNode 근사
def decode_audio(path, sr=48000):
    cmd = ['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-']
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype='<f4').astype(np.float64)


def analyser_features(x, sr=48000, fps=60, fft=1024, smoothing=0.45,
                      min_db=-100.0, max_db=-30.0, band=(70.0, 3000.0)):
    hop = int(round(sr / fps))
    n_frames = max(0, (len(x) - fft) // hop)
    win = np.blackman(fft)
    lo = max(1, int(np.floor(band[0] / (sr / fft))))
    hi = min(len(x) // 2, int(np.floor(band[1] / (sr / fft))))
    prev_sm = None
    prev_byte = None
    times = np.zeros(n_frames)
    rms = np.zeros(n_frames)
    flux = np.zeros(n_frames)
    for i in range(n_frames):
        seg = x[i * hop:i * hop + fft]
        rms[i] = np.sqrt(np.mean(seg ** 2))
        mag = np.abs(np.fft.rfft(seg * win)) / (fft / 2.0)
        sm = mag if prev_sm is None else smoothing * prev_sm + (1 - smoothing) * mag
        prev_sm = sm
        db = 20 * np.log10(sm + 1e-12)
        byte = np.clip((db - min_db) / (max_db - min_db) * 255.0, 0, 255)
        if prev_byte is None:
            prev_byte = byte
        flux[i] = np.maximum(0.0, byte - prev_byte)[lo:hi + 1].mean()
        prev_byte = byte
        times[i] = (i * hop + fft) / sr
    return times, rms, flux


def acf_tempo(flux, fps=60, min_bpm=60, max_bpm=180):
    """교차 검증용 독립 BPM 추정(온셋 포락선 자기상관)."""
    env = np.maximum(flux - flux.mean(), 0)
    if env.max() <= 0:
        return None
    ac = np.correlate(env, env, mode='full')[len(env) - 1:]
    best, best_lag = -1, None
    for lag in range(int(fps * 60 / max_bpm), int(fps * 60 / min_bpm) + 1):
        if lag >= len(ac):
            break
        score = ac[lag] / (ac[0] + 1e-9)
        if score > best:
            best, best_lag = score, lag
    if best_lag is None:
        return None
    return dict(bpm=round(60.0 * fps / best_lag, 1), acf_peak=float(best), lag=best_lag)


# ---------------------------------------------------------------- 앱 루프 시뮬레이션
def simulate(times, rms, flux, sensitivity='normal', max_wait_ms=400, warmup=3.0):
    det = create_onset_detector(sensitivity)
    min_rms = BEAT_MIN_RMS[sensitivity]
    smoothed = 0.0
    last_loud = -1e9
    last_est = -1e9
    tempo = None
    prev_bpm = None
    recent_bpms = []
    all_onsets = []
    rows = []
    for t, r, f in zip(times, rms, flux):
        smoothed = smoothed * 0.82 + r * 0.18
        if smoothed > min_rms:
            last_loud = t
        audible = (t - last_loud) <= BEAT_CORE['AUDIBLE_GRACE_SEC']
        if det['push'](f, t):
            all_onsets.append(t)
        last_onset = det['onsets'][-1] if det['onsets'] else -1e9

        if len(det['onsets']) >= BEAT_CORE['MIN_ONSETS'] and (t - last_est) >= BEAT_CORE['TEMPO_REFRESH_SEC']:
            last_est = t
            est = estimate_tempo(det['onsets'], prev_bpm)
            if est:
                tempo = est
                prev_bpm = est['bpm']
                recent_bpms = (recent_bpms + [est['bpm']])[-5:]

        stable = False
        if len(recent_bpms) >= 3:
            spread = max(recent_bpms) - min(recent_bpms)
            stable = spread <= max(BEAT_CORE['TEMPO_STABILITY_MIN_BPM'],
                                   BEAT_CORE['TEMPO_STABILITY_RATIO'] * float(np.median(recent_bpms)))
        confidence = tempo['confidence'] if (tempo and audible) else 0.0
        available = bool(tempo and audible and stable
                         and confidence >= BEAT_CORE['CONFIDENCE_TO_SNAP']
                         and tempo['contrast'] >= BEAT_CORE['CONTRAST_TO_SNAP']
                         and (t - last_onset) <= 1.5
                         and t >= warmup)
        rows.append(dict(t=float(t), bpm=(tempo['bpm'] if tempo else 0.0),
                         confidence=confidence, contrast=(tempo['contrast'] if tempo else 0.0),
                         stable=stable, audible=audible, rms=float(smoothed),
                         available=available,
                         onsets=list(det['onsets'])))
    return rows, all_onsets


def phase_of(onsets, period):
    if len(onsets) < 4 or not period:
        return None
    last = onsets[-1]
    sx = sy = wsum = 0.0
    for t in onsets[-12:]:
        w = math.exp(-(last - t) / 2.5) + 0.15
        ang = 2 * math.pi * ((t / period) % 1)
        sx += math.cos(ang) * w
        sy += math.sin(ang) * w
        wsum += w
    ang = math.atan2(sy / wsum, sx / wsum)
    if ang < 0:
        ang += 2 * math.pi
    anchor = (ang / (2 * math.pi)) * period
    return anchor + period * round((last - anchor) / period)


def snap_stats(rows, all_onsets, sample_step=0.25, max_wait_ms=400):
    """가용 구간에서 0.25초 간격으로 '끝가사 확인' 요청이 왔다고 보고,
    전환 시각이 (a) 예측 박에 얼마나 맞는지, (b) 실제 소리 타격과 얼마나 가까운지 잽니다."""
    waits, commit_errors, reasons = [], [], {}
    next_sample = 0.0
    for row in rows:
        if row['t'] < next_sample:
            continue
        if not row['available']:
            continue
        next_sample = row['t'] + sample_step
        period = 60.0 / row['bpm'] if row['bpm'] else None
        anchor = phase_of([o for o in all_onsets if o <= row['t']][-30:], period)
        if anchor is None:
            continue
        beat = dict(period=period, phase=anchor, confidence=row['confidence'],
                    next_beat_ms=row['t'] * 1000 + 1000 * 0)
        nb = next_beat_after(dict(period=period, phase=anchor), row['t'])
        if nb is None:
            continue
        beat['next_beat_ms'] = nb * 1000
        plan = plan_beat_snap(True, beat, row['t'] * 1000, max_wait_ms)
        reasons[plan['reason']] = reasons.get(plan['reason'], 0) + 1
        if not plan['snapped']:
            continue
        waits.append(plan['wait_ms'])
        commit = row['t'] + plan['wait_ms'] / 1000.0
        nearest = min(all_onsets, key=lambda o: abs(o - commit))
        commit_errors.append(abs(nearest - commit) * 1000)
        # 예측 박과의 오차(수학적 검산) — 항상 0에 가까워야 함
    return dict(
        requests=sum(reasons.values()),
        snap_ratio=round(sum(1 for r in rows if r['available']) / max(1, len(rows)), 3),
        reasons=reasons,
        snap_count=len(waits),
        wait_median_ms=round(float(np.median(waits)), 1) if waits else None,
        wait_p90_ms=round(float(np.percentile(waits, 90)), 1) if waits else None,
        onset_offset_median_ms=round(float(np.median(commit_errors)), 1) if commit_errors else None,
        onset_offset_p90_ms=round(float(np.percentile(commit_errors, 90)), 1) if commit_errors else None,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('audio')
    ap.add_argument('--truth-bpm', type=float, default=None)
    ap.add_argument('--json', default=None)
    ap.add_argument('--fps', type=float, default=60.0)
    args = ap.parse_args()

    x = decode_audio(args.audio)
    times, rms, flux = analyser_features(x, fps=args.fps)
    rows, all_onsets = simulate(times, rms, flux)

    bpm = np.array([r['bpm'] for r in rows if r['t'] > 5 and r['bpm'] > 0])
    res = dict(file=args.audio, duration=round(len(x) / 48000.0, 2), frames=len(times),
               onsets=len(all_onsets),
               bpm_median=round(float(np.median(bpm)), 1) if len(bpm) else 0,
               bpm_std=round(float(bpm.std()), 2) if len(bpm) else 0,
               bpm_p10_p90=[round(float(np.percentile(bpm, 10)), 1),
                            round(float(np.percentile(bpm, 90)), 1)] if len(bpm) else [0, 0],
               acf=acf_tempo(flux, fps=args.fps))
    if args.truth_bpm and len(bpm):
        res['bpm_error'] = round(abs(float(np.median(bpm)) - args.truth_bpm), 2)
        res['bpm_error_pct'] = round(abs(float(np.median(bpm)) - args.truth_bpm) / args.truth_bpm * 100, 2)
    res.update(snap_stats(rows, all_onsets))

    buckets = {}
    for r in rows:
        buckets.setdefault(int(r['t'] // 10) * 10, []).append(r)
    res['sections'] = [
        dict(t0=b,
             bpm=round(float(np.median([r['bpm'] for r in group if r['bpm'] > 0])), 1) if any(r['bpm'] > 0 for r in group) else 0,
             available=round(float(np.mean([r['available'] for r in group])), 2),
             rms=round(float(np.mean([r['rms'] for r in group])), 4))
        for b, group in sorted(buckets.items())
    ]
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(res, f, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
