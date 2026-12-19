/*!
 * AI Praise Master Pro v8.0 — 송출 창(팝업) 스크립트
 * 모드: projector(회중 프로젝터) · lower(방송 자막 바) · stage(무대 모니터)
 * BroadcastChannel('auto-slide-v8') 로 본 화면의 상태를 받아 그립니다.
 */
(function (root) {
    'use strict';
    var Core = root.AutoSlideV8Core;
    var Render = root.AutoSlideV8Render;
    var conf = root.__V8_WINDOW__ || { mode: 'projector' };
    var mode = conf.mode;
    var rootEl = root.document.getElementById('v8-popup-root');
    var lastSnapshot = null;
    var channel = null;

    function $(sel) { return root.document.querySelector(sel); }
    function esc(v) { return Render.escapeHtml(v); }

    function linesHtml(text, cls) {
        var lines = String(text || '').split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
        if (!lines.length) return '<div class="' + cls + ' v8-empty">표시할 가사가 없습니다</div>';
        return lines.map(function (l) { return '<div class="' + cls + '">' + esc(l) + '</div>'; }).join('');
    }

    /* ---------------- 프로젝터 ---------------- */
    var stage = null;
    if (mode === 'projector') {
        root.document.body.className = 'v8-popup v8-popup-projector';
        stage = Render.mountStage(rootEl);
    }

    /* ---------------- 자막 바 ---------------- */
    if (mode === 'lower') {
        rootEl.innerHTML =
            '<div class="v8-lower">' +
                '<div class="v8-lower-aux"></div>' +
                '<div class="v8-lower-bar">' +
                    '<div class="v8-lower-label"></div>' +
                    '<div class="v8-lower-text">' +
                        '<div class="v8-lower-line" data-line="0"></div>' +
                        '<div class="v8-lower-line" data-line="1"></div>' +
                    '</div>' +
                '</div>' +
            '</div>';
    }

    /* ---------------- 무대 모니터 ---------------- */
    if (mode === 'stage') {
        rootEl.innerHTML =
            '<div class="v8-monitor">' +
                '<header class="v8-mon-head">' +
                    '<span class="v8-mon-title">무대 모니터</span>' +
                    '<span class="v8-mon-state"></span>' +
                    '<span class="v8-mon-clock">--:--:--</span>' +
                '</header>' +
                '<main class="v8-mon-main">' +
                    '<section class="v8-mon-current">' +
                        '<div class="v8-mon-song"></div>' +
                        '<div class="v8-mon-lyrics"></div>' +
                        '<div class="v8-mon-cd"></div>' +
                    '</section>' +
                    '<aside class="v8-mon-side">' +
                        '<div class="v8-mon-side-label">다음 장</div>' +
                        '<div class="v8-mon-next"></div>' +
                    '</aside>' +
                '</main>' +
                '<footer class="v8-mon-foot">' +
                    '<div class="v8-mon-progress"><div class="v8-mon-progress-bar"></div></div>' +
                    '<div class="v8-mon-meta">' +
                        '<span class="v8-mon-count"></span>' +
                        '<span class="v8-mon-nextsong"></span>' +
                        '<span class="v8-mon-hint">← → 로 넘기기 · B 검은 화면 · C 텍스트 · L 로고</span>' +
                    '</div>' +
                '</footer>' +
            '</div>';
    }

    function applySnapshot(model) {
        if (!model) return;
        lastSnapshot = model;
        if (mode === 'projector') {
            stage.update(model);
            var slide = model.slide || {};
            root.document.title = '회중 프로젝터 · ' + (slide.songTitle || 'Auto Slide v8');
            return;
        }
        if (mode === 'lower') applyLower(model);
        else if (mode === 'stage') applyStageMonitor(model);
    }

    function applyLower(model) {
        var body = root.document.body;
        var bg = (model.lowerThird && model.lowerThird.bg) || 'green';
        body.classList.remove('v8-lower-bg-green', 'v8-lower-bg-black', 'v8-lower-bg-transparent');
        body.classList.add('v8-lower-bg-' + bg);

        var bar = $('.v8-lower-bar');
        var aux = $('.v8-lower-aux');
        var label = $('.v8-lower-label');
        var lineEls = root.document.querySelectorAll('.v8-lower-line');
        var slide = model.slide || {};

        bar.classList.remove('v8-hidden');
        aux.classList.remove('v8-hidden');
        aux.innerHTML = '';

        if (model.mode === 'blackout') {
            bar.classList.add('v8-hidden');
            aux.classList.add('v8-hidden');
            return;
        }
        if (model.mode === 'countdown') {
            bar.classList.add('v8-hidden');
            var cd = model.countdown || {};
            aux.classList.remove('v8-hidden');
            if (cd.zero) {
                aux.innerHTML = '<div class="v8-lower-msg">' + esc(cd.message || '예배를 시작합니다') + '</div>';
            } else {
                aux.innerHTML = '<div class="v8-lower-cd"><span class="v8-lower-cd-label">' + esc(cd.message || '예배 시작까지') + '</span><span class="v8-lower-cd-time">' + esc(cd.label || '00:00') + '</span></div>';
            }
            return;
        }
        if (model.mode === 'logo') {
            bar.classList.add('v8-hidden');
            if (model.logo && model.logo.enabled && model.logo.src) {
                aux.innerHTML = '<img class="v8-lower-logo" src="' + esc(model.logo.src) + '" alt="">';
            } else {
                aux.innerHTML = '<div class="v8-lower-msg">로고 화면</div>';
            }
            return;
        }
        if (model.clear) {
            bar.classList.add('v8-hidden');
            aux.classList.add('v8-hidden');
            return;
        }
        // slide 모드: 하단 2줄 자막
        var titleParts = [];
        if (slide.songTitle) titleParts.push(slide.songTitle);
        if (slide.verseLabel) titleParts.push(slide.verseLabel);
        label.textContent = titleParts.join(' · ');
        var lines = Core.pickLowerThirdLines(slide.rawText || '', 2);
        for (var i = 0; i < lineEls.length; i++) {
            lineEls[i].textContent = lines[i] || '';
            lineEls[i].style.display = lines[i] ? '' : 'none';
        }
    }

    function applyStageMonitor(model) {
        var slide = model.slide || {};
        var next = model.nextSlide;
        var meta = model.meta || {};
        var songEl = $('.v8-mon-song');
        var lyricsEl = $('.v8-mon-lyrics');
        var nextEl = $('.v8-mon-next');
        var stateEl = $('.v8-mon-state');
        var cdEl = $('.v8-mon-cd');

        var songText = slide.songTitle || '-';
        if (slide.verseLabel) songText += ' · ' + slide.verseLabel;
        songEl.textContent = songText;
        lyricsEl.innerHTML = linesHtml(model.clear ? '' : (slide.rawText || ''), 'v8-mon-line');
        if (model.clear) lyricsEl.innerHTML = '<div class="v8-mon-line v8-empty">텍스트 숨김 중</div>';
        nextEl.innerHTML = next ? linesHtml(next.rawText || '', 'v8-mon-next-line') : '<div class="v8-mon-next-line v8-empty">마지막 장입니다</div>';

        var states = [];
        if (model.mode === 'blackout') states.push({ label: '검은 화면', on: true });
        if (model.mode === 'countdown') states.push({ label: '카운트다운', on: true });
        if (model.mode === 'logo') states.push({ label: '로고 화면', on: true });
        if (model.clear) states.push({ label: '텍스트 숨김', on: true });
        stateEl.innerHTML = states.length
            ? states.map(function (s) { return '<span class="v8-badge v8-badge-on">' + esc(s.label) + '</span>'; }).join('')
            : '<span class="v8-badge">송출 중</span>';

        cdEl.textContent = '';
        cdEl.classList.add('v8-hidden');
        if (model.mode === 'countdown') {
            var cd = model.countdown || {};
            cdEl.classList.remove('v8-hidden');
            cdEl.textContent = cd.zero ? (cd.message || '예배를 시작합니다') : ((cd.message || '예배 시작까지') + ' ' + (cd.label || '00:00'));
        } else if (model.mode === 'blackout') {
            cdEl.classList.remove('v8-hidden');
            cdEl.textContent = '회중 화면은 검은 화면입니다';
        }

        $('.v8-mon-progress-bar').style.width = Math.max(0, Math.min(100, Number(meta.progressPercent) || 0)) + '%';
        $('.v8-mon-count').textContent = (meta.total ? (meta.index + 1) + ' / ' + meta.total : '0 / 0');
        $('.v8-mon-nextsong').textContent = next ? ('다음 곡: ' + (meta.nextSongTitle || next.songTitle || '-')) : '마지막 곡';
    }

    function updateClock() {
        var el = $('.v8-mon-clock');
        if (el) el.textContent = new Date().toTimeString().slice(0, 8);
    }

    function connect() {
        if (typeof root.BroadcastChannel === 'function') {
            try {
                channel = new root.BroadcastChannel('auto-slide-v8');
                channel.onmessage = function (ev) {
                    var msg = ev && ev.data;
                    if (msg && msg.type === 'v8:state' && msg.snapshot) applySnapshot(msg.snapshot);
                };
            } catch (e) { channel = null; }
        }
        // opener 가 있으면 바로 현재 상태를 받아 옵니다(BroadcastChannel 백업 경로).
        try {
            if (root.opener && !root.opener.closed && root.opener.AutoSlideV8 && typeof root.opener.AutoSlideV8.getSnapshot === 'function') {
                applySnapshot(root.opener.AutoSlideV8.getSnapshot());
            }
        } catch (e) {}
        if (channel) { try { channel.postMessage({ type: 'v8:hello', from: mode }); } catch (e) {} }
    }

    // 원격 조작(무대 모니터에서 넘기기) — 본 화면이 받아 처리합니다.
    function sendCommand(cmd) {
        if (channel) { try { channel.postMessage({ type: 'v8:cmd', cmd: cmd, from: mode }); } catch (e) {} }
    }

    if (mode === 'stage') {
        root.document.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowRight' || e.key === ' ') { e.preventDefault(); sendCommand('next'); }
            if (e.key === 'ArrowLeft') { e.preventDefault(); sendCommand('prev'); }
        });
        updateClock();
        setInterval(updateClock, 500);
    }

    connect();
    // 'hello' 응답이 늦거나 유실됐을 때를 대비해 몇 번 더 요청합니다.
    var tries = 0;
    var helloInt = setInterval(function () {
        if (lastSnapshot || tries++ > 12) { clearInterval(helloInt); return; }
        if (channel) { try { channel.postMessage({ type: 'v8:hello', from: mode }); } catch (e) {} }
        try {
            if (root.opener && !root.opener.closed && root.opener.AutoSlideV8 && root.opener.AutoSlideV8.getSnapshot) {
                applySnapshot(root.opener.AutoSlideV8.getSnapshot());
            }
        } catch (e) {}
    }, 500);
})(typeof window !== 'undefined' ? window : globalThis);
