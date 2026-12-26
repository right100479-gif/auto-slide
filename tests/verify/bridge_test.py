#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE STUDIO <-> AutoSlide 연동 브리지 검증 (실제 HTTP 호출 · 표준 라이브러리만)

가짜 THE STUDIO 서버(메인 API 47615 · 리모컨 47616)와 임시 wps-workspace.json 을 띄우고
bridge/the_studio_bridge.py 를 하위 프로세스로 실행해 다음을 실제 HTTP 로 확인합니다.

- CORS · Private Network Access 헤더(모든 응답 + OPTIONS preflight)
- /status : 브리지 · THE STUDIO 실행 여부 · 작업 파일 · 리모컨 상태
- /workspace : THE STUDIO /api/workspace 및 파일 폴백 → auto-slide 용 정규화(곡 · 가사 · index)
- /remote/connect : PIN 로그인 · 포트 자동 탐색 · 오답/잠금 처리
- /remote/command : next/goto/blackout 등 전달 · 토큰 만료 재로그인 · 연결 끊김 처리
- Origin 허용 목록(GitHub Pages · 로컬 · 파일만)

    python3 bridge_test.py
"""
import hmac
import hashlib
import http.server
import json
import os
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BRIDGE_DIR = os.path.join(ROOT, 'bridge')
BRIDGE_PY = os.path.join(BRIDGE_DIR, 'the_studio_bridge.py')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'build-bridge.yml')
BAT = os.path.join(BRIDGE_DIR, 'THE_STUDIO_자동넘김_브리지.bat')

RESULTS = []
FAILS = []
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DEFAULT_ORIGIN = 'https://right100479-gif.github.io'
SESSION_TOKEN = None   # start_bridge() 가 POST /session 으로 받아 둔 세션 토큰


def check(name, ok, detail=None):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail))
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False)[:600])
    if not ok:
        FAILS.append(name)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def req(url, method='GET', body=None, headers=None, timeout=5.0, auth=True):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    hdrs = {'Accept': 'application/json'}
    if data is not None:
        hdrs['Content-Type'] = 'application/json'
    if auth:
        hdrs['Origin'] = DEFAULT_ORIGIN
        if SESSION_TOKEN:
            hdrs['X-Bridge-Token'] = SESSION_TOKEN
    if headers:
        for k, v in headers.items():
            if v is None:
                # 같은 이름(대소문자 무시)의 기본 헤더를 지웁니다(Origin·토큰 없음 시험용).
                for hk in list(hdrs.keys()):
                    if hk.lower() == k.lower():
                        del hdrs[hk]
            else:
                hdrs[k] = v
    r = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with OPENER.open(r, timeout=timeout) as res:
            raw = res.read()
            try:
                obj = json.loads(raw.decode('utf-8'))
            except Exception:
                obj = None
            return res.status, dict(res.headers), obj
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            obj = json.loads(raw.decode('utf-8'))
        except Exception:
            obj = None
        return e.code, dict(e.headers), obj


# ---------------------------------------------------------------------------
# 가짜 THE STUDIO
# ---------------------------------------------------------------------------
def sample_workspace():
    return {
        'exists': True,
        'updatedAt': '2026-12-19T10:00:00.000Z',
        'selectedServiceId': 'svc-sunday',
        'churchLogo': {'enabled': False},
        'services': [
            {
                'id': 'svc-sunday', 'name': '주일예배',
                'orders': [
                    {'id': 'ord-div-1', 'type': 'divider', 'title': '경배와 찬양', 'slides': []},
                    {'id': 'ord-1', 'type': 'item', 'title': '입례 찬송 · 주 품에 품으소서', 'slides': [
                        {'id': 's1', 'text': '', 'caption': '주 품에 품으소서', 'showCaption': False, 'displayMode': 'lyrics-only', 'bgMode': 'cue'},
                        {'id': 's2', 'text': '주 품에 품으소서\n능력의 팔로 덮으소서', 'section': {'label': '1절', 'color': '#3b82f6'}, 'caption': '주 품에 품으소서', 'displayMode': 'lyrics-only'},
                        {'id': 's3', 'text': '거친 파도 날 향해 와도\n주와 함께 날아오르리', 'section': {'label': '1절', 'color': '#3b82f6'}, 'caption': '주 품에 품으소서', 'displayMode': 'lyrics-only'},
                        {'id': 's4', 'text': '폭풍 가운데 나의 영혼\n잠잠하게 주를 보리라', 'section': {'label': '후렴', 'color': '#ef4444'}, 'caption': '주 품에 품으소서', 'displayMode': 'lyrics-only'},
                    ]},
                    {'id': 'ord-2', 'type': 'item', 'title': '신앙고백 (사도신경)', 'slides': [
                        {'id': 's5', 'text': '전능하신 아버지 하나님\n천지를 지으신 분', 'section': {'label': '신앙고백', 'color': '#94a3b8'}, 'caption': '사도신경', 'displayMode': 'lyrics-only'},
                    ]},
                    {'id': 'ord-div-2', 'type': 'divider', 'title': '말씀과 기도', 'slides': []},
                    {'id': 'ord-3', 'type': 'item', 'title': '말씀 봉독 · 시편 23편', 'slides': [
                        {'id': 's6', 'text': '1 여호와는 나의 목자시니\n2 내게 부족함이 없으리로다', 'caption': '시편 23편', 'bibleLayout': {'headerText': '시편 23편', 'verseNumber': '1'}, 'displayMode': 'lyrics-only'},
                    ]},
                    {'id': 'ord-4', 'type': 'item', 'title': '설교', 'slides': []},
                ],
            },
            {
                'id': 'svc-wed', 'name': '수요예배',
                'orders': [
                    {'id': 'w1', 'type': 'item', 'title': '찬양 · 은혜로다', 'slides': [
                        {'id': 'ws1', 'text': '시작된 우리들의 연약함 속에\n하나님의 은혜가 흘러 넘치네', 'caption': '은혜로다', 'displayMode': 'lyrics-only'},
                        {'id': 'ws2', 'text': '은혜로다 주님의 은혜', 'caption': '은혜로다', 'displayMode': 'lyrics-only'},
                    ]},
                ],
            },
        ],
    }


class MockStudio(object):
    """THE STUDIO 메인 API(47615) + 리모컨(47616~47620) 가짜 서버."""

    def __init__(self):
        self.lock = threading.Lock()
        self.workspace = sample_workspace()
        self.api_down = False
        self.pin = '4821'
        self.salt = 'test-salt'
        self.token = self._token()
        self.commands = []
        self.main_requests = []
        self.failed = 0
        self.locked_until = 0
        self.main = None
        self.remote = None
        self.main_port = None
        self.remote_port = None

    def _token(self):
        return hmac.new(self.salt.encode(), self.pin.encode(), hashlib.sha256).hexdigest()[:32]

    def rotate_token(self):
        """리모컨 토큰 재발급(이전 토큰 무효). PIN은 그대로 → 브리지가 재로그인해야 함."""
        with self.lock:
            self.salt = 'test-salt-' + str(time.time())
            self.token = self._token()

    def change_pin(self, pin):
        with self.lock:
            self.pin = pin
            self.salt = 'test-salt-' + str(time.time())
            self.token = self._token()

    def start(self):
        studio = self

        class MainHandler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = self.path.split('?')[0]
                studio.main_requests.append(('GET', path))
                if path == '/api/workspace':
                    if studio.api_down:
                        self._json(500, {'error': 'down'})
                    elif studio.workspace is None:
                        self._json(200, {'exists': False})
                    else:
                        self._json(200, studio.workspace)
                    return
                if path == '/api/remote/info':
                    studio._json = None
                    self._json(200, {
                        'available': True, 'enabled': True, 'running': bool(studio.remote),
                        'port': studio.remote_port or 0, 'pin': studio.pin, 'error': '', 'clients': 0,
                        'urls': [{'name': 'Wi-Fi', 'url': 'http://192.168.0.10:%d/' % (studio.remote_port or 0)}],
                    })
                    return
                self._json(404, {'error': 'not found'})

            def do_POST(self):
                # v7.9: 외부 포트로 지정한 PIN이 THE STUDIO 메인 API로 전송되지 않는지 기록합니다.
                path = self.path.split('?')[0]
                studio.main_requests.append(('POST', path))
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                except Exception:
                    n = 0
                if n > 0:
                    self.rfile.read(n)
                self._json(404, {'error': 'not found'})

        class RemoteHandler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                except Exception:
                    n = 0
                raw = self.rfile.read(n) if n > 0 else b'{}'
                try:
                    return json.loads(raw.decode('utf-8') or '{}')
                except Exception:
                    return None

            def _authed(self):
                url = self.path.split('?', 1)[1] if '?' in self.path else ''
                t = ''
                for part in url.split('&'):
                    if part.startswith('t='):
                        t = part[2:]
                tok = t or self.headers.get('x-remote-token') or ''
                with studio.lock:
                    return tok == studio.token

            def do_GET(self):
                path = self.path.split('?')[0]
                if path == '/api/remote/check':
                    ok = self._authed()
                    self._json(200 if ok else 401, {'ok': ok})
                    return
                self._json(404, {'error': 'not found'})

            def do_POST(self):
                path = self.path.split('?')[0]
                if path == '/api/remote/login':
                    body = self._body() or {}
                    with studio.lock:
                        if studio.locked_until > time.time():
                            self._json(429, {'error': 'wait'})
                            return
                        if str(body.get('pin')) == studio.pin:
                            studio.failed = 0
                            self._json(200, {'token': studio.token})
                            return
                        studio.failed += 1
                        if studio.failed >= 5:
                            studio.locked_until = time.time() + 30
                        self._json(401, {'error': 'pin'})
                    return
                if path == '/api/remote/cmd':
                    if not self._authed():
                        self._json(401, {'error': 'auth'})
                        return
                    body = self._body()
                    if not isinstance(body, dict) or body.get('cmd') not in ('next', 'prev', 'goto', 'blackout', 'clear', 'logo', 'output'):
                        self._json(400, {'error': 'cmd'})
                        return
                    with studio.lock:
                        studio.commands.append({'cmd': body.get('cmd'), 'index': body.get('index'), 'token': self.headers.get('x-remote-token')})
                    self._json(200, {'ok': True, 'app': True})
                    return
                self._json(404, {'error': 'not found'})

        class Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        # 메인 API: 47615 우선(사용 중이면 빈 포트)
        try:
            self.main = Srv(('127.0.0.1', 47615), MainHandler)
        except OSError:
            self.main = Srv(('127.0.0.1', 0), MainHandler)
        self.main_port = self.main.server_address[1]
        threading.Thread(target=self.main.serve_forever, daemon=True).start()

        # 리모컨: 47616~47620 중 첫 빈 포트
        self.remote = None
        for port in (47616, 47617, 47618, 47619, 47620):
            try:
                self.remote = Srv(('127.0.0.1', port), RemoteHandler)
                self.remote_port = port
                break
            except OSError:
                continue
        if self.remote is None:
            raise RuntimeError('리모컨용 포트 47616~47620 을 모두 사용 중입니다.')
        threading.Thread(target=self.remote.serve_forever, daemon=True).start()

    def stop(self):
        for s in (self.remote, self.main):
            if s:
                s.shutdown()
                s.server_close()


def start_bridge(port, studio_port, wsfile, extra_args=None):
    """브리지를 띄우고, 허용된 Origin으로 POST /session 세션 토큰을 받아 SESSION_TOKEN 에 둡니다."""
    global SESSION_TOKEN
    env = dict(os.environ)
    env.pop('THE_STUDIO_DATA_DIR', None)
    cmd = [sys.executable, BRIDGE_PY, '--port', str(port), '--studio-port', str(studio_port), '--workspace', wsfile]
    if extra_args:
        cmd.extend(list(extra_args))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
    base = 'http://127.0.0.1:%d' % port
    for _ in range(80):
        try:
            st, _, obj = req(base + '/session', method='POST', body={}, headers={'Origin': DEFAULT_ORIGIN}, timeout=1.0, auth=False)
            if st == 200 and obj and obj.get('token'):
                SESSION_TOKEN = obj['token']
                return proc, base
        except Exception:
            pass
        if proc.poll() is not None:
            out, err = proc.communicate()
            raise RuntimeError('브리지가 바로 종료됨: %s %s' % (out, err))
        time.sleep(0.1)
    proc.kill()
    raise RuntimeError('브리지가 응답하지 않습니다.')


def header_ci(headers, name):
    for k, v in headers.items():
        if k.lower() == name.lower():
            return v
    return None


def check_cors(label, headers, origin=DEFAULT_ORIGIN):
    acao = header_ci(headers, 'Access-Control-Allow-Origin')
    vary = header_ci(headers, 'Vary') or ''
    ok = (acao == origin and acao != '*' and 'Origin' in vary and
          header_ci(headers, 'Access-Control-Allow-Private-Network') == 'true' and
          'POST' in (header_ci(headers, 'Access-Control-Allow-Methods') or '') and
          'Content-Type' in (header_ci(headers, 'Access-Control-Allow-Headers') or '') and
          'X-Bridge-Token' in (header_ci(headers, 'Access-Control-Allow-Headers') or ''))
    check(label, ok, {k: v for k, v in headers.items() if k.lower().startswith('access-control') or k.lower() == 'vary'})


def main():
    global SESSION_TOKEN
    t0 = time.time()
    tmpdir = tempfile.mkdtemp(prefix='studio-bridge-test-')
    wsfile = os.path.join(tmpdir, 'wps-workspace.json')
    with open(wsfile, 'w', encoding='utf-8') as f:
        json.dump(sample_workspace(), f, ensure_ascii=False, indent=2)

    studio = MockStudio()
    studio.start()
    bridge_port = free_port()
    proc, base = start_bridge(bridge_port, studio.main_port, wsfile)
    try:
        # ---- 1. CORS / PNA preflight (v7.9: Origin 반사 · null/임의포트 차단) ----
        st, h, obj = req(base + '/workspace', method='OPTIONS', headers={
            'Origin': 'https://right100479-gif.github.io',
            'Access-Control-Request-Method': 'GET',
            'Access-Control-Request-Private-Network': 'true',
        })
        check('1-1 OPTIONS preflight 204 + 검증된 Origin 반사 CORS/PNA 헤더',
              st == 204 and header_ci(h, 'Access-Control-Allow-Origin') == DEFAULT_ORIGIN
              and header_ci(h, 'Access-Control-Allow-Origin') != '*'
              and 'Origin' in (header_ci(h, 'Vary') or '')
              and header_ci(h, 'Access-Control-Allow-Private-Network') == 'true'
              and 'POST' in (header_ci(h, 'Access-Control-Allow-Methods') or '')
              and 'Content-Type' in (header_ci(h, 'Access-Control-Allow-Headers') or '')
              and 'X-Bridge-Token' in (header_ci(h, 'Access-Control-Allow-Headers') or ''),
              dict(status=st, headers={k: v for k, v in h.items() if k.lower().startswith('access-control') or k.lower() == 'vary'}))
        st, h, obj = req(base + '/status', method='OPTIONS', auth=False)
        check('1-2 OPTIONS preflight(Origin 없음) → 403 · ACAO 없음',
              st == 403 and header_ci(h, 'Access-Control-Allow-Origin') is None,
              dict(status=st, headers={k: v for k, v in h.items() if k.lower().startswith('access-control')}))
        st, h, obj = req(base + '/workspace', method='OPTIONS', headers={'Origin': 'https://evil.example'})
        check('1-3 OPTIONS preflight(허용 안 된 Origin) → 403 · ACAO 없음',
              st == 403 and obj.get('error') == 'origin_not_allowed' and header_ci(h, 'Access-Control-Allow-Origin') is None,
              dict(status=st, obj=obj))
        st, h, obj = req(base + '/workspace', method='OPTIONS', headers={'Origin': 'null'})
        check('1-4 OPTIONS preflight(Origin: null) → 403', st == 403, dict(status=st, obj=obj))
        st, h, obj = req(base + '/workspace', method='OPTIONS', headers={'Origin': 'http://127.0.0.1:8080'})
        check('1-5 OPTIONS preflight(임의 localhost 포트) → 403', st == 403, dict(status=st, obj=obj))

        # ---- 2. /status ----------------------------------------------
        st, h, obj = req(base + '/status', headers={'Origin': 'https://right100479-gif.github.io'})
        check_cors('2-1 /status 응답에 CORS/PNA 헤더', h)
        check('2-2 /status — 브리지 · THE STUDIO 실행/API 확인', st == 200 and obj.get('ok') and obj.get('version') == '1.0.0'
              and obj['studio']['running'] is True and obj['studio']['api'] is True
              and obj['studio']['port'] == studio.main_port and obj['studio'].get('remoteEnabled') is True,
              dict(status=st, studio=obj.get('studio')))
        check('2-3 /status — 작업 파일 경로/수정시각/존재', obj['workspace']['path'] == wsfile and obj['workspace']['exists'] is True
              and obj['workspace']['size'] > 0 and bool(obj['workspace']['mtime']), obj.get('workspace'))
        check('2-4 /status — 리모컨 초기 상태 미연결 · PIN 비노출', obj['remote']['connected'] is False and 'pin' not in json.dumps(obj).lower(), obj.get('remote'))

        # ---- 3. /workspace 정규화 -----------------------------------
        st, h, obj = req(base + '/workspace', headers={'Origin': 'https://right100479-gif.github.io'})
        check_cors('3-1 /workspace 응답에 CORS/PNA 헤더', h)
        songs = obj.get('songs', [])
        slides = obj.get('slides', [])
        check('3-2 /workspace — API 소스 · 선택된 예배', st == 200 and obj.get('ok') and obj.get('source') == 'api'
              and obj['service']['id'] == 'svc-sunday' and obj['service']['name'] == '주일예배'
              and obj['services'] == [{'id': 'svc-sunday', 'name': '주일예배'}, {'id': 'svc-wed', 'name': '수요예배'}],
              dict(source=obj.get('source'), service=obj.get('service'), services=obj.get('services')))
        check('3-3 /workspace — 곡 3개(빈 순서 제외)와 곡 이름/순서', len(songs) == 3
              and [s['title'] for s in songs] == ['주 품에 품으소서', '사도신경', '시편 23편']
              and songs[0]['slideCount'] == 4 and songs[1]['slideCount'] == 1 and songs[2]['slideCount'] == 1
              and songs[0]['orderTitle'] == '입례 찬송 · 주 품에 품으소서', songs)
        check('3-4 /workspace — 슬라이드 6장 · 송출 번호 index 0~5 연속', obj['totalSlides'] == 6 and [s['index'] for s in slides] == [0, 1, 2, 3, 4, 5],
              dict(total=obj.get('totalSlides'), indexes=[s.get('index') for s in slides]))
        check('3-5 /workspace — 가사 텍스트 · 절 표시 · 빈 슬라이드 구분',
              slides[0]['kind'] == 'empty' and slides[0]['hasText'] is False
              and slides[1]['text'] == '주 품에 품으소서\n능력의 팔로 덮으소서' and slides[1]['verseLabel'] == '1절'
              and slides[3]['verseLabel'] == '후렴' and slides[4]['verseLabel'] == '신앙고백' and slides[4]['songTitle'] == '사도신경'
              and slides[5]['kind'] == 'bible' and slides[5]['hasText'] is True
              and obj['textSlides'] == 5 and obj['emptySlides'] == 1,
              [dict(i=s['index'], kind=s['kind'], verse=s['verseLabel'], song=s['songTitle'], text=s['text'][:20]) for s in slides])
        sig1 = obj.get('signature')
        st2, _, obj2 = req(base + '/workspace')
        check('3-6 /workspace — 같은 데이터는 같은 signature', bool(sig1) and len(sig1) == 16 and sig1 == obj2.get('signature'), dict(sig=sig1))

        st, _, obj = req(base + '/workspace?service=svc-wed')
        check('3-7 /workspace?service= — 다른 예배 선택', st == 200 and obj['service']['id'] == 'svc-wed' and obj['totalSlides'] == 2
              and obj['songs'][0]['title'] == '은혜로다', dict(service=obj.get('service'), total=obj.get('totalSlides')))

        # ---- 4. Origin · 세션 인증 검사 (v7.9) -----------------------
        st, _, obj = req(base + '/status', headers={'Origin': 'https://evil.example'})
        check('4-1 허용되지 않은 Origin → 403', st == 403 and obj.get('error') == 'origin_not_allowed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/workspace', method='POST', body={}, headers={'Origin': 'https://evil.example'})
        check('4-2 허용되지 않은 Origin POST → 403', st == 403, dict(status=st))
        st, _, obj = req(base + '/status', headers={'Origin': 'http://127.0.0.1:8080'})
        check('4-3 임의 localhost 포트 Origin → 403 (기본 차단)', st == 403 and obj.get('error') == 'origin_not_allowed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/status', headers={'Origin': 'null'})
        check('4-4 file:// (Origin: null) → 403 차단', st == 403 and obj.get('error') == 'origin_not_allowed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/status', headers={'Origin': None})
        check('4-5 Origin 헤더 없는 요청 → 403 차단', st == 403 and obj.get('error') == 'origin_not_allowed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/status', headers={'X-Bridge-Token': None})
        check('4-6 허용 Origin이라도 세션 토큰 없음 → 401 session_required', st == 401 and obj.get('error') == 'session_required', dict(status=st, obj=obj))
        st, _, obj = req(base + '/status', headers={'X-Bridge-Token': 'wrong-token'})
        check('4-7 잘못된 세션 토큰 → 401 session_required', st == 401 and obj.get('error') == 'session_required', dict(status=st, obj=obj))
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'next'}, headers={'X-Bridge-Token': None})
        check('4-8 세션 토큰 없는 상태 변경 POST(/remote/command) → 401', st == 401 and obj.get('error') == 'session_required', dict(status=st, obj=obj))
        st, _, obj = req(base + '/session', method='POST', body={}, headers={'Origin': 'https://evil.example'}, auth=False)
        check('4-9 /session 발급 — 허용 안 된 Origin → 403', st == 403 and not (isinstance(obj, dict) and obj.get('token')), dict(status=st, obj=obj))
        st, _, obj = req(base + '/session', method='POST', body={}, headers={}, auth=False)
        check('4-10 /session 발급 — Origin 없음 → 403', st == 403 and not (isinstance(obj, dict) and obj.get('token')), dict(status=st, obj=obj))
        st, h, obj = req(base + '/session', method='POST', body={}, headers={'Origin': 'https://right100479-gif.github.io'}, auth=False)
        check('4-11 /session 발급 — 허용 Origin → 200 + 토큰(=SESSION_TOKEN) · Origin 반사',
              st == 200 and obj.get('token') and obj.get('token') == SESSION_TOKEN
              and header_ci(h, 'Access-Control-Allow-Origin') == DEFAULT_ORIGIN,
              dict(status=st, token_len=len(obj.get('token') or '')))
        st, _, obj = req(base + '/status')
        check('4-12 /status 응답에 원격 토큰·세션 토큰 비노출', studio.token not in json.dumps(obj) and SESSION_TOKEN not in json.dumps(obj),
              dict(status=st))

        # --allow-origin 으로 지정한 로컬 Origin만 허용되는지 별도 브리지에서 확인
        saved_token = SESSION_TOKEN
        proc2 = None
        try:
            proc2, base2 = start_bridge(free_port(), studio.main_port, wsfile, extra_args=['--allow-origin', 'http://127.0.0.1:8080'])
            st, h, obj = req(base2 + '/status', headers={'Origin': 'http://127.0.0.1:8080', 'X-Bridge-Token': SESSION_TOKEN})
            check('4-13 --allow-origin 으로 지정한 Origin → 200 · 반사 CORS',
                  st == 200 and header_ci(h, 'Access-Control-Allow-Origin') == 'http://127.0.0.1:8080'
                  and header_ci(h, 'Access-Control-Allow-Origin') != '*', dict(status=st, obj=obj and obj.get('ok')))
            st, _, obj = req(base2 + '/status', headers={'Origin': 'http://localhost:8080', 'X-Bridge-Token': SESSION_TOKEN})
            check('4-14 같은 포트의 localhost Origin도 허용', st == 200, dict(status=st))
            st, _, obj = req(base2 + '/status', headers={'Origin': 'http://127.0.0.1:8081', 'X-Bridge-Token': SESSION_TOKEN})
            check('4-15 지정하지 않은 다른 로컬 포트(8081) → 403', st == 403, dict(status=st))
        finally:
            if proc2:
                try:
                    proc2.kill(); proc2.wait(timeout=5)
                except Exception:
                    pass
            SESSION_TOKEN = saved_token

        # ---- 5. 리모컨 연결 ------------------------------------------
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '12'})
        check('5-1 PIN 형식 오류 → 400 invalid_pin', st == 400 and obj.get('error') == 'invalid_pin', dict(status=st, obj=obj))
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '4821', 'host': '192.168.0.50'})
        check('5-2 같은 PC 밖 host 거부 → 400 host_not_allowed', st == 400 and obj.get('error') == 'host_not_allowed', dict(status=st, obj=obj))

        # v7.9: 지정 포트는 THE STUDIO 리모컨 범위(47616~47620)만 — PIN이 다른 로컬 포트로 새지 않게
        studio.main_requests.clear()
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '4821', 'port': studio.main_port})
        check('5-2a 리모컨 범위 밖 포트(메인 API 포트) 지정 → 400 port_not_allowed',
              st == 400 and obj.get('error') == 'port_not_allowed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '4821', 'port': 12345})
        check('5-2b 리모컨 범위 밖 포트(12345) → 400 port_not_allowed',
              st == 400 and obj.get('error') == 'port_not_allowed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '4821', 'port': 'abc'})
        check('5-2c 숫자가 아닌 포트 → 400 invalid_port', st == 400 and obj.get('error') == 'invalid_port', dict(status=st, obj=obj))
        check('5-2d 차단된 포트로는 THE STUDIO 어디에도 PIN(로그인)을 보내지 않음',
              not any(r[0] == 'POST' and 'login' in r[1] for r in studio.main_requests)
              and len(studio.commands) == 0,
              dict(main_requests=studio.main_requests[:6], commands=studio.commands[:3]))

        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '0000'}, headers={'Origin': 'https://right100479-gif.github.io'})
        check('5-3 틀린 PIN → 401 wrong_pin', st == 401 and obj.get('error') == 'wrong_pin' and obj.get('connected') is False, dict(status=st, obj=obj))
        studio.failed = 0  # 다음 테스트를 위해 실패 횟수 초기화

        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '4821'}, headers={'Origin': 'https://right100479-gif.github.io'})
        check('5-4 올바른 PIN → 리모컨 포트 자동 탐색 후 연결', st == 200 and obj.get('ok') is True and obj.get('connected') is True
              and obj.get('port') == studio.remote_port and obj.get('host') == '127.0.0.1', dict(status=st, obj=obj, remote_port=studio.remote_port))

        st, _, obj = req(base + '/status')
        check('5-5 /status — 리모컨 연결됨 · 포트 · 토큰 비노출', obj['remote']['connected'] is True and obj['remote']['port'] == studio.remote_port
              and studio.token not in json.dumps(obj) and SESSION_TOKEN not in json.dumps(obj), obj.get('remote'))

        # ---- 6. 명령 전달 --------------------------------------------
        n0 = len(studio.commands)
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'next'})
        ok1 = st == 200 and obj.get('ok') is True and obj.get('forwarded') is True and obj.get('app') is True
        check('6-1 next → THE STUDIO 리모컨 /api/remote/cmd로 전달', ok1 and studio.commands[n0]['cmd'] == 'next', dict(status=st, obj=obj, recv=studio.commands[-1:]))

        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'goto', 'index': 3})
        check('6-2 goto index=3 전달', st == 200 and obj.get('index') == 3 and studio.commands[-1]['cmd'] == 'goto' and studio.commands[-1]['index'] == 3,
              dict(status=st, obj=obj, recv=studio.commands[-1]))
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'goto', 'index': 0})
        check('6-3 goto index=0 전달(0이 falsy로 빠지지 않음)', st == 200 and studio.commands[-1] == {'cmd': 'goto', 'index': 0, 'token': studio.token}, dict(recv=studio.commands[-1]))

        for act in ('prev', 'blackout', 'clear', 'logo', 'output'):
            st, _, obj = req(base + '/remote/command', method='POST', body={'action': act})
            if not (st == 200 and obj.get('ok') and studio.commands[-1]['cmd'] == act):
                check('6-4 %s 전달' % act, False, dict(status=st, obj=obj))
                break
        else:
            check('6-4 prev/blackout/clear/logo/output 전달', True, dict(count=len(studio.commands)))

        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'explode'})
        check('6-5 알 수 없는 action → 400 invalid_action', st == 400 and obj.get('error') == 'invalid_action', dict(status=st, obj=obj))
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'goto'})
        check('6-6 goto에 index 없음 → 400 invalid_index', st == 400 and obj.get('error') == 'invalid_index', dict(status=st, obj=obj))
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'goto', 'index': -1})
        check('6-7 goto index<0 → 400 invalid_index', st == 400 and obj.get('error') == 'invalid_index', dict(status=st, obj=obj))

        # ---- 7. 토큰 만료 → 재로그인 재시도 ---------------------------
        studio.rotate_token()
        n_before = len(studio.commands)
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'goto', 'index': 2})
        check('7-1 토큰이 바뀌면 저장한 PIN으로 재로그인 후 재시도', st == 200 and obj.get('ok') is True
              and len(studio.commands) == n_before + 1 and studio.commands[-1]['index'] == 2
              and studio.commands[-1]['token'] == studio.token, dict(status=st, obj=obj, recv=studio.commands[-1]))

        # ---- 8. PIN이 바뀐 뒤(자동 재로그인 실패) ----------------------
        studio.change_pin('9117')
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'next'})
        check('8-1 다시 로그인 실패 → 409 auth_failed · 연결 해제', st == 409 and obj.get('error') == 'auth_failed', dict(status=st, obj=obj))
        st, _, obj = req(base + '/status')
        check('8-2 상태가 미연결로 바뀜', obj['remote']['connected'] is False, obj.get('remote'))
        st, _, obj = req(base + '/remote/command', method='POST', body={'action': 'next'})
        check('8-3 미연결 상태 명령 → 409 not_connected', st == 409 and obj.get('error') == 'not_connected', dict(status=st, obj=obj))

        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '9117'})
        check('8-4 새 PIN으로 다시 연결', st == 200 and obj.get('connected') is True, dict(status=st, obj=obj))

        # 5회 연속 실패 → 429 안내
        for _ in range(5):
            req(base + '/remote/connect', method='POST', body={'pin': '0001'})
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '0001'})
        check('8-5 5회 실패 후 → 429 too_many_attempts 안내', st == 429 and obj.get('error') == 'too_many_attempts', dict(status=st, obj=obj))
        studio.locked_until = 0
        studio.failed = 0
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '9117'})
        check('8-6 잠금 해제 후 재연결', st == 200 and obj.get('connected') is True, dict(status=st))

        # ---- 9. 해제 -------------------------------------------------
        st, _, obj = req(base + '/remote/disconnect', method='POST', body={})
        check('9-1 /remote/disconnect → 미연결', st == 200 and obj.get('connected') is False, dict(status=st, obj=obj))

        # ---- 10. 파일 폴백 · THE STUDIO 꺼짐 -------------------------
        studio.api_down = True
        st, _, obj = req(base + '/workspace')
        check('10-1 API 응답 없음 → wps-workspace.json 파일에서 읽기', st == 200 and obj.get('ok') and obj.get('source') == 'file'
              and obj['totalSlides'] == 6 and obj['signature'] == sig1, dict(source=obj.get('source'), total=obj.get('totalSlides')))
        st, _, obj = req(base + '/status')
        check('10-2 /status — API 안 됨 · 파일 존재 확인', obj['studio']['api'] is False and obj['workspace']['exists'] is True, dict(studio=obj.get('studio')))

        # 파일이 바뀌면 signature·내용이 바뀐다
        ws2 = sample_workspace()
        ws2['services'][0]['orders'][1]['slides'].append(
            {'id': 's4b', 'text': '새 가사 한 장', 'section': {'label': '브릿지'}, 'caption': '주 품에 품으소서', 'displayMode': 'lyrics-only'})
        with open(wsfile, 'w', encoding='utf-8') as f:
            json.dump(ws2, f, ensure_ascii=False)
        st, _, obj = req(base + '/workspace')
        check('10-3 파일이 바뀌면 슬라이드 7장 · 새 signature', obj['totalSlides'] == 7 and obj['signature'] != sig1
              and obj['slides'][4]['text'] == '새 가사 한 장' and obj['slides'][4]['verseLabel'] == '브릿지', dict(total=obj.get('totalSlides'), sig=obj.get('signature')))

        studio.api_down = False
        st, _, obj = req(base + '/remote/connect', method='POST', body={'pin': '9117', 'port': studio.remote_port})
        check('10-4 포트를 직접 지정해 연결', st == 200 and obj.get('port') == studio.remote_port, dict(status=st, obj=obj))

        # ---- 11. 작업 데이터가 없을 때 -------------------------------
        studio.workspace = None
        os.remove(wsfile)
        st, _, obj = req(base + '/workspace')
        check('11-1 작업 데이터가 없으면 404 · ok:false · 안내용 빈 목록', st == 404 and obj.get('ok') is False and obj.get('totalSlides') == 0
              and obj.get('songs') == [], dict(status=st, ok=obj.get('ok'), error=obj.get('error')))

        # ---- 12. 정적 구성 확인 -------------------------------------
        check('12-1 브리지 실행기 .bat 존재 · Python 확인 안내', os.path.isfile(BAT) and 'python' in open(BAT, encoding='utf-8', errors='replace').read().lower(), dict(path=BAT))
        wf = open(WORKFLOW, encoding='utf-8').read() if os.path.isfile(WORKFLOW) else ''
        check('12-2 GitHub Actions 빌드 워크플로 — PyInstaller · Windows · exe 이름', 'pyinstaller' in wf.lower() and 'windows-latest' in wf
              and 'THE-STUDIO-AutoSlide-Bridge' in wf and 'upload-artifact' in wf and 'the_studio_bridge.py' in wf, dict(path=WORKFLOW))
        readme = os.path.join(BRIDGE_DIR, 'README.md')
        rt = open(readme, encoding='utf-8').read() if os.path.isfile(readme) else ''
        check('12-3 브리지 README — 실행 순서 · 포트 · PIN · 연동 탭 안내', all(k in rt for k in ['47625', '47615', 'PIN', 'auto-slide', '연동']), dict(path=readme))
    finally:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass
        studio.stop()
        try:
            os.remove(wsfile)
            os.rmdir(tmpdir)
        except Exception:
            pass

    summary = dict(total=len(RESULTS), passed=sum(1 for r in RESULTS if r['ok']), failed=FAILS, elapsedSec=round(time.time() - t0, 1), results=RESULTS)
    with open(os.path.join(HERE, 'results_bridge.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('\n=== %d/%d PASS (%.1fs) ===' % (summary['passed'], summary['total'], summary['elapsedSec']))
    if FAILS:
        print('FAILED:', FAILS)
        sys.exit(1)


if __name__ == '__main__':
    main()
