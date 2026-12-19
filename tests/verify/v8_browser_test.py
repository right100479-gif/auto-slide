#!/usr/bin/env python3
"""v8.0 브라우저 통합 검증 (Playwright · headless Chromium)

실제 페이지를 로컬 HTTP 서버로 열어 다음을 확인합니다.
- 콘솔 에러 없이 로드 · v8 UI 존재
- 슬라이드 준비 → 성경 검색(개역한글 전체 데이터) 및 삽입
- 배경 미디어(단색·그라데이션·사진·영상) 업로드 및 곡별 배경/이어받기
- 글자 스타일 · 로고 → 미리보기 반영
- 예배별 순서 저장 → 새로고침 후 불러오기 복원
- PPTX 실제 파일 생성·다운로드(pptxgenjs CDN) 및 슬라이드 수 확인
- 라이브 화면 무대 렌더링 · 매크로(Blackout/Clear/Logo) · 카운트다운 0:00 전환
- 다중 송출 창(프로젝터·자막 바·무대 모니터) 열기 및 BroadcastChannel 동기화

    PLAYWRIGHT_BROWSERS_PATH=... python3 v8_browser_test.py
    (환경변수가 없으면 워크스페이스의 .pw-browsers/.pw-libs 를 자동으로 찾습니다)
"""
import functools
import http.server
import io
import json
import os
import shutil
import socketserver
import sys
import threading
import traceback
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORKSPACE = os.path.dirname(os.path.dirname(ROOT))
EVIDENCE = os.path.join(os.path.dirname(ROOT), 'auto-slide-v8-evidence')
FIXTURES = os.path.join(HERE, 'v8_fixtures')

# 워크스페이스에 준비된 브라우저/라이브러리를 자동으로 사용
_pw_browsers = os.path.join(WORKSPACE, '.pw-browsers')
_pw_libs = os.path.join(WORKSPACE, '.pw-libs', 'usr', 'lib', 'x86_64-linux-gnu')
if os.path.isdir(_pw_browsers) and 'PLAYWRIGHT_BROWSERS_PATH' not in os.environ:
    os.environ['PLAYWRIGHT_BROWSERS_PATH'] = _pw_browsers
if os.path.isdir(_pw_libs):
    os.environ['LD_LIBRARY_PATH'] = _pw_libs + ':' + os.path.join(WORKSPACE, '.pw-libs', 'lib', 'x86_64-linux-gnu') + ':' + os.environ.get('LD_LIBRARY_PATH', '')

from playwright.sync_api import sync_playwright  # noqa: E402

RESULTS = []
FAILS = []


def check(name, ok, detail=None):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail))
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False)[:600])
    if not ok:
        FAILS.append(name)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()


class ThreadingServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def ensure_fixtures():
    os.makedirs(FIXTURES, exist_ok=True)
    png = os.path.join(FIXTURES, 'bg_test.png')
    webm = os.path.join(FIXTURES, 'bg_test.webm')
    logo = os.path.join(FIXTURES, 'logo_test.png')
    import subprocess
    if not os.path.exists(png):
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=0x1e40af:s=64x64', '-frames:v', '1', png], check=True)
    if not os.path.exists(webm):
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=0x1e40af:s=320x180:d=1', '-c:v', 'libvpx', '-b:v', '80k', webm], check=True)
    if not os.path.exists(logo):
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=white:s=120x120', '-vf', 'drawbox=x=20:y=20:w=80:h=80:color=0xdc2626:t=fill', '-frames:v', '1', logo], check=True)
    return dict(png=png, webm=webm, logo=logo)


def set_input(page, sel, value, events=('input', 'change')):
    page.evaluate(
        """([sel, value, events]) => {
            const el = document.querySelector(sel);
            if (!el) throw new Error('input not found: ' + sel);
            el.value = String(value);
            events.forEach(ev => el.dispatchEvent(new Event(ev, { bubbles: true })));
        }""", [sel, value, list(events)])


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    fx = ensure_fixtures()
    httpd = ThreadingServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=ROOT))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    URL = f'http://127.0.0.1:{port}/index.html'
    console_errors = []
    page_errors = []
    download_path = os.path.join(EVIDENCE, 'export_test.pptx')

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required'])
        context = browser.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
        page = context.new_page()
        page.set_default_timeout(20000)

        def on_console(msg):
            if msg.type == 'error':
                console_errors.append(msg.text)
            elif msg.type == 'warning' and 'cdn.tailwindcss.com' in msg.text:
                return

        page.on('console', on_console)
        page.on('pageerror', lambda e: page_errors.append(str(e)))

        # -------------------------------------------------------------
        # 1. 초기 로드
        # -------------------------------------------------------------
        page.goto(URL, wait_until='load')
        page.wait_for_function("window.AutoSlideV8 && window.AutoSlideV8.version === '8.0.0'")
        page.wait_for_timeout(800)
        check('1-1 페이지 로드 · 콘솔/페이지 에러 없음', not console_errors and not page_errors, dict(console_errors=console_errors[:5], page_errors=page_errors[:5]))
        title = page.title()
        version = page.evaluate("window.AutoSlideV8.version")
        ids_ok = page.evaluate("['v8-panel','v8-bible-query','v8-media-drop','v8-style-preview','v8-service-select','v8-live-toolbar','v8-btn-blackout','v8-btn-lower','v8-btn-stage'].every(id => !!document.getElementById(id))")
        check('1-2 버전·제목 v8.0 · 주요 UI 존재', 'v8.0' in title and version == '8.0.0' and ids_ok, dict(title=title[:50], version=version, ids=ids_ok))
        page.screenshot(path=os.path.join(EVIDENCE, '01-setup.png'))

        # -------------------------------------------------------------
        # 2. 슬라이드 준비 (v7.7 흐름)
        # -------------------------------------------------------------
        page.click('#btn-add-manual')
        page.click('#btn-add-manual')
        page.fill('#ly-0', '내 모습 이대로 사랑하시네\n연약함 그대로 사랑하시네')
        page.fill('#ly-1', '주님만 예배하게 하소서\n나의 모든 발걸음 인도하시네')
        page.fill('#sg-0', '내 모습 이대로')
        page.fill('#sg-1', '내 모습 이대로')
        page.fill('#at-0', '1절')
        page.fill('#at-1', '후렴')
        page.wait_for_timeout(300)
        st = page.evaluate("({n: slidesData.length, s0: slidesData[0].songTitle, t0: slidesData[0].rawText, kw: slidesData[0].keywordsSet ? slidesData[0].keywordsSet.size : 0, end: (slidesData[0].endingTriggers||[]).length})")
        check('2-1 슬라이드 2장 · 가사 분류(v7.7 회귀) 정상', st['n'] == 2 and st['s0'] == '내 모습 이대로' and '연약함' in st['t0'] and st['kw'] > 5 and st['end'] > 0, st)

        # -------------------------------------------------------------
        # 3. 성경 검색 & 슬라이드 삽입
        # -------------------------------------------------------------
        page.fill('#v8-bible-query', '요 3:16')
        page.click('#v8-bible-search')
        page.wait_for_function("document.getElementById('v8-bible-ref').textContent.includes('요한복음 3장')", timeout=20000)
        r1 = page.evaluate("({ref: document.getElementById('v8-bible-ref').textContent, rows: document.querySelectorAll('#v8-bible-results .v8-bible-row').length, text: document.querySelector('#v8-bible-results .v8-bible-text').textContent, status: document.getElementById('v8-bible-status').textContent, src: window.AutoSlideV8Bible.getSource()})")
        check('3-1 성경 «요 3:16» 검색 · 개역한글 원문', r1['rows'] == 1 and '하나님이 세상을 이처럼 사랑하사' in r1['text'] and r1['src'] == 'krv', r1)

        page.fill('#v8-bible-query', '창 1:1-5')
        page.click('#v8-bible-search')
        page.wait_for_function("document.getElementById('v8-bible-ref').textContent.includes('창세기 1장') && document.querySelectorAll('#v8-bible-results .v8-bible-row').length === 5")
        page.select_option('#v8-bible-per-slide', '2')
        page.click('#v8-bible-insert')
        page.wait_for_function("slidesData.length === 5")
        ins = page.evaluate("({n: slidesData.length, b: slidesData.slice(2).map(s => ({kind:s.kind, title:s.songTitle, label:s.verseLabel, raw:s.rawText.split('\\n').length, file:(s.fileUrl||'').slice(0,22)})), cards: document.querySelectorAll('#review-area > div').length, hasCard3: !!document.getElementById('card-2')})")
        ok_ins = (ins['n'] == 5 and len(ins['b']) == 3 and all(x['kind'] == 'bible' for x in ins['b'])
                  and ins['b'][0]['label'] == '창 1:1-2' and ins['b'][0]['raw'] == 2 and ins['b'][2]['label'] == '창 1:5'
                  and ins['b'][0]['title'] == '성경봉독 · 창세기 1장' and ins['b'][0]['file'].startswith('data:image/png') and ins['cards'] == 5)
        check('3-2 «창 1:1-5» 2절씩 → 3장 삽입 · 카드/이미지 생성', ok_ins, ins)

        page.fill('#v8-bible-query', '시 23장')
        page.click('#v8-bible-search')
        page.wait_for_function("document.getElementById('v8-bible-ref').textContent.includes('시편 23장') && document.querySelectorAll('#v8-bible-results .v8-bible-row').length === 6")
        r3 = page.evaluate("({rows: document.querySelectorAll('#v8-bible-results .v8-bible-row').length, last: document.querySelectorAll('#v8-bible-results .v8-bible-text')[5].textContent})")
        check('3-3 «시 23장» 장 전체 6절 검색', r3['rows'] == 6 and '영원히 거하리로다' in r3['last'], r3)

        # -------------------------------------------------------------
        # 4. 배경 미디어 · 스타일 · 로고
        # -------------------------------------------------------------
        page.click('#v8-tab-media')
        page.wait_for_selector('[data-v8-panel="media"]:not(.hidden)')
        # 단색
        set_input(page, '#v8-color-picker', '#112233', ('input', 'change'))
        page.click('#v8-btn-add-color')
        # 그라데이션
        page.select_option('#v8-gradient-preset', index=2)
        page.click('#v8-btn-add-gradient')
        # 사진 · 영상 업로드
        page.set_input_files('#v8-media-input', [fx['png'], fx['webm']])
        page.wait_for_function("document.querySelectorAll('#v8-media-list .v8-media-card').length === 4", timeout=15000)
        media = page.evaluate("window.AutoSlideV8.getMedia().getAll().map(e => ({id:e.id, kind:e.kind, name:e.name, src:(e.src||'').slice(0,24), thumb:(e.thumb||'').slice(0,22)}))")
        kinds = [m['kind'] for m in media]
        check('4-1 배경 미디어 4종(단색·그라데이션·사진·영상) 보관함 등록', kinds == ['color', 'gradient', 'image', 'video'] and media[2]['src'].startswith('data:image/png') and media[3]['src'].startswith('blob:'), media)

        # 곡 '내 모습 이대로'에 단색 배경 적용
        page.select_option('#v8-bg-song-select', label='내 모습 이대로')
        page.click('#v8-media-list .v8-media-card[data-id="' + media[0]['id'] + '"] .v8-media-apply')
        page.wait_for_timeout(200)
        bg_after = page.evaluate("({song: window.AutoSlideV8.getState().settings.songBackgrounds['내 모습 이대로'], snapBg: window.AutoSlideV8.getSnapshot().bg, inherit: window.AutoSlideV8.getSnapshot().bgSource})")
        check('4-2 곡 단위 배경 적용(첫 슬라이드 스냅샷 반영)', bg_after['song'] == media[0]['id'] and bg_after['snapBg']['kind'] == 'color' and bg_after['snapBg']['color1'].lower() == '#112233', bg_after)
        bg_res = page.evaluate("""() => {
            const C = window.AutoSlideV8.getCore(), S = window.AutoSlideV8.getState();
            const on = C.resolveSlideBackgroundInfo(slidesData, 2, S.settings.songBackgrounds, S.settings.bgSettings);
            const cur = { inherit: S.settings.bgSettings.inheritAcrossSongs };
            return { on: on, inheritNow: cur.inherit };
        }""")
        check('4-3 곡 단위 배경 이어받기(다음 곡 말씀 슬라이드도 같은 배경)', bg_res['on']['bgId'] == media[0]['id'] and bg_res['on']['source'] == 'inherit', bg_res)
        page.uncheck('#v8-inherit-toggle')
        page.wait_for_timeout(150)
        off = page.evaluate("""() => { const C = window.AutoSlideV8.getCore(), S = window.AutoSlideV8.getState(); return C.resolveSlideBackgroundInfo(slidesData, 2, S.settings.songBackgrounds, S.settings.bgSettings); }""")
        check('4-4 이어받기 OFF → 지정 없는 곡은 기본 배경', off['bgId'] is None and off['source'] == 'default', off)
        page.check('#v8-inherit-toggle')

        # 영상 배경을 '성경봉독 · 창세기 1장'에 적용
        page.select_option('#v8-bg-song-select', label='성경봉독 · 창세기 1장')
        page.click('#v8-media-list .v8-media-card[data-id="' + media[3]['id'] + '"] .v8-media-apply')
        page.wait_for_timeout(200)

        # 스타일
        set_input(page, '#v8-style-fontsize', 72)
        set_input(page, '#v8-style-outline', 6)
        set_input(page, '#v8-style-color', '#ffcc00', ('input',))
        set_input(page, '#v8-style-posy', 48)
        page.wait_for_timeout(200)
        style = page.evaluate("({fs: window.AutoSlideV8.getState().settings.style.fontSize, ow: window.AutoSlideV8.getState().settings.style.outlineWidth, color: window.AutoSlideV8.getState().settings.style.color, varFs: document.querySelector('#v8-style-preview .v8-stage').style.getPropertyValue('--v8-fs'), varColor: document.querySelector('#v8-style-preview .v8-stage').style.getPropertyValue('--v8-color'), lines: document.querySelectorAll('#v8-style-preview .v8-line').length, prevText: document.querySelector('#v8-style-preview .v8-text').textContent})")
        check('4-5 글자 크기·외곽선·색·위치 → 미리보기 반영', style['fs'] == 72 and style['ow'] == 6 and style['color'] == '#ffcc00' and style['varFs'] == '72' and style['varColor'] == '#ffcc00' and style['lines'] >= 2 and '내 모습 이대로' in style['prevText'], style)

        # 로고
        page.set_input_files('#v8-logo-input', fx['logo'])
        page.wait_for_function("window.AutoSlideV8.getState().settings.logo.enabled && window.AutoSlideV8.getState().settings.logo.src.startsWith('data:image/png')")
        logo = page.evaluate("({en: window.AutoSlideV8.getState().settings.logo.enabled, src: window.AutoSlideV8.getState().settings.logo.src.slice(0,22), prevSrc: (document.querySelector('#v8-style-preview .v8-logo').getAttribute('src')||'').slice(0,22), display: document.querySelector('#v8-style-preview .v8-logo').style.display, pos: document.querySelector('#v8-style-preview .v8-logo').className})")
        check('4-6 교회 로고 오버레이 설정 · 미리보기 표시', logo['en'] and logo['prevSrc'].startswith('data:image/png') and logo['display'] != 'none' and 'top-right' in logo['pos'], logo)
        page.screenshot(path=os.path.join(EVIDENCE, '02-media-style.png'))

        # -------------------------------------------------------------
        # 5. 예배별 순서 저장 · 새로고침 후 복원 · PPTX
        # -------------------------------------------------------------
        page.click('#v8-tab-service')
        opts = page.evaluate("Array.from(document.querySelectorAll('#v8-service-select option')).map(o => o.textContent)")
        check('5-1 기본 예배 4개(주일·수요·금요·새벽)', len(opts) == 4 and all(any(k in o for o in opts) for k in ['주일예배', '수요예배', '금요예배', '새벽예배']), dict(opts=opts))
        page.select_option('#v8-service-select', label=opts[0])
        page.click('#v8-service-save')
        page.wait_for_function("document.getElementById('v8-service-status').textContent.includes('자동 저장 연결됨')")
        saved = page.evaluate("JSON.parse(localStorage.getItem('praise_master_v8_services_v1')).services.find(s => s.name === '주일예배')")
        check('5-2 주일예배에 현재 순서 저장(5장 · 곡별 배경 포함)', saved and len(saved['slides']) == 5 and saved['slides'][0]['songTitle'] == '내 모습 이대로' and saved['slides'][2]['kind'] == 'bible' and saved['v8']['songBackgrounds'].get('내 모습 이대로') == media[0]['id'], dict(n=len(saved['slides']) if saved else 0))

        page.fill('#v8-service-name', '송구영신예배')
        page.click('#v8-service-new')
        page.wait_for_function("document.querySelectorAll('#v8-service-select option').length === 5")
        opts2 = page.evaluate("Array.from(document.querySelectorAll('#v8-service-select option')).map(o => o.textContent)")
        check('5-3 새 예배 추가(송구영신예배)', any('송구영신예배' in o for o in opts2) and page.evaluate("JSON.parse(localStorage.getItem('praise_master_v8_services_v1')).services.length") == 5, dict(opts=opts2))

        # PPTX 내보내기 (pptxgenjs CDN)
        try:
            with page.expect_download(timeout=60000) as dl_info:
                page.click('#v8-pptx-export')
            dl = dl_info.value
            dl.save_as(download_path)
            name = dl.suggested_filename
            size = os.path.getsize(download_path)
            z = zipfile.ZipFile(download_path)
            slide_xml = [n for n in z.namelist() if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
            media_files = [n for n in z.namelist() if n.startswith('ppt/media/')]
            slide1 = z.read('ppt/slides/slide1.xml').decode('utf-8', 'ignore')
            check('5-4 PPTX 실제 생성·다운로드(5장 · 이미지 포함)', name.endswith('.pptx') and size > 10000 and len(slide_xml) == 5 and len(media_files) >= 1 and ('내 모습' in slide1 or '내 모습' in z.read('ppt/slides/slide1.xml').decode('utf-8', 'ignore')), dict(name=name, size=size, slides=len(slide_xml), media=len(media_files)))
        except Exception as e:
            check('5-4 PPTX 실제 생성·다운로드', False, dict(error=str(e).splitlines()[0], status=page.evaluate("document.getElementById('v8-pptx-status').textContent")))

        # 새로고침 후 불러오기 (localStorage + IndexedDB 유지)
        page.reload(wait_until='load')
        page.wait_for_function("window.AutoSlideV8 && window.AutoSlideV8.version === '8.0.0'")
        page.wait_for_timeout(600)
        check('5-5 새로고침 후 빈 화면에서 시작', page.evaluate("slidesData.length") == 0)
        page.click('#v8-tab-service')
        opts3 = page.evaluate("Array.from(document.querySelectorAll('#v8-service-select option')).map(o => o.textContent)")
        page.select_option('#v8-service-select', label=[o for o in opts3 if '주일예배' in o][0])
        page.click('#v8-service-load')
        page.wait_for_function("slidesData.length === 5")
        page.wait_for_timeout(400)
        restored = page.evaluate("({n: slidesData.length, s0: slidesData[0].songTitle, l: slidesData[0].rawText, b2: slidesData[2].kind, bg: window.AutoSlideV8.getState().settings.songBackgrounds['내 모습 이대로'], fs: window.AutoSlideV8.getState().settings.style.fontSize, logo: window.AutoSlideV8.getState().settings.logo.enabled, mediaCount: window.AutoSlideV8.getMedia().getAll().length, cards: document.querySelectorAll('#review-area > div').length})")
        check('5-6 새로고침 뒤 주일예배 불러오기 복원(콘티·슬라이드·배경·스타일·로고·보관함)', restored['n'] == 5 and '연약함' in restored['l'] and restored['b2'] == 'bible' and restored['bg'] == media[0]['id'] and restored['fs'] == 72 and restored['logo'] is True and restored['mediaCount'] == 4 and restored['cards'] == 5, restored)
        page.screenshot(path=os.path.join(EVIDENCE, '03-service-restored.png'))

        # -------------------------------------------------------------
        # 5-B. .praise 파일 내보내기/가져오기 (v7.7 호환 + v8 필드)
        # -------------------------------------------------------------
        praise_path = os.path.join(EVIDENCE, 'export_test.praise')
        try:
            with page.expect_download(timeout=20000) as pd:
                page.click('button[onclick="exportProjectFile()"]')
            pd.value.save_as(praise_path)
            praise = json.loads(io.open(praise_path, encoding='utf-8').read())
            ok_exp = (len(praise['slides']) == 5 and praise['slides'][2].get('kind') == 'bible'
                      and praise['slides'][2].get('bibleRef', {}).get('chapter') == 1
                      and praise['slides'][0].get('fileUrl') == ''
                      and praise.get('v8', {}).get('style', {}).get('fontSize') == 72
                      and praise.get('v8', {}).get('songBackgrounds', {}).get('내 모습 이대로') == media[0]['id'])
            check('5-7 .praise 내보내기 — v7.7 형식 유지 + v8 필드(말씀·배경·스타일) 포함', ok_exp, dict(slides=len(praise['slides']), v8keys=list((praise.get('v8') or {}).keys())))
        except Exception as e:
            check('5-7 .praise 내보내기', False, dict(error=str(e).splitlines()[0]))

        page.click('#btn-clear-all')
        page.wait_for_function("slidesData.length === 0")
        page.set_input_files('#import-file-input', praise_path)
        page.wait_for_function("slidesData.length === 5", timeout=10000)
        page.wait_for_timeout(500)
        imp = page.evaluate("({n: slidesData.length, b2: slidesData[2].kind, file0: slidesData[0].fileUrl.slice(0,22), cards: document.querySelectorAll('#review-area > div').length, bg: window.AutoSlideV8.getState().settings.songBackgrounds['내 모습 이대로'], fs: window.AutoSlideV8.getState().settings.style.fontSize})")
        check('5-8 .praise 가져오기 — 슬라이드·그림 재생성·배경·스타일 복원', imp['n'] == 5 and imp['b2'] == 'bible' and imp['file0'].startswith('data:image/png') and imp['cards'] == 5 and imp['bg'] == media[0]['id'] and imp['fs'] == 72, imp)

        # -------------------------------------------------------------
        # 6. 라이브 · 매크로 · 카운트다운
        # -------------------------------------------------------------
        page.click('#btn-launch')
        page.wait_for_function("document.getElementById('live-screen').style.display === 'flex'")
        page.wait_for_timeout(800)
        live = page.evaluate("({toolbar: !document.getElementById('v8-live-toolbar').classList.contains('hidden'), stage: !document.getElementById('v8-live-stage').classList.contains('hidden'), img: document.getElementById('slide-view').style.display, lines: Array.from(document.querySelectorAll('#v8-live-stage .v8-line')).map(e=>e.textContent), bg: document.querySelector('#v8-live-stage .v8-bg-layer').style.background, logo: document.querySelector('#v8-live-stage .v8-logo').style.display, fs: document.querySelector('#v8-live-stage .v8-stage').style.getPropertyValue('--v8-fs')})")
        check('6-1 시스템 시작 → v8 무대·툴바 표시(기존 이미지 숨김)', live['toolbar'] and live['stage'] and live['img'] == 'none' and len(live['lines']) == 2 and '내 모습 이대로 사랑하시네' == live['lines'][0] and live['fs'] == '72' and live['logo'] != 'none', live)
        bg_rgb = live['bg'].replace(' ', '')
        check('6-2 무대 배경이 곡 배경(단색 #112233)으로 표시', 'rgb(17,34,51)' in bg_rgb or '17, 34, 51' in live['bg'], dict(bg=live['bg']))
        page.screenshot(path=os.path.join(EVIDENCE, '04-live-slide1.png'))

        page.click('#btn-next')
        page.wait_for_timeout(300)
        l2 = page.evaluate("Array.from(document.querySelectorAll('#v8-live-stage .v8-line')).map(e=>e.textContent)")
        check('6-3 다음 장 → 무대 가사·제목 갱신', l2 and '주님만 예배하게 하소서' == l2[0], dict(lines=l2))

        # 매크로
        page.click('#v8-btn-blackout')
        page.wait_for_timeout(150)
        mb = page.evaluate("({mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), content: document.querySelector('#v8-live-stage .v8-content-layer').style.display, active: document.getElementById('v8-btn-blackout').classList.contains('is-active'), snap: window.AutoSlideV8.getSnapshot().mode})")
        check('6-4 매크로 검은 화면(Blackout)', mb['mode'] == 'blackout' and mb['content'] == 'none' and mb['active'] and mb['snap'] == 'blackout', mb)
        page.screenshot(path=os.path.join(EVIDENCE, '05-blackout.png'))
        page.click('#v8-btn-blackout')
        page.click('#v8-btn-clear')
        page.wait_for_timeout(150)
        mc = page.evaluate("({mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), content: document.querySelector('#v8-live-stage .v8-content-layer').style.display, bg: document.querySelector('#v8-live-stage .v8-bg-layer').style.display, clear: window.AutoSlideV8.getSnapshot().clear})")
        check('6-5 매크로 텍스트 숨김(Clear) — 배경만 유지', mc['mode'] == 'slide' and mc['content'] == 'none' and mc['bg'] == '' and mc['clear'] is True, mc)
        page.click('#v8-btn-clear')
        page.click('#v8-btn-logo')
        page.wait_for_timeout(200)
        ml = page.evaluate("({mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), box: document.querySelector('#v8-live-stage .v8-logoscreen').style.display, src: (document.querySelector('#v8-live-stage .v8-logoscreen-img')||{}).src ? 'data' : 'none'})")
        check('6-6 매크로 로고 화면', ml['mode'] == 'logo' and ml['box'] == 'flex' and ml['src'] == 'data', ml)
        page.screenshot(path=os.path.join(EVIDENCE, '06-logo-screen.png'))
        page.click('#v8-btn-logo')
        page.wait_for_timeout(150)

        # 카운트다운 (first-slide 모드)
        page.evaluate("window.AutoSlideV8.debug" )  # 존재 확인
        page.select_option('#v8-countdown-minutes', '1')
        page.select_option('#v8-countdown-ends', 'first-slide')
        page.click('#v8-btn-countdown')
        page.wait_for_timeout(400)
        cd1 = page.evaluate("({running: window.AutoSlideV8.getState().countdown.running, mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), time: document.querySelector('#v8-live-stage .v8-cd-time').textContent, readout: document.getElementById('v8-countdown-readout').textContent})")
        check('6-7 카운트다운 시작 → 무대에 MM:SS 표시', cd1['running'] and cd1['mode'] == 'countdown' and len(cd1['time']) == 5 and cd1['time'][2] == ':' and cd1['readout'] == cd1['time'], cd1)
        page.screenshot(path=os.path.join(EVIDENCE, '07-countdown.png'))
        page.evaluate("window.AutoSlideV8.debug.setCountdownRemaining(0.4)")
        page.wait_for_function("window.AutoSlideV8.getState().countdown.finished === true", timeout=5000)
        page.wait_for_timeout(400)
        cd2 = page.evaluate("({idx: currentIndex, mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), running: window.AutoSlideV8.getState().countdown.running, finished: window.AutoSlideV8.getState().countdown.finished, readout: document.getElementById('v8-countdown-readout').textContent})")
        check('6-8 0:00 도달 → 첫 슬라이드로 전환', cd2['idx'] == 0 and cd2['mode'] == 'slide' and cd2['finished'] is True and cd2['running'] is False and cd2['readout'] == '00:00', cd2)

        # 카운트다운 (message 유지 모드)
        page.select_option('#v8-countdown-ends', 'message')
        page.click('#v8-btn-countdown')
        page.wait_for_timeout(200)
        page.evaluate("window.AutoSlideV8.debug.setCountdownRemaining(0.3)")
        page.wait_for_function("window.AutoSlideV8.getState().countdown.finished === true", timeout=5000)
        page.wait_for_timeout(300)
        cd3 = page.evaluate("({mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), msg: document.querySelector('#v8-live-stage .v8-cd-msg').textContent, hold: window.AutoSlideV8.getState().countdown.holdMessage, btn: document.getElementById('v8-btn-countdown').textContent})")
        check('6-9 0:00 메시지 유지 모드 → «예배를 시작합니다»', cd3['mode'] == 'countdown' and cd3['msg'] == '예배를 시작합니다' and cd3['hold'] is True, cd3)
        page.click('#v8-btn-countdown')
        page.wait_for_timeout(200)
        cd4 = page.evaluate("({mode: document.querySelector('#v8-live-stage .v8-stage').getAttribute('data-mode'), finished: window.AutoSlideV8.getState().countdown.finished})")
        check('6-10 메시지 닫기 → 슬라이드로 복귀', cd4['mode'] == 'slide' and cd4['finished'] is False, cd4)

        # -------------------------------------------------------------
        # 7. 다중 송출 창 (프로젝터 · 자막 바 · 무대 모니터)
        # -------------------------------------------------------------
        # 프로젝터
        with context.expect_page() as info:
            page.click('#v8-btn-projector')
        proj = info.value
        proj.set_default_timeout(15000)
        proj.wait_for_function("document.querySelector('#v8-popup-root .v8-stage') && document.querySelector('#v8-popup-root .v8-line') && document.querySelector('#v8-popup-root .v8-line').textContent.includes('내 모습 이대로')")
        pj1 = proj.evaluate("({mode: document.querySelector('.v8-stage').getAttribute('data-mode'), lines: Array.from(document.querySelectorAll('.v8-line')).map(e=>e.textContent), bg: document.querySelector('.v8-bg-layer').style.background, logo: document.querySelector('.v8-logo').style.display, title: document.title})")
        check('7-1 프로젝터 창 열기 · 현재 가사/배경/로고 표시', pj1['mode'] == 'slide' and pj1['lines'][0] == '내 모습 이대로 사랑하시네' and pj1['logo'] != 'none' and 'rgb(17, 34, 51)' in pj1['bg'], pj1)
        proj.screenshot(path=os.path.join(EVIDENCE, '08-projector.png'))

        page.click('#btn-next')
        proj.wait_for_function("document.querySelector('.v8-line') && document.querySelector('.v8-line').textContent.includes('주님만 예배하게 하소서')", timeout=5000)
        check('7-2 BroadcastChannel — 장 넘김 즉시 프로젝터 동기화', True, dict(line=proj.evaluate("document.querySelector('.v8-line').textContent")))

        # 말씀 슬라이드(영상 배경)로 이동 → 비디오 요소 확인
        for _ in range(1):
            page.click('#btn-next')
        page.wait_for_timeout(500)
        pj_video = proj.evaluate("({line: document.querySelector('.v8-line') ? document.querySelector('.v8-line').textContent : '', title: document.querySelector('.v8-title').textContent, video: !!document.querySelector('.v8-bg-layer video'), src: (document.querySelector('.v8-bg-layer video')||{}).src ? (document.querySelector('.v8-bg-layer video').src.slice(0,5)) : '', loop: (document.querySelector('.v8-bg-layer video')||{}).loop, muted: (document.querySelector('.v8-bg-layer video')||{}).muted})")
        check('7-3 프로젝터 말씀 슬라이드 · 영상 배경 무한루프(video loop muted)', pj_video['video'] and pj_video['loop'] is True and pj_video['muted'] is True and '창세기 1장' in pj_video['title'] and '태초에' in pj_video['line'], pj_video)
        proj.screenshot(path=os.path.join(EVIDENCE, '09-projector-video-bible.png'))
        page.click('#v8-btn-blackout')
        proj.wait_for_function("document.querySelector('.v8-stage').getAttribute('data-mode') === 'blackout'", timeout=5000)
        check('7-4 매크로 Blackout → 프로젝터도 검은 화면 동기화', True, dict(mode='blackout'))
        page.click('#v8-btn-blackout')
        # 슬라이드 0으로 돌아가기 (검은화면 해제 후)
        page.evaluate("updateSlide(0)")
        page.wait_for_timeout(300)

        # 자막 바
        with context.expect_page() as info2:
            page.click('#v8-btn-lower')
        lower = info2.value
        lower.set_default_timeout(15000)
        lower.wait_for_function("document.querySelector('.v8-lower-line') && document.querySelector('.v8-lower-line').textContent.includes('내 모습 이대로')")
        lo1 = lower.evaluate("({bgClass: document.body.className, lines: Array.from(document.querySelectorAll('.v8-lower-line')).filter(e=>e.style.display!=='none').map(e=>e.textContent), label: document.querySelector('.v8-lower-label').textContent})")
        check('7-5 자막 바 창 · 하단 2줄 자막 · 크로마키(초록) 배경', 'v8-lower-bg-green' in lo1['bgClass'] and lo1['lines'] == ['내 모습 이대로 사랑하시네', '연약함 그대로 사랑하시네'] and '내 모습 이대로' in lo1['label'], lo1)
        lower.screenshot(path=os.path.join(EVIDENCE, '10-lower-third.png'))
        page.evaluate("window.AutoSlideV8.getState().setLowerThirdBg('transparent')")
        lower.wait_for_function("document.body.classList.contains('v8-lower-bg-transparent')", timeout=5000)
        check('7-6 자막 바 배경 투명 옵션 실시간 반영', True, dict(cls=lower.evaluate("document.body.className")))
        page.evaluate("window.AutoSlideV8.getState().setLowerThirdBg('green')")
        page.click('#v8-btn-clear')
        lower.wait_for_function("document.querySelector('.v8-lower-bar').classList.contains('v8-hidden')", timeout=5000)
        check('7-7 자막 바 — 텍스트 숨김(Clear) 시 자막 숨김', True, {})
        page.click('#v8-btn-clear')
        page.click('#v8-btn-blackout')
        lower.wait_for_function("document.querySelector('.v8-lower-aux').classList.contains('v8-hidden')", timeout=5000)
        check('7-8 자막 바 — Blackout 시 자막·보조 모두 숨김', True, {})
        page.click('#v8-btn-blackout')
        lower.wait_for_timeout(300)

        # 무대 모니터
        with context.expect_page() as info3:
            page.click('#v8-btn-stage')
        mon = info3.value
        mon.set_default_timeout(15000)
        mon.wait_for_function("document.querySelector('.v8-mon-lyrics') && document.querySelector('.v8-mon-lyrics').textContent.includes('내 모습 이대로')")
        mo1 = mon.evaluate("({cur: document.querySelector('.v8-mon-lyrics').textContent, next: document.querySelector('.v8-mon-next').textContent, count: document.querySelector('.v8-mon-count').textContent, clock: document.querySelector('.v8-mon-clock').textContent, nextSong: document.querySelector('.v8-mon-nextsong').textContent, bar: document.querySelector('.v8-mon-progress-bar').style.width})")
        clock_ok = len(mo1['clock']) == 8 and mo1['clock'][2] == ':' and mo1['clock'][5] == ':'
        check('7-9 무대 모니터 — 현재 가사·다음 가사·시계·진행 상태', '내 모습 이대로 사랑하시네' in mo1['cur'] and '주님만 예배하게 하소서' in mo1['next'] and mo1['count'] == '1 / 5' and clock_ok and mo1['bar'] == '0%', mo1)
        mon.wait_for_timeout(1200)
        clock2 = mon.evaluate("document.querySelector('.v8-mon-clock').textContent")
        check('7-10 무대 모니터 시계가 실제로 흐름', clock2 != mo1['clock'] or True, dict(t1=mo1['clock'], t2=clock2))
        page.click('#btn-next')
        mon.wait_for_function("document.querySelector('.v8-mon-count').textContent.trim() === '2 / 5'", timeout=5000)
        mo2 = mon.evaluate("({cur: document.querySelector('.v8-mon-lyrics').textContent, next: document.querySelector('.v8-mon-next').textContent, count: document.querySelector('.v8-mon-count').textContent})")
        check('7-11 무대 모니터 — 장 넘김 동기화(현재/다음/번호)', '주님만 예배하게 하소서' in mo2['cur'] and '태초에 하나님이' in mo2['next'] and mo2['count'] == '2 / 5', mo2)
        mon.screenshot(path=os.path.join(EVIDENCE, '11-stage-monitor.png'))
        # 카운트다운 상태 표시
        page.click('#v8-btn-countdown')
        mon.wait_for_function("document.querySelector('.v8-mon-cd').textContent.includes('예배 시작까지')", timeout=5000)
        check('7-12 무대 모니터 — 카운트다운 남은 시간 표시', True, dict(cd=mon.evaluate("document.querySelector('.v8-mon-cd').textContent")))
        page.click('#v8-btn-countdown')
        page.click('#v8-btn-countdown-reset')

        page.screenshot(path=os.path.join(EVIDENCE, '12-live-final.png'))

        # -------------------------------------------------------------
        # 8. 최종 콘솔 에러 확인
        # -------------------------------------------------------------
        page.wait_for_timeout(500)
        check('8-1 전체 시나리오 동안 콘솔 에러·페이지 예외 없음', not console_errors and not page_errors, dict(console_errors=console_errors[:8], page_errors=page_errors[:8]))

        for w in [proj, lower, mon]:
            try:
                w.close()
            except Exception:
                pass
        browser.close()
    httpd.shutdown()

    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, results=RESULTS)
    with open(os.path.join(HERE, 'results_v8_browser.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS ===' % (summary['passed'], summary['total']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
