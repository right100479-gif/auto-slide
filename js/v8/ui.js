/*!
 * AI Praise Master Pro v8.0 — UI 연결 및 통합 송출 오케스트레이션
 * 성경 검색 삽입 · 배경/스타일 편집 · 매크로/카운트다운 · 예배별 순서 · PPTX · 다중 송출 창
 */
(function (root) {
    'use strict';
    var Core = root.AutoSlideV8Core;
    var State = root.AutoSlideV8State;
    var Media = root.AutoSlideV8Media;
    var Bible = root.AutoSlideV8Bible;
    var Render = root.AutoSlideV8Render;
    var Win = root.AutoSlideV8Windows;

    var PPTX_CDN = 'https://cdn.jsdelivr.net/npm/pptxgenjs@3.12.0/dist/pptxgen.bundle.js';
    var bibleResult = null;      // 마지막 성경 검색 결과(resolveBibleReference)
    var liveStageMount = null;   // 라이브 화면 무대 렌더러
    var previewStageMount = null;
    var autoSaveTimer = null;
    var lastZeroHandledAt = 0;

    function $(id) { return root.document.getElementById(id); }
    function notify(msg, type) {
        if (typeof root.showNotification === 'function') root.showNotification(msg, type || 'success');
    }
    function getSlides() { return (typeof slidesData !== 'undefined' && Array.isArray(slidesData)) ? slidesData : []; }
    function getIndex() { return (typeof currentIndex !== 'undefined') ? currentIndex : 0; }
    function liveVisible() {
        return typeof liveScreen !== 'undefined' && liveScreen && liveScreen.style.display === 'flex';
    }
    function esc(v) { return Render.escapeHtml(v); }
    function readFileText(file) {
        return new Promise(function (resolve, reject) {
            try {
                var r = new root.FileReader();
                r.onload = function (e) { resolve(String(e.target.result || '')); };
                r.onerror = function () { reject(new Error('파일을 읽지 못했습니다.')); };
                r.readAsText(file);
            } catch (e) { reject(e); }
        });
    }
    function readFileDataURL(file) {
        return new Promise(function (resolve, reject) {
            try {
                var r = new root.FileReader();
                r.onload = function (e) { resolve(String(e.target.result || '')); };
                r.onerror = function () { reject(new Error('파일을 읽지 못했습니다.')); };
                r.readAsDataURL(file);
            } catch (e) { reject(e); }
        });
    }

    /* ===========================================================
     * 새로고침(화면 갱신)
     * =========================================================== */
    function refreshLiveStage() {
        if (!liveStageMount) return;
        liveStageMount.update(Win.buildSnapshot());
    }
    function refreshPreview() {
        if (!previewStageMount) return;
        var slides = getSlides();
        var previewSlides = slides.length ? slides : [{
            songTitle: '내 모습 이대로', verseLabel: '1절',
            rawText: '내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네',
            isManual: true, fileUrl: ''
        }];
        var model = Core.buildStageModel({
            slides: previewSlides, index: 0,
            style: State.settings.style, logo: State.settings.logo,
            macro: Core.createMacroState(), countdown: Core.createCountdownState(300),
            songBackgrounds: State.settings.songBackgrounds, bgSettings: State.settings.bgSettings,
            mediaById: Media.getDescriptorMap(), progressPercent: 0
        });
        previewStageMount.update(model);
    }
    function refreshAll() {
        syncLiveControls();
        refreshLiveStage();
        refreshPreview();
        Win.broadcastState();
    }
    function syncLiveControls() {
        var m = State.macros, cd = State.countdown;
        var map = { 'v8-btn-blackout': m.blackout, 'v8-btn-clear': m.clear, 'v8-btn-logo': m.logoScreen };
        Object.keys(map).forEach(function (id) {
            var el = $(id);
            if (el) el.classList.toggle('is-active', !!map[id]);
        });
        var readout = $('v8-countdown-readout');
        if (readout) readout.textContent = Core.formatCountdown(cd.remainingSec);
        var cdBtn = $('v8-btn-countdown');
        if (cdBtn) {
            if (cd.running) cdBtn.textContent = '⏸ 일시정지';
            else if (cd.finished && cd.holdMessage) cdBtn.textContent = '✔ 메시지 닫기';
            else cdBtn.textContent = '⏱ 시작';
            cdBtn.classList.toggle('is-active', !!cd.running);
        }
        var minSel = $('v8-countdown-minutes');
        if (minSel && root.document.activeElement !== minSel) minSel.value = String(State.settings.countdownMinutes);
        var endsSel = $('v8-countdown-ends');
        if (endsSel && root.document.activeElement !== endsSel) endsSel.value = State.settings.countdownEndsWith;
    }

    /* ===========================================================
     * 탭
     * =========================================================== */
    function bindTabs() {
        var tabWrap = $('v8-tabs');
        if (!tabWrap) return;
        var buttons = tabWrap.querySelectorAll('[data-v8-tab]');
        for (var i = 0; i < buttons.length; i++) {
            buttons[i].addEventListener('click', function () {
                var name = this.getAttribute('data-v8-tab');
                switchTab(name);
            });
        }
    }
    function switchTab(name) {
        var tabWrap = $('v8-tabs');
        if (!tabWrap) return;
        var buttons = tabWrap.querySelectorAll('[data-v8-tab]');
        for (var i = 0; i < buttons.length; i++) {
            buttons[i].classList.toggle('is-active', buttons[i].getAttribute('data-v8-tab') === name);
        }
        var panels = root.document.querySelectorAll('[data-v8-panel]');
        for (var j = 0; j < panels.length; j++) {
            panels[j].classList.toggle('hidden', panels[j].getAttribute('data-v8-panel') !== name);
        }
        if (name === 'media') { populateSongSelect(); renderMediaList(); }
        if (name === 'service') renderServiceSelect();
    }

    /* ===========================================================
     * 성경 검색
     * =========================================================== */
    function sourceLabel(source) {
        if (source === 'krv') return '개역한글 전체';
        if (source === 'user') return '사용자 JSON';
        if (source === 'sample') return '내장 샘플(일부)';
        return '-';
    }
    function setBibleStatus(text, type) {
        var el = $('v8-bible-status');
        if (!el) return;
        el.textContent = text;
        el.className = 'text-xs mt-2 leading-relaxed ' + (type === 'danger' ? 'text-danger' : type === 'success' ? 'text-success' : type === 'warning' ? 'text-warning' : 'text-gray-400');
    }

    function runBibleSearch() {
        var input = $('v8-bible-query');
        var q = input ? input.value.trim() : '';
        if (!q) { setBibleStatus('구절을 입력해 주세요. 예: 요 3:16 · 창 1:1-5 · 시 23장', 'warning'); return Promise.resolve(null); }
        setBibleStatus('성경 데이터를 불러오며 검색하는 중...', '');
        return Bible.search(q).then(function (res) {
            if (!res || !res.ok) {
                bibleResult = null;
                renderBibleResults();
                setBibleStatus((res && res.error) || '구절을 찾지 못했습니다.', 'danger');
                return null;
            }
            bibleResult = res;
            renderBibleResults();
            var ref = res.ref;
            var label = ref.bookName + ' ' + ref.chapter + '장 ' + (ref.wholeChapter ? '전체' : (Core.formatBibleRefLabel(ref.short, ref.chapter, ref.verseStart, ref.verseEnd).split(':')[1] + '절'));
            var extra = ref.clamped ? ' (장 끝까지만 표시합니다)' : '';
            setBibleStatus('[' + label + '] ' + res.verses.length + '절 · 출처: ' + sourceLabel(res.source) + extra, 'success');
            return res;
        }).catch(function (e) {
            setBibleStatus('검색 중 오류: ' + ((e && e.message) || e), 'danger');
            return null;
        });
    }

    function renderBibleResults() {
        var box = $('v8-bible-results');
        var bar = $('v8-bible-result-bar');
        if (!box || !bar) return;
        box.innerHTML = '';
        if (!bibleResult || !bibleResult.ok) { bar.style.display = 'none'; return; }
        bar.style.display = 'flex';
        var refEl = $('v8-bible-ref');
        if (refEl) refEl.textContent = bibleResult.ref.bookName + ' ' + bibleResult.ref.chapter + '장 · ' + bibleResult.verses.length + '절';
        // 삽입 위치 목록 갱신
        var posSel = $('v8-bible-insert-pos');
        if (posSel) {
            var slides = getSlides();
            var prev = posSel.value;
            posSel.innerHTML = '<option value="end">맨 끝에 추가</option>' +
                slides.map(function (s, i) {
                    return '<option value="' + i + '">' + (i + 1) + '번 슬라이드 뒤 (' + esc((s.songTitle || '').slice(0, 14)) + ')</option>';
                }).join('');
            posSel.value = prev && prev !== 'end' && Number(prev) < slides.length ? prev : 'end';
        }
        bibleResult.verses.forEach(function (v) {
            var row = root.document.createElement('label');
            row.className = 'v8-bible-row';
            row.innerHTML = '<input type="checkbox" data-verse="' + v.verse + '" checked>' +
                '<span class="v8-bible-num">' + v.verse + '</span>' +
                '<span class="v8-bible-text">' + esc(v.text) + '</span>';
            box.appendChild(row);
        });
    }

    function insertBibleSlides() {
        if (!bibleResult || !bibleResult.ok) { notify('먼저 성경 구절을 검색해 주세요.', 'warning'); return; }
        var box = $('v8-bible-results');
        var checks = box ? box.querySelectorAll('input[type="checkbox"][data-verse]') : [];
        var selected = [];
        for (var i = 0; i < checks.length; i++) if (checks[i].checked) selected.push(Number(checks[i].getAttribute('data-verse')));
        if (!selected.length) { notify('삽입할 절을 하나 이상 선택해 주세요.', 'warning'); return; }
        var perSlide = Number(($('v8-bible-per-slide') || {}).value) || 1;
        var built = Core.buildBibleSlides(bibleResult, { perSlide: perSlide, selectedVerses: selected });
        if (!built.ok) { notify(built.error || '슬라이드를 만들지 못했습니다.', 'danger'); return; }

        var posVal = ($('v8-bible-insert-pos') || {}).value || 'end';
        var slides = getSlides();
        var insertAt = (posVal === 'end' || posVal === '') ? slides.length : Math.max(0, Math.min(slides.length, Number(posVal) + 1));

        var newSlides = built.slides.map(function (draft) {
            var fileUrl = '';
            try { fileUrl = drawTextSlide(draft.songTitle, draft.verseLabel, draft.rawText); } catch (e) { fileUrl = ''; }
            return {
                kind: draft.kind, fileUrl: fileUrl, rawText: draft.rawText, songTitle: draft.songTitle,
                verseLabel: draft.verseLabel, isManual: true, bibleRef: draft.bibleRef
            };
        });
        Array.prototype.splice.apply(slides, [insertAt, 0].concat(newSlides));

        try { toggleCompactDropzone(true); } catch (e) {}
        if (typeof rebuildReviewArea === 'function') rebuildReviewArea();
        scheduleAutoSave();
        populateSongSelect();
        renderBibleResults(); // 삽입 위치 목록 갱신
        refreshAll();
        notify(bibleResult.ref.bookName + ' ' + bibleResult.ref.chapter + '장 ' + newSlides.length + '개 슬라이드를 예배 순서에 삽입했습니다.', 'success');
        try {
            var card = root.document.getElementById('card-' + insertAt);
            if (card && card.scrollIntoView) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } catch (e) {}
    }

    function bindBible() {
        var btn = $('v8-bible-search');
        if (btn) btn.addEventListener('click', function () { runBibleSearch(); });
        var input = $('v8-bible-query');
        if (input) input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); runBibleSearch(); }
        });
        var ins = $('v8-bible-insert');
        if (ins) ins.addEventListener('click', insertBibleSlides);
        var upload = $('v8-bible-upload');
        if (upload) upload.addEventListener('change', function (e) {
            var file = e.target.files && e.target.files[0];
            if (!file) return;
            readFileText(file).then(function (text) {
                var res = Bible.applyDataset(text);
                if (res.ok) {
                    setBibleStatus('성경 데이터를 불러왔습니다: ' + res.books + '권 · ' + res.verseCount + '절 (사용자 JSON, 이번 세션에만 적용)', 'success');
                    notify('성경 JSON을 적용했습니다. 이제 모든 구절을 검색할 수 있습니다.', 'success');
                } else {
                    setBibleStatus(res.error || '성경 JSON을 읽지 못했습니다.', 'danger');
                }
            }).catch(function (err) { setBibleStatus(String((err && err.message) || err), 'danger'); });
            e.target.value = '';
        });
        // 첫 입력 시 미리 전체 성경 데이터를 백그라운드로 불러옵니다.
        if (input) input.addEventListener('focus', function once() {
            input.removeEventListener('focus', once);
            Bible.ensureLoaded().then(function (info) {
                if (info && info.source === 'krv') setBibleStatus('개역한글 66권 · ' + info.verseCount.toLocaleString() + '절 준비 완료. 구절을 입력해 검색하세요.', '');
                else if (info && info.source === 'sample') setBibleStatus('전체 성경 데이터를 불러오지 못해 내장 샘플(일부 구절)로 동작합니다. 다른 성경 JSON을 올려 사용할 수도 있습니다.', 'warning');
            });
        });
    }

    /* ===========================================================
     * 배경 미디어 보관함
     * =========================================================== */
    function populateSongSelect() {
        var sel = $('v8-bg-song-select');
        if (!sel) return;
        var slides = getSlides();
        var titles = [];
        slides.forEach(function (s) { if (s && s.songTitle && titles.indexOf(s.songTitle) < 0) titles.push(s.songTitle); });
        var prev = sel.value;
        sel.innerHTML = titles.length
            ? titles.map(function (t) { return '<option value="' + esc(t) + '">' + esc(t) + '</option>'; }).join('')
            : '<option value="">(슬라이드를 먼저 추가하세요)</option>';
        if (titles.indexOf(prev) >= 0) sel.value = prev;
        updateSongBgStatus();
        highlightAssignedMedia();
    }
    function backgroundName(bgId) {
        if (!bgId) return '지정 없음 (이어받기/기본)';
        if (Core.BUILTIN_BACKGROUNDS[bgId]) return Core.BUILTIN_BACKGROUNDS[bgId].name;
        var e = Media.getById(bgId);
        return e ? e.name : '(삭제된 배경)';
    }
    function updateSongBgStatus() {
        var sel = $('v8-bg-song-select');
        var el = $('v8-bg-song-status');
        if (!sel || !el) return;
        var song = sel.value;
        if (!song) { el.textContent = '슬라이드를 추가하면 곡별로 배경을 지정할 수 있습니다.'; return; }
        el.textContent = '[' + song + '] 배경: ' + backgroundName(State.settings.songBackgrounds[song]);
        var inh = $('v8-inherit-toggle');
        if (inh) inh.checked = !!State.settings.bgSettings.inheritAcrossSongs;
    }
    function highlightAssignedMedia() {
        var sel = $('v8-bg-song-select');
        var song = sel ? sel.value : '';
        var assigned = song ? State.settings.songBackgrounds[song] : null;
        var cards = root.document.querySelectorAll('#v8-media-list .v8-media-card');
        for (var i = 0; i < cards.length; i++) {
            cards[i].classList.toggle('is-assigned', cards[i].getAttribute('data-id') === assigned);
        }
    }

    function renderMediaList() {
        var list = $('v8-media-list');
        if (!list) return;
        var entries = Media.getAll();
        list.innerHTML = '';
        if (!entries.length) {
            list.innerHTML = '<div class="text-[11px] text-gray-500 col-span-2 py-3">아직 추가한 배경이 없습니다. 사진·영상을 올리거나 단색·그라데이션을 추가해 보세요.</div>';
            highlightAssignedMedia();
            return;
        }
        entries.forEach(function (entry) {
            var card = root.document.createElement('div');
            card.className = 'v8-media-card';
            card.setAttribute('data-id', entry.id);
            var thumb = root.document.createElement('div');
            thumb.className = 'v8-media-thumb';
            if (entry.kind === 'image' && entry.src) {
                var img = root.document.createElement('img'); img.src = entry.src; img.alt = ''; thumb.appendChild(img);
            } else if (entry.kind === 'video') {
                if (entry.thumb) {
                    var ti = root.document.createElement('img'); ti.src = entry.thumb; ti.alt = ''; thumb.appendChild(ti);
                }
                var badge = root.document.createElement('span'); badge.className = 'v8-media-play'; badge.textContent = '▶ 영상';
                thumb.appendChild(badge);
            } else {
                thumb.style.background = Core.backgroundCss({ kind: entry.kind, color1: entry.color1, color2: entry.color2, angle: entry.angle });
            }
            var info = root.document.createElement('div');
            info.className = 'v8-media-info';
            info.innerHTML = '<div class="v8-media-name" title="' + esc(entry.name) + '">' + esc(entry.name) + '</div>' +
                '<div class="v8-media-kind">' + Media.getKindLabel(entry.kind) + '</div>';
            var actions = root.document.createElement('div');
            actions.className = 'v8-media-actions';
            var applyBtn = root.document.createElement('button');
            applyBtn.className = 'v8-media-apply'; applyBtn.textContent = '이 곡에 적용'; applyBtn.type = 'button';
            applyBtn.addEventListener('click', function () { applyBackgroundToSong(entry.id); });
            var delBtn = root.document.createElement('button');
            delBtn.className = 'v8-media-del'; delBtn.textContent = '삭제'; delBtn.type = 'button';
            delBtn.addEventListener('click', function () {
                Media.remove(entry.id).then(function () {
                    State.removeBackgroundEverywhere(entry.id);
                    renderMediaList(); updateSongBgStatus(); refreshPreview();
                    notify('배경 "' + entry.name + '"을(를) 삭제했습니다.', 'warning');
                });
            });
            actions.appendChild(applyBtn); actions.appendChild(delBtn);
            card.appendChild(thumb); card.appendChild(info); card.appendChild(actions);
            list.appendChild(card);
        });
        highlightAssignedMedia();
    }

    function applyBackgroundToSong(bgId) {
        var sel = $('v8-bg-song-select');
        var song = sel ? sel.value : '';
        if (!song) { notify('먼저 슬라이드를 추가해 주세요.', 'warning'); return; }
        State.setSongBackground(song, bgId);
        updateSongBgStatus();
        highlightAssignedMedia();
        refreshAll();
        notify('[' + song + '] 배경을 "' + backgroundName(bgId) + '"(으)로 지정했습니다.', 'success');
    }

    function handleMediaFiles(files) {
        var list = Array.prototype.slice.call(files || []);
        if (!list.length) return Promise.resolve();
        var chain = Promise.resolve();
        list.forEach(function (file) {
            chain = chain.then(function () {
                return Media.addFile(file).then(function (res) {
                    if (!res.ok) notify(res.error || '파일을 추가하지 못했습니다.', 'danger');
                });
            });
        });
        return chain.then(function () {
            renderMediaList();
            refreshPreview();
            var n = Media.getAll().length;
            if (list.length) notify('배경 미디어 ' + list.length + '개를 확인했습니다. (보관함 ' + n + '개)', 'success');
        });
    }

    function bindMedia() {
        var drop = $('v8-media-drop');
        var input = $('v8-media-input');
        if (drop && input) {
            drop.addEventListener('click', function () { input.click(); });
            drop.addEventListener('dragover', function (e) { e.preventDefault(); drop.classList.add('is-drag'); });
            drop.addEventListener('dragleave', function () { drop.classList.remove('is-drag'); });
            drop.addEventListener('drop', function (e) {
                e.preventDefault(); drop.classList.remove('is-drag');
                handleMediaFiles(e.dataTransfer && e.dataTransfer.files);
            });
            input.addEventListener('change', function (e) {
                handleMediaFiles(e.target.files).then(function () { input.value = ''; });
            });
        }
        var addColorBtn = $('v8-btn-add-color');
        if (addColorBtn) addColorBtn.addEventListener('click', function () {
            var c = ($('v8-color-picker') || {}).value || '#101828';
            var entry = Media.addColor(c);
            renderMediaList(); refreshPreview();
            notify('단색 배경을 추가했습니다: ' + entry.name, 'success');
        });
        var addGradBtn = $('v8-btn-add-gradient');
        if (addGradBtn) addGradBtn.addEventListener('click', function () {
            var sel = $('v8-gradient-preset');
            var parts = sel ? String(sel.value).split('|') : [];
            var entry = Media.addGradient(parts[1], parts[2], parts[3], parts[0]);
            renderMediaList(); refreshPreview();
            notify('그라데이션 배경을 추가했습니다: ' + entry.name, 'success');
        });
        var songSel = $('v8-bg-song-select');
        if (songSel) songSel.addEventListener('change', function () { updateSongBgStatus(); highlightAssignedMedia(); });
        var clearBtn = $('v8-btn-bg-clear');
        if (clearBtn) clearBtn.addEventListener('click', function () {
            var sel = $('v8-bg-song-select');
            if (!sel || !sel.value) return;
            State.setSongBackground(sel.value, null);
            updateSongBgStatus(); highlightAssignedMedia(); refreshAll();
            notify('[' + sel.value + '] 곡 배경 지정을 해제했습니다.', 'warning');
        });
        var inh = $('v8-inherit-toggle');
        if (inh) inh.addEventListener('change', function () {
            State.setBgSettings({ inheritAcrossSongs: !!inh.checked });
            notify(inh.checked ? '새 곡은 이전 곡의 배경을 이어받습니다.' : '새 곡은 기본 배경을 씁니다.', 'success');
        });

        // --- 스타일 ---
        bindStyleControls();
        // --- 로고 ---
        bindLogoControls();
    }

    function styleInputBinding(id, prop, parse, after) {
        var el = $(id);
        if (!el) return;
        var handler = function () {
            var value = parse(el);
            var patch = {}; patch[prop] = value;
            State.setStyle(patch);
            if (after) after(value);
        };
        el.addEventListener('input', handler);
        el.addEventListener('change', handler);
    }
    function setText(id, text) { var el = $(id); if (el) el.textContent = text; }

    function bindStyleControls() {
        styleInputBinding('v8-style-fontsize', 'fontSize', function (el) { return Number(el.value); });
        styleInputBinding('v8-style-titlesize', 'titleSize', function (el) { return Number(el.value); });
        styleInputBinding('v8-style-lineheight', 'lineHeight', function (el) { return Number(el.value); });
        styleInputBinding('v8-style-weight', 'fontWeight', function (el) { return Number(el.value); });
        styleInputBinding('v8-style-color', 'color', function (el) { return el.value; });
        styleInputBinding('v8-style-align', 'align', function (el) { return el.value; });
        styleInputBinding('v8-style-posx', 'posX', function (el) { return Number(el.value); }, function (v) { setText('v8-style-posx-val', v + '%'); });
        styleInputBinding('v8-style-posy', 'posY', function (el) { return Number(el.value); }, function (v) { setText('v8-style-posy-val', v + '%'); });
        styleInputBinding('v8-style-maxwidth', 'maxWidth', function (el) { return Number(el.value); }, function (v) { setText('v8-style-maxwidth-val', v + '%'); });
        styleInputBinding('v8-style-outline', 'outlineWidth', function (el) { return Number(el.value); }, function (v) { setText('v8-style-outline-val', v); });
        styleInputBinding('v8-style-outlinecolor', 'outlineColor', function (el) { return el.value; });
        styleInputBinding('v8-style-shadow', 'shadow', function (el) { return !!el.checked; });
        styleInputBinding('v8-style-shadowblur', 'shadowBlur', function (el) { return Number(el.value); }, function (v) { setText('v8-style-shadowblur-val', v); });
        styleInputBinding('v8-style-showtitle', 'showTitle', function (el) { return !!el.checked; });
        var reset = $('v8-style-reset');
        if (reset) reset.addEventListener('click', function () {
            State.setStyle(Core.defaultStyle());
            syncStyleUI();
            refreshAll();
            notify('글자 스타일을 기본값으로 되돌렸습니다.', 'success');
        });
        syncStyleUI();
    }
    function setVal(id, value) { var el = $(id); if (el && root.document.activeElement !== el) el.value = value; }
    function setChecked(id, value) { var el = $(id); if (el) el.checked = !!value; }
    function syncStyleUI() {
        var s = State.settings.style;
        setVal('v8-style-fontsize', s.fontSize);
        setVal('v8-style-titlesize', s.titleSize);
        setVal('v8-style-lineheight', s.lineHeight);
        setVal('v8-style-weight', s.fontWeight);
        setVal('v8-style-color', s.color);
        setVal('v8-style-align', s.align);
        setVal('v8-style-posx', s.posX); setText('v8-style-posx-val', s.posX + '%');
        setVal('v8-style-posy', s.posY); setText('v8-style-posy-val', s.posY + '%');
        setVal('v8-style-maxwidth', s.maxWidth); setText('v8-style-maxwidth-val', s.maxWidth + '%');
        setVal('v8-style-outline', s.outlineWidth); setText('v8-style-outline-val', s.outlineWidth);
        setVal('v8-style-outlinecolor', s.outlineColor);
        setChecked('v8-style-shadow', s.shadow);
        setVal('v8-style-shadowblur', s.shadowBlur); setText('v8-style-shadowblur-val', s.shadowBlur);
        setChecked('v8-style-showtitle', s.showTitle);
    }

    function bindLogoControls() {
        var input = $('v8-logo-input');
        if (input) input.addEventListener('change', function (e) {
            var file = e.target.files && e.target.files[0];
            if (!file) return;
            if (file.size > 4 * 1024 * 1024) { notify('로고 이미지는 4MB 이하를 권장합니다.', 'warning'); }
            readFileDataURL(file).then(function (dataUrl) {
                State.setLogo({ src: dataUrl, enabled: true });
                syncLogoUI(); refreshAll();
                notify('교회 로고를 설정했습니다. (오른쪽 위 기본 위치)', 'success');
            }).catch(function (err) { notify(String((err && err.message) || err), 'danger'); });
            e.target.value = '';
        });
        var en = $('v8-logo-enabled');
        if (en) en.addEventListener('change', function () { State.setLogo({ enabled: !!en.checked }); refreshAll(); });
        var size = $('v8-logo-size');
        if (size) { var hSize = function () { State.setLogo({ size: Number(size.value) }); setText('v8-logo-size-val', size.value + 'px'); }; size.addEventListener('input', hSize); size.addEventListener('change', hSize); }
        var op = $('v8-logo-opacity');
        if (op) { var hOp = function () { State.setLogo({ opacity: Number(op.value) / 100 }); setText('v8-logo-opacity-val', op.value + '%'); }; op.addEventListener('input', hOp); op.addEventListener('change', hOp); }
        var pos = $('v8-logo-pos');
        if (pos) pos.addEventListener('change', function () { State.setLogo({ pos: pos.value }); refreshAll(); });
        var rm = $('v8-logo-remove');
        if (rm) rm.addEventListener('click', function () { State.setLogo({ src: '', enabled: false }); syncLogoUI(); refreshAll(); notify('로고 이미지를 지웠습니다.', 'warning'); });
        syncLogoUI();
    }
    function syncLogoUI() {
        var l = State.settings.logo;
        setChecked('v8-logo-enabled', l.enabled);
        setVal('v8-logo-size', l.size); setText('v8-logo-size-val', l.size + 'px');
        setVal('v8-logo-opacity', Math.round(l.opacity * 100)); setText('v8-logo-opacity-val', Math.round(l.opacity * 100) + '%');
        setVal('v8-logo-pos', l.pos);
        var prev = $('v8-logo-preview');
        if (prev) {
            if (l.src) { prev.src = l.src; prev.classList.remove('hidden'); }
            else { if (typeof prev.removeAttribute === 'function') prev.removeAttribute('src'); else prev.src = ''; prev.classList.add('hidden'); }
        }
    }

    /* ===========================================================
     * 예배별 순서 · PPTX
     * =========================================================== */
    function boundService() {
        return Core.findService(State.serviceStore, State.boundServiceId) || null;
    }
    function renderServiceSelect() {
        var sel = $('v8-service-select');
        var status = $('v8-service-status');
        if (!sel) return;
        var store = State.serviceStore;
        var selected = State.boundServiceId || store.activeId || '';
        sel.innerHTML = store.services.map(function (s) {
            return '<option value="' + esc(s.id) + '">' + esc(s.name) + ' (' + (s.slides ? s.slides.length : 0) + '장)</option>';
        }).join('');
        if (Core.findService(store, selected)) sel.value = selected;
        if (status) {
            var svc = Core.findService(store, sel.value);
            var slidesNow = getSlides().length;
            var savedInfo = svc ? (svc.slides ? svc.slides.length : 0) + '장 · ' + (svc.updatedAt ? new Date(svc.updatedAt).toLocaleString('ko-KR') : '저장 전') : '-';
            status.textContent = '현재 화면: ' + slidesNow + '장 / 선택한 예배 [' + (svc ? svc.name : '-') + '] 저장본: ' + savedInfo + (State.boundServiceId === (svc && svc.id) ? ' · 자동 저장 연결됨' : '');
        }
    }
    function scheduleAutoSave() {
        if (!State.boundServiceId) return;
        if (autoSaveTimer) clearTimeout(autoSaveTimer);
        autoSaveTimer = setTimeout(function () {
            autoSaveTimer = null;
            if (!State.boundServiceId) return;
            var svc = Core.saveServiceSnapshot(State.serviceStore, State.boundServiceId, State.currentSnapshot());
            var res = State.saveServices();
            if (res && res.ok) renderServiceSelect();
        }, 1200);
    }
    function loadServiceById(id) {
        var svc = Core.findService(State.serviceStore, id);
        if (!svc) { notify('예배를 찾지 못했습니다.', 'danger'); return; }
        State.applyServiceSnapshot(svc);
        var loadedSlides = Core.deserializeSlides(svc.slides);
        // 저장할 때 뺀 직접 입력·성경 슬라이드 그림을 글자에서 다시 그립니다.
        loadedSlides.forEach(function (s) {
            if (s.isManual && !s.fileUrl) {
                try { s.fileUrl = drawTextSlide(s.songTitle, s.verseLabel, s.rawText); } catch (e) { s.fileUrl = ''; }
            }
        });
        if (typeof slidesData !== 'undefined') {
            slidesData.length = 0;
            loadedSlides.forEach(function (s) { slidesData.push(s); });
        }
        if (getSlides().length) { try { toggleCompactDropzone(true); } catch (e) {} }
        else { try { toggleCompactDropzone(false); } catch (e) {} }
        if (typeof rebuildReviewArea === 'function') rebuildReviewArea();
        syncStyleUI(); syncLogoUI(); populateSongSelect(); renderServiceSelect();
        refreshAll();
        notify('[' + svc.name + '] 예배 순서를 불러왔습니다 (' + getSlides().length + '장).', 'success');
    }
    function saveCurrentService() {
        var sel = $('v8-service-select');
        var id = sel && sel.value ? sel.value : State.boundServiceId;
        if (!id) { notify('저장할 예배를 먼저 선택해 주세요.', 'warning'); return; }
        var svc = Core.saveServiceSnapshot(State.serviceStore, id, State.currentSnapshot());
        State.boundServiceId = svc.id;
        var res = State.saveServices();
        renderServiceSelect();
        if (!res.ok) notify(res.error || '저장에 실패했습니다.', 'danger');
        else notify('[' + svc.name + '] 현재 순서 ' + getSlides().length + '장을 저장했습니다.', 'success');
    }
    function bindServices() {
        var sel = $('v8-service-select');
        if (sel) sel.addEventListener('change', function () { renderServiceSelect(); highlightAssignedMedia(); });
        var newBtn = $('v8-service-new');
        if (newBtn) newBtn.addEventListener('click', function () {
            var nameEl = $('v8-service-name');
            var name = nameEl && nameEl.value.trim() ? nameEl.value.trim() : '';
            var snapshot = State.currentSnapshot();
            var svc = Core.addService(State.serviceStore, name || undefined, snapshot);
            State.boundServiceId = svc.id;
            var res = State.saveServices();
            if (nameEl) nameEl.value = '';
            renderServiceSelect();
            notify('새 예배 [' + svc.name + ']을(를) 추가하고 현재 화면을 저장했습니다.' + (res.ok ? '' : ' (' + res.error + ')'), res.ok ? 'success' : 'warning');
        });
        var loadBtn = $('v8-service-load');
        if (loadBtn) loadBtn.addEventListener('click', function () { var s = $('v8-service-select'); if (s) loadServiceById(s.value); });
        var saveBtn = $('v8-service-save');
        if (saveBtn) saveBtn.addEventListener('click', saveCurrentService);
        var renBtn = $('v8-service-rename');
        if (renBtn) renBtn.addEventListener('click', function () {
            var s = $('v8-service-select'); var svc = Core.findService(State.serviceStore, s && s.value);
            if (!svc) return;
            var nameEl = $('v8-service-name');
            var next = nameEl && nameEl.value.trim() ? nameEl.value.trim() : (root.prompt ? root.prompt('예배 이름을 바꿔 주세요:', svc.name) : '');
            if (!next) return;
            Core.renameService(State.serviceStore, svc.id, next);
            State.saveServices();
            if (nameEl) nameEl.value = '';
            renderServiceSelect();
            notify('예배 이름을 [' + next + '](으)로 바꿨습니다.', 'success');
        });
        var delBtn = $('v8-service-delete');
        if (delBtn) delBtn.addEventListener('click', function () {
            var s = $('v8-service-select'); var svc = Core.findService(State.serviceStore, s && s.value);
            if (!svc) return;
            if (root.confirm && !root.confirm('[' + svc.name + '] 예배 순서를 삭제할까요? 되돌릴 수 없습니다.')) return;
            Core.removeService(State.serviceStore, svc.id);
            if (State.boundServiceId === svc.id) State.boundServiceId = null;
            State.saveServices();
            renderServiceSelect();
            notify('[' + svc.name + '] 예배를 삭제했습니다.', 'warning');
        });
        var pptxBtn = $('v8-pptx-export');
        if (pptxBtn) pptxBtn.addEventListener('click', function () { exportPptx(); });

        var conti = $('conti-input');
        if (conti) conti.addEventListener('input', scheduleAutoSave);
        renderServiceSelect();
    }

    var pctxPromise = null;
    function loadPptxLib() {
        if (root.PptxGenJS) return Promise.resolve(root.PptxGenJS);
        if (pctxPromise) return pctxPromise;
        pctxPromise = new Promise(function (resolve, reject) {
            try {
                var script = root.document.createElement('script');
                script.src = PPTX_CDN;
                script.async = true;
                script.onload = function () { if (root.PptxGenJS) resolve(root.PptxGenJS); else reject(new Error('pptxgenjs 를 불러오지 못했습니다.')); };
                script.onerror = function () { reject(new Error('인터넷에서 pptxgenjs(CDN)를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.')); };
                (root.document.head || root.document.body).appendChild(script);
            } catch (e) { reject(e); }
        });
        return pctxPromise;
    }
    function stripHash(hex) { return String(hex || 'FFFFFF').replace('#', '').toUpperCase(); }
    function gradientPngDataUrl(color1, color2, angle) {
        try {
            var c = root.document.createElement('canvas');
            c.width = 640; c.height = 360;
            var ctx = c.getContext('2d');
            var a = (Number(angle) || 180) * Math.PI / 180;
            var dx = Math.sin(a), dy = -Math.cos(a);
            var len = Math.abs(dx) * c.width / 2 + Math.abs(dy) * c.height / 2;
            var g = ctx.createLinearGradient(c.width / 2 - dx * len, c.height / 2 - dy * len, c.width / 2 + dx * len, c.height / 2 + dy * len);
            g.addColorStop(0, color1 || '#0b1220'); g.addColorStop(1, color2 || '#05070c');
            ctx.fillStyle = g; ctx.fillRect(0, 0, c.width, c.height);
            return c.toDataURL('image/png');
        } catch (e) { return ''; }
    }
    function exportPptx() {
        var slides = getSlides();
        var statusEl = $('v8-pptx-status');
        if (!slides.length) { notify('내보낼 슬라이드가 없습니다. 먼저 예배 순서를 채워 주세요.', 'warning'); return Promise.resolve(false); }
        if (statusEl) statusEl.textContent = 'pptxgenjs 를 불러오고 PPTX 파일을 만드는 중...';
        var btn = $('v8-pptx-export');
        if (btn) btn.disabled = true;
        return loadPptxLib().then(function (PptxGenJS) {
            var plan = Core.buildPptxPlan({
                slides: slides, style: State.settings.style, songBackgrounds: State.settings.songBackgrounds,
                bgSettings: State.settings.bgSettings, mediaById: Media.getDescriptorMap(), logo: State.settings.logo
            });
            var pptx = new PptxGenJS();
            pptx.layout = 'LAYOUT_WIDE';
            pptx.author = 'AI Praise Master Pro v8.0';
            var svc = boundService();
            pptx.title = (svc ? svc.name + ' ' : '') + '예배 순서';
            var W = 13.333, H = 7.5;

            plan.forEach(function (spec) {
                var s = pptx.addSlide();
                // 배경
                if (spec.bg.kind === 'image' && spec.bg.src) {
                    s.addImage({ data: spec.bg.src, x: 0, y: 0, w: W, h: H, sizing: { type: 'cover', w: W, h: H } });
                } else if (spec.bg.kind === 'gradient') {
                    var gurl = gradientPngDataUrl(spec.bg.color1, spec.bg.color2, spec.bg.angle);
                    if (gurl) s.addImage({ data: gurl, x: 0, y: 0, w: W, h: H });
                    else s.background = { color: stripHash(spec.bg.color1) };
                } else if (spec.bg.kind === 'color') {
                    s.background = { color: stripHash(spec.bg.color1) };
                } else {
                    s.background = { color: '05070C' };
                }
                // 로고
                if (spec.logo && spec.logo.src) {
                    var lh = (spec.logo.size / 1920) * W;
                    var pos = spec.logo.pos || 'top-right';
                    var lx = (pos.indexOf('right') >= 0) ? (W - lh - 0.25) : 0.25;
                    var ly = (pos.indexOf('bottom') >= 0) ? (H - lh - 0.25) : 0.25;
                    s.addImage({ data: spec.logo.src, x: lx, y: ly, w: lh, h: lh, sizing: { type: 'contain', w: lh, h: lh } });
                }
                if (spec.isTextSlide) {
                    if (spec.style.showTitle && (spec.title || spec.verseLabel)) {
                        s.addText([spec.title, spec.verseLabel].filter(Boolean).join(' · '), {
                            x: 0.5, y: 0.25, w: W - 1, h: 0.45, align: 'center', valign: 'middle',
                            fontSize: Math.max(10, spec.style.titlePt), fontFace: '맑은 고딕', bold: true,
                            color: stripHash(spec.style.color), transparency: 10
                        });
                    }
                    s.addText(spec.lines.join('\n'), {
                        x: 0.6, y: 0.85, w: W - 1.2, h: H - 1.35,
                        align: spec.style.align || 'center', valign: 'middle',
                        fontSize: spec.style.fontSizePt, fontFace: '맑은 고딕', bold: true,
                        color: stripHash(spec.style.color), margin: 0,
                        shadow: { type: 'outer', color: '000000', blur: 6, offset: 2, angle: 45, opacity: 0.75 },
                        lineSpacingMultiple: 1.15
                    });
                } else if (spec.image) {
                    s.addImage({ data: spec.image, x: 0, y: 0, w: W, h: H, sizing: { type: 'contain', w: W, h: H } });
                }
            });
            var today = new Date().toISOString().slice(0, 10);
            var fileName = '예배순서_' + ((svc && svc.name) ? svc.name.replace(/[\\/:*?"<>|]/g, '_') : '예배') + '_' + today + '.pptx';
            return pptx.writeFile({ fileName: fileName }).then(function () {
                if (statusEl) statusEl.textContent = '내보내기 완료: ' + fileName + ' (' + plan.length + '장)';
                notify('PPTX 파일을 내보냈습니다: ' + fileName, 'success');
                return true;
            });
        }).catch(function (err) {
            var msg = (err && err.message) || String(err);
            if (statusEl) statusEl.textContent = 'PPTX 내보내기 실패: ' + msg;
            notify('PPTX 내보내기 실패: ' + msg, 'danger');
            return false;
        }).then(function (res) {
            if (btn) btn.disabled = false;
            return res;
        });
    }

    /* ===========================================================
     * 라이브 툴바 · 매크로 · 카운트다운
     * =========================================================== */
    function bindLiveControls() {
        var ep = $('v8-btn-projector');
        if (ep) ep.addEventListener('click', function () { Win.openProjector(); });
        var el = $('v8-btn-lower');
        if (el) el.addEventListener('click', function () { Win.openLowerThird(); });
        var es = $('v8-btn-stage');
        if (es) es.addEventListener('click', function () { Win.openStageMonitor(); });

        var eb = $('v8-btn-blackout');
        if (eb) eb.addEventListener('click', function () {
            var on = State.toggleMacro('blackout');
            notify(on ? '검은 화면(Blackout) — 회중 화면을 가렸습니다.' : '검은 화면을 해제했습니다.', on ? 'warning' : 'success');
        });
        var ec = $('v8-btn-clear');
        if (ec) ec.addEventListener('click', function () {
            var on = State.toggleMacro('clear');
            notify(on ? '텍스트 숨김 — 배경만 표시합니다.' : '텍스트를 다시 표시합니다.', on ? 'warning' : 'success');
        });
        var elg = $('v8-btn-logo');
        if (elg) elg.addEventListener('click', function () {
            var on = State.toggleMacro('logoScreen');
            notify(on ? '로고 화면으로 전환했습니다.' : '로고 화면을 해제했습니다.', on ? 'warning' : 'success');
        });

        var minSel = $('v8-countdown-minutes');
        if (minSel) minSel.addEventListener('change', function () {
            State.setCountdownPrefs(Number(minSel.value), State.settings.countdownEndsWith);
            syncLiveControls();
        });
        var endsSel = $('v8-countdown-ends');
        if (endsSel) endsSel.addEventListener('change', function () {
            State.setCountdownPrefs(null, endsSel.value);
        });
        var cdBtn = $('v8-btn-countdown');
        if (cdBtn) cdBtn.addEventListener('click', function () {
            var cd = State.countdown;
            if (cd.running) { State.pauseCountdown(); notify('카운트다운을 일시정지했습니다.', 'warning'); }
            else if (cd.finished && cd.holdMessage) { State.resetCountdown(); notify('카운트다운을 정리했습니다.', 'success'); }
            else {
                State.startCountdown(Number(State.settings.countdownMinutes));
                notify('예배 시작 카운트다운을 시작했습니다 (' + Core.formatCountdown(State.countdown.remainingSec) + ').', 'success');
            }
        });
        var cdReset = $('v8-btn-countdown-reset');
        if (cdReset) cdReset.addEventListener('click', function () {
            State.resetCountdown();
            notify('카운트다운을 초기화했습니다.', 'warning');
        });

        root.document.addEventListener('keydown', function (e) {
            if (e.ctrlKey || e.metaKey || e.altKey) return;
            var tag = (e.target && e.target.tagName) || '';
            if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
            if (!liveVisible()) return;
            var k = String(e.key || '').toLowerCase();
            if (k === 'b') { e.preventDefault(); State.toggleMacro('blackout'); }
            else if (k === 'c') { e.preventDefault(); State.toggleMacro('clear'); }
            else if (k === 'l') { e.preventDefault(); State.toggleMacro('logoScreen'); }
        });
    }

    function handleCountdownZero() {
        var now = Date.now();
        if (now - lastZeroHandledAt < 800) return;
        lastZeroHandledAt = now;
        var cd = State.countdown;
        var slides = getSlides();
        if (cd.endsWith === 'first-slide' && slides.length > 0) {
            if (typeof updateSlide === 'function') updateSlide(0);
            notify('예배 시작 시간입니다. 첫 번째 슬라이드로 전환했습니다.', 'success');
        } else {
            cd.holdMessage = true;
            notify('예배 시작 시간입니다.', 'success');
        }
        syncLiveControls();
        refreshAll();
    }

    /* ===========================================================
     * 본 화면 훅 (main 스크립트에서 호출)
     * =========================================================== */
    function onLaunch() {
        var stageEl = $('v8-live-stage');
        var toolbar = $('v8-live-toolbar');
        var slideImg = root.document.getElementById('slide-view');
        if (stageEl) stageEl.classList.remove('hidden');
        if (toolbar) toolbar.classList.remove('hidden');
        if (slideImg) slideImg.style.display = 'none';
        syncLiveControls();
        refreshLiveStage();
        refreshPreview();
        Win.broadcastState();
        if (State.boundServiceId) {
            var svc = Core.saveServiceSnapshot(State.serviceStore, State.boundServiceId, State.currentSnapshot());
            State.saveServices();
            renderServiceSelect();
        }
    }
    function onSlideChange() {
        refreshLiveStage();
        refreshPreview();
        Win.broadcastState();
        scheduleAutoSave();
    }

    function exportState() {
        return {
            version: Core.VERSION,
            style: State.settings.style,
            logo: State.settings.logo,
            songBackgrounds: State.settings.songBackgrounds,
            bgSettings: State.settings.bgSettings,
            lowerThird: State.settings.lowerThird
        };
    }
    function importState(v8) {
        if (!v8 || typeof v8 !== 'object') return;
        if (v8.style) State.settings.style = Core.sanitizeStyle(v8.style);
        if (v8.logo) State.settings.logo = Core.sanitizeLogo(v8.logo);
        if (v8.songBackgrounds && typeof v8.songBackgrounds === 'object') State.settings.songBackgrounds = v8.songBackgrounds;
        if (v8.bgSettings) State.settings.bgSettings = Object.assign(Core.defaultBgSettings(), v8.bgSettings);
        if (v8.lowerThird && ['green', 'black', 'transparent'].indexOf(v8.lowerThird.bg) >= 0) State.settings.lowerThird.bg = v8.lowerThird.bg;
        State.saveSettings();
        syncStyleUI(); syncLogoUI();
        renderMediaList(); populateSongSelect(); renderServiceSelect();
        refreshAll();
    }

    /* ===========================================================
     * 초기화
     * =========================================================== */
    function init() {
        State.load();
        Win.init();

        // 무대 렌더러 (라이브 · 미리보기)
        var liveStageEl = $('v8-live-stage');
        if (liveStageEl) liveStageMount = Render.mountStage(liveStageEl);
        var previewEl = $('v8-style-preview');
        if (previewEl) previewStageMount = Render.mountStage(previewEl);

        bindTabs();
        bindBible();
        bindMedia();
        bindServices();
        bindLiveControls();

        State.addEventListener('change', function () {
            syncLiveControls();
            refreshLiveStage();
            refreshPreview();
            Win.broadcastState();
        });
        State.addEventListener('countdown-tick', function () {
            syncLiveControls();
            Win.broadcastThrottled(350);
        });
        State.addEventListener('countdown-zero', handleCountdownZero);

        // 첫 데이터 로드
        Media.loadAll().then(function () {
            renderMediaList();
            populateSongSelect();
            syncStyleUI();
            syncLogoUI();
            renderServiceSelect();
            refreshPreview();
            Win.broadcastState();
        });

        setInterval(function () { State.tick(Date.now()); }, 250);

        // main 스크립트의 변경(콘티 반영 등) 뒤 곡 목록 동기화
        var syncBtn = $('btn-sync-conti');
        if (syncBtn) syncBtn.addEventListener('click', function () { setTimeout(function () { populateSongSelect(); renderServiceSelect(); }, 50); });
        var addManual = $('btn-add-manual');
        if (addManual) addManual.addEventListener('click', function () { setTimeout(function () { populateSongSelect(); renderServiceSelect(); scheduleAutoSave(); }, 50); });
        var clearAll = $('btn-clear-all');
        if (clearAll) clearAll.addEventListener('click', function () { setTimeout(function () { populateSongSelect(); renderServiceSelect(); }, 50); });
        var fileInput = $('file-input');
        if (fileInput) fileInput.addEventListener('change', function () { setTimeout(function () { populateSongSelect(); renderServiceSelect(); scheduleAutoSave(); }, 600); });

        root.AutoSlideV8 = {
            version: Core.VERSION,
            getSnapshot: Win.buildSnapshot,
            broadcastState: Win.broadcastState,
            openProjector: Win.openProjector,
            openLowerThird: Win.openLowerThird,
            openStageMonitor: Win.openStageMonitor,
            onLaunch: onLaunch,
            onSlideChange: onSlideChange,
            exportState: exportState,
            importState: importState,
            refresh: refreshAll,
            getState: function () { return State; },
            getMedia: function () { return Media; },
            getBible: function () { return Bible; },
            getCore: function () { return Core; },
            switchTab: switchTab,
            debug: {
                setCountdownRemaining: function (sec) { State.countdown.remainingSec = Math.max(0, Number(sec) || 0); State.emit('change'); },
                exportPptx: exportPptx,
                loadServiceById: loadServiceById
            }
        };
    }

    if (root.document && root.document.readyState === 'loading') {
        root.document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(typeof window !== 'undefined' ? window : globalThis);
