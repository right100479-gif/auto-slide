#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""THE STUDIO <-> AutoSlide 실시간 연동 브리지 (로컬 전용 · 표준 라이브러리만 사용)

정광연 님의 예배 가사 자동 넘김 웹앱(auto-slide)과  THE STUDIO(방송실 송출 프로그램)를
같은 PC 안에서 이어 줍니다.

  [auto-slide 웹앱]  ── HTTP ──▶  이 브리지 (127.0.0.1:47625)  ── HTTP ──▶  THE STUDIO
   · POST /session          허용된 Origin 페이지에 로컬 세션 토큰 발급(이후 모든 요청에 X-Bridge-Token 헤더)
   · GET  /status           브리지·THE STUDIO·리모컨 상태
   · GET  /workspace        THE STUDIO의 현재 예배 순서/가사 슬라이드를 정규화해 전달
   · POST /remote/connect   {pin, host?, port?}  THE STUDIO 리모컨에 PIN 로그인 → 토큰 보관 (port는 47616~47620만)
   · POST /remote/command   {action, index}      next/prev/goto/blackout/clear/logo/output 전달
   · POST /remote/disconnect

보안(v7.9): Origin 검사는 GitHub Pages(https://right100479-gif.github.io)와 --allow-origin 으로
명시한 Origin만 허용합니다. Origin 없는 요청·Origin: null(file://)·임의 localhost 포트는 403입니다.
CORS는 '*' 대신 검증된 요청 Origin만 반사하고, /session 을 제외한 모든 요청에 세션 토큰을 요구합니다.

THE STUDIO는 수정·복제하지 않습니다. 이 브리지는 THE STUDIO가 스스로 제공하는 로컬 HTTP
API(작업 데이터 /api/workspace 또는 내 문서\\THE STUDIO\\wps-workspace.json, 리모컨
/api/remote/*)를 호출하는 상호운용 클라이언트일 뿐입니다.

실행:
    python the_studio_bridge.py            # 기본 127.0.0.1:47625
    python the_studio_bridge.py --port 47625 --workspace "C:\\Users\\me\\Documents\\THE STUDIO"
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.0.0"
BRIDGE_NAME = "THE STUDIO <-> AutoSlide Bridge"
DEFAULT_PORT = 47625
DEFAULT_STUDIO_PORT = 47615
STUDIO_HOST = "127.0.0.1"
REMOTE_PORT_RANGE = (47616, 47617, 47618, 47619, 47620)
MAX_BODY = 16 * 1024
ACTION_MAP = {
    "next": "next",
    "prev": "prev",
    "previous": "prev",
    "goto": "goto",
    "jump": "goto",
    "blackout": "blackout",
    "clear": "clear",
    "logo": "logo",
    "output": "output",
}
WORKSPACE_FILE = "wps-workspace.json"
ALLOWED_ORIGINS = (
    "https://right100479-gif.github.io",
    "http://right100479-gif.github.io",
)
# v7.9 보안: Origin이 없는 요청·Origin: null(file://)·임의 localhost 포트를 차단합니다.
# 로컬 페이지(예: http://127.0.0.1:8080)는 --allow-origin 으로 명시적으로만 허용합니다.
LOCAL_ORIGIN_HOSTS = ("127.0.0.1", "localhost", "::1")
DEFAULT_LOCAL_PORTS = (DEFAULT_PORT,)
# v7.9 보안: 브라우저 페이지는 먼저 POST /session 으로 이 브리지의 세션 토큰을 받고,
# 모든 요청에 X-Bridge-Token 헤더로 그 토큰을 보내야 합니다.
SESSION_HEADER = "X-Bridge-Token"
SESSION_TTL_SEC = 12 * 3600
ALLOWED_CORS_HEADERS = "Content-Type, Accept, X-Requested-With, X-Remote-Token, X-Bridge-Token"
# THE STUDIO 리모컨 포트(47616~47620) 밖으로는 PIN을 보내지 않습니다.
REMOTE_PORT_MIN = min(REMOTE_PORT_RANGE)
REMOTE_PORT_MAX = max(REMOTE_PORT_RANGE)

# 로컬 호스트 요청에 시스템 프록시가 끼어들지 않게 한다.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# ---------------------------------------------------------------------------
# 작은 유틸
# ---------------------------------------------------------------------------
def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def eprint(*args):
    try:
        print(*args, file=sys.stderr, flush=True)
    except Exception:
        pass


def ipv4_loopback(host):
    return host in ("127.0.0.1", "localhost", "::1", "[::1]")


def http_json(url, method="GET", body=None, timeout=2.0, headers=None):
    """로컬 HTTP 호출. (status, json_or_None, error_or_None) 를 돌려준다."""
    data = None
    hdrs = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with _OPENER.open(req, timeout=timeout) as res:
            raw = res.read(MAX_BODY * 512)
            return res.status, _parse_json(raw), None
    except urllib.error.HTTPError as err:
        try:
            raw = err.read(MAX_BODY * 4)
        except Exception:
            raw = b""
        return err.code, _parse_json(raw), None
    except Exception as err:  # 연결 거부·시간 초과 등
        return 0, None, str(err)


def _parse_json(raw):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return None


def _windows_documents_dir():
    """Windows '내 문서' 실제 경로(OneDrive 로 리디렉션된 경우 포함)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        guid = GUID(
            0xFDD39AD0,
            0x238F,
            0x46AF,
            (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7),
        )
        ptr = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(ptr))
        if hr == 0 and ptr.value:
            path = ptr.value
            try:
                ctypes.windll.ole32.CoTaskMemFree(ptr)
            except Exception:
                pass
            return path
    except Exception:
        return None
    return None


def workspace_candidates(explicit=None):
    """wps-workspace.json 후보 경로(우선순위 순)."""
    out = []

    def add(path):
        if path:
            path = os.path.abspath(os.path.expanduser(path))
            if path not in out:
                out.append(path)

    if explicit:
        p = os.path.expanduser(explicit)
        if os.path.isdir(p) or not p.lower().endswith(".json"):
            add(os.path.join(p, WORKSPACE_FILE))
        else:
            add(p)
        return out

    env_dir = os.environ.get("THE_STUDIO_DATA_DIR")
    if env_dir:
        add(os.path.join(env_dir, WORKSPACE_FILE))

    docs = _windows_documents_dir()
    if docs:
        add(os.path.join(docs, "THE STUDIO", WORKSPACE_FILE))

    home = os.path.expanduser("~")
    bases = [
        os.path.join(home, "Documents"),
        os.path.join(home, "문서"),
        os.path.join(home, "OneDrive", "Documents"),
        os.path.join(home, "OneDrive", "문서"),
        os.path.join(home, "내 문서"),
        os.path.join(home, "OneDrive"),
    ]
    for base in bases:
        add(os.path.join(base, "THE STUDIO", WORKSPACE_FILE))
    return out


def _clean_text(value):
    text = str(value or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # 줄 끝 공백만 정리하고 가사 내부 줄바꿈은 그대로 둔다.
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def _section_label(slide):
    sec = slide.get("section")
    if isinstance(sec, dict):
        return str(sec.get("label") or "").strip()
    if isinstance(sec, str):
        return sec.strip()
    return ""


def normalize_workspace(ws, service_id=None):
    """THE STUDIO 작업 데이터를 auto-slide 가 바로 쓰는 형태로 정규화한다.

    THE STUDIO의 송출 슬라이드 번호(리모컨 goto index)는 선택된 예배의
    'item' 순서에 들어 있는 슬라이드를 앞에서부터 센 0-based 번호다.
    그래서 slides[].index 가 곧 goto index 가 된다.
    """
    services = []
    raw_services = ws.get("services") if isinstance(ws, dict) else None
    if isinstance(raw_services, list):
        services = [s for s in raw_services if isinstance(s, dict)]

    selected_id = service_id or (ws.get("selectedServiceId") if isinstance(ws, dict) else None)
    svc = None
    for s in services:
        if s.get("id") == selected_id:
            svc = s
            break
    if svc is None and services:
        svc = services[0]

    slides = []
    songs = []
    index = 0
    skipped_empty = 0

    if svc:
        for order in svc.get("orders") or []:
            if not isinstance(order, dict):
                continue
            if order.get("type") != "item":
                continue
            order_slides = order.get("slides") or []
            if not isinstance(order_slides, list) or not order_slides:
                continue
            order_title = str(order.get("title") or "").strip()
            caption = ""
            for sl in order_slides:
                if isinstance(sl, dict) and str(sl.get("caption") or "").strip():
                    caption = str(sl.get("caption")).strip()
                    break
            song_title = caption or order_title or "이름 없는 순서"
            order_id = str(order.get("id") or "")
            song_index = len(songs)
            indexes = []
            for local, sl in enumerate(order_slides):
                sl = sl if isinstance(sl, dict) else {}
                text = _clean_text(sl.get("text"))
                bible_layout = sl.get("bibleLayout")
                if isinstance(bible_layout, dict) and bible_layout:
                    kind = "bible"
                elif text:
                    kind = "lyric"
                else:
                    kind = "empty"
                verse = _section_label(sl)
                if not verse and isinstance(bible_layout, dict) and bible_layout.get("verseNumber"):
                    verse = str(bible_layout.get("verseNumber"))
                if not verse:
                    verse = "%d장" % (local + 1)
                if not text:
                    skipped_empty += 1
                entry = {
                    "index": index,
                    "songIndex": song_index,
                    "songTitle": song_title,
                    "orderId": order_id,
                    "orderTitle": order_title or song_title,
                    "localIndex": local,
                    "verseLabel": verse,
                    "text": text,
                    "kind": kind,
                    "hasText": bool(text and kind in ("lyric", "bible")),
                    "caption": str(sl.get("caption") or "").strip(),
                }
                slides.append(entry)
                indexes.append(index)
                index += 1
            songs.append(
                {
                    "orderId": order_id,
                    "title": song_title,
                    "orderTitle": order_title or song_title,
                    "startIndex": indexes[0] if indexes else index,
                    "slideCount": len(indexes),
                    "slideIndexes": indexes,
                }
            )

    sig_src = json.dumps(
        [[s["index"], s["songTitle"], s["verseLabel"], s["kind"], s["text"]] for s in slides],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    signature = hashlib.sha1(sig_src.encode("utf-8")).hexdigest()[:16]

    return {
        "service": {
            "id": str(svc.get("id") or "") if svc else "",
            "name": str(svc.get("name") or "") if svc else "",
            "orderCount": len([o for o in (svc.get("orders") or []) if isinstance(o, dict)]) if svc else 0,
            "itemCount": len(songs),
        },
        "services": [
            {"id": str(s.get("id") or ""), "name": str(s.get("name") or "")} for s in services
        ],
        "songs": songs,
        "slides": slides,
        "totalSlides": len(slides),
        "textSlides": len([s for s in slides if s["hasText"]]),
        "emptySlides": skipped_empty,
        "signature": signature,
    }


# ---------------------------------------------------------------------------
# 브리지 상태 + HTTP 처리
# ---------------------------------------------------------------------------
class Bridge(object):
    def __init__(self, args):
        self.port = args.port
        self.studio_port = args.studio_port
        self.workspace_arg = args.workspace
        self.origin_check = not args.no_origin_check
        self.extra_origins = tuple(str(o).strip().rstrip("/") for o in (args.allow_origin or []) if str(o).strip())
        # 허용할 로컬 페이지 포트: 브리지 자신의 포트 + --allow-origin 으로 명시한 loopback Origin의 포트
        local_ports = set(DEFAULT_LOCAL_PORTS) | {int(self.port)}
        for origin in self.extra_origins:
            try:
                u = urllib.parse.urlparse(origin)
                if u.scheme in ("http", "https") and (u.hostname or "").lower() in LOCAL_ORIGIN_HOSTS:
                    port = u.port or (443 if u.scheme == "https" else 80)
                    local_ports.add(int(port))
            except Exception:
                pass
        self.local_ports = frozenset(local_ports)
        self.started_at = time.time()
        self.lock = threading.Lock()
        self.session_token = secrets.token_urlsafe(32)
        self.session_issued_at = time.time()
        self.remote = {
            "connected": False,
            "host": None,
            "port": None,
            "token": None,
            "pin": None,
            "connectedAt": None,
            "lastCommandAt": None,
            "lastCommand": None,
            "lastError": None,
        }

    # ---- 자원 탐색 ------------------------------------------------------
    def studio_base(self):
        return "http://%s:%d" % (STUDIO_HOST, self.studio_port)

    def resolve_workspace_file(self):
        for path in workspace_candidates(self.workspace_arg):
            if os.path.isfile(path):
                return path
        cands = workspace_candidates(self.workspace_arg)
        return cands[0] if cands else ""

    def workspace_file_info(self):
        path = self.resolve_workspace_file()
        info = {"path": path, "exists": False, "size": 0, "mtime": None}
        try:
            st = os.stat(path)
            info.update(
                exists=True,
                size=st.st_size,
                mtime=datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
            )
        except Exception:
            pass
        return info

    def probe_studio(self):
        """THE STUDIO 메인 포트(47615) 확인."""
        status, obj, err = http_json(self.studio_base() + "/api/workspace", timeout=0.8)
        api_ok = status == 200 and isinstance(obj, dict)
        info = {
            "running": status != 0,
            "port": self.studio_port,
            "url": self.studio_base(),
            "api": api_ok,
            "apiStatus": status,
            "exists": bool(obj.get("exists", True)) if isinstance(obj, dict) else None,
        }
        if status == 0:
            info["error"] = err or "unreachable"
        # 리모컨 상태(켜짐/꺼짐)는 PIN 없이 확인만 한다.
        ts, tobj, _ = http_json(self.studio_base() + "/api/remote/info", timeout=0.6)
        if ts == 200 and isinstance(tobj, dict):
            info["remoteEnabled"] = bool(tobj.get("enabled"))
            info["remoteRunning"] = bool(tobj.get("running"))
            info["remotePort"] = tobj.get("port") or None
        return info

    # ---- 작업 데이터 ----------------------------------------------------
    def load_raw_workspace(self):
        """(raw_ws_dict_or_None, source, api_status, error)."""
        status, obj, err = http_json(self.studio_base() + "/api/workspace", timeout=1.5)
        if status == 200 and isinstance(obj, dict) and isinstance(obj.get("services"), list):
            return obj, "api", status, None
        api_note = None
        if status == 200 and isinstance(obj, dict) and obj.get("exists") is False:
            api_note = "api_exists_false"
        path = self.resolve_workspace_file()
        if path and os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data, "file", status, None
                return None, "file", status, "workspace_not_object"
            except Exception as e:  # noqa: BLE001
                return None, "file", status, "workspace_read_error: %s" % e
        return None, "none", status, api_note or (err if status == 0 else "workspace_not_found")

    def build_workspace_payload(self, service_id=None):
        raw, source, api_status, error = self.load_raw_workspace()
        winfo = self.workspace_file_info()
        studio = self.probe_studio()
        payload = {
            "ok": raw is not None,
            "bridge": {"name": BRIDGE_NAME, "version": VERSION, "port": self.port},
            "generatedAt": now_iso(),
            "source": source,
            "studio": studio,
            "workspace": {
                "path": winfo["path"],
                "exists": winfo["exists"],
                "size": winfo["size"],
                "mtime": winfo["mtime"],
                "updatedAt": raw.get("updatedAt") if isinstance(raw, dict) else None,
            },
        }
        if raw is None:
            payload.update(
                error=error or "workspace_not_found",
                service={"id": "", "name": "", "orderCount": 0, "itemCount": 0},
                services=[],
                songs=[],
                slides=[],
                totalSlides=0,
                textSlides=0,
                emptySlides=0,
                signature="",
            )
            return payload
        norm = normalize_workspace(raw, service_id)
        payload.update(norm)
        return payload

    # ---- 리모컨 ---------------------------------------------------------
    def _remote_request(self, host, port, path, method="GET", body=None, token=None, timeout=2.0):
        headers = {}
        if token:
            headers["x-remote-token"] = token
        return http_json("http://%s:%d%s" % (host, port, path), method=method, body=body, timeout=timeout, headers=headers)

    def _remote_login(self, host, port, pin):
        status, obj, err = self._remote_request(host, port, "/api/remote/login", method="POST", body={"pin": pin}, timeout=2.5)
        if status == 200 and isinstance(obj, dict) and obj.get("token"):
            return str(obj["token"]), None, status
        if status == 401:
            return None, "wrong_pin", status
        if status == 429:
            return None, "too_many_attempts", status
        if status == 0:
            return None, "remote_unreachable", status
        return None, "login_failed", status

    def _find_remote_port(self, host, ports):
        for port in ports:
            status, obj, _ = self._remote_request(host, port, "/api/remote/check", timeout=0.8)
            if isinstance(obj, dict) and "ok" in obj:
                return port
        return None

    def remote_connect(self, pin, host=None, port=None):
        pin = str(pin if pin is not None else "").strip()
        if not re.fullmatch(r"\d{4}", pin):
            return 400, {"ok": False, "connected": False, "error": "invalid_pin", "message": "PIN은 숫자 4자리입니다."}
        host = str(host or "127.0.0.1").strip()
        if not ipv4_loopback(host):
            return 400, {
                "ok": False,
                "connected": False,
                "error": "host_not_allowed",
                "message": "이 브리지는 같은 PC의 THE STUDIO(127.0.0.1)에만 연결합니다.",
            }

        if port not in (None, "", 0):
            try:
                if isinstance(port, bool):
                    raise ValueError("bool")
                port_num = int(port)
            except Exception:
                return 400, {"ok": False, "connected": False, "error": "invalid_port"}
            if port_num < REMOTE_PORT_MIN or port_num > REMOTE_PORT_MAX:
                # v7.9 보안: 지정 포트를 THE STUDIO 리모컨 범위(47616~47620)로 제한해
                # PIN이 다른 로컬 서비스로 전송되지 않게 합니다.
                return 400, {
                    "ok": False,
                    "connected": False,
                    "error": "port_not_allowed",
                    "message": "리모컨 포트는 THE STUDIO 리모컨 범위(%d~%d) 안에서만 지정할 수 있습니다." % (REMOTE_PORT_MIN, REMOTE_PORT_MAX),
                }
            ports = [port_num]
        else:
            ports = list(REMOTE_PORT_RANGE)

        found = self._find_remote_port(host, ports)
        if found is None:
            if len(ports) == 1:
                # 지정 포트에 응답이 없으면 로그인 자체를 시도해 오류를 정확히 돌려준다.
                found = ports[0]
            else:
                with self.lock:
                    self.remote.update(
                        connected=False,
                        host=None,
                        port=None,
                        token=None,
                        pin=None,
                        lastError="remote_not_running",
                    )
                return 502, {
                    "ok": False,
                    "connected": False,
                    "error": "remote_server_not_found",
                    "message": "THE STUDIO 리모컨 서버를 찾지 못했습니다. THE STUDIO에서 리모컨을 켜 주세요(포트 47616~47620).",
                }

        token, error, raw_status = self._remote_login(host, found, pin)
        if not token:
            msg = {
                "wrong_pin": "PIN이 일치하지 않습니다.",
                "too_many_attempts": "실패가 5회 이상이라 THE STUDIO가 30초 동안 로그인을 막았습니다. 30초 뒤 다시 시도해 주세요.",
                "remote_unreachable": "THE STUDIO 리모컨 포트(%d)에 연결하지 못했습니다." % found,
            }.get(error, "리모컨 로그인에 실패했습니다.")
            with self.lock:
                self.remote["lastError"] = error
            code = 429 if error == "too_many_attempts" else (401 if error == "wrong_pin" else 502)
            return code, {"ok": False, "connected": False, "error": error, "message": msg, "port": found}

        with self.lock:
            self.remote.update(
                connected=True,
                host=host,
                port=found,
                token=token,
                pin=pin,
                connectedAt=now_iso(),
                lastError=None,
            )
        return 200, {"ok": True, "connected": True, "host": host, "port": found}

    def remote_disconnect(self):
        with self.lock:
            self.remote.update(connected=False, host=None, port=None, token=None, pin=None)
        return 200, {"ok": True, "connected": False}

    def remote_command(self, action, index=None):
        cmd = ACTION_MAP.get(str(action if action is not None else "").strip().lower())
        if not cmd:
            return 400, {"ok": False, "error": "invalid_action", "message": "action은 next/prev/goto/blackout/clear/logo/output 중 하나입니다."}
        payload = {"cmd": cmd}
        if cmd == "goto":
            try:
                idx = int(index)
            except Exception:
                return 400, {"ok": False, "error": "invalid_index", "message": "goto에는 0 이상의 슬라이드 번호(index)가 필요합니다."}
            if idx < 0:
                return 400, {"ok": False, "error": "invalid_index", "message": "index는 0 이상이어야 합니다."}
            payload["index"] = idx
        elif index is not None:
            try:
                payload["index"] = int(index)
            except Exception:
                pass

        with self.lock:
            r = dict(self.remote)
        if not r.get("connected") or not r.get("token"):
            return 409, {"ok": False, "error": "not_connected", "message": "THE STUDIO 리모컨에 먼저 연결(PIN)해 주세요."}

        host, port = r["host"], r["port"]
        status, obj, err = self._remote_request(host, port, "/api/remote/cmd", method="POST", body=payload, token=r["token"], timeout=2.5)

        if status == 401:
            # 토큰이 바뀌었으면(테마 PIN 재발급 등) 저장한 PIN으로 한 번만 다시 로그인한다.
            token, login_err, _ = self._remote_login(host, port, r.get("pin") or "")
            if not token:
                with self.lock:
                    self.remote.update(connected=False, token=None, lastError=login_err or "auth_failed")
                return 409, {"ok": False, "error": "auth_failed", "message": "리모컨 토큰이 만료되어 다시 로그인하지 못했습니다. PIN을 다시 입력해 주세요."}
            with self.lock:
                self.remote["token"] = token
            status, obj, err = self._remote_request(host, port, "/api/remote/cmd", method="POST", body=payload, token=token, timeout=2.5)

        if status == 0:
            with self.lock:
                self.remote.update(connected=False, lastError="studio_unreachable")
            return 502, {"ok": False, "error": "studio_unreachable", "message": "THE STUDIO에 연결하지 못했습니다. 프로그램이 실행 중인지 확인해 주세요."}
        if status != 200 or not isinstance(obj, dict):
            with self.lock:
                self.remote["lastError"] = "command_failed_%d" % status
            return 502, {"ok": False, "error": "command_failed", "message": "THE STUDIO가 명령을 받지 못했습니다.", "studioStatus": status}

        with self.lock:
            self.remote["lastCommandAt"] = now_iso()
            self.remote["lastCommand"] = {"action": cmd, "index": payload.get("index")}
            self.remote["lastError"] = None
        return 200, {
            "ok": True,
            "forwarded": True,
            "action": cmd,
            "index": payload.get("index"),
            "app": bool(obj.get("app")),
            "port": port,
        }

    # ---- 상태 -----------------------------------------------------------
    def status(self):
        studio = self.probe_studio()
        winfo = self.workspace_file_info()
        with self.lock:
            r = dict(self.remote)
        return {
            "ok": True,
            "name": BRIDGE_NAME,
            "version": VERSION,
            "port": self.port,
            "time": now_iso(),
            "uptimeSec": int(time.time() - self.started_at),
            "studio": studio,
            "workspace": winfo,
            "remote": {
                "connected": bool(r.get("connected")),
                "host": r.get("host"),
                "port": r.get("port"),
                "connectedAt": r.get("connectedAt"),
                "lastCommandAt": r.get("lastCommandAt"),
                "lastCommand": r.get("lastCommand"),
                "lastError": r.get("lastError"),
            },
            "originCheck": self.origin_check,
            "auth": {"type": "session", "header": SESSION_HEADER, "ttlSec": SESSION_TTL_SEC},
        }

    # ---- 세션 인증 ---------------------------------------------------------
    def issue_session(self):
        """허용된 Origin 페이지에 로컬 세션 토큰을 발급합니다(만료됐으면 새로 발급)."""
        with self.lock:
            if (not self.session_token) or (time.time() - self.session_issued_at) > SESSION_TTL_SEC:
                self.session_token = secrets.token_urlsafe(32)
                self.session_issued_at = time.time()
            return self.session_token, max(0, int(SESSION_TTL_SEC - (time.time() - self.session_issued_at)))

    def session_valid(self, token):
        if not token:
            return False
        with self.lock:
            if (time.time() - self.session_issued_at) > SESSION_TTL_SEC:
                return False
            return hmac.compare_digest(str(token), self.session_token)

    # ---- Origin 검사 -------------------------------------------------------
    def origin_allowed(self, origin):
        if not self.origin_check:
            return True
        if not origin:
            return False  # Origin 헤더가 없는 요청 차단(브라우저가 아닌 임의 클라이언트·리다이렉트)
        origin = str(origin).strip()
        if origin in self.extra_origins:
            return True  # --allow-origin 으로 명시한 Origin만 예외
        if origin == "null":
            return False  # file:// · data: · sandbox 등
        if origin in ALLOWED_ORIGINS:
            return True
        try:
            u = urllib.parse.urlparse(origin)
        except Exception:
            return False
        if u.scheme not in ("http", "https") or not u.hostname:
            return False
        if u.path not in ("", "/") or u.query or u.fragment or u.username or u.password:
            return False
        host = (u.hostname or "").lower()
        if host in LOCAL_ORIGIN_HOSTS:
            try:
                port = u.port or (443 if u.scheme == "https" else 80)
            except ValueError:
                return False
            return port in self.local_ports
        return False

    def allowed_cors_origin(self, origin):
        """CORS 헤더에 되돌려 줄 Origin. 허용된 Origin만 반사하고 나머지는 None."""
        if not self.origin_check:
            return (str(origin).strip() if origin else None)
        if origin and self.origin_allowed(origin):
            return str(origin).strip()
        return None


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "TheStudioAutoSlideBridge/" + VERSION
    protocol_version = "HTTP/1.1"
    bridge = None  # type: Bridge

    # ---- 응답 헬퍼 ------------------------------------------------------
    def _cors_headers(self):
        # v7.9 보안: '*' 대신 검증된 요청 Origin만 되돌려 주고 Vary: Origin 을 붙입니다.
        origin = self.headers.get("Origin")
        allowed = self.bridge.allowed_cors_origin(origin) if self.bridge else None
        if allowed:
            self.send_header("Access-Control-Allow-Origin", allowed)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", ALLOWED_CORS_HEADERS)
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")

    def _send_json(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(raw)
            except Exception:
                pass

    def _send_preflight(self):
        self.send_response(204)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length > MAX_BODY:
            return None, "too_large"
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}, None
        try:
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict):
                return None, "invalid_json"
            return obj, None
        except Exception:
            return None, "invalid_json"

    def log_message(self, fmt, *args):  # 조용히: 필요한 것만 직접 찍는다
        pass

    # ---- 라우팅 ---------------------------------------------------------
    def do_OPTIONS(self):  # noqa: N802
        # v7.9: preflight도 일반 요청과 같은 Origin 검사를 합니다(허용되지 않은 Origin → 403).
        origin = self.headers.get("Origin")
        if not self.bridge.origin_allowed(origin):
            self._send_json(403, {"ok": False, "error": "origin_not_allowed", "message": "허용되지 않은 페이지에서 보낸 요청입니다."})
            return
        self._send_preflight()

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")

    def _dispatch(self, method):
        b = self.bridge
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(parsed.query)

        origin = self.headers.get("Origin")
        if not b.origin_allowed(origin):
            self._send_json(403, {"ok": False, "error": "origin_not_allowed", "message": "허용되지 않은 페이지에서 보낸 요청입니다."})
            return

        # v7.9: 허용된 Origin 페이지에 로컬 세션 토큰을 발급합니다(상태 변경 없음).
        if path == "/session" and method == "POST":
            self._read_json_body()   # 본문이 있으면 비워 둔다(HTTP keep-alive)
            token, expires = b.issue_session()
            self._send_json(200, {"ok": True, "token": token, "header": SESSION_HEADER, "expiresInSec": expires})
            return

        # v7.9: /session 을 제외한 모든 요청은 X-Bridge-Token 세션 토큰이 있어야 합니다.
        if not b.session_valid(self.headers.get(SESSION_HEADER)):
            self._send_json(401, {"ok": False, "error": "session_required", "message": "브리지 세션이 없거나 만료되었습니다. auto-slide 앱에서 다시 연결해 주세요."})
            return

        if path == "/" or path == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "name": BRIDGE_NAME,
                    "version": VERSION,
                    "endpoints": ["/session", "/status", "/workspace", "/remote/connect", "/remote/command", "/remote/disconnect"],
                },
            )
            return

        if path == "/status" and method == "GET":
            self._send_json(200, b.status())
            return

        if path == "/workspace" and method == "GET":
            service_id = (qs.get("service") or [None])[0]
            try:
                payload = b.build_workspace_payload(service_id)
            except Exception as e:  # noqa: BLE001
                self._send_json(500, {"ok": False, "error": "workspace_error", "message": str(e)})
                return
            self._send_json(200 if payload.get("ok") else 404, payload)
            return

        if path == "/remote/connect" and method == "POST":
            body, err = self._read_json_body()
            if err:
                self._send_json(400, {"ok": False, "error": err})
                return
            code, obj = b.remote_connect(body.get("pin"), body.get("host"), body.get("port"))
            self._send_json(code, obj)
            return

        if path == "/remote/command" and method == "POST":
            body, err = self._read_json_body()
            if err:
                self._send_json(400, {"ok": False, "error": err})
                return
            action = body.get("action") if body.get("action") is not None else body.get("cmd")
            code, obj = b.remote_command(action, body.get("index"))
            self._send_json(code, obj)
            return

        if path == "/remote/disconnect" and method == "POST":
            code, obj = b.remote_disconnect()
            self._send_json(code, obj)
            return

        self._send_json(404, {"ok": False, "error": "not_found", "path": path})


class BridgeServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=BRIDGE_NAME + " v" + VERSION)
    ap.add_argument("--host", default="127.0.0.1", help="브리지 바인딩 주소(기본 127.0.0.1 · 로컬 전용 권장)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("THE_STUDIO_BRIDGE_PORT", DEFAULT_PORT)), help="브리지 포트(기본 47625)")
    ap.add_argument("--studio-port", type=int, default=int(os.environ.get("THE_STUDIO_PORT", DEFAULT_STUDIO_PORT)), help="THE STUDIO 로컬 API 포트(기본 47615)")
    ap.add_argument("--workspace", default=os.environ.get("THE_STUDIO_WORKSPACE", ""), help="wps-workspace.json 파일 또는 그 폴더(기본 자동 탐색)")
    ap.add_argument("--no-origin-check", action="store_true", help="Origin 허용 목록 검사를 끕니다(모든 페이지 허용 · 권장하지 않음)")
    ap.add_argument("--allow-origin", action="append", default=[], help="허용할 Origin 추가(여러 번 사용 가능 · 예: http://127.0.0.1:8080)")
    ap.add_argument("--version", action="store_true", help="버전만 출력하고 종료")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.version:
        print(BRIDGE_NAME, VERSION)
        return 0
    bridge = Bridge(args)
    BridgeHandler.bridge = bridge
    try:
        httpd = BridgeServer((args.host, args.port), BridgeHandler)
    except OSError as e:
        eprint("[오류] %s:%d 에서 브리지를 열지 못했습니다: %s" % (args.host, args.port, e))
        eprint("       이미 브리지가 실행 중이거나 다른 프로그램이 포트를 쓰고 있습니다.")
        eprint("       다른 포트로 실행하려면:  the_studio_bridge.py --port 47625")
        return 1

    print("=" * 62)
    print(" %s v%s" % (BRIDGE_NAME, VERSION))
    print("=" * 62)
    print(" 브리지 주소 : http://%s:%d" % (args.host, args.port))
    print(" THE STUDIO  : http://%s:%d (작업 API)" % (STUDIO_HOST, args.studio_port))
    print(" 작업 파일   : %s" % bridge.resolve_workspace_file())
    print(" Origin 검사 : %s" % ("켜짐 (GitHub Pages · --allow-origin 으로 지정한 Origin만)" if bridge.origin_check else "꺼짐(권장하지 않음)"))
    print(" 세션 인증   : 켜짐 (POST /session 토큰 · 헤더 %s)" % SESSION_HEADER)
    print(" 종료        : 이 창에서 Ctrl+C")
    print("-" * 62)
    print(" 1) THE STUDIO에서 리모컨을 켜고 PIN 4자리를 확인하세요.")
    print(" 2) auto-slide(https://right100479-gif.github.io/auto-slide/)를 엽니다.")
    print(" 3) '🔌 THE STUDIO 연동' 탭에서 [연결 및 슬라이드 가져오기]를 누릅니다.")
    print("=" * 62, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n브리지를 종료합니다.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
