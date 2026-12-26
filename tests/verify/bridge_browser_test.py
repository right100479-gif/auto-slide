#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE STUDIO 연동 — 실제 웹앱(Playwright · headless Chromium) 통합 검증

가짜 THE STUDIO(메인 API · 리모컨) + 진짜 브리지(bridge/the_studio_bridge.py)를 띄우고,
auto-slide 웹앱을 브라우저로 열어 다음을 실제로 확인합니다.

- 🔌 THE STUDIO 연동 탭 · 배지 · 브리지 URL/PIN 입력
- 잘못된 PIN → 오류 안내, 올바른 PIN → 리모컨 연결(🟢)
- [연결 및 슬라이드 가져오기] → 곡/가사/절/빈 슬라이드 제외 → auto-slide slidesData 반영 + 분류(키워드·끝가사)
- 라이브 송출 · [실시간 연동 송출 ON] → 다음/이전/자동 넘김(commitAdvance) → 브리지 /remote/command → THE STUDIO에 goto 도착
- 중복 goto 방지 · 송출 OFF 시 명령 없음
- 자동 동기화 → THE STUDIO 수정 감지 → 재반영(현재 장 유지 · 재반영 중 명령 폭주 없음)
- 리모컨 테스트 버튼 → next/prev 전달

    python3 bridge_browser_test.py
"""
import functools
import http.server
import json
import os
import socketserver
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORKSPACE = os.path.dirname(os.path.dirname(ROOT))
EVIDENCE = os.path.join(os.path.dirname(ROOT), 'auto-slide-v8-evidence')
sys.path.insert(0, HERE)

_pw_browsers = os.path.join(WORKSPACE, '.pw-browsers')
_pw_libs = os.path.join(WORKSPACE, '.pw-libs', 'usr', 'lib', 'x86_64-linux-gnu')
if os.path.isdir(_pw_browsers) and 'PLAYWRIGHT_BROWSERS_PATH' not in os.environ:
    os.environ['PLAYWRIGHT_BROWSERS_PATH'] = _pw_browsers
if os.path.isdir(_pw_libs):
    os.environ['LD_LIBRARY_PATH'] = _pw_libs + ':' + os.path.join(WORKSPACE, '.pw-libs', 'lib', 'x86_64-linux-gnu') + ':' + os.environ.get('LD_LIBRARY_PATH', '')

from playwright.sync_api import sync_playwright  # noqa: E402

import bridge_test as bt  # noqa: E402  (가짜 THE STUDIO · 브리지 실행기 재사용)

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


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def cmds(studio):
    with studio.lock:
        return [{'cmd': c['cmd'], 'index': c['index']} for c in studio.commands]


def wait_cmd_count(studio, n, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if len(cmds(studio)) >= n:
            return True
        time.sleep(0.05)
    return False


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix='studio-bridge-browser-')
    wsfile = os.path.join(tmpdir, 'wps-workspace.json')
    with open(wsfile, 'w', encoding='utf-8') as f:
        json.dump(bt.sample_workspace(), f, ensure_ascii=False, indent=2)

    studio = bt.MockStudio()
    studio.start()
    # 실제 기본 포트(47625)가 비어 있으면 기본 포트로, 아니면 빈 포트로 브리지를 띄운다.
    import socket

    def port_free(n):
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # TIME_WAIT은 브리지(allow_reuse_address)처럼 허용
        try:
            s.bind(('127.0.0.1', n))
            return True
        except OSError:
            return False
        finally:
            s.close()

    bridge_port = 47625 if port_free(47625) else bt.free_port()

    # 테스트 페이지는 http://127.0.0.1:<빈 포트> 에서 열리므로, 이 Origin만 브리지에 명시적으로 허용합니다(v7.9 Origin 검사).
    httpd = ThreadingServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=ROOT))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    URL = 'http://127.0.0.1:%d/index.html' % port

    proc, bridge_url = bt.start_bridge(bridge_port, studio.main_port, wsfile, extra_args=['--allow-origin', 'http://127.0.0.1:%d' % port])
    console_errors, page_errors = [], []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=['--autoplay-policy=no-user-gesture-required'])
            context = browser.new_context(viewport={'width': 1440, 'height': 900})
            page = context.new_page()
            page.set_default_timeout(20000)
            def on_console(m):
                if m.type != 'error':
                    return
                # 기본 포트(47625)에 브리지가 없을 때 첫 폴링의 연결 거부는 테스트 환경상 정상
                if bridge_port != 47625 and 'ERR_CONNECTION_REFUSED' in m.text:
                    return
                # 일부러 만든 실패 응답(틀린 PIN 401 · 토큰 만료 409)은 브라우저가 네트워크 로그로 남김
                if 'Failed to load resource: the server responded with a status of ' in m.text and any(('status of ' + c) in m.text for c in ('401', '409', '429')):
                    return
                console_errors.append(m.text)

            page.on('console', on_console)
            page.on('pageerror', lambda e: page_errors.append(str(e)))

            # ---------------------------------------------------------
            # 1. 로드 · 연동 탭 · 초기 배지
            # ---------------------------------------------------------
            page.goto(URL, wait_until='load')
            page.wait_for_function("window.AutoSlideV8 && window.AutoSlideV8.version === '8.0.0' && window.AutoSlideV8Bridge")
            check('1-1 페이지 로드 · bridge 모듈 로드 · 콘솔 에러 없음', not console_errors and not page_errors, dict(console=console_errors[:5], page_errors=page_errors[:5]))
            check('1-2 기본 브리지 URL · 탭 버튼 존재', page.input_value('#v8-bridge-url') == 'http://127.0.0.1:47625' and page.is_visible('#v8-tab-bridge'), {})
            page.click('#v8-tab-bridge')
            page.wait_for_selector('[data-v8-panel="bridge"]:not(.hidden)')
            page.wait_for_function("document.getElementById('v8-bridge-badge').textContent.includes('브리지 연결됨')", timeout=8000)
            badge0 = page.evaluate("({b: document.getElementById('v8-bridge-badge').textContent, cls: document.getElementById('v8-bridge-badge').className, s: document.getElementById('v8-bridge-status').textContent})")
            check('1-3 연동 탭 열림 · 브리지 상태 폴링 → 🟠 브리지 연결됨(리모컨 미연결)', '브리지 연결됨' in badge0['b'] and '리모컨 미연결' in badge0['b'] and 'warn' in badge0['cls']
                  and 'THE STUDIO 실행 중' in badge0['s'] and '작업 API 정상' in badge0['s'], badge0)
            page.screenshot(path=os.path.join(EVIDENCE, 'bridge-01-panel.png'))

            # ---------------------------------------------------------
            # 2. 잘못된 PIN → 안내 · 슬라이드는 가져옴(리모컨은 미연결)
            # ---------------------------------------------------------
            page.fill('#v8-bridge-url', bridge_url)
            page.fill('#v8-bridge-pin', '0000')
            page.click('#v8-bridge-connect')
            page.wait_for_function("window.AutoSlideV8Bridge.getState().bridgeOk === true && slidesData.length === 5", timeout=10000)
            page.wait_for_timeout(400)
            toast = page.evaluate("Array.from(document.querySelectorAll('div')).map(d => d.textContent).find(t => t && t.includes('PIN이 일치하지 않습니다')) || ''")
            st1 = page.evaluate("({remote: window.AutoSlideV8Bridge.getState().remote, output: window.AutoSlideV8Bridge.getState().output, badge: document.getElementById('v8-bridge-badge').textContent})")
            check('2-1 잘못된 PIN → "PIN이 일치하지 않습니다" 안내 · 리모컨 미연결 유지', 'PIN이 일치하지 않습니다' in toast and st1['remote'] is False and '리모컨 미연결' in st1['badge'], dict(toast=toast[:80], st=st1))
            studio.failed = 0

            # ---------------------------------------------------------
            # 3. 올바른 PIN → 연결 · 슬라이드 정규화 반영
            # ---------------------------------------------------------
            page.fill('#v8-bridge-pin', '4821')
            page.click('#v8-bridge-connect')
            page.wait_for_function("window.AutoSlideV8Bridge.getState().remote === true", timeout=10000)
            page.wait_for_function("document.getElementById('v8-bridge-badge').textContent.includes('🟢 연결됨')", timeout=8000)
            badge1 = page.evaluate("({b: document.getElementById('v8-bridge-badge').textContent, cls: document.getElementById('v8-bridge-badge').className, s: document.getElementById('v8-bridge-status').textContent})")
            check('3-1 올바른 PIN → 🟢 연결됨 · 리모컨 포트 표시', '🟢 연결됨' in badge1['b'] and (':' + str(studio.remote_port)) in badge1['b'] and 'ok' in badge1['cls'], badge1)

            sl = page.evaluate("""({
                n: slidesData.length,
                songs: slidesData.map(s => s.songTitle),
                verses: slidesData.map(s => s.verseLabel),
                studio: slidesData.map(s => s.studioIndex),
                texts: slidesData.map(s => s.rawText),
                manual: slidesData.every(s => s.isManual === true),
                files: slidesData.every(s => (s.fileUrl || '').startsWith('data:image/png')),
                kw: slidesData.map(s => (s.keywordsSet ? s.keywordsSet.size : 0)),
                ends: slidesData.map(s => (s.endingTriggers || []).length),
                cards: document.querySelectorAll('#review-area > div').length,
                drop: document.getElementById('drop-zone').className.includes('rounded-xl'),
                counter: document.getElementById('page-counter').textContent
            })""")
            ok3 = (sl['n'] == 5 and sl['songs'] == ['주 품에 품으소서', '주 품에 품으소서', '주 품에 품으소서', '사도신경', '시편 23편']
                   and sl['verses'] == ['1절', '1절', '후렴', '신앙고백', '1']
                   and sl['studio'] == [1, 2, 3, 4, 5]
                   and '주 품에 품으소서\n능력의 팔로 덮으소서' in sl['texts'][0] and '전능하신 아버지 하나님' in sl['texts'][3]
                   and sl['manual'] and sl['files'] and min(sl['kw']) > 3 and min(sl['ends']) > 0 and sl['cards'] == 5 and sl['drop'])
            check('3-2 슬라이드 5장 반영(빈 슬라이드 index 0 제외) · 곡/절/가사/isManual/이미지', ok3, sl)
            check('3-3 THE STUDIO 송출 번호(studioIndex 1~5) 보존 · v7.7 가사 분류(키워드·끝가사) 완료', sl['studio'] == [1, 2, 3, 4, 5] and min(sl['kw']) > 3 and min(sl['ends']) > 0, dict(studio=sl['studio'], kw=sl['kw'], ends=sl['ends']))
            check('3-4 상태문 — 가져온 예배 이름·장수', '가져온 예배: 주일예배 (5장)' in page.text_content('#v8-bridge-status'), page.text_content('#v8-bridge-status'))
            check('3-5 연결 중에는 THE STUDIO로 명령을 보내지 않음(송출 OFF)', len(cmds(studio)) == 0, cmds(studio))
            page.screenshot(path=os.path.join(EVIDENCE, 'bridge-02-imported.png'))

            # ---------------------------------------------------------
            # 4. 라이브 송출 시작 → 연동 송출 ON → 현재 장 goto
            # ---------------------------------------------------------
            page.click('#btn-launch')
            page.wait_for_function("document.getElementById('live-screen').style.display === 'flex'", timeout=8000)
            page.wait_for_function("document.getElementById('page-counter').textContent.trim() === '1 / 5'", timeout=5000)
            check('4-1 라이브 송출 시작(1 / 5) · v8 무대 표시', page.is_visible('#v8-live-stage') and page.is_visible('#v8-btn-bridge-toggle'), {})
            page.click('#v8-btn-bridge-toggle')
            page.wait_for_function("window.AutoSlideV8Bridge.getState().output === true", timeout=5000)
            got = wait_cmd_count(studio, 1)
            page.wait_for_timeout(300)
            check('4-2 연동 송출 ON → 현재 장(THE STUDIO index 1) goto 전달', got and cmds(studio)[-1] == {'cmd': 'goto', 'index': 1}, cmds(studio))
            lb = page.evaluate("({t: document.getElementById('v8-bridge-live-badge').textContent, btn: document.getElementById('v8-btn-bridge-toggle').textContent, on: document.getElementById('v8-btn-bridge-toggle').classList.contains('is-active'), ot: document.getElementById('v8-bridge-output-toggle').checked})")
            check('4-3 라이브 툴바 배지·버튼 상태(송출 ON)', '송출 ON' in lb['t'] and 'ON' in lb['btn'] and lb['on'] and lb['ot'], lb)

            # ---------------------------------------------------------
            # 5. 수동 다음/이전 → goto 2/3/2
            # ---------------------------------------------------------
            page.click('#btn-next')
            wait_cmd_count(studio, 2)
            page.wait_for_timeout(250)
            check('5-1 [다음] → goto 2', cmds(studio)[-1] == {'cmd': 'goto', 'index': 2} and len(cmds(studio)) == 2, cmds(studio))
            page.click('#btn-next')
            wait_cmd_count(studio, 3)
            page.wait_for_timeout(250)
            check('5-2 [다음] → goto 3', cmds(studio)[-1] == {'cmd': 'goto', 'index': 3} and len(cmds(studio)) == 3, cmds(studio))
            page.click('#btn-prev')
            wait_cmd_count(studio, 4)
            page.wait_for_timeout(250)
            check('5-3 [이전] → goto 2', cmds(studio)[-1] == {'cmd': 'goto', 'index': 2} and len(cmds(studio)) == 4, cmds(studio))

            # ---------------------------------------------------------
            # 6. 자동 넘김 경로(박자/가사가 쓰는 commitAdvance) → goto
            # ---------------------------------------------------------
            page.evaluate("commitAdvance('테스트 자동 넘김', false)")
            wait_cmd_count(studio, 5)
            page.wait_for_timeout(300)
            c = cmds(studio)
            check('6-1 commitAdvance(자동 넘김) → THE STUDIO goto 3 · 중복 없음', len(c) == 5 and c[-1] == {'cmd': 'goto', 'index': 3}, c)

            # 같은 장에서 updateSlide가 다시 불려도 짧은 시간 안에 중복 전송하지 않음
            page.evaluate("updateSlide(2)")
            page.wait_for_timeout(400)
            check('6-2 같은 장 재호출 → 중복 goto 없음(무한 루프/연타 방지)', len(cmds(studio)) == 5, cmds(studio))

            # ---------------------------------------------------------
            # 7. 자동 동기화 — THE STUDIO 수정 → 재반영(현재 장 유지)
            # ---------------------------------------------------------
            page.evaluate("document.getElementById('btn-edit-back').click()")
            page.wait_for_timeout(300)
            page.click('#v8-tab-bridge')
            page.check('#v8-bridge-autosync-toggle')
            page.wait_for_timeout(200)
            check('7-0 자동 동기화 토글(UI) ON · 상태 저장', page.evaluate("window.AutoSlideV8Bridge.getState().autoSync === true && JSON.parse(localStorage.getItem('praise_master_studio_bridge_cfg_v1')||'{}').autoSync === true"), {})

            n_before_relaunch = len(cmds(studio))
            page.click('#btn-launch')
            page.wait_for_function("document.getElementById('live-screen').style.display === 'flex' && document.getElementById('page-counter').textContent.trim() === '1 / 5'", timeout=8000)
            page.click('#btn-next')
            page.click('#btn-next')
            page.wait_for_function("currentIndex === 2", timeout=5000)
            wait_cmd_count(studio, n_before_relaunch + 3)
            page.wait_for_timeout(300)
            n_before_sync = len(cmds(studio))
            check('7-1 다시 라이브(3 / 5) → 송출 ON 유지 · goto 1·2·3 전달', cmds(studio)[-1] == {'cmd': 'goto', 'index': 3} and n_before_sync == n_before_relaunch + 3
                  and cmds(studio)[n_before_relaunch:] == [{'cmd': 'goto', 'index': 1}, {'cmd': 'goto', 'index': 2}, {'cmd': 'goto', 'index': 3}], cmds(studio)[n_before_relaunch:])

            # THE STUDIO 에서 가사 한 장 추가(같은 순서 중간 → 뒤 번호가 하나씩 밀림)
            ws2 = bt.sample_workspace()
            ws2['services'][0]['orders'][2]['slides'].append(
                {'id': 's5b', 'text': '추가된 가사 한 장', 'section': {'label': '2절', 'color': '#06b6d4'}, 'caption': '사도신경', 'displayMode': 'lyrics-only'})
            with studio.lock:
                studio.workspace = ws2
            page.wait_for_function("slidesData.length === 6 && slidesData.some(s => s.rawText === '추가된 가사 한 장')", timeout=12000)
            page.wait_for_timeout(1500)
            sl2 = page.evaluate("({n: slidesData.length, studio: slidesData.map(s => s.studioIndex), texts: slidesData.map(s => s.rawText.slice(0, 12)), cur: currentIndex, counter: document.getElementById('page-counter').textContent, sig: window.AutoSlideV8Bridge.getState().lastSig, live: document.getElementById('live-screen').style.display})")
            c2 = cmds(studio)
            check('7-2 자동 동기화 — 변경 감지 후 6장으로 재반영 · THE STUDIO 번호 재매핑', sl2['n'] == 6 and '추가된 가사 한 장' in sl2['texts'][4] and sl2['studio'] == [1, 2, 3, 4, 5, 6] and sl2['live'] == 'flex', sl2)
            check('7-3 재반영 뒤에도 현재 장 유지(3 / 6 · 폭풍 가운데)', sl2['cur'] == 2 and sl2['counter'].strip() == '3 / 6' and sl2['texts'][2].startswith('폭풍 가운데'), sl2)
            check('7-4 재반영 중 명령 폭주 없음 — 정렬용 goto 3 한 번만 추가', len(c2) == n_before_sync + 1 and c2[-1] == {'cmd': 'goto', 'index': 3}, c2)
            page.evaluate("window.AutoSlideV8Bridge.setAutoSync(false)")

            # ---------------------------------------------------------
            # 8. 리모컨 테스트 버튼(next/prev) — 슬라이드 이동과 무관하게 전달
            # ---------------------------------------------------------
            n_before = len(cmds(studio))
            page.evaluate("window.AutoSlideV8Bridge.testRemote('next')")
            wait_cmd_count(studio, n_before + 1)
            page.wait_for_timeout(200)
            check('8-1 리모컨 테스트 next → THE STUDIO로 next 전달', cmds(studio)[-1] == {'cmd': 'next', 'index': None}, cmds(studio)[-2:])
            page.evaluate("window.AutoSlideV8Bridge.testRemote('prev')")
            wait_cmd_count(studio, n_before + 2)
            page.wait_for_timeout(200)
            check('8-2 리모컨 테스트 prev → THE STUDIO로 prev 전달', cmds(studio)[-1] == {'cmd': 'prev', 'index': None}, cmds(studio)[-2:])

            # ---------------------------------------------------------
            # 9. 송출 OFF → 이동해도 명령 없음
            # ---------------------------------------------------------
            n_off = len(cmds(studio))
            page.evaluate("window.AutoSlideV8Bridge.setOutput(false)")
            page.wait_for_timeout(200)
            page.evaluate("updateSlide(3)")
            page.wait_for_timeout(500)
            check('9-1 송출 OFF → 장 이동해도 명령 없음', len(cmds(studio)) == n_off, cmds(studio)[n_off:])

            # ---------------------------------------------------------
            # 10. 토큰 재발급(만료) → 다음 명령에서 브리지가 재로그인 후 전달
            # ---------------------------------------------------------
            page.evaluate("window.AutoSlideV8Bridge.setOutput(true)")
            page.wait_for_timeout(300)
            studio.rotate_token()
            n_tok = len(cmds(studio))
            page.evaluate("updateSlide(4)")
            wait_cmd_count(studio, n_tok + 1)
            page.wait_for_timeout(300)
            with studio.lock:
                last = studio.commands[-1] if studio.commands else None
            check('10-1 리모컨 토큰 만료 → 브리지 재로그인 후 goto 5 전달', len(cmds(studio)) == n_tok + 1 and last and last['cmd'] == 'goto' and last['index'] == 5 and last['token'] == studio.token,
                  dict(cmds=cmds(studio)[n_tok:], token_ok=bool(last and last['token'] == studio.token)))

            # ---------------------------------------------------------
            # 11. 연결 끊김(PIN 변경) → 배지/송출 해제 안내
            # ---------------------------------------------------------
            studio.change_pin('7777')
            n_cut = len(cmds(studio))
            page.evaluate("updateSlide(5)")
            page.wait_for_function("window.AutoSlideV8Bridge.getState().remote === false", timeout=5000)
            page.wait_for_timeout(400)
            st_cut = page.evaluate("({out: window.AutoSlideV8Bridge.getState().output, remote: window.AutoSlideV8Bridge.getState().remote, badge: document.getElementById('v8-bridge-badge').textContent, toast: Array.from(document.querySelectorAll('div')).map(d => d.textContent).filter(t => t && t.includes('리모컨')).slice(-3)})")
            check('11-1 PIN 변경으로 재로그인 실패 → 리모컨 해제 · 송출 OFF · 🟠 배지', st_cut['remote'] is False and st_cut['out'] is False and '리모컨 미연결' in st_cut['badge'], st_cut)

            # 다시 새 PIN 으로 연결 복구
            page.evaluate("document.getElementById('btn-edit-back') && document.getElementById('btn-edit-back').click()")
            page.wait_for_timeout(300)
            page.fill('#v8-bridge-pin', '7777')
            page.click('#v8-bridge-connect')
            page.wait_for_function("window.AutoSlideV8Bridge.getState().remote === true", timeout=8000)
            check('11-2 새 PIN(7777)으로 다시 연결 복구', page.evaluate("window.AutoSlideV8Bridge.getState().remote") is True and (':' + str(studio.remote_port)) in page.text_content('#v8-bridge-badge'), page.text_content('#v8-bridge-badge'))

            page.screenshot(path=os.path.join(EVIDENCE, 'bridge-03-live.png'))
            page.wait_for_timeout(500)
            check('12-1 전체 시나리오 동안 콘솔 에러·페이지 예외 없음', not console_errors and not page_errors, dict(console_errors=console_errors[:8], page_errors=page_errors[:8]))

            browser.close()
    except Exception:
        traceback.print_exc()
        check('예외 없이 시나리오 완료', False, dict(error=traceback.format_exc().splitlines()[-1]))
        try:
            check('예외 시점 콘솔/페이지 에러', not console_errors and not page_errors, dict(console_errors=console_errors[:8], page_errors=page_errors[:8]))
        except Exception:
            pass
    finally:
        try:
            proc.kill(); proc.wait(timeout=5)
        except Exception:
            pass
        studio.stop()
        httpd.shutdown()
        try:
            os.remove(wsfile); os.rmdir(tmpdir)
        except Exception:
            pass

    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, results=RESULTS)
    with open(os.path.join(HERE, 'results_bridge_browser.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS ===' % (summary['passed'], summary['total']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
