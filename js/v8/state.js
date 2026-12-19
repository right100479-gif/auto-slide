/*!
 * AI Praise Master Pro v8.0 — 상태 저장소 (설정 · 예배 순서 · 매크로 · 카운트다운)
 */
(function (root) {
    'use strict';
    var Core = root.AutoSlideV8Core;
    var SETTINGS_KEY = 'praise_master_v8_settings_v1';
    var SERVICES_KEY = 'praise_master_v8_services_v1';

    function safeGet(key) {
        try { return root.localStorage ? root.localStorage.getItem(key) : null; } catch (e) { return null; }
    }
    function safeSet(key, value) {
        try {
            if (!root.localStorage) return { ok: false, error: '저장소를 쓸 수 없습니다.' };
            root.localStorage.setItem(key, value);
            return { ok: true };
        } catch (e) {
            return { ok: false, error: (e && e.name === 'QuotaExceededError') ? '브라우저 저장 공간이 부족합니다. 이미지가 많은 순서는 .praise 파일로 내보내 보관해 주세요.' : String((e && e.message) || e) };
        }
    }

    var settings = {
        style: Core.defaultStyle(),
        logo: Core.defaultLogo(),
        songBackgrounds: {},
        bgSettings: Core.defaultBgSettings(),
        lowerThird: { bg: 'green' },
        countdownMinutes: 5,
        countdownEndsWith: 'first-slide'
    };
    var macros = Core.createMacroState();
    var countdown = Core.createCountdownState(300);
    var serviceStore = Core.seedServiceStore();
    var boundServiceId = null;
    var listeners = [];

    function addEventListener(type, fn) {
        if (typeof fn !== 'function') return;
        listeners.push({ type: type || 'change', fn: fn });
    }
    function emit(type, detail) {
        var t = type || 'change';
        for (var i = 0; i < listeners.length; i++) {
            if (listeners[i].type === t || listeners[i].type === '*') {
                try { listeners[i].fn(detail, t); } catch (e) { console.warn('v8 state listener error:', e); }
            }
        }
    }

    function load() {
        var raw = safeGet(SETTINGS_KEY);
        if (raw) {
            try {
                var d = JSON.parse(raw) || {};
                settings.style = Core.sanitizeStyle(d.style);
                settings.logo = Core.sanitizeLogo(d.logo);
                settings.songBackgrounds = (d.songBackgrounds && typeof d.songBackgrounds === 'object') ? d.songBackgrounds : {};
                settings.bgSettings = {
                    inheritAcrossSongs: d.bgSettings && d.bgSettings.inheritAcrossSongs === false ? false : true,
                    defaultBgId: (d.bgSettings && d.bgSettings.defaultBgId) || null
                };
                if (d.lowerThird && ['green', 'black', 'transparent'].indexOf(d.lowerThird.bg) >= 0) settings.lowerThird.bg = d.lowerThird.bg;
                if (Number(d.countdownMinutes) > 0) settings.countdownMinutes = Math.max(1, Math.min(180, Number(d.countdownMinutes)));
                if (d.countdownEndsWith === 'message' || d.countdownEndsWith === 'first-slide') settings.countdownEndsWith = d.countdownEndsWith;
            } catch (e) { console.warn('v8 설정 불러오기 실패:', e); }
        }
        countdown = Core.createCountdownState(settings.countdownMinutes * 60);
        countdown.endsWith = settings.countdownEndsWith;

        var rawServices = safeGet(SERVICES_KEY);
        var parsed = Core.parseServiceStore(rawServices);
        serviceStore = parsed && parsed.services.length ? parsed : Core.seedServiceStore();
        // 처음 열었을 때는 저장된 예배에 자동으로 덮어쓰지 않도록 '연결'을 비워 둡니다.
        // 사용자가 불러오기/저장/새 예배를 누르면 그 예배에 연결됩니다.
        boundServiceId = null;
        return api;
    }

    function saveSettings() {
        return safeSet(SETTINGS_KEY, JSON.stringify({
            style: settings.style, logo: settings.logo, songBackgrounds: settings.songBackgrounds,
            bgSettings: settings.bgSettings, lowerThird: settings.lowerThird,
            countdownMinutes: settings.countdownMinutes, countdownEndsWith: settings.countdownEndsWith
        }));
    }

    function saveServices() {
        var res = safeSet(SERVICES_KEY, JSON.stringify(serviceStore));
        if (res.ok) boundServiceId = serviceStore.activeId;
        return res;
    }

    function setStyle(patch) {
        settings.style = Core.sanitizeStyle(Object.assign({}, settings.style, patch || {}));
        saveSettings();
        emit('style', settings.style);
        emit('change');
        return settings.style;
    }
    function setLogo(patch) {
        settings.logo = Core.sanitizeLogo(Object.assign({}, settings.logo, patch || {}));
        saveSettings();
        emit('style', settings.logo);
        emit('change');
        return settings.logo;
    }
    function setSongBackground(songTitle, bgId) {
        if (!songTitle) return;
        if (bgId) settings.songBackgrounds[songTitle] = bgId;
        else delete settings.songBackgrounds[songTitle];
        saveSettings();
        emit('background', { songTitle: songTitle, bgId: bgId || null });
        emit('change');
    }
    function setBgSettings(patch) {
        settings.bgSettings = Object.assign({}, settings.bgSettings, patch || {});
        saveSettings();
        emit('background', settings.bgSettings);
        emit('change');
    }
    function removeBackgroundEverywhere(bgId) {
        Object.keys(settings.songBackgrounds).forEach(function (k) {
            if (settings.songBackgrounds[k] === bgId) delete settings.songBackgrounds[k];
        });
        if (settings.bgSettings.defaultBgId === bgId) settings.bgSettings.defaultBgId = null;
        saveSettings();
        emit('change');
    }
    function setLowerThirdBg(bg) {
        if (['green', 'black', 'transparent'].indexOf(bg) < 0) return;
        settings.lowerThird.bg = bg;
        saveSettings();
        emit('change');
    }
    function setCountdownPrefs(minutes, endsWith) {
        if (minutes != null) settings.countdownMinutes = Math.max(1, Math.min(180, Math.round(Number(minutes) || 5)));
        if (endsWith === 'message' || endsWith === 'first-slide') settings.countdownEndsWith = endsWith;
        countdown.endsWith = settings.countdownEndsWith;
        if (!countdown.running && !countdown.finished) {
            countdown.totalSec = settings.countdownMinutes * 60;
            countdown.remainingSec = countdown.totalSec;
        }
        saveSettings();
        emit('change');
    }

    /* --- 매크로 --- */
    function setMacro(name, value) {
        if (!(name in macros)) return;
        macros[name] = !!value;
        if (macros[name] && name === 'blackout') { /* blackout 이 다른 화면을 덮음 */ }
        emit('macro', macros);
        emit('change');
    }
    function toggleMacro(name) {
        if (!(name in macros)) return false;
        macros[name] = !macros[name];
        emit('macro', macros);
        emit('change');
        return macros[name];
    }
    function clearMacros() {
        macros.blackout = false; macros.clear = false; macros.logoScreen = false;
        emit('macro', macros);
        emit('change');
    }

    /* --- 카운트다운 --- */
    function startCountdown(minutes) {
        var m = minutes != null ? minutes : settings.countdownMinutes;
        countdown.endsWith = settings.countdownEndsWith;
        Core.startCountdown(countdown, countdown.finished || countdown.remainingSec <= 0 || minutes != null ? m : null);
        if (minutes != null) settings.countdownMinutes = Math.max(1, Math.min(180, Math.round(Number(minutes) || 5)));
        emit('countdown', countdown);
        emit('change');
        return countdown;
    }
    function pauseCountdown() {
        Core.pauseCountdown(countdown);
        emit('countdown', countdown);
        emit('change');
    }
    function resetCountdown() {
        countdown.endsWith = settings.countdownEndsWith;
        countdown.totalSec = settings.countdownMinutes * 60;
        Core.resetCountdown(countdown);
        emit('countdown', countdown);
        emit('change');
    }
    function dismissCountdown() {
        Core.dismissCountdown(countdown);
        emit('countdown', countdown);
        emit('change');
    }
    var lastTickAt = 0;
    function tick(nowMs) {
        if (!countdown.running) { lastTickAt = nowMs; return null; }
        if (!lastTickAt) lastTickAt = nowMs;
        var dt = nowMs - lastTickAt;
        lastTickAt = nowMs;
        if (dt <= 0) return null;
        var res = Core.tickCountdown(countdown, dt);
        if (res && (res.changed || res.reachedZero)) {
            emit('countdown-tick', { countdown: countdown, reachedZero: res.reachedZero });
            if (res.reachedZero) emit('countdown-zero', countdown);
        }
        return res;
    }

    /* --- 예배 순서 --- */
    function currentSnapshot() {
        var slides = (typeof slidesData !== 'undefined' && Array.isArray(slidesData)) ? slidesData : [];
        var contiEl = (typeof document !== 'undefined') ? document.getElementById('conti-input') : null;
        return {
            contiInput: contiEl ? contiEl.value : '',
            slides: slides.map(Core.serializeSlideForStorage),
            v8: { songBackgrounds: Object.assign({}, settings.songBackgrounds), inheritAcrossSongs: !!settings.bgSettings.inheritAcrossSongs }
        };
    }
    function applyServiceSnapshot(svc) {
        if (!svc) return false;
        var contiEl = document.getElementById('conti-input');
        if (contiEl) contiEl.value = svc.contiInput || '';
        settings.songBackgrounds = Object.assign({}, (svc.v8 && svc.v8.songBackgrounds) || {});
        settings.bgSettings.inheritAcrossSongs = !(svc.v8 && svc.v8.inheritAcrossSongs === false);
        saveSettings();
        serviceStore.activeId = svc.id;
        boundServiceId = svc.id;
        return true;
    }

    var api = {
        SETTINGS_KEY: SETTINGS_KEY,
        SERVICES_KEY: SERVICES_KEY,
        settings: settings,
        macros: macros,
        get countdown() { return countdown; },
        get serviceStore() { return serviceStore; },
        get boundServiceId() { return boundServiceId; },
        set boundServiceId(v) { boundServiceId = v; },
        addEventListener: addEventListener,
        emit: emit,
        load: load,
        saveSettings: saveSettings,
        saveServices: saveServices,
        setStyle: setStyle,
        setLogo: setLogo,
        setSongBackground: setSongBackground,
        setBgSettings: setBgSettings,
        removeBackgroundEverywhere: removeBackgroundEverywhere,
        setLowerThirdBg: setLowerThirdBg,
        setCountdownPrefs: setCountdownPrefs,
        setMacro: setMacro,
        toggleMacro: toggleMacro,
        clearMacros: clearMacros,
        startCountdown: startCountdown,
        pauseCountdown: pauseCountdown,
        resetCountdown: resetCountdown,
        dismissCountdown: dismissCountdown,
        tick: tick,
        currentSnapshot: currentSnapshot,
        applyServiceSnapshot: applyServiceSnapshot
    };
    root.AutoSlideV8State = api;
})(typeof window !== 'undefined' ? window : globalThis);
