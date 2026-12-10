#!/usr/bin/env python3
"""합성 테스트 음원 생성 (저작권 걱정 없는 자체 신호).

앱의 박자 감지(BPM 추정·비트 그리드·스냅)를 검증하기 위한 기준 신호입니다.
모두 48kHz 모노 16bit WAV 로 씁니다(크롬 AudioContext 기본 샘플레이트와 맞춤).

    python3 synth_audio.py            # tests/verify/audio/*.wav 생성
"""
import math
import os
import wave

import numpy as np

SR = 48000
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'audio')


def write_wav(path, signal, sr=SR):
    data = np.clip(signal, -1.0, 1.0)
    pcm = (data * 32767).astype('<i2')
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def env(n, attack, decay):
    a = max(1, int(attack * SR))
    d = max(1, int(decay * SR))
    e = np.zeros(n)
    a = min(a, n)
    e[:a] = np.linspace(0, 1, a)
    tail = np.minimum(n, a + d) - a
    if tail > 0:
        e[a:a + tail] = np.exp(-np.linspace(0, 5, tail))
    return e


def add(sig, start, sample, gain=1.0):
    i = int(start * SR)
    if i < 0:
        return
    n = min(len(sample), len(sig) - i)
    if n <= 0:
        return
    sig[i:i + n] += sample[:n] * gain


def kick(dur=0.35, f0=95, f1=45):
    n = int(dur * SR)
    t = np.linspace(0, dur, n)
    f = np.linspace(f0, f1, n)
    phase = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(phase) * env(n, 0.002, dur)


def snare(dur=0.25):
    n = int(dur * SR)
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, n)
    # 대역을 대충 좁힘: 저역 성분 제거
    noise = np.diff(np.concatenate([[0], noise]))
    tone = np.sin(2 * np.pi * 190 * np.arange(n) / SR)
    return (0.7 * noise / (np.max(np.abs(noise)) + 1e-9) + 0.5 * tone) * env(n, 0.002, dur)


def hat(dur=0.06):
    n = int(dur * SR)
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 1, n)
    noise = np.diff(np.concatenate([[0], noise]), n=2)
    noise = np.concatenate([noise, np.zeros(n - len(noise))])
    return 0.5 * noise / (np.max(np.abs(noise)) + 1e-9) * env(n, 0.001, dur)


def click(dur=0.08):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return (0.7 * np.sin(2 * np.pi * 1200 * t) + 0.6 * np.sin(2 * np.pi * 180 * t)) * env(n, 0.001, dur)


def pad(freqs, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    sig = sum(0.12 * np.sin(2 * np.pi * f * t) for f in freqs)
    return sig * np.minimum(1, np.linspace(0, 3, n)) * 0.5


def beat_times(bpm, dur, start=0.3):
    period = 60.0 / bpm
    times = []
    t = start
    while t < dur - 0.05:
        times.append(t)
        t += period
    return times, period


def drum_loop(bpm, dur, tempo_curve=None):
    """킥/스네어/하이햇 + 패드로 만든 기본 드럼 루프."""
    n = int(dur * SR)
    sig = np.zeros(n)
    rng = np.random.default_rng(3)
    sig += rng.normal(0, 0.0015, n)                     # 아주 약한 바닥 잡음
    t = 0.3
    beat_index = 0
    while t < dur - 0.1:
        bpm_now = bpm if tempo_curve is None else tempo_curve(t)
        period = 60.0 / bpm_now
        # 다운비트 킥, 2·4박 스네어
        if beat_index % 4 in (0, 2):
            add(sig, t, kick(), 0.9)
        else:
            add(sig, t, snare(), 0.6)
        add(sig, t, hat(), 0.25)
        add(sig, t + period / 2, hat(), 0.18)
        t += period
        beat_index += 1
    # 패드(화성) — 곡의 흐름 역할
    chord = pad([196.0, 246.94, 293.66], dur)
    sig[:len(chord)] += 0.18 * chord
    return sig


def metronome(bpm, dur, start=0.3):
    n = int(dur * SR)
    sig = np.zeros(n)
    rng = np.random.default_rng(5)
    sig += rng.normal(0, 0.001, n)
    times, _ = beat_times(bpm, dur, start)
    for i, t in enumerate(times):
        add(sig, t, click(), 1.0 if i % 4 == 0 else 0.7)
    # 실제 반주처럼 이어지는 소리(패드)를 아주 약하게 깔아 둠 — 무음 구간 판정이 실제와 같아지도록
    chord = pad([220.0, 277.18, 329.63], dur)
    sig[:len(chord)] += 0.28 * chord
    return sig


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    jobs = []

    sig = metronome(90, 10.0)
    jobs.append(('metronome_90bpm.wav', sig, 90.0, '메트로놈 90 BPM · 10초'))

    sig = drum_loop(120, 10.0)
    jobs.append(('loop_120bpm.wav', sig, 120.0, '드럼 루프 120 BPM · 10초'))

    # 템포가 100 → 112 BPM 으로 서서히 흔들리는 변주
    dur = 14.0
    curve = lambda t: 100.0 + 12.0 * min(1.0, max(0.0, (t - 1.0) / 12.0))
    sig = drum_loop(100, dur, tempo_curve=curve)
    jobs.append(('drift_100to112.wav', sig, None, '템포 변주 100→112 BPM · 14초'))

    # 곡 → 무음(디지털 0 아님, -60dB 수준) → 곡
    dur = 12.0
    sig = np.zeros(int(dur * SR))
    music_a = drum_loop(96, 4.2)
    add(sig, 0.0, music_a, 0.9)
    rng = np.random.default_rng(9)
    quiet = rng.normal(0, 0.0006, int(3.0 * SR))
    add(sig, 4.2, quiet, 1.0)
    music_b = drum_loop(96, 4.5)
    add(sig, 7.2, music_b, 0.9)
    jobs.append(('music_quiet_music.wav', sig, 96.0, '96 BPM 곡 → 3초 무음 → 곡 · 12초'))

    # 박자가 전혀 없는 잡음만
    rng = np.random.default_rng(13)
    n = int(8.0 * SR)
    noise = rng.normal(0, 0.02, n)
    jobs.append(('noise_only.wav', noise, None, '박자 없는 잡음 · 8초'))

    for name, sig, bpm, desc in jobs:
        path = os.path.join(OUT_DIR, name)
        write_wav(path, sig)
        print(f'{name:24s} {desc:38s} truth_bpm={bpm}')


if __name__ == '__main__':
    main()
