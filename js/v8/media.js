/*!
 * AI Praise Master Pro v8.0 — 배경 미디어 보관함 (영상 · 사진 · 단색 · 그라데이션)
 * IndexedDB(auto-slide-v8-media)에 보관해 새로고침해도 유지됩니다.
 * IndexedDB를 못 쓰는 환경에서는 이번 세션 동안만 메모리에 둡니다.
 */
(function (root) {
    'use strict';

    var DB_NAME = 'auto-slide-v8-media';
    var STORE = 'media';
    var entries = [];
    var byId = {};
    var seq = 0;
    var dbPromise = null;
    var loaded = false;

    var IMAGE_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp'];
    var VIDEO_TYPES = ['video/mp4', 'video/webm', 'video/quicktime', 'video/x-m4v', 'video/ogg'];
    var IMAGE_EXT = /\.(jpe?g|png|webp)$/i;
    var VIDEO_EXT = /\.(mp4|webm|mov|m4v|ogv)$/i;

    function openDB() {
        if (dbPromise) return dbPromise;
        dbPromise = new Promise(function (resolve) {
            try {
                if (!root.indexedDB) { resolve(null); return; }
                var req = root.indexedDB.open(DB_NAME, 1);
                req.onupgradeneeded = function () {
                    var db = req.result;
                    if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE, { keyPath: 'id' });
                };
                req.onsuccess = function () { resolve(req.result); };
                req.onerror = function () { resolve(null); };
            } catch (e) { resolve(null); }
        });
        return dbPromise;
    }

    function dbPut(entry) {
        return openDB().then(function (db) {
            if (!db) return false;
            return new Promise(function (resolve) {
                try {
                    var tx = db.transaction(STORE, 'readwrite');
                    tx.objectStore(STORE).put(entry);
                    tx.oncomplete = function () { resolve(true); };
                    tx.onerror = function () { resolve(false); };
                } catch (e) { resolve(false); }
            });
        });
    }

    function dbDelete(id) {
        return openDB().then(function (db) {
            if (!db) return false;
            return new Promise(function (resolve) {
                try {
                    var tx = db.transaction(STORE, 'readwrite');
                    tx.objectStore(STORE).delete(id);
                    tx.oncomplete = function () { resolve(true); };
                    tx.onerror = function () { resolve(false); };
                } catch (e) { resolve(false); }
            });
        });
    }

    function nextId(prefix) {
        seq += 1;
        return (prefix || 'bg') + '-' + Date.now().toString(36) + '-' + seq.toString(36) + Math.floor(Math.random() * 46656).toString(36);
    }

    function register(entry) {
        byId[entry.id] = entry;
        var i = entries.findIndex(function (e) { return e.id === entry.id; });
        if (i >= 0) entries[i] = entry; else entries.push(entry);
        return entry;
    }

    function hydrateRecord(rec) {
        // IndexedDB 레코드 → 런타임 엔트리 (영상 Blob 은 objectURL 로)
        var entry = {
            id: rec.id, name: rec.name || '', kind: rec.kind || 'color',
            mime: rec.mime || '', size: rec.size || 0, createdAt: rec.createdAt || 0,
            color1: rec.color1 || '#000000', color2: rec.color2 || rec.color1 || '#000000',
            angle: Number(rec.angle) || 180
        };
        if (entry.kind === 'video' && rec.blob) {
            try { entry.src = root.URL.createObjectURL(rec.blob); entry.blob = rec.blob; entry._objectUrl = true; }
            catch (e) { entry.src = ''; }
        } else if (entry.kind === 'image') {
            if (rec.dataUrl) entry.src = rec.dataUrl;
            else if (rec.blob) { try { entry.src = root.URL.createObjectURL(rec.blob); entry.blob = rec.blob; entry._objectUrl = true; } catch (e) { entry.src = ''; } }
        }
        entry.thumb = rec.thumb || (entry.kind === 'image' ? entry.src : '');
        return entry;
    }

    /** 앱 시작 시 한 번 호출: 보관함을 메모리로 올립니다. */
    function loadAll() {
        if (loaded) return Promise.resolve(getAll());
        loaded = true;
        return openDB().then(function (db) {
            if (!db) return getAll();
            return new Promise(function (resolve) {
                try {
                    var tx = db.transaction(STORE, 'readonly');
                    var req = tx.objectStore(STORE).getAll();
                    req.onsuccess = function () {
                        var list = req.result || [];
                        list.sort(function (a, b) { return (a.createdAt || 0) - (b.createdAt || 0); });
                        list.forEach(function (rec) { if (rec && rec.id && !byId[rec.id]) register(hydrateRecord(rec)); });
                        resolve(getAll());
                    };
                    req.onerror = function () { resolve(getAll()); };
                } catch (e) { resolve(getAll()); }
            });
        });
    }

    function getAll() { return entries.slice(); }
    function getById(id) { return byId[id] || null; }
    function getMap() {
        var map = {};
        entries.forEach(function (e) { map[e.id] = e; });
        return map;
    }
    function toDescriptor(entry) {
        return entry ? {
            id: entry.id, kind: entry.kind, name: entry.name || '',
            src: entry.src || '', color1: entry.color1 || '#000000', color2: entry.color2 || '#000000',
            angle: entry.angle || 180, mime: entry.mime || '', thumb: entry.thumb || ''
        } : null;
    }
    function getDescriptorMap() {
        var map = {};
        entries.forEach(function (e) { map[e.id] = toDescriptor(e); });
        return map;
    }

    function fileKind(file) {
        var type = String(file.type || '').toLowerCase();
        var name = String(file.name || '');
        if (IMAGE_TYPES.indexOf(type) >= 0 || IMAGE_EXT.test(name)) return 'image';
        if (VIDEO_TYPES.indexOf(type) >= 0 || VIDEO_EXT.test(name)) return 'video';
        return null;
    }

    function readAsDataURL(file) {
        return new Promise(function (resolve, reject) {
            try {
                var r = new root.FileReader();
                r.onload = function (e) { resolve(e.target.result); };
                r.onerror = function () { reject(new Error('파일을 읽지 못했습니다.')); };
                r.readAsDataURL(file);
            } catch (e) { reject(e); }
        });
    }

    function makeVideoThumb(url) {
        return new Promise(function (resolve) {
            var done = false;
            var finish = function (data) { if (!done) { done = true; resolve(data || ''); } };
            try {
                var v = root.document.createElement('video');
                v.muted = true; v.preload = 'metadata'; v.src = url;
                var timer = setTimeout(function () { finish(''); }, 2500);
                v.onloadeddata = function () {
                    try {
                        v.currentTime = Math.min(0.5, (v.duration || 1) * 0.05);
                    } catch (e) { finish(''); }
                };
                v.onseeked = function () {
                    try {
                        var c = root.document.createElement('canvas');
                        c.width = 320; c.height = Math.round(320 * (v.videoHeight || 9) / (v.videoWidth || 16));
                        c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
                        clearTimeout(timer);
                        finish(c.toDataURL('image/jpeg', 0.7));
                    } catch (e) { clearTimeout(timer); finish(''); }
                };
                v.onerror = function () { clearTimeout(timer); finish(''); };
            } catch (e) { finish(''); }
        });
    }

    /** 파일(사진/영상)을 배경 보관함에 추가합니다. */
    function addFile(file) {
        var kind = fileKind(file);
        if (!kind) return Promise.resolve({ ok: false, error: '지원하지 않는 파일 형식입니다. 사진(jpg·png·webp) 또는 영상(mp4·webm·mov)만 올려 주세요.' });
        if (kind === 'image' && file.size > 20 * 1024 * 1024) {
            return Promise.resolve({ ok: false, error: '사진이 너무 큽니다(20MB 이하 권장).' });
        }
        if (kind === 'video' && file.size > 600 * 1024 * 1024) {
            return Promise.resolve({ ok: false, error: '영상이 너무 큽니다(600MB 이하 권장).' });
        }
        var id = nextId(kind === 'video' ? 'vid' : 'img');
        var entry = {
            id: id, name: file.name || (kind === 'video' ? '영상 배경' : '사진 배경'), kind: kind,
            mime: file.type || '', size: file.size || 0, createdAt: Date.now(),
            color1: '#000000', color2: '#000000', angle: 180
        };
        if (kind === 'image') {
            return readAsDataURL(file).then(function (dataUrl) {
                entry.src = dataUrl; entry.thumb = dataUrl; entry.dataUrl = dataUrl;
                register(entry);
                return dbPut({ id: entry.id, name: entry.name, kind: 'image', mime: entry.mime, size: entry.size, createdAt: entry.createdAt, dataUrl: dataUrl, thumb: entry.thumb })
                    .then(function () { return { ok: true, entry: entry }; });
            }).catch(function (e) { return { ok: false, error: String((e && e.message) || e) }; });
        }
        // 영상
        try {
            entry.src = root.URL.createObjectURL(file);
            entry.blob = file;
            entry._objectUrl = true;
        } catch (e) { return Promise.resolve({ ok: false, error: '영상을 열지 못했습니다.' }); }
        return makeVideoThumb(entry.src).then(function (thumb) {
            entry.thumb = thumb || '';
            register(entry);
            return dbPut({ id: entry.id, name: entry.name, kind: 'video', mime: entry.mime, size: entry.size, createdAt: entry.createdAt, blob: file, thumb: entry.thumb })
                .then(function () { return { ok: true, entry: entry }; });
        });
    }

    function addColor(color) {
        var c = /^#[0-9a-fA-F]{6}$/.test(String(color || '')) ? color : '#101828';
        var entry = {
            id: nextId('clr'), name: '단색 ' + c.toUpperCase(), kind: 'color', src: '',
            color1: c, color2: c, angle: 180, mime: '', size: 0, createdAt: Date.now(), thumb: ''
        };
        register(entry);
        dbPut({ id: entry.id, name: entry.name, kind: 'color', color1: c, color2: c, angle: 180, createdAt: entry.createdAt });
        return entry;
    }

    function addGradient(color1, color2, angle, name) {
        var c1 = /^#[0-9a-fA-F]{6}$/.test(String(color1 || '')) ? color1 : '#0b1220';
        var c2 = /^#[0-9a-fA-F]{6}$/.test(String(color2 || '')) ? color2 : '#1d4ed8';
        var a = Math.max(0, Math.min(360, Math.round(Number(angle) || 135)));
        var entry = {
            id: nextId('grd'), name: name || ('그라데이션 ' + c1.toUpperCase() + ' → ' + c2.toUpperCase()), kind: 'gradient', src: '',
            color1: c1, color2: c2, angle: a, mime: '', size: 0, createdAt: Date.now(), thumb: ''
        };
        register(entry);
        dbPut({ id: entry.id, name: entry.name, kind: 'gradient', color1: c1, color2: c2, angle: a, createdAt: entry.createdAt });
        return entry;
    }

    function remove(id) {
        var entry = byId[id];
        if (!entry) return Promise.resolve(false);
        if (entry._objectUrl && entry.src) { try { root.URL.revokeObjectURL(entry.src); } catch (e) {} }
        delete byId[id];
        entries = entries.filter(function (e) { return e.id !== id; });
        return dbDelete(id).then(function () { return true; });
    }

    function getKindLabel(kind) {
        return kind === 'video' ? '영상' : kind === 'image' ? '사진' : kind === 'gradient' ? '그라데이션' : '단색';
    }

    root.AutoSlideV8Media = {
        loadAll: loadAll,
        addFile: addFile,
        addColor: addColor,
        addGradient: addGradient,
        remove: remove,
        getAll: getAll,
        getById: getById,
        getMap: getMap,
        getDescriptorMap: getDescriptorMap,
        toDescriptor: toDescriptor,
        getKindLabel: getKindLabel,
        fileKind: fileKind,
        _resetForTest: function () { entries = []; byId = {}; loaded = false; }
    };
})(typeof window !== 'undefined' ? window : globalThis);
