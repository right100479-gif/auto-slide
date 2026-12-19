/*!
 * AI Praise Master Pro v8.0 — 다중 송출 창 관리자
 * BroadcastChannel('auto-slide-v8') + 팝업 창(회중 프로젝터 · 자막 바 · 무대 모니터)
 */
(function (root) {
    'use strict';
    var Core = root.AutoSlideV8Core;
    var CHANNEL_NAME = 'auto-slide-v8';
    var channel = null;
    var windowsByMode = {};
    var lastBroadcastAt = 0;
    var throttleTimer = null;

    var WINDOW_CONF = {
        projector: { name: 'auto-slide-v8-projector', width: 1280, height: 720, title: '회중 프로젝터 — Auto Slide v8' },
        lower: { name: 'auto-slide-v8-lower', width: 1280, height: 240, title: '방송 자막 바 — Auto Slide v8' },
        stage: { name: 'auto-slide-v8-stage', width: 900, height: 700, title: '무대 모니터 — Auto Slide v8' }
    };

    function hasChannel() { return typeof root.BroadcastChannel === 'function'; }

    function init() {
        if (channel || !hasChannel()) return;
        try {
            channel = new root.BroadcastChannel(CHANNEL_NAME);
            channel.onmessage = function (ev) {
                var msg = ev && ev.data;
                if (!msg) return;
                if (msg.type === 'v8:hello') broadcastState();
                else if (msg.type === 'v8:cmd') handleCommand(msg.cmd);
            };
        } catch (e) { channel = null; }
    }

    function handleCommand(cmd) {
        // 팝업(무대 모니터 등)에서 보내는 원격 명령
        if (cmd === 'next' && typeof updateSlide === 'function' && typeof currentIndex !== 'undefined' && slidesData[currentIndex + 1]) updateSlide(currentIndex + 1);
        else if (cmd === 'prev' && typeof updateSlide === 'function' && typeof currentIndex !== 'undefined' && slidesData[currentIndex - 1]) updateSlide(currentIndex - 1);
    }

    function pad2(n) { return (n < 10 ? '0' : '') + n; }
    function clockString(d) {
        d = d || new Date();
        return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
    }

    function buildSnapshot() {
        var V8State = root.AutoSlideV8State;
        var V8Media = root.AutoSlideV8Media;
        var slides = (typeof slidesData !== 'undefined' && Array.isArray(slidesData)) ? slidesData : [];
        var idx = (typeof currentIndex !== 'undefined') ? currentIndex : 0;
        var progress = (typeof currentProgress !== 'undefined') ? currentProgress : 0;
        var model = Core.buildStageModel({
            slides: slides, index: idx,
            style: V8State.settings.style, logo: V8State.settings.logo,
            macro: V8State.macros, countdown: V8State.countdown,
            songBackgrounds: V8State.settings.songBackgrounds, bgSettings: V8State.settings.bgSettings,
            mediaById: V8Media.getDescriptorMap(), progressPercent: progress
        });
        var svc = Core.findService(V8State.serviceStore, V8State.boundServiceId || V8State.serviceStore.activeId);
        model.clock = clockString(new Date());
        model.clockMs = Date.now();
        model.lowerThird = { bg: V8State.settings.lowerThird.bg };
        model.serviceName = svc ? svc.name : '';
        return model;
    }

    function postState(snapshot) {
        if (!channel) return;
        try { channel.postMessage({ type: 'v8:state', snapshot: snapshot }); } catch (e) { console.warn('v8 broadcast 실패:', e); }
    }

    function broadcastState() {
        lastBroadcastAt = Date.now();
        postState(buildSnapshot());
    }

    /** 카운트다운처럼 잦은 갱신은 400ms 간격으로 묶어 보냅니다. */
    function broadcastThrottled(minIntervalMs) {
        var wait = Math.max(100, Number(minIntervalMs) || 400);
        var elapsed = Date.now() - lastBroadcastAt;
        if (elapsed >= wait) { broadcastState(); return; }
        if (throttleTimer) return;
        throttleTimer = setTimeout(function () {
            throttleTimer = null;
            broadcastState();
        }, wait - elapsed);
    }

    function popupHtml(mode) {
        var conf = WINDOW_CONF[mode];
        var cfgJson = JSON.stringify({ mode: mode, version: Core.VERSION }).replace(/</g, '\\u003c');
        return '<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8">' +
            '<meta name="viewport" content="width=device-width, initial-scale=1.0">' +
            '<base href="' + String(root.document.baseURI || '').replace(/"/g, '&quot;') + '">' +
            '<title>' + conf.title + '</title>' +
            '<link rel="stylesheet" href="css/v8.css">' +
            '</head><body class="v8-popup v8-popup-' + mode + '">' +
            '<div id="v8-popup-root"></div>' +
            '<script>window.__V8_WINDOW__=' + cfgJson + ';<\/script>' +
            '<script src="js/v8/core.js"><\/script>' +
            '<script src="js/v8/render.js"><\/script>' +
            '<script src="js/v8/popup.js"><\/script>' +
            '</body></html>';
    }

    function notify(message, type) {
        try { if (typeof root.showNotification === 'function') root.showNotification(message, type || 'success'); } catch (e) {}
    }

    function openWindow(mode) {
        init();
        var conf = WINDOW_CONF[mode];
        if (!conf) return null;
        var existing = windowsByMode[mode];
        if (existing && !existing.closed) {
            try { existing.focus(); } catch (e) {}
            broadcastState();
            return existing;
        }
        var features = 'popup=yes,width=' + conf.width + ',height=' + conf.height + ',left=40,top=40';
        var win = null;
        try { win = root.open('', conf.name, features); } catch (e) { win = null; }
        if (!win) { notify('브라우저 팝업 차단을 해제해 주세요. 주소창 오른쪽의 팝업 허용을 켜면 열립니다.', 'warning'); return null; }
        try {
            win.document.open();
            win.document.write(popupHtml(mode));
            win.document.close();
        } catch (e) {
            console.warn('v8 popup open error:', e);
            notify('송출 창을 열지 못했습니다: ' + ((e && e.message) || e), 'danger');
            return null;
        }
        windowsByMode[mode] = win;
        setTimeout(broadcastState, 120);
        setTimeout(broadcastState, 600);
        return win;
    }

    function requestFullscreen(mode) {
        var win = windowsByMode[mode];
        if (win && !win.closed) { try { win.focus(); } catch (e) {} }
        broadcastState();
        return win;
    }

    root.AutoSlideV8Windows = {
        CHANNEL_NAME: CHANNEL_NAME,
        WINDOW_CONF: WINDOW_CONF,
        init: init,
        buildSnapshot: buildSnapshot,
        broadcastState: broadcastState,
        broadcastThrottled: broadcastThrottled,
        openWindow: openWindow,
        requestFullscreen: requestFullscreen,
        clockString: clockString,
        openProjector: function () { return openWindow('projector'); },
        openLowerThird: function () { return openWindow('lower'); },
        openStageMonitor: function () { return openWindow('stage'); },
        getWindow: function (mode) { return windowsByMode[mode] || null; },
        _setChannelForTest: function (ch) { channel = ch; }
    };
})(typeof window !== 'undefined' ? window : globalThis);
