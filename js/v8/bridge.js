/*!
 * AI Praise Master Pro v8.0 — 🔌 THE STUDIO 연동 (로컬 브리지 경유)
 *
 *  · 브리지 http://127.0.0.1:47625 (bridge/the_studio_bridge.py · THE-STUDIO-AutoSlide-Bridge.exe)
 *  · [연결 및 슬라이드 가져오기] → PIN으로 THE STUDIO 리모컨 연결 + 작업 데이터를 auto-slide 슬라이드로 반영
 *  · [실시간 연동 송출 ON] → auto-slide 장 이동(박자·가사·강세·수동)을 THE STUDIO로 goto 전달
 *  · [자동 동기화] → THE STUDIO 변경 감지 시 슬라이드 재반영
 *
 * THE STUDIO는 이 브리지가 제공하는 로컬 HTTP API로만 대화합니다(원본 수정·복제 없음).
 */
(function (root) {
    'use strict';

    var DEFAULT_URL = 'http://127.0.0.1:47625';
    var CFG_KEY = 'praise_master_studio_bridge_cfg_v1';
    var PIN_KEY = 'praise_master_studio_bridge_pin_v1';
    var POLL_MS = 3000;
    var STATUS_MS = 5000;
    var FETCH_TIMEOUT = 4500;
    var DEDUPE_MS = 900;

    var st = {
        url: DEFAULT_URL,
        autoSync: false,
        output: false,
        bridgeOk: false,
        bridgeVersion: '',
        studioRunning: false,
        studioApi: false,
        remote: false,
        remotePort: 0,
        lastSig: '',
        lastService: '',
        importedCount: 0,
        importedAt: 0,
        polling: false,
        suppress: false,
        lastSentIndex: null,
        lastSentAt: 0,
        autoTimer: null,
        statusTimer: null,
        used: false,
        initing: false,
        launchWrapped: false,
        manualNote: '',
        sessionToken: '',
        importUnmatched: false
    };
    var sendChain = Promise.resolve();
    var sessionPromise = null;

    /* ----------------------------------------------------------------
     * 공통 도우미
     * ---------------------------------------------------------------- */
    function $(id) { return root.document ? root.document.getElementById(id) : null; }
    function notify(msg, type) {
        if (typeof root.showNotification === 'function') root.showNotification(msg, type || 'success');
    }
    function getSlides() { return (typeof slidesData !== 'undefined' && Array.isArray(slidesData)) ? slidesData : []; }
    function getIndex() { return (typeof currentIndex !== 'undefined') ? currentIndex : 0; }
    function liveVisible() {
        return typeof liveScreen !== 'undefined' && liveScreen && liveScreen.style.display === 'flex';
    }
    function setText(id, text) { var el = $(id); if (el) el.textContent = text; }

    function normalizeUrl(raw) {
        var s = String(raw == null ? '' : raw).trim();
        if (!s) s = DEFAULT_URL;
        if (!/^https?:\/\//i.test(s)) s = 'http://' + s;
        return s.replace(/\/+$/, '');
    }
    function isLoopbackUrl(u) {
        try {
            var x = new root.URL(u);
            if (!/^https?:$/.test(x.protocol)) return false;
            var h = String(x.hostname || '').toLowerCase();
            return h === '127.0.0.1' || h === 'localhost' || h === '::1';
        } catch (e) { return false; }
    }

    function loadCfg() {
        try {
            var raw = root.localStorage ? root.localStorage.getItem(CFG_KEY) : null;
            if (raw) {
                var d = JSON.parse(raw) || {};
                if (d.url && isLoopbackUrl(normalizeUrl(d.url))) st.url = normalizeUrl(d.url);
                st.autoSync = !!d.autoSync;
                st.used = !!d.used;
            }
        } catch (e) { /* 저장값 없음/손상 시 기본값 */ }
    }
    function saveCfg() {
        try {
            if (root.localStorage) root.localStorage.setItem(CFG_KEY, JSON.stringify({ url: st.url, autoSync: !!st.autoSync, used: !!st.used }));
        } catch (e) { /* 저장소 없음 */ }
    }

    /* ----------------------------------------------------------------
     * 브리지 HTTP 호출 (v7.9: 세션 토큰 인증)
     * ---------------------------------------------------------------- */
    function fetchJson(path, opts, token) {
        opts = opts || {};
        var ctrl = null, timer = null;
        try { if (typeof root.AbortController === 'function') ctrl = new root.AbortController(); } catch (e) { ctrl = null; }
        var init = { method: opts.method || 'GET', headers: { 'Accept': 'application/json' }, cache: 'no-store' };
        if (token) init.headers['X-Bridge-Token'] = token;
        if (opts.body !== undefined) {
            init.headers['Content-Type'] = 'application/json';
            init.body = JSON.stringify(opts.body);
        }
        if (ctrl) {
            init.signal = ctrl.signal;
            timer = setTimeout(function () { try { ctrl.abort(); } catch (e) { /* noop */ } }, opts.timeout || FETCH_TIMEOUT);
        }
        return root.fetch(st.url + path, init).then(function (res) {
            return res.text().then(function (txt) {
                if (timer) clearTimeout(timer);
                var data = null;
                try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = null; }
                var ok = res.ok && !!data && data.ok !== false;
                return { ok: !!ok, status: res.status, data: data || {}, network: false };
            });
        }).catch(function (err) {
            if (timer) clearTimeout(timer);
            return { ok: false, status: 0, data: { error: 'bridge_unreachable', message: String((err && err.message) || err) }, network: true };
        });
    }

    // 브리지는 허용된 Origin 페이지에만 로컬 세션 토큰(POST /session)을 발급하고,
    // /session 을 제외한 모든 요청에 X-Bridge-Token 헤더를 요구합니다.
    // 토큰은 이 탭 메모리에만 두고 저장하지 않습니다(브리지가 재시작되면 401 → 자동 재발급 1회).
    function issueSession() {
        if (sessionPromise) return sessionPromise;
        sessionPromise = fetchJson('/session', { method: 'POST', body: {}, timeout: 3000 }, '').then(function (r) {
            sessionPromise = null;
            if (r.ok && r.data && r.data.token) {
                st.sessionToken = String(r.data.token);
                return st.sessionToken;
            }
            st.sessionToken = '';
            return '';
        }, function () { sessionPromise = null; return ''; });
        return sessionPromise;
    }

    function api(path, opts) {
        opts = opts || {};
        var attempt = function (token) {
            return fetchJson(path, opts, token).then(function (r) {
                if (r.status === 401 && r.data && r.data.error === 'session_required' && !opts._retriedSession) {
                    st.sessionToken = '';
                    return issueSession().then(function (tok) {
                        if (!tok) return r;
                        var o2 = {};
                        for (var k in opts) o2[k] = opts[k];
                        o2._retriedSession = true;
                        return api(path, o2);
                    });
                }
                return r;
            });
        };
        if (st.sessionToken) return attempt(st.sessionToken);
        return issueSession().then(function (tok) { return attempt(tok); });
    }

    /* ----------------------------------------------------------------
     * 상태 배지 · 안내문
     * ---------------------------------------------------------------- */
    function badgeInfo() {
        if (!st.used) return { cls: 'off', text: '⚪ 미연결' };
        if (!st.bridgeOk) return { cls: 'err', text: '🔴 브리지 연결 안 됨' };
        if (!st.remote) return { cls: 'warn', text: '🟠 브리지 연결됨 · 리모컨 미연결' };
        return { cls: 'ok', text: '🟢 연결됨 · 리모컨 :' + st.remotePort + (st.output ? ' · 송출 ON' : '') + (st.importUnmatched ? ' · 장 재선택 필요' : '') };
    }
    function composeStatus() {
        if (!st.used) return '아직 연결하지 않았습니다. THE STUDIO에서 리모컨을 켜고 PIN 4자리를 입력한 뒤 [연결 및 슬라이드 가져오기]를 누르세요.';
        if (!st.bridgeOk) return '브리지에 연결하지 못했습니다. 방송실 PC에서 THE-STUDIO-AutoSlide-Bridge.exe(또는 .bat)가 실행 중인지, 브리지 URL이 맞는지 확인하세요.';
        var bits = [];
        bits.push('브리지 v' + (st.bridgeVersion || '?') + ' 정상');
        bits.push('THE STUDIO ' + (st.studioRunning ? '실행 중' : '꺼짐') + ' · ' + (st.studioApi ? '작업 API 정상' : '파일 읽기/대기'));
        bits.push(st.remote ? ('리모컨 연결됨 (:' + st.remotePort + ')') : '리모컨 미연결');
        if (st.lastService) bits.push('가져온 예배: ' + st.lastService + (st.importedCount ? ' (' + st.importedCount + '장)' : ''));
        if (st.manualNote) bits.push(st.manualNote);
        return bits.join(' · ');
    }
    function updateBadge() {
        var b = badgeInfo();
        var el = $('v8-bridge-badge');
        if (el) { el.className = 'v8-bridge-badge ' + b.cls; el.textContent = b.text; }
        var lb = $('v8-bridge-live-badge');
        if (lb) { lb.className = 'v8-tb-bridge-badge ' + b.cls; lb.textContent = b.text; }
        var btn = $('v8-btn-bridge-toggle');
        if (btn) {
            btn.classList.toggle('is-active', !!st.output);
            btn.textContent = st.output ? '🔌 연동 송출 ON' : '🔌 연동 송출 OFF';
        }
        var ot = $('v8-bridge-output-toggle');
        if (ot && ot.checked !== !!st.output) ot.checked = !!st.output;
        var at = $('v8-bridge-autosync-toggle');
        if (at && at.checked !== !!st.autoSync) at.checked = !!st.autoSync;
    }
    function refreshStatusText() { setText('v8-bridge-status', composeStatus()); }
    function setLastCmd(text) { setText('v8-bridge-lastcmd', '마지막 명령: ' + text); }

    /* ----------------------------------------------------------------
     * /status
     * ---------------------------------------------------------------- */
    // 브리지 상태 확인은 사용자가 연동을 시작했을 때(탭 열기·연결·저장된 설정)부터만 한다.
    // 쓰지 않을 때는 브리지가 꺼져 있어도 조용해야 한다(불필요한 연결 시도/콘솔 오류 없음).
    function startStatus() {
        if (!st.used) { st.used = true; saveCfg(); }
        updateBadge();
        refreshStatusText();
        refreshStatus();
        if (!st.statusTimer) st.statusTimer = setInterval(refreshStatus, STATUS_MS);
    }

    function refreshStatus() {
        return api('/status', { timeout: 2500 }).then(function (r) {
            if (r.ok && r.data && r.data.ok) {
                st.bridgeOk = true;
                st.bridgeVersion = r.data.version || st.bridgeVersion;
                var studio = r.data.studio || {};
                st.studioRunning = !!studio.running;
                st.studioApi = !!studio.api;
                var rem = r.data.remote || {};
                st.remote = !!rem.connected;
                st.remotePort = rem.port || 0;
                if (!st.remote && st.output) setOutput(false, 'remote_lost');
            } else {
                st.bridgeOk = false;
                st.remote = false;
                if (st.output) setOutput(false, 'remote_lost');
            }
            updateBadge();
            refreshStatusText();
            return r;
        });
    }

    /* ----------------------------------------------------------------
     * 슬라이드 반영
     * ---------------------------------------------------------------- */
    function applyImportedSlides(data, importable, reason) {
        if (typeof slidesData === 'undefined' || typeof drawTextSlide !== 'function') {
            notify('auto-slide 슬라이드 저장소를 찾지 못했습니다.', 'danger');
            return;
        }
        var cur = slidesData[getIndex()];
        var curStudio = (cur && cur.studioIndex != null) ? cur.studioIndex : null;
        var curText = cur ? String(cur.rawText || '') : '';

        var built = importable.map(function (s, i) {
            var title = String(s.songTitle || '이름 없는 곡').trim();
            var verse = String(s.verseLabel || '1장').trim();
            var text = String(s.text || '').trim();
            var fileUrl = '';
            try { fileUrl = drawTextSlide(title, verse, text); } catch (e) { fileUrl = ''; }
            return {
                index: i, fileUrl: fileUrl, rawText: text, songTitle: title, verseLabel: verse,
                isManual: true, studioIndex: s.index, studioKind: s.kind || 'lyric', studioSource: true
            };
        });

        st.suppress = true;
        var live = liveVisible();
        var target = null;      // v7.9: 일치 실패를 null 로 구분합니다(예전에는 0 으로 남아 첫 장으로 이동).
        var keptCurrent = false;
        try {
            slidesData.length = 0;
            for (var k = 0; k < built.length; k++) slidesData.push(built[k]);
            if (typeof toggleCompactDropzone === 'function') { try { toggleCompactDropzone(true); } catch (e) { /* noop */ } }
            if (typeof rebuildReviewArea === 'function') rebuildReviewArea();
            else if (typeof checkAndClassifySlides === 'function') checkAndClassifySlides();

            // 지금 보던 장 유지: ① 같은 THE STUDIO 번호 → ② 같은 가사(텍스트 대조 fallback)
            if (curStudio != null) {
                for (var i = 0; i < built.length; i++) { if (built[i].studioIndex === curStudio) { target = i; break; } }
            }
            if (target === null && curText) {
                for (var j = 0; j < built.length; j++) { if (built[j].rawText === curText) { target = j; break; } }
            }

            if (live) {
                if (target !== null) {
                    try { updateSlide(target); } catch (e) { /* noop */ }
                } else if (curStudio != null || curText) {
                    // v7.9: 보던 장이 새 목록에 없으면 라이브 화면과 THE STUDIO 장을 그대로 유지(goto 미전송)하고
                    // 운영자가 직접 장을 다시 선택하도록 안내합니다.
                    keptCurrent = true;
                    st.importUnmatched = true;
                    st.manualNote = '지금 송출 중인 장을 새 목록에서 찾지 못해 화면을 유지합니다 — 원하는 장을 직접 선택해 주세요';
                    if (typeof cancelPendingAdvance === 'function') { try { cancelPendingAdvance(); } catch (e) { /* noop */ } }
                } else {
                    try { updateSlide(0); } catch (e) { /* noop */ }
                }
            }
            if (!keptCurrent) {
                st.importUnmatched = false;
                if (st.manualNote && st.manualNote.indexOf('지금 송출 중인 장') === 0) st.manualNote = '';
                try { if (root.AutoSlideV8 && typeof root.AutoSlideV8.refresh === 'function') root.AutoSlideV8.refresh(); } catch (e) { /* noop */ }
                try { if (root.AutoSlideV8State && typeof root.AutoSlideV8State.emit === 'function') root.AutoSlideV8State.emit('change'); } catch (e) { /* noop */ }
            }
        } finally {
            st.suppress = false;
        }

        st.importedAt = Date.now();
        var songs = Array.isArray(data.songs) ? data.songs.length : 0;
        var skipped = Math.max(0, (data.totalSlides || built.length) - built.length);
        var msg = 'THE STUDIO [' + (st.lastService || '예배') + ']에서 곡 ' + songs + '개 · 슬라이드 ' + built.length + '장을 가져왔습니다'
            + (skipped > 0 ? ' (가사 없는 ' + skipped + '장 제외)' : '') + '.';
        if (keptCurrent) {
            notify((reason === 'auto' ? 'THE STUDIO 변경 감지 — ' : '') + msg
                + ' 다만 지금 보던 장을 새 목록에서 찾지 못해 화면과 THE STUDIO 장을 그대로 유지했습니다. 원하는 장을 직접 선택해 주세요.', 'warning');
        } else {
            notify((reason === 'auto' ? 'THE STUDIO 변경 감지 — ' : '') + msg, 'success');
            // 라이브 + 송출 ON 이면 현재 장으로 THE STUDIO를 맞춘다.
            if (liveVisible() && st.output && st.remote) {
                var now = slidesData[getIndex()];
                if (now && now.studioIndex != null) sendCommand('goto', now.studioIndex, { force: true });
            }
        }
        refreshStatusText();
        updateBadge();
    }

    function importWorkspace(reason) {
        if (!st.used) { st.used = true; saveCfg(); updateBadge(); }
        return api('/workspace', { timeout: 5000 }).then(function (r) {
            if (r.network) {
                st.bridgeOk = false; st.remote = false; updateBadge(); refreshStatusText();
                notify('브리지를 찾지 못했습니다 (' + st.url + '). 브리지가 실행 중인지 확인해 주세요.', 'danger');
                return { ok: false, error: 'bridge_unreachable' };
            }
            st.bridgeOk = true;
            var d = r.data || {};
            if (!r.ok || !d.ok) {
                var code = d.error || ('http_' + r.status);
                var msg;
                if (code === 'workspace_not_found' || code === 'api_exists_false') {
                    msg = 'THE STUDIO 작업 데이터를 찾지 못했습니다. THE STUDIO에서 예배를 열고 슬라이드가 있는지 확인해 주세요.';
                } else {
                    msg = '작업 데이터를 가져오지 못했습니다: ' + (d.message || code);
                }
                st.manualNote = '가져오기 실패(' + code + ')';
                notify(msg, 'warning');
                refreshStatusText();
                return { ok: false, error: code };
            }
            var slides = Array.isArray(d.slides) ? d.slides : [];
            var importable = slides.filter(function (s) {
                return s && s.hasText !== false && String(s.text || '').trim() !== '';
            });
            st.lastSig = d.signature || '';
            st.lastService = (d.service && d.service.name) || '';
            st.importedCount = importable.length;
            st.manualNote = '';
            if (!importable.length) {
                var m2 = 'THE STUDIO [' + (st.lastService || '선택된 예배') + ']에 가져올 가사 슬라이드가 없습니다.';
                notify(m2, 'warning');
                refreshStatusText();
                return { ok: false, error: 'empty' };
            }
            applyImportedSlides(d, importable, reason);
            return { ok: true, count: importable.length };
        });
    }

    /* ----------------------------------------------------------------
     * 리모컨 명령 (auto-slide → THE STUDIO)
     * ---------------------------------------------------------------- */
    function sendCommand(action, index, opts) {
        opts = opts || {};
        var body = { action: action };
        if (index !== undefined && index !== null) body.index = index;
        sendChain = sendChain.then(function () {
            return api('/remote/command', { method: 'POST', body: body, timeout: 3000 }).then(function (r) {
                var label = String(action).toUpperCase() + (index !== undefined && index !== null ? ' ' + index : '');
                if (r.ok && r.data && r.data.forwarded) {
                    st.remote = true;
                    if (action === 'goto') { st.lastSentIndex = index; st.lastSentAt = Date.now(); }
                    setLastCmd(label + ' → OK' + (r.data.app === false ? ' (THE STUDIO 송출 창이 명령을 못 받음)' : ''));
                    updateBadge();
                    return r;
                }
                if (r.network) {
                    st.bridgeOk = false; st.remote = false;
                    if (st.output) setOutput(false, 'remote_lost');
                    updateBadge(); refreshStatusText();
                    notify('브리지에 연결하지 못해 THE STUDIO 명령을 보내지 못했습니다.', 'danger');
                    return r;
                }
                var err = (r.data && r.data.error) || ('http_' + r.status);
                if (err === 'not_connected' || err === 'auth_failed' || err === 'studio_unreachable') {
                    st.remote = false;
                    if (st.output) setOutput(false, 'remote_lost');
                    updateBadge(); refreshStatusText();
                    notify((r.data && r.data.message) || 'THE STUDIO 리모컨 연결이 끊겼습니다. PIN을 다시 입력해 연결하세요.', 'danger');
                } else {
                    setLastCmd(label + ' → 실패 (' + err + ')');
                    if (!opts.silent) notify((r.data && r.data.message) || '명령을 전달하지 못했습니다.', 'warning');
                }
                return r;
            });
        });
        return sendChain;
    }

    function onSlideChange(index) {
        if (st.suppress) return;
        if (st.importUnmatched) {
            // 운영자가 새 목록에서 장을 다시 선택하면 '재선택 필요' 상태를 풉니다.
            st.importUnmatched = false;
            if (st.manualNote && st.manualNote.indexOf('지금 송출 중인 장') === 0) st.manualNote = '';
            refreshStatusText();
            updateBadge();
        }
        var slides = getSlides();
        var i = (typeof index === 'number') ? index : getIndex();
        var slide = slides[i];
        if (!slide) return;
        if (!(st.output && st.remote)) return;
        if (slide.studioIndex == null) return; // THE STUDIO에서 가져온 장이 아니면 보내지 않음
        var now = Date.now();
        if (st.lastSentIndex === slide.studioIndex && (now - st.lastSentAt) < DEDUPE_MS) return; // 중복 방지
        sendCommand('goto', slide.studioIndex);
    }

    function setOutput(on, reason) {
        on = !!on;
        if (on && !st.remote) {
            if (reason !== 'remote_lost') notify('먼저 THE STUDIO 리모컨에 연결하세요 (PIN 입력 → 연결 및 슬라이드 가져오기).', 'warning');
            st.output = false; updateBadge(); refreshStatusText();
            return false;
        }
        var was = st.output;
        st.output = on;
        updateBadge(); refreshStatusText();
        if (on && !was) {
            notify('실시간 연동 송출 ON — auto-slide 장 이동(박자·가사·강세·수동)이 THE STUDIO로 전달됩니다.', 'success');
            if (liveVisible()) {
                var s = getSlides()[getIndex()];
                if (s && s.studioIndex != null) sendCommand('goto', s.studioIndex, { force: true });
            }
        } else if (!on && was && reason !== 'remote_lost') {
            notify('실시간 연동 송출 OFF', 'warning');
        }
        return true;
    }

    /* ----------------------------------------------------------------
     * 자동 동기화
     * ---------------------------------------------------------------- */
    function autoSyncTick() {
        if (!st.autoSync || st.polling) return;
        if (root.document && root.document.hidden) return;
        st.polling = true;
        api('/workspace', { timeout: 4000 }).then(function (r) {
            st.polling = false;
            if (r.network) { st.bridgeOk = false; updateBadge(); refreshStatusText(); return; }
            if (!r.ok || !r.data || !r.data.ok) return;
            st.bridgeOk = true;
            var sig = r.data.signature || '';
            if (!sig) return;
            var emptyNow = getSlides().length === 0;
            if (sig !== st.lastSig || emptyNow) importWorkspace('auto');
        }).catch(function () { st.polling = false; });
    }
    function startAutoSync() {
        stopAutoSync();
        st.autoTimer = setInterval(autoSyncTick, POLL_MS);
        autoSyncTick();
    }
    function stopAutoSync() {
        if (st.autoTimer) { clearInterval(st.autoTimer); st.autoTimer = null; }
    }
    function setAutoSync(on) {
        on = !!on;
        st.autoSync = on;
        saveCfg();
        updateBadge();
        if (on) {
            notify('자동 동기화 ON — THE STUDIO에서 고쳐 저장하면 3초 안에 다시 반영합니다.', 'success');
            startAutoSync();
        } else {
            stopAutoSync();
            notify('자동 동기화 OFF', 'warning');
        }
    }

    /* ----------------------------------------------------------------
     * 버튼 동작
     * ---------------------------------------------------------------- */
    function connect() {
        var urlInput = $('v8-bridge-url'), pinInput = $('v8-bridge-pin');
        var url = normalizeUrl(urlInput && urlInput.value);
        if (!isLoopbackUrl(url)) {
            notify('브리지 URL은 이 PC 안 주소(127.0.0.1 또는 localhost)만 쓸 수 있습니다.', 'danger');
            return Promise.resolve({ ok: false, error: 'bad_url' });
        }
        st.url = url;
        if (urlInput) urlInput.value = url;
        st.used = true;
        saveCfg();
        if (!st.statusTimer) st.statusTimer = setInterval(refreshStatus, STATUS_MS);
        var pin = pinInput ? String(pinInput.value || '').replace(/\D/g, '').slice(0, 4) : '';
        if (pinInput) pinInput.value = pin;
        try { if (pin && root.sessionStorage) root.sessionStorage.setItem(PIN_KEY, pin); } catch (e) { /* noop */ }

        var btn = $('v8-bridge-connect');
        if (btn) btn.disabled = true;
        var chain = Promise.resolve();
        if (pin) {
            chain = api('/remote/connect', { method: 'POST', body: { pin: pin, host: '127.0.0.1' } }).then(function (r) {
                if (r.ok && r.data && r.data.connected) {
                    st.bridgeOk = true; st.remote = true; st.remotePort = r.data.port || 0;
                    notify('THE STUDIO 리모컨에 연결했습니다 (포트 ' + st.remotePort + ').', 'success');
                } else if (r.network) {
                    st.bridgeOk = false; st.remote = false;
                    notify('브리지에 연결하지 못했습니다. 브리지가 실행 중인지 확인해 주세요: ' + url, 'danger');
                } else {
                    st.remote = false;
                    notify((r.data && r.data.message) || 'THE STUDIO 리모컨 연결에 실패했습니다.', 'danger');
                }
                updateBadge(); refreshStatusText();
            });
        } else {
            st.manualNote = 'PIN을 입력하면 THE STUDIO 리모컨도 연결됩니다';
        }
        return chain.then(function () {
            return importWorkspace('manual');
        }).then(function (res) {
            if (btn) btn.disabled = false;
            return refreshStatus().then(function () { return res; });
        });
    }

    function testRemote(action) {
        if (!st.remote) {
            notify('THE STUDIO 리모컨에 먼저 연결하세요 (PIN 입력 → 연결).', 'warning');
            return Promise.resolve({ ok: false });
        }
        return sendCommand(action, null, { silent: false }).then(function (r) {
            if (r.ok) notify('THE STUDIO로 ' + String(action).toUpperCase() + ' 명령을 보냈습니다.', 'success');
            return r;
        });
    }

    /* ----------------------------------------------------------------
     * auto-slide 훅 연결 · 초기화
     * ---------------------------------------------------------------- */
    function wrapOnSlideChange() {
        var api8 = root.AutoSlideV8;
        if (!api8 || api8.__bridgeWrapped) return;
        var prev = api8.onSlideChange;
        api8.onSlideChange = function (index) {
            var res;
            if (typeof prev === 'function') res = prev.apply(this, arguments);
            try { onSlideChange(typeof index === 'number' ? index : getIndex()); } catch (e) { console.warn('bridge onSlideChange 오류:', e); }
            return res;
        };
        api8.__bridgeWrapped = true;
        if (typeof api8.onLaunch === 'function' && !api8.__bridgeLaunchWrapped) {
            var prevL = api8.onLaunch;
            api8.onLaunch = function () {
                var res = prevL.apply(this, arguments);
                updateBadge(); refreshStatusText();
                return res;
            };
            api8.__bridgeLaunchWrapped = true;
        }
    }

    function init() {
        if (st.initing || !root.document) return;
        st.initing = true;
        loadCfg();
        var urlInput = $('v8-bridge-url');
        if (urlInput) urlInput.value = st.url;
        var pinInput = $('v8-bridge-pin');
        try {
            var p = root.sessionStorage ? root.sessionStorage.getItem(PIN_KEY) : '';
            if (p && pinInput && /^\d{4}$/.test(p)) pinInput.value = p;
        } catch (e) { /* noop */ }
        if (pinInput) {
            pinInput.addEventListener('input', function () {
                pinInput.value = String(pinInput.value || '').replace(/\D/g, '').slice(0, 4);
            });
        }

        var tabBtn = $('v8-tab-bridge');
        if (tabBtn) tabBtn.addEventListener('click', function () { startStatus(); });
        var connectBtn = $('v8-bridge-connect');
        if (connectBtn) connectBtn.addEventListener('click', function () { connect(); });
        var importBtn = $('v8-bridge-import');
        if (importBtn) importBtn.addEventListener('click', function () {
            saveCfg();
            importWorkspace('manual');
        });
        var outToggle = $('v8-bridge-output-toggle');
        if (outToggle) outToggle.addEventListener('change', function () { if (!setOutput(!!outToggle.checked)) outToggle.checked = false; });
        var liveToggle = $('v8-btn-bridge-toggle');
        if (liveToggle) liveToggle.addEventListener('click', function () {
            if (!st.used) startStatus();
            setOutput(!st.output);
        });
        var autoToggle = $('v8-bridge-autosync-toggle');
        if (autoToggle) autoToggle.addEventListener('change', function () { setAutoSync(!!autoToggle.checked); });
        var prevBtn = $('v8-bridge-send-prev');
        if (prevBtn) prevBtn.addEventListener('click', function () { testRemote('prev'); });
        var nextBtn = $('v8-bridge-send-next');
        if (nextBtn) nextBtn.addEventListener('click', function () { testRemote('next'); });

        wrapOnSlideChange();
        updateBadge();
        refreshStatusText();
        if (st.used || st.autoSync) {
            st.used = true;
            refreshStatus();
            st.statusTimer = setInterval(refreshStatus, STATUS_MS);
        }
        if (st.autoSync) startAutoSync();
    }

    root.AutoSlideV8Bridge = {
        version: '1.0.0',
        init: init,
        startStatus: startStatus,
        connect: connect,
        importWorkspace: importWorkspace,
        onSlideChange: onSlideChange,
        sendCommand: sendCommand,
        testRemote: testRemote,
        setOutput: setOutput,
        setAutoSync: setAutoSync,
        refreshStatus: refreshStatus,
        getState: function () { return st; }
    };

    if (root.document) {
        if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', init);
        else init();
    }
})(typeof window !== 'undefined' ? window : globalThis);
