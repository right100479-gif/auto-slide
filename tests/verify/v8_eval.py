#!/usr/bin/env python3
"""v8.0 통합 송출 검증 — QuickJS 로 실제 제품 코드(js/v8/*.js + index.html 인라인)를 실행합니다.

- 성경 구절 파서(약어) · 개역한글 전체 데이터(66권 31,103절) · 슬라이드 생성
- 배경 해상도(곡 단위 · 이어받기 · 슬라이드 지정) · 스타일/로고 정규화
- 매크로(Blackout/Clear/Logo) · 카운트다운 · 화면 모드 결정
- 예배별 순서 저장 직렬화(localStorage 왕복) · PPTX 계획 · 하단 자막 2줄
- index.html UI 요소/스크립트 연결 정적 확인 + v8 모듈 로드 스모크

    python3 v8_eval.py
"""
import io
import json
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
INDEX = os.path.join(ROOT, 'index.html')
V8_DIR = os.path.join(ROOT, 'js', 'v8')
DATA_JS = os.path.join(ROOT, 'data', 'bible-krv.js')
RESULTS = []
FAILS = []


def check(name, ok, detail=None):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail))
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False))
    if not ok:
        FAILS.append(name)


def read(path):
    return io.open(path, encoding='utf-8').read()


def extract_scripts(html):
    return re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, flags=re.S)


def make_ctx(with_main=True, with_v8=True):
    import quickjs
    sys.path.insert(0, HERE)
    import headless_sim as hs
    ctx = quickjs.Context()
    ctx.set_time_limit(280)
    ctx.eval(hs.STUBS)
    if with_main:
        blocks = extract_scripts(read(INDEX))
        ctx.eval(blocks[-1])
    if with_v8:
        for name in ['core.js', 'state.js', 'media.js', 'bible.js', 'render.js', 'windows.js', 'ui.js']:
            ctx.eval(read(os.path.join(V8_DIR, name)))
    return ctx


def j(ctx, expr):
    return json.loads(ctx.eval('JSON.stringify((function(){' + expr + '})())'))


# ---------------------------------------------------------------------------
# 1. 문법
# ---------------------------------------------------------------------------
def test_syntax():
    import quickjs
    html = read(INDEX)
    blocks = extract_scripts(html)
    ok = True
    for idx, b in enumerate(blocks):
        try:
            quickjs.Context().eval('(function(){' + b + '\n})')
        except Exception as e:
            ok = False
            check(f'문법-인라인[{idx}]', False, dict(error=str(e)))
    check('문법-인라인 스크립트', ok, dict(blocks=[len(b) for b in blocks]))
    v8_ok = True
    for name in sorted(os.listdir(V8_DIR)):
        if not name.endswith('.js'):
            continue
        try:
            quickjs.Context().eval('(function(){' + read(os.path.join(V8_DIR, name)) + '\n})')
        except Exception as e:
            v8_ok = False
            check('문법-' + name, False, dict(error=str(e)))
    check('문법-js/v8 모듈', v8_ok, dict(files=sorted(f for f in os.listdir(V8_DIR) if f.endswith('.js'))))


# ---------------------------------------------------------------------------
# 2. 개역한글 데이터
# ---------------------------------------------------------------------------
def test_bible_data():
    src = read(DATA_JS)
    ok_meta = ('개역한글' in src and '대한성서공회' in src and 'Public Domain' not in src or '퍼블릭 도메인' in src)
    lic_ok = ('thiagobodruk/bible' in src and 'MIT' in src and '퍼블릭 도메인' in src)
    m = re.search(r'\.BIBLE_KRV_DATA = (\[.*\]);\s*$', src, re.S)
    if not m:
        check('성경-데이터 파싱', False, dict(error='BIBLE_KRV_DATA 를 찾지 못함'))
        return
    data = json.loads(m.group(1))
    total = sum(len(ch) for b in data for ch in b['chapters'])
    empty = sum(1 for b in data for ch in b['chapters'] for v in ch if not v.strip())
    check('성경-데이터 66권 · 절 수', len(data) == 66 and total == 31103 and empty == 0,
          dict(books=len(data), verses=total, empty=empty))
    check('성경-출처·라이선스 표기', bool(lic_ok), dict(header=src[:260]))
    keys = {
        (0, 1, 1): '태초에 하나님이 천지를 창조하시니라',
        (42, 3, 16): '하나님이 세상을 이처럼 사랑하사 독생자를 주셨으니 이는 저를 믿는 자마다 멸망치 않고 영생을 얻게 하려 하심이니라',
        (18, 23, 1): '여호와는 나의 목자시니 내가 부족함이 없으리로다',
        (18, 23, 6): '나의 평생에 선하심과 인자하심이 정녕 나를 따르리니 내가 여호와의 집에 영원히 거하리로다',
        (44, 8, 28): '우리가 알거니와 하나님을 사랑하는 자 곧 그 뜻대로 부르심을 입은 자들에게는 모든 것이 합력하여 선을 이루느니라',
        (49, 4, 13): '내게 능력 주시는 자 안에서 내가 모든 것을 할 수 있느니라',
        (65, 22, 21): '주 예수의 은혜가 모든 자들에게 있을찌어다 아멘',
    }
    bad = []
    for (bi, ch, v), text in keys.items():
        got = data[bi]['chapters'][ch - 1][v - 1]
        if got != text:
            bad.append(dict(book=bi, ch=ch, v=v, got=got[:40]))
    check('성경-핵심 구절 원문 일치', not bad, dict(bad=bad))

    # QuickJS 에 전체 데이터를 올려 실제 파서·검색 실행
    import quickjs
    ctx = quickjs.Context()
    ctx.set_time_limit(280)
    ctx.eval(src)
    ctx.eval(read(os.path.join(V8_DIR, 'core.js')))
    res = j(ctx, r'''
      var C = globalThis.AutoSlideV8Core, D = globalThis.BIBLE_KRV_DATA;
      function q(s){ var r = C.resolveBibleReference(s, D); return r.ok ? {ok:true, book:r.ref.bookName, ch:r.ref.chapter, n:r.verses.length, first:r.verses[0].text, last:r.verses[r.verses.length-1].text, label:C.formatBibleRefLabel(r.ref.short, r.ref.chapter, r.ref.verseStart, r.ref.verseEnd), clamped:!!r.ref.clamped} : {ok:false, error:r.error}; }
      var shortOk = 0, shortBad = [];
      C.BOOKS.forEach(function(b, i){ var p = C.parseBibleReference(b.short + ' 1:1'); if (p.ok && p.bookIndex === i) shortOk++; else shortBad.push(b.short); });
      return {
        yo316: q('요 3:16'), yoLong: q('요한복음 3장 16절'), yoNoSpace: q('요3:16'),
        chang: q('창 1:1-5'), si23: q('시 23장'), si23b: q('시편 23:1-6'), si23c: q('시 23:1'),
        gocheon: q('고전 13:4-7'), rom: q('롬 8:28'), gye: q('계 22:21'), sa: q('사 40:31'),
        bad1: q(''), bad2: q('없는책 1:1'), bad3: q('창 99:1'), bad4: q('창 1:99'), bad5: q('요 3:abc'),
        clamp: q('창 1:1-50'), swapped: q('요 3:18-16'), tooWide: q('창 1:1-999'),
        shortOk: shortOk, shortTotal: C.BOOKS.length, shortBad: shortBad
      };
    ''')
    check('성경-약어 «요 3:16»', res['yo316']['ok'] and res['yo316']['book'] == '요한복음' and res['yo316']['first'].startswith('하나님이 세상을 이처럼 사랑하사'), res['yo316'])
    check('성경-«요한복음 3장 16절» · «요3:16»', res['yoLong']['first'] == res['yo316']['first'] and res['yoNoSpace']['first'] == res['yo316']['first'], dict(long=res['yoLong']['book'], nospace=res['yoNoSpace']['ok']))
    check('성경-«창 1:1-5» 범위', res['chang']['ok'] and res['chang']['n'] == 5 and res['chang']['first'] == '태초에 하나님이 천지를 창조하시니라' and res['chang']['label'] == '창 1:1-5', res['chang'])
    check('성경-«시 23장» 장 전체', res['si23']['ok'] and res['si23']['n'] == 6 and res['si23']['last'].endswith('영원히 거하리로다'), dict(n=res['si23']['n'], label=res['si23']['label']))
    check('성경-«시편 23:1-6» · «시 23:1»', res['si23b']['n'] == 6 and res['si23c']['n'] == 1 and res['si23c']['label'] == '시 23:1', dict(b=res['si23b']['label'], c=res['si23c']['label']))
    check('성경-«고전 13:4-7» · «롬 8:28» · «계 22:21»', res['gocheon']['ok'] and res['gocheon']['n'] == 4 and res['gocheon']['book'] == '고린도전서' and res['rom']['ok'] and res['gye']['ok'], dict(gocheon=res['gocheon']['label'], rom=res['rom']['label'], gye=res['gye']['label']))
    check('성경-잘못된 입력 오류 처리', (not res['bad1']['ok']) and (not res['bad2']['ok']) and (not res['bad3']['ok']) and (not res['bad4']['ok']) and (not res['bad5']['ok']), dict(b1=res['bad1'].get('error'), b3=res['bad3'].get('error'), b4=res['bad4'].get('error')))
    check('성경-범위 보정(장 끝 · 거꾸로 범위 · 너무 넓은 범위 거부)', res['clamp']['ok'] and res['clamp']['clamped'] and res['clamp']['n'] == 31 and res['swapped']['ok'] and res['swapped']['n'] == 3 and not res['tooWide']['ok'], dict(clamp=res['clamp'].get('n'), clamped=res['clamp'].get('clamped'), swapped=res['swapped'].get('n'), tooWide=res['tooWide'].get('error')))
    check('성경-66권 약어 전부 자기 책으로', res['shortOk'] == 66, dict(ok=res['shortOk'], bad=res['shortBad']))


# ---------------------------------------------------------------------------
# 3. v8 코어 로직 (QuickJS)
# ---------------------------------------------------------------------------
def test_core():
    ctx = make_ctx(with_main=False, with_v8=False)
    ctx.eval(read(os.path.join(V8_DIR, 'core.js')))
    ctx.eval(read(os.path.join(V8_DIR, 'bible.js')))
    res = j(ctx, r'''
      var C = globalThis.AutoSlideV8Core;
      var D = globalThis.BIBLE_KRV_DATA || null;

      // --- 성경 슬라이드 생성 (샘플 구절로) ---
      var sample = globalThis.AutoSlideV8Bible.SAMPLE_RAW;
      var books = new Array(C.BOOKS.length);
      sample.forEach(function(sb){ var ch = new Array(151); Object.keys(sb.chapters).forEach(function(k){ ch[Number(k)] = sb.chapters[k].slice(); }); books[sb.bookIndex] = {name:sb.name, chapters:ch}; });
      var r5 = C.resolveBibleReference('창 1:1-5', books);
      var s1 = C.buildBibleSlides(r5, {perSlide:1});
      var s2 = C.buildBibleSlides(r5, {perSlide:2});
      var s3 = C.buildBibleSlides(r5, {perSlide:3});
      var s9 = C.buildBibleSlides(r5, {perSlide:9});
      var rY = C.resolveBibleReference('요 3:16-18', books);
      var sel = C.buildBibleSlides(rY, {perSlide:1, selectedVerses:[16,18]});

      // 사용자 JSON 형식들
      var objCh = {}; for (var oi=1; oi<=25; oi++) objCh[String(oi)] = '테스트 구절 ' + oi;
      var n1 = C.normalizeBibleDataset({ '창세기': { '1': objCh } });
      var fakeMany = []; for (var i=0;i<25;i++) fakeMany.push('테스트 구절 ' + i);
      var n2 = C.normalizeBibleDataset(JSON.stringify([{name:'창세기', chapters:[fakeMany]}]));
      var n3 = C.normalizeBibleDataset('not json');
      var n4 = C.normalizeBibleDataset({books:[{name:'창세기', chapters:[fakeMany]}]});

      // --- 스타일 ---
      var ds = C.defaultStyle();
      var san = C.sanitizeStyle({fontSize:999, titleSize:-5, lineHeight:9, posX:-10, posY:200, maxWidth:5, outlineWidth:100, color:'red', outlineColor:'#zzz', fontWeight:123, align:'justify', shadow:false, showTitle:false, shadowBlur:999});
      var san2 = C.sanitizeStyle({fontSize:72, color:'#ff00aa', align:'left', posX:30});
      var sanKeep = C.sanitizeStyle(san2);

      // --- 배경 해상도 ---
      var slides = [
        {songTitle:'곡A', rawText:'a1'}, {songTitle:'곡A', rawText:'a2'},
        {songTitle:'곡B', rawText:'b1'}, {songTitle:'곡B', rawText:'b2'}, {songTitle:'곡C', rawText:'c1'}
      ];
      var bgA = { '곡A':'bgA' }, bgAB = { '곡A':'bgA', '곡B':'bgB' };
      var inhOn = C.defaultBgSettings(), inhOff = C.defaultBgSettings(); inhOff.inheritAcrossSongs = false;
      var resA = slides.map(function(_, i){ return C.resolveSlideBackgroundInfo(slides, i, bgA, inhOn); });
      var resAB = slides.map(function(_, i){ return C.resolveSlideBackgroundInfo(slides, i, bgAB, inhOn); });
      var resOff = slides.map(function(_, i){ return C.resolveSlideBackgroundInfo(slides, i, bgA, inhOff); });
      var slidesOverride = [{songTitle:'곡A', bgId:'bgX', rawText:'a1'}, {songTitle:'곡A', rawText:'a2'}];
      var resOv = C.resolveSlideBackgroundInfo(slidesOverride, 0, bgA, inhOn);
      var resDefOff = C.resolveSlideBackgroundInfo(slides, 2, {}, Object.assign({}, inhOff, {defaultBgId:'solid-black'}));
      var desc = C.resolveBackgroundDescriptor('solid-black', {});
      var desc2 = C.resolveBackgroundDescriptor('nope', {});
      var desc3 = C.resolveBackgroundDescriptor('m1', {m1:{id:'m1', kind:'video', name:'영상', src:'blob:x', mime:'video/mp4'}});
      var css = C.backgroundCss({kind:'gradient', color1:'#000000', color2:'#ffffff', angle:90});

      // --- 매크로 · 카운트다운 ---
      var cd = C.createCountdownState(300);
      var fmt = [C.formatCountdown(300), C.formatCountdown(65), C.formatCountdown(9), C.formatCountdown(0), C.formatCountdown(59.2)];
      C.startCountdown(cd); var run1 = {running: cd.running, rem: cd.remainingSec};
      C.tickCountdown(cd, 1000); var rem2 = cd.remainingSec;
      C.pauseCountdown(cd); C.tickCountdown(cd, 5000); var remPaused = cd.remainingSec;
      cd.remainingSec = 1.0; C.startCountdown(cd); var zeroFirst = C.tickCountdown(cd, 1500);
      var modeAfterZeroFirst = C.resolveStageMode(C.createMacroState(), cd);
      var cd2 = C.createCountdownState(120); cd2.endsWith = 'message'; C.startCountdown(cd2);
      var zeroMsg = C.tickCountdown(cd2, 999999); var modeAfterZeroMsg = C.resolveStageMode(C.createMacroState(), cd2);
      var mediaMap = { bgA:{id:'bgA', kind:'color', name:'단색', color1:'#111111'}, bgB:{id:'bgB', kind:'image', name:'사진', src:'data:image/png;base64,ZZZ'}, img1:{id:'img1', kind:'image', name:'사진', src:'data:image/png;base64,CCC'}, vid1:{id:'vid1', kind:'video', name:'영상', src:'blob:x'} };
      var cdModel = C.buildStageModel({slides:slides, index:0, countdown:cd2, style:ds, logo:C.defaultLogo(), macro:C.createMacroState(), songBackgrounds:bgA, bgSettings:inhOn, mediaById:mediaMap});
      C.resetCountdown(cd); var afterReset = {running:cd.running, finished:cd.finished, rem:cd.remainingSec, hold:cd.holdMessage};
      var mBlack = C.createMacroState(); mBlack.blackout = true; mBlack.logoScreen = true;
      var modeBlack = C.resolveStageMode(mBlack, cd2);
      var mClear = C.createMacroState(); mClear.clear = true;
      var modelClear = C.buildStageModel({slides:slides, index:0, style:ds, logo:C.defaultLogo(), macro:mClear, countdown:C.createCountdownState(300), songBackgrounds:bgA, bgSettings:inhOn, mediaById:mediaMap});
      var mLogo = C.createMacroState(); mLogo.logoScreen = true;
      var modelLogo = C.buildStageModel({slides:slides, index:0, style:ds, logo:C.defaultLogo(), macro:mLogo, countdown:C.createCountdownState(300), songBackgrounds:bgA, bgSettings:inhOn, mediaById:mediaMap});
      var modelSlide = C.buildStageModel({slides:slides, index:2, style:ds, logo:C.defaultLogo(), macro:C.createMacroState(), countdown:C.createCountdownState(300), songBackgrounds:bgAB, bgSettings:inhOn, mediaById:mediaMap, progressPercent:42});

      // --- 하단 자막 2줄 ---
      var lt1 = C.pickLowerThirdLines('한 줄만', 2);
      var lt2 = C.pickLowerThirdLines('첫째 줄\n둘째 줄', 2);
      var lt4 = C.pickLowerThirdLines('1\n2\n3\n4', 2);

      // --- 예배 순서 ---
      var store = C.seedServiceStore();
      var seeds = store.services.map(function(s){ return s.name; });
      var rtSlide = {index:0, fileUrl:'data:image/png;base64,AAA', rawText:'가사', songTitle:'곡A', verseLabel:'1절', isManual:true, kind:'bible', bibleRef:{bookIndex:42, chapter:3, verseStart:16, verseEnd:16}, bgId:'bgA', cleanText:'가사', keywordsSet:new Set(['가','사']), endingTriggers:['가사'], endingHoldStart:5, isChorus:false, firstWord:'가사', lastWord:'가사'};
      var ser = C.serializeSlideForStorage(rtSlide);
      var svc = C.addService(store, '송구영신예배', {contiInput:'1. 곡A (1)', slides:[rtSlide], v8:{songBackgrounds:{'곡A':'bgA'}, inheritAcrossSongs:false}});
      var storeJson = JSON.stringify(store);
      var parsed = C.parseServiceStore(storeJson);
      var back = parsed.services[parsed.services.length - 1];
      var ren = C.renameService(store, svc.id, '부활절 새벽');
      var removed = C.removeService(store, store.services[0].id);
      var parsedBad = C.parseServiceStore('{"nope":1}');
      var deser = C.deserializeSlides([ser]);

      // --- PPTX 계획 ---
      var pptxSlides = [
        {songTitle:'곡A', verseLabel:'1절', rawText:'첫 줄\n둘째 줄', isManual:true, kind:'song'},
        {songTitle:'곡B', verseLabel:'악보', rawText:'', isManual:false, fileUrl:'data:image/png;base64,BBB'},
        {songTitle:'성경봉독 · 요한복음 3장', verseLabel:'요 3:16', rawText:'16 하나님이 세상을 이처럼 사랑하사', isManual:true, kind:'bible'}
      ];
      var plan = C.buildPptxPlan({slides:pptxSlides, style:ds, songBackgrounds:{'곡A':'img1', '곡B':'vid1'}, bgSettings:inhOn, mediaById:mediaMap, logo:{enabled:true, src:'data:image/png;base64,LOGO', pos:'top-right', size:110, opacity:0.9}});
      var planNoInherit = C.buildPptxPlan({slides:pptxSlides, style:ds, songBackgrounds:{'곡A':'img1'}, bgSettings:inhOff, mediaById:mediaMap, logo:C.defaultLogo()});

      return {
        s1:{n:s1.slides.length, label0:s1.slides[0].verseLabel, raw0:s1.slides[0].rawText.split('\n')[0], raw1:s1.slides[0].rawText.split('\n')[1], kind:s1.slides[0].kind, title:s1.slides[0].songTitle, manual:s1.slides[0].isManual, ref:s1.slides[0].bibleRef},
        s2:{n:s2.slides.length, l0:s2.slides[0].verseLabel, lLast:s2.slides[s2.slides.length-1].verseLabel, raw0n:s2.slides[0].rawText.split('\n').length, lastLine:s2.slides[s2.slides.length-1].rawText},
        s3n:s3.slides.length, s9n:s9.slides.length,
        sel:{n:sel.slides.length, l0:sel.slides[0].verseLabel, l1:sel.slides[1].verseLabel, t0:sel.slides[0].rawText.slice(0,30)},
        norm:{n1:n1.ok, n1v:n1.ok ? n1.verseCount : 0, n2:n2.ok, n2v:n2.ok ? n2.verseCount : 0, n3:n3.ok, n4:n4.ok},
        style:{ds:ds, san:san, san2:san2, sanKeep:sanKeep},
        bg:{resA:resA, resAB:resAB, resOff:resOff, resOv:resOv, resDefOff:resDefOff, desc:desc, desc2:desc2, desc3:desc3, css:css},
        cd:{fmt:fmt, run1:run1, rem2:rem2, remPaused:remPaused, zeroFirst:zeroFirst, modeAfterZeroFirst:modeAfterZeroFirst, zeroMsg:zeroMsg, modeAfterZeroMsg:modeAfterZeroMsg, afterReset:afterReset, modeBlack:modeBlack, cdModel:{mode:cdModel.mode, zero:cdModel.countdown.zero, label:cdModel.countdown.label, msg:cdModel.countdown.message}},
        models:{clear:{mode:modelClear.mode, showText:modelClear.showText, clear:modelClear.clear, bg:modelClear.bg.id}, logo:{mode:modelLogo.mode, showText:modelLogo.showText}, slide:{mode:modelSlide.mode, showText:modelSlide.showText, bg:modelSlide.bg.id, bgSource:modelSlide.bgSource, next:modelSlide.nextSlide && modelSlide.nextSlide.rawText, meta:modelSlide.meta}},
        lt:{lt1:lt1, lt2:lt2, lt4:lt4},
        svc:{seeds:seeds, ser:ser, hasRuntime:('keywordsSet' in ser) || ('cleanText' in ser), svcName:svc.name, parsedOk:!!parsed, parsedCount:parsed.services.length, backName:back.name, backConti:back.contiInput, backSlide0:back.slides[0], backBg:back.v8.songBackgrounds, backInherit:back.v8.inheritAcrossSongs, renName:ren.name, removed:removed, parsedBad:parsedBad, deser0:deser[0]},
        plan:{n:plan.length, p0:plan[0], p1:plan[1], p2:plan[2], ni1:planNoInherit[1].bg, pt: C.pxToPt(56)}
      };
    ''')

    s1 = res['s1']
    check('성경슬라이드-1절씩 5장 · 제목/절표기/원문', s1['n'] == 5 and s1['label0'] == '창 1:1' and s1['raw0'].startswith('1 태초에 하나님이 천지를 창조하시니라') and 'raw1' not in s1, s1)
    check('성경슬라이드-kind=bible · songTitle · isManual', s1['kind'] == 'bible' and s1['title'] == '성경봉독 · 창세기 1장' and s1['manual'] is True and s1['ref']['bookIndex'] == 0 and s1['ref']['verseStart'] == 1, dict(kind=s1['kind'], title=s1['title']))
    s2 = res['s2']
    check('성경슬라이드-2절씩 3장 (마지막 1절) · 절 범위 라벨', s2['n'] == 3 and s2['l0'] == '창 1:1-2' and s2['lLast'] == '창 1:5' and s2['raw0n'] == 2 and s2['lastLine'].startswith('5 빛을 낮이라'), s2)
    check('성경슬라이드-3절씩 2장 · perSlide 상한 3', res['s3n'] == 2 and res['s9n'] == 2, dict(s3=res['s3n'], s9=res['s9n']))
    sel = res['sel']
    check('성경슬라이드-선택 절만(16,18) 순서 유지', sel['n'] == 2 and sel['l0'] == '요 3:16' and sel['l1'] == '요 3:18' and '하나님이 세상을' in sel['t0'], sel)
    nm = res['norm']
    check('성경데이터-사용자 JSON 여러 형식', nm['n1'] and nm['n2'] and nm['n4'] and not nm['n3'], nm)

    st = res['style']
    ds, san = st['ds'], st['san']
    check('스타일-기본값', ds['fontSize'] == 56 and ds['lineHeight'] == 1.32 and ds['posX'] == 50 and ds['posY'] == 52 and ds['outlineWidth'] == 4 and ds['shadow'] is True and ds['showTitle'] is True, {k: ds[k] for k in ['fontSize', 'lineHeight', 'posX', 'posY', 'outlineWidth']})
    check('스타일-범위·색 정규화', san['fontSize'] == 140 and san['titleSize'] == 12 and san['lineHeight'] == 2.2 and san['posX'] == 5 and san['posY'] == 95 and san['maxWidth'] == 40 and san['outlineWidth'] == 16 and san['color'] == '#ffffff' and san['outlineColor'] == '#000000' and san['fontWeight'] == 800 and san['align'] == 'center' and san['shadow'] is False and san['showTitle'] is False and san['shadowBlur'] == 60, san)
    check('스타일-정상값 유지', st['sanKeep']['fontSize'] == 72 and st['sanKeep']['color'] == '#ff00aa' and st['sanKeep']['align'] == 'left' and st['sanKeep']['posX'] == 30, st['sanKeep'])

    bg = res['bg']
    check('배경-곡 지정(A)이 곡A 두 장에', bg['resA'][0]['bgId'] == 'bgA' and bg['resA'][1]['bgId'] == 'bgA' and bg['resA'][0]['source'] == 'song', bg['resA'][:2])
    check('배경-이어받기 ON: 새 곡 B·C가 앞 곡 배경 이어받음', bg['resA'][2]['bgId'] == 'bgA' and bg['resA'][2]['source'] == 'inherit' and bg['resA'][4]['bgId'] == 'bgA', bg['resA'][2:])
    check('배경-곡마다 지정하면 그 곡은 자기 배경', bg['resAB'][2]['bgId'] == 'bgB' and bg['resAB'][2]['source'] == 'song' and bg['resAB'][4]['bgId'] == 'bgB' and bg['resAB'][4]['source'] == 'inherit', bg['resAB'][2:])
    check('배경-이어받기 OFF: 지정 없는 곡은 기본', bg['resOff'][2]['bgId'] is None and bg['resOff'][2]['source'] == 'default' and bg['resOff'][4]['bgId'] is None, bg['resOff'][2:])
    check('배경-슬라이드 자체 지정이 최우선', bg['resOv']['bgId'] == 'bgX' and bg['resOv']['source'] == 'slide', bg['resOv'])
    check('배경-기본 배경 설정 반영', bg['resDefOff']['bgId'] == 'solid-black' and bg['resDefOff']['source'] == 'default', bg['resDefOff'])
    check('배경-디스크립터(단색·기본·영상) · CSS', bg['desc']['kind'] == 'color' and bg['desc']['color1'] == '#000000' and bg['desc2']['kind'] == 'gradient' and bg['desc2']['id'] == 'default-dark' and bg['desc3']['kind'] == 'video' and bg['desc3']['src'] == 'blob:x' and 'linear-gradient' in bg['css'], dict(d1=bg['desc']['kind'], d2=bg['desc2']['id'], d3=bg['desc3']['kind']))

    cd = res['cd']
    check('카운트다운-표시 형식 MM:SS', cd['fmt'] == ['05:00', '01:05', '00:09', '00:00', '01:00'], cd['fmt'])
    check('카운트다운-시작·1초 감소·일시정지', cd['run1']['running'] is True and cd['run1']['rem'] == 300 and cd['rem2'] == 299 and cd['remPaused'] == 299, dict(run1=cd['run1'], rem2=cd['rem2'], paused=cd['remPaused']))
    check('카운트다운-0:00 도달 → first-slide 모드면 슬라이드로', cd['zeroFirst']['reachedZero'] is True and cd['modeAfterZeroFirst'] == 'slide', dict(z=cd['zeroFirst'], mode=cd['modeAfterZeroFirst']))
    check('카운트다운-0:00 도달 → message 모드면 메시지 화면 유지', cd['zeroMsg']['reachedZero'] is True and cd['modeAfterZeroMsg'] == 'countdown' and cd['cdModel']['zero'] is True and cd['cdModel']['msg'] == '예배를 시작합니다', cd['cdModel'])
    check('카운트다운-리셋', cd['afterReset']['running'] is False and cd['afterReset']['finished'] is False and cd['afterReset']['rem'] == 300 and cd['afterReset']['hold'] is False, cd['afterReset'])
    check('매크로-우선순위(Blackout > 카운트다운 > 로고 > 슬라이드)', cd['modeBlack'] == 'blackout', dict(mode=cd['modeBlack']))
    md = res['models']
    check('매크로-Clear: 모드 slide 유지 · 텍스트만 숨김', md['clear']['mode'] == 'slide' and md['clear']['showText'] is False and md['clear']['clear'] is True and md['clear']['bg'] == 'bgA', md['clear'])
    check('매크로-로고 화면', md['logo']['mode'] == 'logo' and md['logo']['showText'] is False, md['logo'])
    sl = md['slide']
    check('무대 모델-현재/다음/배경/진행률', sl['mode'] == 'slide' and sl['showText'] is True and sl['bg'] == 'bgB' and sl['bgSource'] == 'song' and sl['next'] == 'b2' and sl['meta']['index'] == 2 and sl['meta']['total'] == 5 and sl['meta']['progressPercent'] == 42 and sl['meta']['nextSongTitle'] == '곡B', sl)

    lt = res['lt']
    check('하단 자막-2줄 제한', lt['lt1'] == ['한 줄만'] and lt['lt2'] == ['첫째 줄', '둘째 줄'] and lt['lt4'] == ['1', '2 3 4'], lt)

    sv = res['svc']
    check('예배 순서-기본 4개(주일·수요·금요·새벽)', sv['seeds'] == ['주일예배', '수요예배', '금요예배', '새벽예배'], sv['seeds'])
    check('예배 순서-저장 슬라이드에서 런타임 필드 제거', (not sv['hasRuntime']) and sv['ser']['kind'] == 'bible' and sv['ser']['bibleRef']['verseStart'] == 16 and sv['ser']['bgId'] == 'bgA' and 'fileUrl' in sv['ser'], sv['ser'])
    b0 = sv['backSlide0']
    check('예배 순서-JSON 왕복(이름·콘티·슬라이드·곡별 배경)', sv['parsedOk'] and sv['parsedCount'] == 5 and sv['backName'] == '송구영신예배' and sv['backConti'] == '1. 곡A (1)' and b0['kind'] == 'bible' and b0['bibleRef']['chapter'] == 3 and sv['backBg'].get('곡A') == 'bgA' and sv['backInherit'] is False, dict(count=sv['parsedCount'], name=sv['backName']))
    check('예배 순서-이름 변경·삭제·잘못된 저장값', sv['renName'] == '부활절 새벽' and sv['removed'] is True and sv['parsedBad'] is None and sv['deser0']['index'] == 0, dict(ren=sv['renName'], removed=sv['removed']))
    pl = res['plan']
    check('PPTX-계획(텍스트·악보이미지·말씀)', pl['n'] == 3 and pl['p0']['isTextSlide'] is True and pl['p0']['lines'] == ['첫 줄', '둘째 줄'] and pl['p0']['bg']['kind'] == 'image' and pl['p1']['isTextSlide'] is False and pl['p1']['image'] == 'data:image/png;base64,BBB' and pl['p2']['kind'] == 'bible', dict(n=pl['n'], p0bg=pl['p0']['bg']['kind'], p1text=pl['p1']['isTextSlide']))
    check('PPTX-배경 이어받기·글꼴 pt 변환·로고', pl['p0']['style']['fontSizePt'] == 28 and pl['p0']['logo'] is not None and pl['p1']['bg']['kind'] == 'video' and pl['p2']['bg']['kind'] == 'video' and pl['ni1']['kind'] == 'gradient', dict(fs=pl['p0']['style']['fontSizePt'], p1=pl['p1']['bg']['kind'], ni=pl['ni1']['kind']))
    check('PPTX-px→pt (1920px=13.333in)', pl['pt'] == 28.0, dict(pt=pl['pt']))


# ---------------------------------------------------------------------------
# 4. 모듈 로드 스모크 (index.html + js/v8/*.js, 가짜 DOM)
# ---------------------------------------------------------------------------
def test_ui_smoke():
    try:
        ctx = make_ctx(with_main=True, with_v8=True)
    except Exception:
        check('v8 모듈 로드 스모크', False, dict(error=traceback.format_exc().splitlines()[-1]))
        return
    out = j(ctx, r'''
      var api = window.AutoSlideV8;
      var snap = api.getSnapshot();
      var before = snap.style.fontSize;
      api.getState().setStyle({fontSize: 64});
      var after = api.getSnapshot().style.fontSize;
      var exp = api.exportState();
      api.getState().setStyle({fontSize: 40});
      api.importState(exp);
      var restored = api.getSnapshot().style.fontSize;
      api.getState().toggleMacro('blackout');
      var modeBlack = api.getSnapshot().mode;
      api.getState().toggleMacro('blackout');
      api.onLaunch();
      api.onSlideChange(0);
      return {
        version: api.version, hasCore: !!window.AutoSlideV8Core, hasBible: !!window.AutoSlideV8Bible,
        snapMode: snap.mode, snapBg: snap.bg.id, before: before, after: after, restored: restored, modeBlack: modeBlack,
        expHasStyle: !!(exp && exp.style && exp.logo && exp.bgSettings),
        storyKey: !!window.localStorage.getItem('praise_master_v8_services_v1')
      };
    ''')
    check('v8 모듈 로드·AutoSlideV8 API', out['version'] == '8.0.0' and out['hasCore'] and out['hasBible'], out)
    check('스모크-스타일 변경 → 스냅샷 반영 · 내보내기/가져오기', out['before'] == 56 and out['after'] == 64 and out['restored'] == 64 and out['expHasStyle'], dict(before=out['before'], after=out['after'], restored=out['restored']))
    check('스모크-매크로 Blackout → 스냅샷 모드', out['modeBlack'] == 'blackout', dict(mode=out['modeBlack']))


# ---------------------------------------------------------------------------
# 5. index.html 정적 연결 확인
# ---------------------------------------------------------------------------
def test_html_static():
    html = read(INDEX)
    ids = ['v8-panel', 'v8-tabs', 'v8-bible-query', 'v8-bible-search', 'v8-bible-status', 'v8-bible-results',
           'v8-bible-per-slide', 'v8-bible-insert-pos', 'v8-bible-insert', 'v8-bible-upload',
           'v8-media-drop', 'v8-media-input', 'v8-color-picker', 'v8-btn-add-color', 'v8-gradient-preset', 'v8-btn-add-gradient',
           'v8-media-list', 'v8-bg-song-select', 'v8-btn-bg-clear', 'v8-inherit-toggle',
           'v8-style-fontsize', 'v8-style-titlesize', 'v8-style-lineheight', 'v8-style-weight', 'v8-style-color', 'v8-style-align',
           'v8-style-posx', 'v8-style-posy', 'v8-style-maxwidth', 'v8-style-outline', 'v8-style-outlinecolor', 'v8-style-shadow', 'v8-style-shadowblur', 'v8-style-showtitle',
           'v8-style-reset', 'v8-style-preview', 'v8-logo-input', 'v8-logo-enabled', 'v8-logo-size', 'v8-logo-opacity', 'v8-logo-pos', 'v8-logo-remove', 'v8-logo-preview',
           'v8-service-select', 'v8-service-load', 'v8-service-save', 'v8-service-name', 'v8-service-new', 'v8-service-rename', 'v8-service-delete', 'v8-service-status',
           'v8-pptx-export', 'v8-pptx-status',
           'v8-live-stage', 'v8-live-toolbar', 'v8-btn-projector', 'v8-btn-lower', 'v8-btn-stage',
           'v8-btn-blackout', 'v8-btn-clear', 'v8-btn-logo', 'v8-countdown-minutes', 'v8-countdown-ends', 'v8-btn-countdown', 'v8-btn-countdown-reset', 'v8-countdown-readout',
           'v8-tab-bridge', 'v8-bridge-badge', 'v8-bridge-url', 'v8-bridge-pin', 'v8-bridge-connect', 'v8-bridge-import',
           'v8-bridge-output-toggle', 'v8-bridge-autosync-toggle', 'v8-bridge-status', 'v8-bridge-lastcmd',
           'v8-bridge-send-prev', 'v8-bridge-send-next', 'v8-bridge-live-badge', 'v8-btn-bridge-toggle']
    missing = [i for i in ids if ('id="' + i + '"') not in html]
    check('UI-요소 id 전부 존재', not missing, dict(total=len(ids), missing=missing))
    check('UI-bridge 탭/패널 존재', 'data-v8-tab="bridge"' in html and 'data-v8-panel="bridge"' in html, {})
    scripts = re.findall(r'<script src="([^"]+)"', html)
    need_scripts = ['js/v8/core.js', 'js/v8/state.js', 'js/v8/media.js', 'js/v8/bible.js', 'js/v8/render.js', 'js/v8/windows.js', 'js/v8/ui.js', 'js/v8/bridge.js']
    check('UI-v8 스크립트 연결 순서', all(s in scripts for s in need_scripts) and scripts.index('js/v8/ui.js') < scripts.index('js/v8/bridge.js'), dict(found=[s for s in scripts if s.startswith('js/v8')]))
    check('UI-CSS 연결 · 버전 표기', 'css/v8.css' in html and 'PRO v8.0' in html and 'v8.0' in html.split('<title>')[1].split('</title>')[0], {})
    ui = read(os.path.join(V8_DIR, 'ui.js'))
    win = read(os.path.join(V8_DIR, 'windows.js'))
    popup = read(os.path.join(V8_DIR, 'popup.js'))
    check('연결-pptxgenjs CDN · BroadcastChannel · 훅', 'pptxgenjs' in ui and 'cdn.jsdelivr.net' in ui and 'BroadcastChannel' in win and 'BroadcastChannel' in popup
          and 'AutoSlideV8.onSlideChange' in html and 'AutoSlideV8.onLaunch' in html and 'AutoSlideV8.openProjector' in html, {})
    check('보존-v7.7 기능 문자열 유지', all(k in html for k in ['beat-only-toggle', 'beat-per-slide', 'btn-beat-only', '.praise', 'exportProjectFile', 'importProjectFile', 'saveProjectData', 'detectSpeechJump', 'stepBeatAdvance', 'planBeatSnap']), {})
    # THE STUDIO 코드·데이터를 복제해 넣지 않았는지.
    # v8.1에서 '🔌 THE STUDIO 연동' 탭이 생겨 이름('THE STUDIO')은 화면에 쓰지만, 원본 코드/데이터/URL은 쓰지 않는다.
    # · bridge.js 는 로컬 브리지(127.0.0.1:47625)의 /workspace · /remote/command 만 호출한다.
    # · 다른 v8 모듈과 index.html 에는 THE STUDIO·krv.json·제작사 문자/데이터가 없다.
    other_v8 = ''.join(read(os.path.join(V8_DIR, f)) for f in sorted(os.listdir(V8_DIR)) if f.endswith('.js') and f != 'bridge.js')
    bridge_js = read(os.path.join(V8_DIR, 'bridge.js'))
    bad = [k for k in ['krv.json', 'forthechurch', 'wps-workspace', '47615', '/api/remote'] if k in other_v8 or k in html]
    if 'THE STUDIO' in other_v8:
        bad.append('THE STUDIO(other v8)')
    bad += [k for k in ['krv.json', 'forthechurch', 'wps-workspace', '47615', '47616', '/api/remote'] if k in bridge_js]
    check('저작권-THE STUDIO 코드·데이터 미사용', not bad, dict(bad=bad))
    check('연동-bridge.js 는 로컬 브리지 API 만 호출', all(k in bridge_js for k in ['127.0.0.1:47625', '/workspace', '/remote/connect', '/remote/command', '/status']), {})


def main():
    for fn in [test_syntax, test_bible_data, test_core, test_ui_smoke, test_html_static]:
        try:
            fn()
        except Exception:
            traceback.print_exc()
            check('실행 ' + fn.__name__, False, dict(error=traceback.format_exc().splitlines()[-1]))
    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, results=RESULTS)
    with open(os.path.join(HERE, 'results_v8.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS ===' % (summary['passed'], summary['total']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
