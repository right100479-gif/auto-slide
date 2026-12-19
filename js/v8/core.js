/*!
 * AI Praise Master Pro v8.0 — 통합 송출 코어 (순수 로직)
 * DOM·오디오·네트워크에 의존하지 않는 함수만 모았습니다.
 * 브라우저(전역 AutoSlideV8Core)와 검증 스크립트(QuickJS/CommonJS)에서 함께 씁니다.
 */
(function (root) {
    'use strict';

    var VERSION = '8.0.0';

    /* -----------------------------------------------------------
     * 1. 성경 66권 메타 · 약어 · 구절 파서
     * ----------------------------------------------------------- */
    // 표준 순서(창세기~요한계시록). 성경 데이터(bible-krv)의 책 순서와 같습니다.
    var BOOKS = [
        { name: '창세기', short: '창', aliases: ['창세기', '창세', '창'] },
        { name: '출애굽기', short: '출', aliases: ['출애굽기', '출애굽', '탈출기', '출'] },
        { name: '레위기', short: '레', aliases: ['레위기', '레위', '레'] },
        { name: '민수기', short: '민', aliases: ['민수기', '민수', '민'] },
        { name: '신명기', short: '신', aliases: ['신명기', '신명', '신'] },
        { name: '여호수아', short: '수', aliases: ['여호수아서', '여호수아', '여호', '수'] },
        { name: '사사기', short: '삿', aliases: ['사사기', '사사', '삿'] },
        { name: '룻기', short: '룻', aliases: ['룻기', '룻'] },
        { name: '사무엘상', short: '삼상', aliases: ['사무엘상서', '사무엘상', '삼상'] },
        { name: '사무엘하', short: '삼하', aliases: ['사무엘하서', '사무엘하', '삼하'] },
        { name: '열왕기상', short: '왕상', aliases: ['열왕기상서', '열왕기상', '왕상'] },
        { name: '열왕기하', short: '왕하', aliases: ['열왕기하서', '열왕기하', '왕하'] },
        { name: '역대상', short: '대상', aliases: ['역대상서', '역대상', '대상'] },
        { name: '역대하', short: '대하', aliases: ['역대하서', '역대하', '대하'] },
        { name: '에스라', short: '스', aliases: ['에스라서', '에스라', '스'] },
        { name: '느헤미야', short: '느', aliases: ['느헤미야서', '느헤미야', '느헤', '느'] },
        { name: '에스더', short: '에', aliases: ['에스더서', '에스더', '에'] },
        { name: '욥기', short: '욥', aliases: ['욥기', '욥'] },
        { name: '시편', short: '시', aliases: ['시편', '시'] },
        { name: '잠언', short: '잠', aliases: ['잠언', '잠'] },
        { name: '전도서', short: '전', aliases: ['전도서', '전도', '전'] },
        { name: '아가', short: '아', aliases: ['아가서', '아가', '아'] },
        { name: '이사야', short: '사', aliases: ['이사야서', '이사야', '이사', '사'] },
        { name: '예레미야', short: '렘', aliases: ['예레미야서', '예레미야', '예레', '렘'] },
        { name: '예레미야애가', short: '애', aliases: ['예레미야애가', '애가', '애'] },
        { name: '에스겔', short: '겔', aliases: ['에스겔서', '에스겔', '에스', '겔'] },
        { name: '다니엘', short: '단', aliases: ['다니엘서', '다니엘', '단'] },
        { name: '호세아', short: '호', aliases: ['호세아서', '호세아', '호'] },
        { name: '요엘', short: '욜', aliases: ['요엘서', '요엘', '욜'] },
        { name: '아모스', short: '암', aliases: ['아모스서', '아모스', '암'] },
        { name: '오바댜', short: '옵', aliases: ['오바댜서', '오바댜', '옵'] },
        { name: '요나', short: '욘', aliases: ['요나서', '요나', '욘'] },
        { name: '미가', short: '미', aliases: ['미가서', '미가', '미'] },
        { name: '나훔', short: '나', aliases: ['나훔서', '나훔', '나'] },
        { name: '하박국', short: '합', aliases: ['하박국서', '하박국', '합'] },
        { name: '스바냐', short: '습', aliases: ['스바냐서', '스바냐', '습'] },
        { name: '학개', short: '학', aliases: ['학개서', '학개', '학'] },
        { name: '스가랴', short: '슥', aliases: ['스가랴서', '스가랴', '슥'] },
        { name: '말라기', short: '말', aliases: ['말라기서', '말라기', '말'] },
        { name: '마태복음', short: '마', aliases: ['마태복음', '마태', '마'] },
        { name: '마가복음', short: '막', aliases: ['마가복음', '마가', '막'] },
        { name: '누가복음', short: '눅', aliases: ['누가복음', '누가', '눅'] },
        { name: '요한복음', short: '요', aliases: ['요한복음', '요한', '요'] },
        { name: '사도행전', short: '행', aliases: ['사도행전', '행전', '사도', '행'] },
        { name: '로마서', short: '롬', aliases: ['로마서', '로마', '롬'] },
        { name: '고린도전서', short: '고전', aliases: ['고린도전서', '고린도전', '고전서', '고전'] },
        { name: '고린도후서', short: '고후', aliases: ['고린도후서', '고린도후', '고후서', '고후'] },
        { name: '갈라디아서', short: '갈', aliases: ['갈라디아서', '갈라디아', '갈서', '갈'] },
        { name: '에베소서', short: '엡', aliases: ['에베소서', '에베소', '엡서', '엡'] },
        { name: '빌립보서', short: '빌', aliases: ['빌립보서', '빌립보', '빌립', '빌'] },
        { name: '골로새서', short: '골', aliases: ['골로새서', '골로새', '골'] },
        { name: '데살로니가전서', short: '살전', aliases: ['데살로니가전서', '데살로니가전', '데살전서', '데살전', '살전서', '살전'] },
        { name: '데살로니가후서', short: '살후', aliases: ['데살로니가후서', '데살로니가후', '데살후서', '데살후', '살후서', '살후'] },
        { name: '디모데전서', short: '딤전', aliases: ['디모데전서', '디모데전', '디모전서', '디모전', '딤전서', '딤전'] },
        { name: '디모데후서', short: '딤후', aliases: ['디모데후서', '디모데후', '디모후서', '디모후', '딤후서', '딤후'] },
        { name: '디도서', short: '딛', aliases: ['디도서', '디도', '딛'] },
        { name: '빌레몬서', short: '몬', aliases: ['빌레몬서', '빌레몬', '몬'] },
        { name: '히브리서', short: '히', aliases: ['히브리서', '히브리', '히'] },
        { name: '야고보서', short: '약', aliases: ['야고보서', '야고보', '약'] },
        { name: '베드로전서', short: '벧전', aliases: ['베드로전서', '베드로전', '베드전서', '베드전', '벧전서', '벧전'] },
        { name: '베드로후서', short: '벧후', aliases: ['베드로후서', '베드로후', '베드후서', '베드후', '벧후서', '벧후'] },
        { name: '요한일서', short: '요일', aliases: ['요한일서', '요한1서', '요일서', '요일'] },
        { name: '요한이서', short: '요이', aliases: ['요한이서', '요한2서', '요이서', '요이'] },
        { name: '요한삼서', short: '요삼', aliases: ['요한삼서', '요한3서', '요삼서', '요삼'] },
        { name: '유다서', short: '유', aliases: ['유다서', '유다', '유'] },
        { name: '요한계시록', short: '계', aliases: ['요한계시록', '계시록', '묵시록', '계시', '계'] }
    ];

    // 긴 별칭부터 매칭되도록 길이 내림차순 정렬한 (콤팩트 별칭, 책 인덱스) 표.
    var BOOK_ALIAS_TABLE = (function () {
        var table = [];
        for (var i = 0; i < BOOKS.length; i++) {
            for (var j = 0; j < BOOKS[i].aliases.length; j++) {
                table.push({ key: BOOKS[i].aliases[j].replace(/\s+/g, ''), index: i });
            }
        }
        table.sort(function (a, b) { return b.key.length - a.key.length; });
        return table;
    })();

    function findBookInCompact(compact) {
        for (var i = 0; i < BOOK_ALIAS_TABLE.length; i++) {
            var row = BOOK_ALIAS_TABLE[i];
            if (compact.indexOf(row.key) === 0) return row;
        }
        return null;
    }

    /**
     * "요 3:16", "창 1:1-5", "시 23장", "고전 13:4-7", "요한복음 3장 16절" 같은 입력을 해석합니다.
     * 성경 데이터 없이도 해석 가능한 순수 파서이며, 장·절 존재 여부는 resolveBibleReference 가 확인합니다.
     * @returns {{ok:boolean, error?:string, bookIndex?:number, bookName?:string, short?:string,
     *            chapter?:number, verseStart?:number, verseEnd?:number, wholeChapter?:boolean, input?:string}}
     */
    function parseBibleReference(input) {
        var raw = String(input == null ? '' : input).trim();
        if (!raw) return { ok: false, error: '구절을 입력해 주세요. 예: 요 3:16 · 창 1:1-5 · 시 23장' };
        var compact = raw.replace(/\./g, '').replace(/\s+/g, '');
        var found = findBookInCompact(compact);
        if (!found) return { ok: false, error: '성경 책 이름을 찾지 못했습니다. 예: 요 3:16, 창 1:1-5, 시 23장', input: raw };
        var rest = compact.substring(found.key.length);
        rest = rest.replace(/절/g, '').replace(/[：]/g, ':');
        if (!rest) return { ok: false, error: '장을 입력해 주세요. 예: ' + BOOKS[found.index].short + ' 3:16', input: raw };

        var chapter = null, vStart = null, vEnd = null, wholeChapter = false;
        var m;
        // 23장 / 23장1-6 / 23장:1-6
        if ((m = rest.match(/^(\d+)장:?(\d+)?(?:[-~–—](\d+))?$/))) {
            chapter = parseInt(m[1], 10);
            if (m[2] != null && m[2] !== '') {
                vStart = parseInt(m[2], 10);
                vEnd = (m[3] != null && m[3] !== '') ? parseInt(m[3], 10) : vStart;
            } else {
                wholeChapter = true;
            }
        } else if ((m = rest.match(/^(\d+):(\d+)(?:[-~–—](\d+))?$/))) {
            chapter = parseInt(m[1], 10);
            vStart = parseInt(m[2], 10);
            vEnd = (m[3] != null && m[3] !== '') ? parseInt(m[3], 10) : vStart;
        } else if ((m = rest.match(/^(\d+)$/))) {
            chapter = parseInt(m[1], 10);
            wholeChapter = true;
        } else {
            return { ok: false, error: '형식을 알아보지 못했습니다. 예: 요 3:16 · 창 1:1-5 · 시 23장', input: raw };
        }

        if (!(chapter >= 1)) return { ok: false, error: '장 번호는 1 이상이어야 합니다.', input: raw };
        if (!wholeChapter) {
            if (!(vStart >= 1)) return { ok: false, error: '절 번호는 1 이상이어야 합니다.', input: raw };
            if (!(vEnd >= 1)) vEnd = vStart;
            if (vEnd < vStart) { var tmp = vStart; vStart = vEnd; vEnd = tmp; }
            if (vEnd - vStart > 199) return { ok: false, error: '한 번에 너무 넓은 범위입니다. 절 범위를 줄여 주세요.', input: raw };
        }

        return {
            ok: true,
            input: raw,
            bookIndex: found.index,
            bookName: BOOKS[found.index].name,
            short: BOOKS[found.index].short,
            chapter: chapter,
            verseStart: wholeChapter ? null : vStart,
            verseEnd: wholeChapter ? null : vEnd,
            wholeChapter: wholeChapter
        };
    }

    /**
     * 파서 결과를 실제 성경 데이터(책 배열: [{name, chapters:[[절,...],...]}, ...])에 비추어 확정합니다.
     * @returns {{ok:boolean, error?:string, ref?:object, verses?:Array}}
     */
    function resolveBibleReference(refOrInput, bible) {
        var ref = (typeof refOrInput === 'string') ? parseBibleReference(refOrInput) : refOrInput;
        if (!ref || !ref.ok) return { ok: false, error: (ref && ref.error) || '구절을 해석하지 못했습니다.' };
        if (!Array.isArray(bible) || !bible.length) return { ok: false, error: '성경 데이터가 아직 준비되지 않았습니다.' };
        var book = bible[ref.bookIndex];
        if (!book || !Array.isArray(book.chapters)) return { ok: false, error: ref.bookName + ' 데이터를 찾지 못했습니다.' };
        var chapterIdx = ref.chapter - 1;
        var chapterVerses = book.chapters[chapterIdx];
        if (!Array.isArray(chapterVerses)) {
            return { ok: false, error: ref.bookName + '은(는) 1~' + book.chapters.length + '장까지 있습니다.' };
        }
        var maxVerse = chapterVerses.length;
        var vStart, vEnd, clamped = false;
        if (ref.wholeChapter) { vStart = 1; vEnd = maxVerse; }
        else {
            vStart = ref.verseStart; vEnd = ref.verseEnd;
            if (vStart > maxVerse) {
                return { ok: false, error: ref.bookName + ' ' + ref.chapter + '장은 ' + maxVerse + '절까지 있습니다.' };
            }
            if (vEnd > maxVerse) { vEnd = maxVerse; clamped = true; }
        }
        var verses = [];
        for (var v = vStart; v <= vEnd; v++) {
            verses.push({
                bookIndex: ref.bookIndex,
                bookName: ref.bookName,
                bookShort: ref.short,
                chapter: ref.chapter,
                verse: v,
                text: chapterVerses[v - 1],
                label: ref.short + ' ' + ref.chapter + ':' + v
            });
        }
        var finalRef = {
            ok: true,
            input: ref.input || '',
            bookIndex: ref.bookIndex,
            bookName: ref.bookName,
            short: ref.short,
            chapter: ref.chapter,
            verseStart: vStart,
            verseEnd: vEnd,
            wholeChapter: !!ref.wholeChapter,
            clamped: clamped
        };
        return { ok: true, ref: finalRef, verses: verses };
    }

    function formatBibleRefLabel(short, chapter, verseStart, verseEnd) {
        var label = short + ' ' + chapter + ':' + verseStart;
        if (verseEnd != null && verseEnd !== verseStart) label += '-' + verseEnd;
        return label;
    }

    /**
     * 검색 결과 절 목록에서 슬라이드를 만듭니다. 한 슬라이드에 1~3절.
     * options.perSlide: 1|2|3, options.selectedVerses: 절 번호 배열(없으면 전체)
     * 반환 슬라이드 초안: {kind:'bible', songTitle, verseLabel, rawText, isManual:true, bibleRef}
     */
    function buildBibleSlides(resolved, options) {
        options = options || {};
        if (!resolved || !resolved.ok || !Array.isArray(resolved.verses)) {
            return { ok: false, error: (resolved && resolved.error) || '성경 구절이 없습니다.', slides: [] };
        }
        var ref = resolved.ref;
        var perSlide = Math.max(1, Math.min(3, parseInt(options.perSlide, 10) || 1));
        var verses = resolved.verses;
        if (Array.isArray(options.selectedVerses) && options.selectedVerses.length) {
            var selected = {};
            options.selectedVerses.forEach(function (n) { selected[Number(n)] = true; });
            verses = verses.filter(function (v) { return !!selected[v.verse]; });
        }
        if (!verses.length) return { ok: false, error: '선택된 절이 없습니다.', slides: [] };

        var slides = [];
        for (var i = 0; i < verses.length; i += perSlide) {
            var group = verses.slice(i, i + perSlide);
            var vStart = group[0].verse;
            var vEnd = group[group.length - 1].verse;
            var lines = group.map(function (v) { return v.verse + ' ' + v.text; });
            slides.push({
                kind: 'bible',
                songTitle: '성경봉독 · ' + ref.bookName + ' ' + ref.chapter + '장',
                verseLabel: formatBibleRefLabel(ref.short, ref.chapter, vStart, vEnd),
                rawText: lines.join('\n'),
                isManual: true,
                bibleRef: {
                    bookIndex: ref.bookIndex,
                    bookName: ref.bookName,
                    short: ref.short,
                    chapter: ref.chapter,
                    verseStart: vStart,
                    verseEnd: vEnd
                }
            });
        }
        return { ok: true, slides: slides, ref: ref };
    }

    /**
     * 사용자가 올린 여러 형태의 성경 JSON을 내부 형식([{name, chapters:[[절,...]]}])으로 바꿉니다.
     * 지원: 내부 형식 배열 · {books:[...]} · {책이름:[[절,...]]} · {책이름:{"1":{"1":"..."}}} · {책이름:{"1":["..."]}}
     */
    function normalizeBibleDataset(raw) {
        if (!raw) return { ok: false, error: '빈 데이터입니다.' };
        var src = raw;
        if (typeof src === 'string') { try { src = JSON.parse(src); } catch (e) { return { ok: false, error: 'JSON 형식이 아닙니다.' }; } }
        if (src && !Array.isArray(src) && Array.isArray(src.books)) src = src.books;
        if (src && !Array.isArray(src) && src.BIBLE_KRV_DATA) src = src.BIBLE_KRV_DATA;

        var books = [];
        if (Array.isArray(src)) {
            for (var i = 0; i < src.length; i++) {
                var b = src[i];
                if (!b) continue;
                var meta = BOOKS[i] ? { name: BOOKS[i].name } : null;
                var name = meta ? meta.name : String(b.name || b.book || ('책' + (i + 1)));
                var chaptersRaw = b.chapters || b.chapter || b;
                var chapters = normalizeChapters(chaptersRaw);
                if (chapters.length) books.push({ name: name, chapters: chapters });
            }
        } else if (src && typeof src === 'object') {
            var keys = Object.keys(src);
            for (var k = 0; k < keys.length; k++) {
                var key = keys[k];
                // 책 이름 찾기(별칭 허용)
                var compactKey = key.replace(/\s+/g, '');
                var hit = null;
                for (var bi = 0; bi < BOOKS.length; bi++) {
                    if (BOOKS[bi].name === key || BOOKS[bi].aliases.indexOf(compactKey) >= 0) { hit = bi; break; }
                }
                var chapters2 = normalizeChapters(src[key]);
                if (hit != null) {
                    while (books.length <= hit) books.push(null);
                    books[hit] = { name: BOOKS[hit].name, chapters: chapters2 };
                } else {
                    books.push({ name: key, chapters: chapters2 });
                }
            }
            books = books.filter(Boolean);
        }
        if (!books.length) return { ok: false, error: '성경 권을 찾지 못했습니다. 형식을 확인해 주세요.' };
        var verseCount = 0;
        books.forEach(function (bk) { bk.chapters.forEach(function (ch) { verseCount += ch.length; }); });
        if (verseCount < 20) return { ok: false, error: '절이 너무 적습니다(' + verseCount + '절). 형식을 확인해 주세요.' };
        return { ok: true, books: books, verseCount: verseCount };
    }

    function normalizeChapters(chRaw) {
        var chapters = [];
        if (Array.isArray(chRaw)) {
            chRaw.forEach(function (ch) {
                if (Array.isArray(ch)) chapters.push(ch.map(function (t) { return String(t == null ? '' : t).trim(); }));
                else if (ch && typeof ch === 'object') chapters.push(normalizeChapterObject(ch));
            });
        } else if (chRaw && typeof chRaw === 'object') {
            var keys = Object.keys(chRaw).sort(function (a, b) { return Number(a) - Number(b); });
            keys.forEach(function (k) {
                var ch = chRaw[k];
                if (Array.isArray(ch)) chapters[Number(k) - 1] = ch.map(function (t) { return String(t == null ? '' : t).trim(); });
                else if (ch && typeof ch === 'object') chapters[Number(k) - 1] = normalizeChapterObject(ch);
            });
            chapters = chapters.filter(Boolean);
        }
        return chapters;
    }

    function normalizeChapterObject(chObj) {
        var keys = Object.keys(chObj).sort(function (a, b) { return Number(a) - Number(b); });
        var arr = [];
        keys.forEach(function (k) {
            var v = chObj[k];
            if (v && typeof v === 'object') v = v.text || v.verse || '';
            arr[Number(k) - 1] = String(v == null ? '' : v).trim();
        });
        return arr.filter(function (t) { return t != null; });
    }

    /* -----------------------------------------------------------
     * 2. 배경 미디어 · 스타일 · 로고
     * ----------------------------------------------------------- */
    var BUILTIN_BACKGROUNDS = {
        'default-dark': { id: 'default-dark', kind: 'gradient', name: '기본 (먹색 그라데이션)', color1: '#0b1220', color2: '#05070c', angle: 135, builtin: true },
        'solid-black': { id: 'solid-black', kind: 'color', name: '검정', color1: '#000000', builtin: true }
    };

    var STYLE_LIMITS = {
        fontSize: [24, 140], titleSize: [12, 48], lineHeight: [1.0, 2.2],
        posX: [5, 95], posY: [5, 95], maxWidth: [40, 100],
        outlineWidth: [0, 16], shadowBlur: [0, 60]
    };

    function defaultStyle() {
        return {
            fontSize: 56, titleSize: 22, lineHeight: 1.32, fontWeight: 800,
            color: '#ffffff', align: 'center',
            posX: 50, posY: 52, maxWidth: 86,
            outlineWidth: 4, outlineColor: '#000000',
            shadow: true, shadowBlur: 14, shadowColor: '#000000',
            showTitle: true,
            fontFamily: "'Pretendard', 'Noto Sans KR', 'Malgun Gothic', sans-serif"
        };
    }

    function isHexColor(value) {
        return /^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$/.test(String(value || ''));
    }

    function clampNumber(value, min, max, fallback) {
        var n = Number(value);
        if (!isFinite(n)) return fallback;
        return Math.max(min, Math.min(max, n));
    }

    function sanitizeStyle(input) {
        var base = defaultStyle();
        input = input || {};
        var out = {};
        out.fontSize = Math.round(clampNumber(input.fontSize, STYLE_LIMITS.fontSize[0], STYLE_LIMITS.fontSize[1], base.fontSize));
        out.titleSize = Math.round(clampNumber(input.titleSize, STYLE_LIMITS.titleSize[0], STYLE_LIMITS.titleSize[1], base.titleSize));
        out.lineHeight = Math.round(clampNumber(input.lineHeight, STYLE_LIMITS.lineHeight[0], STYLE_LIMITS.lineHeight[1], base.lineHeight) * 100) / 100;
        out.fontWeight = [400, 600, 700, 800, 900].indexOf(Number(input.fontWeight)) >= 0 ? Number(input.fontWeight) : base.fontWeight;
        out.color = isHexColor(input.color) ? input.color : base.color;
        out.align = ['left', 'center', 'right'].indexOf(input.align) >= 0 ? input.align : base.align;
        out.posX = Math.round(clampNumber(input.posX, STYLE_LIMITS.posX[0], STYLE_LIMITS.posX[1], base.posX));
        out.posY = Math.round(clampNumber(input.posY, STYLE_LIMITS.posY[0], STYLE_LIMITS.posY[1], base.posY));
        out.maxWidth = Math.round(clampNumber(input.maxWidth, STYLE_LIMITS.maxWidth[0], STYLE_LIMITS.maxWidth[1], base.maxWidth));
        out.outlineWidth = Math.round(clampNumber(input.outlineWidth, STYLE_LIMITS.outlineWidth[0], STYLE_LIMITS.outlineWidth[1], base.outlineWidth));
        out.outlineColor = isHexColor(input.outlineColor) ? input.outlineColor : base.outlineColor;
        out.shadow = input.shadow === undefined ? base.shadow : !!input.shadow;
        out.shadowBlur = Math.round(clampNumber(input.shadowBlur, STYLE_LIMITS.shadowBlur[0], STYLE_LIMITS.shadowBlur[1], base.shadowBlur));
        out.shadowColor = isHexColor(input.shadowColor) ? input.shadowColor : base.shadowColor;
        out.showTitle = input.showTitle === undefined ? base.showTitle : !!input.showTitle;
        out.fontFamily = typeof input.fontFamily === 'string' && input.fontFamily.trim() ? input.fontFamily.trim().slice(0, 120) : base.fontFamily;
        return out;
    }

    var LOGO_POSITIONS = ['top-left', 'top-right', 'bottom-left', 'bottom-right'];

    function defaultLogo() {
        return { enabled: false, src: '', size: 110, opacity: 0.9, pos: 'top-right' };
    }

    function sanitizeLogo(input) {
        var base = defaultLogo();
        input = input || {};
        return {
            enabled: !!input.enabled,
            src: typeof input.src === 'string' ? input.src : '',
            size: Math.round(clampNumber(input.size, 30, 400, base.size)),
            opacity: Math.round(clampNumber(input.opacity, 0.1, 1, base.opacity) * 100) / 100,
            pos: LOGO_POSITIONS.indexOf(input.pos) >= 0 ? input.pos : base.pos
        };
    }

    function defaultBgSettings() {
        return { inheritAcrossSongs: true, defaultBgId: null };
    }

    /**
     * 슬라이드에 적용할 배경 id를 정합니다.
     * 우선순위: 슬라이드 자체 지정 → 곡 지정(songBackgrounds[곡명]) → (이어받기 ON) 앞 곡 배경 → 기본 배경.
     */
    function resolveSlideBackgroundInfo(slides, index, songBackgrounds, bgSettings) {
        slides = slides || [];
        songBackgrounds = songBackgrounds || {};
        bgSettings = bgSettings || defaultBgSettings();
        var slide = slides[index];
        if (!slide) return { bgId: bgSettings.defaultBgId || null, source: 'default' };
        if (slide.bgId) return { bgId: slide.bgId, source: 'slide' };
        var title = String(slide.songTitle || '');
        if (title && Object.prototype.hasOwnProperty.call(songBackgrounds, title) && songBackgrounds[title]) {
            return { bgId: songBackgrounds[title], source: 'song' };
        }
        if (bgSettings.inheritAcrossSongs) {
            for (var j = index - 1; j >= 0; j--) {
                var prev = slides[j];
                if (!prev) continue;
                if (prev.bgId) return { bgId: prev.bgId, source: 'inherit' };
                var pt = String(prev.songTitle || '');
                if (pt && Object.prototype.hasOwnProperty.call(songBackgrounds, pt) && songBackgrounds[pt]) {
                    return { bgId: songBackgrounds[pt], source: 'inherit' };
                }
            }
        }
        if (bgSettings.defaultBgId) return { bgId: bgSettings.defaultBgId, source: 'default' };
        return { bgId: null, source: 'default' };
    }

    function resolveSlideBackground(slides, index, songBackgrounds, bgSettings) {
        return resolveSlideBackgroundInfo(slides, index, songBackgrounds, bgSettings).bgId;
    }

    /** 배경 id → 렌더용 디스크립터 */
    function resolveBackgroundDescriptor(bgId, mediaById) {
        if (bgId && BUILTIN_BACKGROUNDS[bgId]) {
            var b = BUILTIN_BACKGROUNDS[bgId];
            return { id: b.id, kind: b.kind, name: b.name, color1: b.color1, color2: b.color2 || b.color1, angle: b.angle || 180, src: '', builtin: true };
        }
        var entry = bgId && mediaById ? mediaById[bgId] : null;
        if (entry) {
            return {
                id: entry.id, kind: entry.kind, name: entry.name || '',
                src: entry.src || '', color1: entry.color1 || '#000000', color2: entry.color2 || entry.color1 || '#000000',
                angle: Number(entry.angle) || 180, mime: entry.mime || '', builtin: false
            };
        }
        var d = BUILTIN_BACKGROUNDS['default-dark'];
        return { id: d.id, kind: d.kind, name: d.name, color1: d.color1, color2: d.color2, angle: d.angle, src: '', builtin: true };
    }

    function backgroundCss(bg) {
        if (!bg) bg = resolveBackgroundDescriptor(null, null);
        if (bg.kind === 'color') return bg.color1 || '#000';
        if (bg.kind === 'gradient') return 'linear-gradient(' + (Number(bg.angle) || 180) + 'deg, ' + (bg.color1 || '#000') + ', ' + (bg.color2 || bg.color1 || '#000') + ')';
        if (bg.kind === 'image') return 'radial-gradient(circle at 50% 45%, #111827, #05070c)';
        if (bg.kind === 'video') return '#000';
        return '#05070c';
    }

    /* -----------------------------------------------------------
     * 3. 매크로 · 카운트다운
     * ----------------------------------------------------------- */
    function createMacroState() {
        return { blackout: false, clear: false, logoScreen: false };
    }

    function createCountdownState(seconds) {
        var total = Math.max(1, Math.round(Number(seconds) || 300));
        return {
            running: false, finished: false, holdMessage: false,
            totalSec: total, remainingSec: total, endsWith: 'first-slide'
        };
    }

    function formatCountdown(sec) {
        var s = Math.max(0, Math.ceil(Number(sec) || 0));
        var mm = Math.floor(s / 60);
        var ss = s % 60;
        return (mm < 10 ? '0' : '') + mm + ':' + (ss < 10 ? '0' : '') + ss;
    }

    function startCountdown(state, minutes) {
        if (minutes != null) {
            var total = Math.max(1, Math.round(Number(minutes) * 60));
            if (!isFinite(total) || total <= 0) total = 300;
            state.totalSec = total;
            state.remainingSec = total;
        } else if (!(state.remainingSec > 0)) {
            state.remainingSec = state.totalSec || 300;
        }
        state.running = true;
        state.finished = false;
        state.holdMessage = false;
        return state;
    }

    function pauseCountdown(state) {
        if (state.running) state.running = false;
        return state;
    }

    function resetCountdown(state) {
        state.running = false;
        state.finished = false;
        state.holdMessage = false;
        state.remainingSec = state.totalSec || 300;
        return state;
    }

    function dismissCountdown(state) {
        state.running = false;
        state.finished = false;
        state.holdMessage = false;
        return state;
    }

    /**
     * deltaMs 만큼 카운트다운을 진행합니다.
     * 0에 도달하면 reachedZero=true, finished=true, running=false.
     * endsWith==='first-slide' 이면 holdMessage=false(화면이 슬라이드로 돌아감), 아니면 holdMessage=true(0:00 메시지 유지).
     */
    function tickCountdown(state, deltaMs) {
        if (!state.running) return { changed: false, reachedZero: false, remainingSec: state.remainingSec };
        var dt = Math.max(0, Number(deltaMs) || 0) / 1000;
        if (dt <= 0) return { changed: false, reachedZero: false, remainingSec: state.remainingSec };
        state.remainingSec = Math.max(0, state.remainingSec - dt);
        if (state.remainingSec <= 0) {
            state.remainingSec = 0;
            state.running = false;
            state.finished = true;
            state.holdMessage = state.endsWith !== 'first-slide';
            return { changed: true, reachedZero: true, remainingSec: 0 };
        }
        return { changed: true, reachedZero: false, remainingSec: state.remainingSec };
    }

    /** 화면 모드 결정: blackout > countdown > logo > slide */
    function resolveStageMode(macro, countdown) {
        macro = macro || createMacroState();
        if (macro.blackout) return 'blackout';
        if (countdown && (countdown.running || (countdown.finished && countdown.holdMessage))) return 'countdown';
        if (macro.logoScreen) return 'logo';
        return 'slide';
    }

    /* -----------------------------------------------------------
     * 4. 예배별 순서 저장 · 직렬화
     * ----------------------------------------------------------- */
    var SERVICE_DEFAULT_NAMES = ['주일예배', '수요예배', '금요예배', '새벽예배'];

    var RUNTIME_SLIDE_FIELDS = ['cleanText', 'isChorus', 'firstWord', 'endingTriggers', 'lastWord', 'keywordsSet', 'endingHoldStart', 'index'];

    function serializeSlideForStorage(slide) {
        var out = {
            // 직접 입력·성경 슬라이드의 그림은 글자에서 다시 그릴 수 있으므로 저장하지 않습니다.
            // (1920x1080 캔버스 PNG 는 장당 2~3MB라 localStorage 용량을 금방 넘깁니다.)
            fileUrl: slide.isManual ? '' : (slide.fileUrl || ''),
            rawText: slide.rawText || '',
            songTitle: slide.songTitle || '',
            verseLabel: slide.verseLabel || '',
            isManual: !!slide.isManual
        };
        if (slide.kind) out.kind = slide.kind;
        if (slide.bibleRef) out.bibleRef = slide.bibleRef;
        if (slide.bgId) out.bgId = slide.bgId;
        return out;
    }

    function deserializeSlides(list) {
        if (!Array.isArray(list)) return [];
        return list.map(function (s, i) {
            var out = {
                index: i, fileUrl: s.fileUrl || '', rawText: s.rawText || '',
                songTitle: s.songTitle || '', verseLabel: s.verseLabel || '', isManual: !!s.isManual
            };
            if (s.kind) out.kind = s.kind;
            if (s.bibleRef) out.bibleRef = s.bibleRef;
            if (s.bgId) out.bgId = s.bgId;
            return out;
        });
    }

    var __serviceSeq = 0;
    function newServiceId() {
        __serviceSeq += 1;
        return 'svc-' + Date.now().toString(36) + '-' + __serviceSeq.toString(36) + Math.floor(Math.random() * 1296).toString(36);
    }

    function createService(name, snapshot) {
        snapshot = snapshot || {};
        return {
            id: newServiceId(),
            name: String(name || '새 예배').trim().slice(0, 40) || '새 예배',
            contiInput: typeof snapshot.contiInput === 'string' ? snapshot.contiInput : '',
            slides: Array.isArray(snapshot.slides) ? snapshot.slides.map(serializeSlideForStorage) : [],
            v8: {
                songBackgrounds: (snapshot.v8 && snapshot.v8.songBackgrounds) || {},
                inheritAcrossSongs: snapshot.v8 && snapshot.v8.inheritAcrossSongs !== undefined ? !!snapshot.v8.inheritAcrossSongs : true
            },
            updatedAt: Date.now()
        };
    }

    function createServiceStore() {
        return { version: 1, activeId: null, services: [] };
    }

    function seedServiceStore() {
        var store = createServiceStore();
        SERVICE_DEFAULT_NAMES.forEach(function (name) {
            var svc = createService(name, {});
            store.services.push(svc);
        });
        store.activeId = store.services.length ? store.services[0].id : null;
        return store;
    }

    function findService(store, id) {
        if (!store || !Array.isArray(store.services)) return null;
        for (var i = 0; i < store.services.length; i++) if (store.services[i].id === id) return store.services[i];
        return null;
    }

    function addService(store, name, snapshot) {
        var base = String(name || '').trim() || ('새 예배 ' + (store.services.length + 1));
        var svc = createService(base, snapshot || {});
        store.services.push(svc);
        store.activeId = svc.id;
        return svc;
    }

    function removeService(store, id) {
        var before = store.services.length;
        store.services = store.services.filter(function (s) { return s.id !== id; });
        if (store.activeId === id) store.activeId = store.services.length ? store.services[0].id : null;
        return store.services.length !== before;
    }

    function renameService(store, id, name) {
        var svc = findService(store, id);
        if (!svc) return null;
        var clean = String(name || '').trim().slice(0, 40);
        if (clean) svc.name = clean;
        return svc;
    }

    function setActiveService(store, id) {
        if (findService(store, id)) { store.activeId = id; return true; }
        return false;
    }

    /** 현재 화면(콘티·슬라이드·곡별 배경)을 해당 예배에 저장합니다. */
    function saveServiceSnapshot(store, id, snapshot) {
        var svc = findService(store, id) || addService(store, snapshot && snapshot.name, snapshot);
        svc.contiInput = typeof snapshot.contiInput === 'string' ? snapshot.contiInput : svc.contiInput;
        svc.slides = Array.isArray(snapshot.slides) ? snapshot.slides.map(serializeSlideForStorage) : [];
        svc.v8 = svc.v8 || { songBackgrounds: {}, inheritAcrossSongs: true };
        if (snapshot.v8) {
            if (snapshot.v8.songBackgrounds) svc.v8.songBackgrounds = snapshot.v8.songBackgrounds;
            if (snapshot.v8.inheritAcrossSongs !== undefined) svc.v8.inheritAcrossSongs = !!snapshot.v8.inheritAcrossSongs;
        }
        svc.updatedAt = Date.now();
        store.activeId = svc.id;
        return svc;
    }

    function parseServiceStore(raw) {
        if (!raw) return null;
        var data = raw;
        if (typeof raw === 'string') { try { data = JSON.parse(raw); } catch (e) { return null; } }
        if (!data || !Array.isArray(data.services)) return null;
        var store = createServiceStore();
        store.services = data.services.filter(Boolean).map(function (s) {
            return {
                id: String(s.id || newServiceId()),
                name: String(s.name || '예배').slice(0, 40),
                contiInput: typeof s.contiInput === 'string' ? s.contiInput : '',
                slides: deserializeSlides(s.slides),
                v8: {
                    songBackgrounds: (s.v8 && s.v8.songBackgrounds) || {},
                    inheritAcrossSongs: !(s.v8 && s.v8.inheritAcrossSongs === false)
                },
                updatedAt: Number(s.updatedAt) || 0
            };
        });
        store.activeId = findService(store, data.activeId) ? data.activeId : (store.services[0] ? store.services[0].id : null);
        return store;
    }

    /* -----------------------------------------------------------
     * 5. 하단 자막 · 무대 모니터 · PPTX 계획
     * ----------------------------------------------------------- */
    /** 하단 바자막용 2줄 텍스트. 줄이 2개를 넘으면 첫 줄 + 나머지를 둘째 줄로 합칩니다. */
    function pickLowerThirdLines(rawText, maxLines) {
        maxLines = Math.max(1, maxLines || 2);
        var lines = String(rawText || '').split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
        if (lines.length <= maxLines) return lines;
        if (maxLines === 1) return [lines.join(' ')];
        var head = lines.slice(0, maxLines - 1);
        head.push(lines.slice(maxLines - 1).join(' '));
        return head;
    }

    function slideForView(slide) {
        if (!slide) return null;
        return {
            kind: slide.kind || 'song',
            songTitle: slide.songTitle || '',
            verseLabel: slide.verseLabel || '',
            rawText: slide.rawText || '',
            isManual: !!slide.isManual,
            fileUrl: slide.fileUrl || '',
            bibleRef: slide.bibleRef || null,
            bgId: slide.bgId || null
        };
    }

    /** 렌더러(라이브·프로젝터·자막·무대 모니터)가 함께 쓰는 화면 모델. */
    function buildStageModel(params) {
        params = params || {};
        var slides = params.slides || [];
        var total = slides.length;
        var index = clampNumber(params.index, 0, Math.max(0, total - 1), 0);
        var slide = slides[index] || null;
        var nextSlide = slides[index + 1] || null;
        var macro = params.macro || createMacroState();
        var countdown = params.countdown || createCountdownState();
        var style = sanitizeStyle(params.style);
        var logo = sanitizeLogo(params.logo);
        var mode = resolveStageMode(macro, countdown);
        var bgInfo = resolveSlideBackgroundInfo(slides, index, params.songBackgrounds, params.bgSettings);
        var bg = resolveBackgroundDescriptor(bgInfo.bgId, params.mediaById || {});
        var cdZero = !!(countdown && (countdown.remainingSec <= 0) && (countdown.finished || countdown.running));
        return {
            version: VERSION,
            mode: mode,
            clear: !!macro.clear,
            showText: mode === 'slide' && !macro.clear,
            slide: slideForView(slide),
            nextSlide: slideForView(nextSlide),
            bg: bg,
            bgSource: bgInfo.source,
            style: style,
            logo: logo,
            macro: { blackout: !!macro.blackout, clear: !!macro.clear, logoScreen: !!macro.logoScreen },
            countdown: {
                running: !!countdown.running, finished: !!countdown.finished, holdMessage: !!countdown.holdMessage,
                remainingSec: Number(countdown.remainingSec) || 0, totalSec: Number(countdown.totalSec) || 0,
                label: formatCountdown(countdown.remainingSec), zero: cdZero,
                message: cdZero ? '예배를 시작합니다' : '예배 시작까지', endsWith: countdown.endsWith
            },
            meta: {
                index: index, total: total,
                progressPercent: Number(params.progressPercent) || 0,
                songTitle: slide ? (slide.songTitle || '') : '',
                nextSongTitle: nextSlide ? (nextSlide.songTitle || '') : ''
            }
        };
    }

    function pxToPt(px) {
        // 1920px(13.333in) 슬라이드 기준: 1px = 0.5pt
        return Math.round(Number(px || 0) * 0.5 * 10) / 10;
    }

    /** PPTX 내보내기용 슬라이드 계획. */
    function buildPptxPlan(params) {
        params = params || {};
        var slides = params.slides || [];
        var mediaById = params.mediaById || {};
        var style = sanitizeStyle(params.style);
        var logo = sanitizeLogo(params.logo);
        var plan = [];
        for (var i = 0; i < slides.length; i++) {
            var s = slides[i];
            if (!s) continue;
            var bgInfo = resolveSlideBackgroundInfo(slides, i, params.songBackgrounds, params.bgSettings);
            var bg = resolveBackgroundDescriptor(bgInfo.bgId, mediaById);
            var isImageSlide = !s.isManual && !!s.fileUrl;
            plan.push({
                index: i,
                kind: s.kind || 'song',
                title: s.songTitle || '',
                verseLabel: s.verseLabel || '',
                rawText: s.rawText || '',
                lines: String(s.rawText || '').split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean),
                isTextSlide: !isImageSlide,
                image: isImageSlide ? s.fileUrl : null,
                bg: { kind: bg.kind, color1: bg.color1, color2: bg.color2, angle: bg.angle, src: bg.kind === 'image' ? bg.src : '' },
                style: { fontSizePt: pxToPt(style.fontSize), titlePt: pxToPt(style.titleSize), color: style.color, outlineColor: style.outlineColor, outlineWidth: style.outlineWidth, align: style.align, showTitle: style.showTitle },
                logo: (logo.enabled && logo.src) ? { src: logo.src, pos: logo.pos, size: logo.size, opacity: logo.opacity } : null
            });
        }
        return plan;
    }

    /* -----------------------------------------------------------
     * 내보내기
     * ----------------------------------------------------------- */
    var api = {
        VERSION: VERSION,
        BOOKS: BOOKS,
        BUILTIN_BACKGROUNDS: BUILTIN_BACKGROUNDS,
        STYLE_LIMITS: STYLE_LIMITS,
        LOGO_POSITIONS: LOGO_POSITIONS,
        SERVICE_DEFAULT_NAMES: SERVICE_DEFAULT_NAMES,
        RUNTIME_SLIDE_FIELDS: RUNTIME_SLIDE_FIELDS,
        parseBibleReference: parseBibleReference,
        resolveBibleReference: resolveBibleReference,
        formatBibleRefLabel: formatBibleRefLabel,
        buildBibleSlides: buildBibleSlides,
        normalizeBibleDataset: normalizeBibleDataset,
        defaultStyle: defaultStyle,
        sanitizeStyle: sanitizeStyle,
        isHexColor: isHexColor,
        defaultLogo: defaultLogo,
        sanitizeLogo: sanitizeLogo,
        defaultBgSettings: defaultBgSettings,
        resolveSlideBackgroundInfo: resolveSlideBackgroundInfo,
        resolveSlideBackground: resolveSlideBackground,
        resolveBackgroundDescriptor: resolveBackgroundDescriptor,
        backgroundCss: backgroundCss,
        createMacroState: createMacroState,
        createCountdownState: createCountdownState,
        formatCountdown: formatCountdown,
        startCountdown: startCountdown,
        pauseCountdown: pauseCountdown,
        resetCountdown: resetCountdown,
        dismissCountdown: dismissCountdown,
        tickCountdown: tickCountdown,
        resolveStageMode: resolveStageMode,
        serializeSlideForStorage: serializeSlideForStorage,
        deserializeSlides: deserializeSlides,
        createServiceStore: createServiceStore,
        seedServiceStore: seedServiceStore,
        findService: findService,
        addService: addService,
        removeService: removeService,
        renameService: renameService,
        setActiveService: setActiveService,
        saveServiceSnapshot: saveServiceSnapshot,
        parseServiceStore: parseServiceStore,
        pickLowerThirdLines: pickLowerThirdLines,
        slideForView: slideForView,
        buildStageModel: buildStageModel,
        pxToPt: pxToPt,
        buildPptxPlan: buildPptxPlan
    };

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    root.AutoSlideV8Core = api;
})(typeof window !== 'undefined' ? window : globalThis);
