# 🔌 THE STUDIO ↔ AutoSlide 실시간 연동 브리지

방송실 PC 한 대에서 **THE STUDIO**(예배 송출·편집)와 **auto-slide**(박자·가사 자동 넘김 웹앱)를 이어 주는 로컬 브리지입니다.

- 슬라이드는 **THE STUDIO에서만** 만듭니다(양쪽에 두 번 만들지 않음).
- 브리지가 THE STUDIO의 작업 데이터(현재 예배 순서·곡·슬라이드 가사)를 읽어 auto-slide로 넘겨줍니다.
- auto-slide가 박자·가사·강세 점프로 장을 넘기면, 브리지가 THE STUDIO 리모컨 API로 `goto`(또는 `next`/`prev`)를 보내 **THE STUDIO 송출 화면도 같이 넘어갑니다**.

> THE STUDIO 프로그램(.exe)과 내부 코드는 수정·복제·재배포하지 않습니다. 이 브리지는 THE STUDIO가 스스로 제공하는 로컬 HTTP API(작업 데이터 API, 리모컨 API)만 호출하는 상호운용 도구이며, Python 3 표준 라이브러리만으로 동작합니다.

---

## 1. 방송실 PC에서 쓰는 순서

### 준비물
- Windows 10/11 PC (THE STUDIO와 auto-slide를 쓰는 그 PC)
- THE STUDIO 1.0.16 BETA (리모컨 기능이 있는 버전)
- 최신 Chrome
- 둘 중 하나:
  - **THE-STUDIO-AutoSlide-Bridge.exe** (권장 · Python 설치 불필요) — GitHub 저장소 → **Actions** → `build-bridge` 최신 실행 → **Artifacts** → `THE-STUDIO-AutoSlide-Bridge-windows-x64` 압축을 풀어 폴더에 둡니다.
  - 또는 Python 3가 설치된 PC에서 `THE_STUDIO_자동넘김_브리지.bat` 더블클릭.

### ① THE STUDIO에서 리모컨 켜기 & PIN 확인
1. THE STUDIO 실행 → 원하는 예배(예: 주일예배)를 선택하고 순서·가사를 준비합니다.
2. 리모컨(휴대폰 리모컨) 설정을 **켜기**로 바꿉니다. → THE STUDIO가 `47616~47620` 중 빈 포트에 리모컨 서버를 엽니다.
3. 화면에 표시되는 **4자리 PIN**을 확인합니다.
   - 리모컨은 기본 꺼짐 상태입니다. 꺼져 있으면 브리지가 연결할 수 없습니다.
   - Windows Defender 방화벽이 물어보면 **개인/사설 네트워크 허용**을 눌러 주세요(같은 PC의 브리지는 127.0.0.1로 붙으므로 보통 허용이 필요 없지만, 휴대폰 리모컨도 함께 쓸 때 필요).
   - PIN을 바꾸면(auto 새로 발급) auto-slide에서도 새 PIN을 다시 입력해야 합니다.

### ② 브리지 실행
- `THE-STUDIO-AutoSlide-Bridge.exe`(또는 `THE_STUDIO_자동넘김_브리지.bat`)를 **더블클릭**합니다.
- 검은 창이 뜨고 아래처럼 보이면 정상입니다.

```
==============================================================
 THE STUDIO <-> AutoSlide Bridge v1.0.0
==============================================================
 브리지 주소 : http://127.0.0.1:47625
 THE STUDIO  : http://127.0.0.1:47615 (작업 API)
 작업 파일   : C:\Users\...\Documents\THE STUDIO\wps-workspace.json
 Origin 검사 : 켜짐 (GitHub Pages · --allow-origin 으로 지정한 Origin만)
 세션 인증   : 켜짐 (POST /session 토큰 · 헤더 X-Bridge-Token)
```

- 방송 중에는 이 창을 **최소화**해 두세요. 창을 닫으면 연동이 끊깁니다.
- 같은 PC에서 브리지가 127.0.0.1:47625에만 열리므로, 같은 Wi-Fi의 다른 기기에서는 보이지 않습니다.

### ③ auto-slide에서 연동 켜기
1. Chrome에서 <https://right100479-gif.github.io/auto-slide/> 를 엽니다.
   - v7.9부터는 `file://` 로 연 `index.html` 은 Origin이 `null` 로 보내져 브리지가 거부합니다. 반드시 위 GitHub Pages 주소로 여세요.
2. **1-C. 통합 송출** 패널의 **🔌 THE STUDIO 연동** 탭을 누릅니다.
3. **브리지 URL**: `http://127.0.0.1:47625` 그대로 둡니다.
4. **리모컨 PIN**: THE STUDIO에 보이는 4자리를 입력합니다.
5. **[🔌 연결 및 슬라이드 가져오기]** 를 누릅니다.
   - THE STUDIO의 현재 예배(선택된 예배) 곡과 가사가 auto-slide 슬라이드로 들어옵니다.
   - 가사가 빈 슬라이드(배경 시작용 큐 등)는 건너뜁니다.
   - 상태 배지가 **🟢 연결됨**으로 바뀝니다.
6. **[실시간 연동 송출 ON]** 스위치를 켭니다(라이브 화면 툴바의 **🔌 연동 송출** 버튼도 같은 기능).
   - 이제 auto-slide에서 박자·가사·강세 점프·수동 이전/다음으로 장이 바뀔 때마다 THE STUDIO도 같은 슬라이드로 이동합니다.
7. **[자동 동기화]** 를 켜 두면 THE STUDIO에서 가사를 고치고 저장할 때(3초 간격 확인) auto-slide 슬라이드가 자동으로 다시 반영됩니다.

> 순서를 바꾸지 않았어도 THE STUDIO에서 **다른 예배를 선택**하면 자동 동기화가 그 예배로 다시 가져옵니다.
> 자동 동기화를 끈 상태라면 **[슬라이드 다시 가져오기]** 를 누르세요.

### 방송 중 동작
- auto-slide의 슬라이드는 THE STUDIO의 송출 번호(`goto index`, 0부터)를 기억하고 있어, 가사가 빈 슬라이드를 건너뛰었어도 **THE STUDIO의 정확한 그 장**으로 이동합니다.
- 같은 장으로 두 번 명령을 보내지 않으며(중복 방지), 슬라이드를 다시 가져오는 중에는 THE STUDIO로 명령을 보내지 않습니다(무한 루프 방지).
- 연결이 끊기면 배지가 바뀌고 안내가 뜹니다. PIN을 다시 입력해 연결하세요.

---

## 2. 브리지 HTTP API (auto-slide가 호출)

### Origin · 세션 인증 (v7.9 보안 강화)
- 요청 `Origin` 이 **`https://right100479-gif.github.io`** (또는 `http://...`)일 때만 응답합니다.
  - `Origin` 헤더가 없는 요청, `Origin: null`(`file://` 로 연 `index.html`), 허용 목록에 없는 도메인, 지정하지 않은 localhost 포트는 **403** 입니다.
  - 로컬 페이지(`python -m http.server` 등)를 쓰려면 브리지를 실행할 때 `--allow-origin http://127.0.0.1:8080` 처럼 명시적으로 지정하세요.
- 허용된 Origin 페이지만 `POST /session` 으로 **로컬 세션 토큰**을 받을 수 있고, 그 밖의 모든 요청은 헤더 `X-Bridge-Token: <토큰>` 이 있어야 합니다(없거나 틀리면 401).
- 대부분(auto-slide 페이지)은 이 흐름을 자동으로 처리합니다. 브리지가 재시작되면 토큰이 새로 발급되고, 앱이 401을 받으면 자동으로 한 번 다시 받아 옵니다.
- CORS 헤더는 `Access-Control-Allow-Origin: *` 대신 **검증된 요청 Origin만 반사**하고 `Vary: Origin` 을 붙입니다.

모든 응답(OPTIONS preflight 포함)에 아래 헤더가 붙습니다(허용된 Origin 요청일 때).

```
Access-Control-Allow-Origin: <검증된 요청 Origin>
Access-Control-Allow-Methods: GET, POST, OPTIONS
Access-Control-Allow-Headers: Content-Type, Accept, X-Requested-With, X-Remote-Token, X-Bridge-Token
Access-Control-Allow-Private-Network: true
Cache-Control: no-store
Vary: Origin
```

| 기능 | 요청 | 설명 |
|---|---|---|
| 세션 발급 | `POST /session` | 허용된 Origin 페이지에만 세션 토큰 `{ "ok": true, "token": "…" }` 발급(요청: `X-Bridge-Token`으로 전달) |
| 상태 | `GET /status` | 브리지 정보, THE STUDIO 실행 여부(`127.0.0.1:47615`), 작업 파일 경로·수정시각, 리모컨 연결 상태 |
| 작업 데이터 | `GET /workspace` (선택 `?service=<예배id>`) | THE STUDIO `/api/workspace` → 없으면 `wps-workspace.json` → auto-slide용 정규화 JSON |
| 리모컨 연결 | `POST /remote/connect` `{ "pin": "1234", "host": "127.0.0.1", "port": 47616 }` | `47616~47620` 자동 탐색 후 PIN 로그인. 토큰은 브리지 메모리에만 보관. `port`는 47616~47620만 지정 가능 |
| 명령 전달 | `POST /remote/command` `{ "action": "goto", "index": 3 }` | `next` `prev` `goto` `blackout` `clear` `logo` `output`. 토큰 만료 시 저장한 PIN으로 자동 재로그인 1회 |
| 연결 해제 | `POST /remote/disconnect` | 토큰 폐기 |

### `/workspace` 정규화 결과 (요약)

```json
{
  "ok": true,
  "source": "api",
  "service": { "id": "svc-sunday", "name": "주일예배" },
  "songs": [
    { "orderId": "ord-1", "title": "주 품에 품으소서", "orderTitle": "입례 찬송 · 주 품에 품으소서",
      "startIndex": 0, "slideCount": 4, "slideIndexes": [0, 1, 2, 3] }
  ],
  "slides": [
    { "index": 0, "songTitle": "주 품에 품으소서", "verseLabel": "1절",
      "text": "주 품에 품으소서\n능력의 팔로 덮으소서", "kind": "lyric", "hasText": true },
    { "index": 4, "songTitle": "사도신경", "verseLabel": "신앙고백", "kind": "lyric", "hasText": true },
    { "index": 5, "songTitle": "시편 23편", "verseLabel": "1", "kind": "bible", "hasText": true }
  ],
  "totalSlides": 6, "textSlides": 5, "emptySlides": 1,
  "signature": "9f2c…"
}
```

- `slides[].index` 는 THE STUDIO 리모컨의 `goto` 번호와 **같은 번호**입니다(선택된 예배의 `type: "item"` 순서에 든 슬라이드를 앞에서부터 0부터 셈 · 구분선 제외).
- `songTitle` 은 THE STUDIO 슬라이드의 `caption`(곡 이름), 없으면 순서 제목입니다. 같은 순서(곡)의 모든 장이 같은 `songTitle` 을 씁니다.
- `verseLabel` 은 `section.label`(1절·후렴·신앙고백 등), 없으면 `"1장"` 형식입니다.
- `kind`: `lyric`(찬양·기도 가사) · `bible`(성경 봉독) · `empty`(가사 없음 — auto-slide 가져오기에서 제외).
- `signature`: 슬라이드 내용의 짧은 해시(자동 동기화 변경 감지용).

### THE STUDIO와 통신하는 부분 (상호운용 스펙)

| 대상 | 요청 | 비고 |
|---|---|---|
| THE STUDIO 메인 API | `GET http://127.0.0.1:47615/api/workspace` | `{exists, updatedAt, selectedServiceId, services:[{id,name,orders:[{id,type:'item'\|'divider',title,slides:[{id,text,section,caption,displayMode,bibleLayout…}]}]}]}` |
| THE STUDIO 메인 API | `GET http://127.0.0.1:47615/api/remote/info` | 리모컨 켜짐/포트 **상태 확인용**(PIN은 브리지 응답에 내보내지 않음) |
| THE STUDIO 리모컨 | `GET /api/remote/check` | 포트 탐색(로그인 실패 횟수에 영향 없음) |
| THE STUDIO 리모컨 | `POST /api/remote/login` `{pin}` → `{token}` | 401 `wrong_pin`, 429 30초 잠금 |
| THE STUDIO 리모컨 | `POST /api/remote/cmd` 헤더 `x-remote-token`, 본문 `{cmd, index}` | 401 이면 재로그인 후 1회 재시도 |
| 파일 폴백 | `%USERPROFILE%\Documents\THE STUDIO\wps-workspace.json` | Windows '내 문서' 실제 경로(OneDrive 포함) 자동 탐색 |

---

## 3. 실행 옵션

```
the_studio_bridge.py [--host 127.0.0.1] [--port 47625] [--studio-port 47615]
                     [--workspace "경로\wps-workspace.json 또는 폴더"]
                     [--no-origin-check] [--allow-origin https://...] [--version]
```

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--host` | `127.0.0.1` | 브리지 바인딩. **로컬 전용** 그대로 두세요 |
| `--port` | `47625` (env `THE_STUDIO_BRIDGE_PORT`) | 브리지 포트. auto-slide의 '브리지 URL'과 맞춰야 함 |
| `--studio-port` | `47615` (env `THE_STUDIO_PORT`) | THE STUDIO 메인 API 포트(47615가 다른 프로그램에 막혀 다른 포트로 떴을 때) |
| `--workspace` | 자동 탐색 (env `THE_STUDIO_DATA_DIR`, `THE_STUDIO_WORKSPACE`) | `wps-workspace.json` 파일 또는 그 폴더 |
| `--no-origin-check` | 꺼짐 | Origin 허용 검사를 끔(권장하지 않음) |
| `--allow-origin` | – | 허용 Origin 추가(여러 번 사용) |

### 보안 메모
- 브리지는 `127.0.0.1` 에만 열립니다.
- **Origin 허용 목록(v7.9)**: 기본은 `https://right100479-gif.github.io`, `http://right100479-gif.github.io` 뿐입니다. `Origin` 없는 요청, `Origin: null`(`file://`), 허용 목록에 없는 도메인, 지정하지 않은 localhost 포트는 403입니다. 로컬 페이지가 필요할 때만 `--allow-origin http://127.0.0.1:8080` 처럼 명시적으로 추가하세요(`--no-origin-check` 로만 전체 해제).
- **세션 토큰(v7.9)**: 허용된 Origin 페이지가 `POST /session` 으로 받은 로컬 세션 토큰을 `/session` 을 제외한 모든 요청에 `X-Bridge-Token` 헤더로 보내야 합니다. CORS는 `*` 대신 검증된 요청 Origin만 반사합니다.
- **리모컨 포트 제한(v7.9)**: `/remote/connect` 의 `port` 는 THE STUDIO 리모컨 범위(47616~47620)만 허용합니다. 다른 로컬 포트로 PIN이 전송되지 않습니다.
- PIN과 리모컨 토큰은 브리지 메모리에만 있고 디스크에 쓰지 않습니다. auto-slide 페이지는 PIN을 브라우저 탭을 닫을 때 지워지는 `sessionStorage` 에만, 세션 토큰은 탭 메모리에만 둡니다.
- `/remote/connect` 는 같은 PC(`127.0.0.1`·`localhost`·`::1`)만 허용합니다.

---

## 4. 문제 해결

| 증상 | 확인할 것 |
|---|---|
| auto-slide 배지에 🔴 "브리지 연결 안 됨" | 브리지 창이 떠 있는지, 주소가 `http://127.0.0.1:47625` 인지. 다른 포트로 실행했다면 브리지 URL을 바꿔 주세요 |
| `index.html` 을 `file://` 로 열었을 때 연결 거부(403) | v7.9부터는 `Origin: null` 을 막습니다. <https://right100479-gif.github.io/auto-slide/> 를 여세요(로컬 서버를 쓸 때는 `--allow-origin http://127.0.0.1:<포트>` 로 실행) |
| 브리지를 재시작하면 잠깐 연결이 끊김 | 세션 토큰이 새로 발급됩니다. 앱이 자동으로 다시 받아 오니 잠시 뒤 상태가 돌아옵니다 |
| "THE STUDIO 리모컨 서버를 찾지 못했습니다" | THE STUDIO 리모컨이 꺼져 있음. 리모컨을 켜고 PIN 확인 |
| "PIN이 일치하지 않습니다" | THE STUDIO에 보이는 4자리 PIN 다시 확인(바꾸면 자동 발급됨) |
| "30초 동안 로그인을 막았습니다" | 5회 실패 시 THE STUDIO가 30초 잠금. 30초 뒤 다시 시도 |
| 가져올 슬라이드가 0장 | THE STUDIO에서 예배를 선택했는지, 슬라이드에 가사가 들어 있는지 확인 |
| THE STUDIO가 47615를 못 쓸 때 | THE STUDIO는 47615가 사용 중이면 다른 포트로 뜹니다. 화면 주소의 포트를 확인해 `--studio-port <포트>` 로 실행 |
| 작업 파일을 못 찾을 때 | `--workspace "C:\Users\...\Documents\THE STUDIO"` 로 지정. THE STUDIO의 '톱니 > 자료 폴더'에서 실제 경로 확인 |
| 브리지 창이 바로 닫힘 | `.bat` 으로 실행해 안내 메시지 확인(Python 미설치 등) |
| Chrome가 「로컬 네트워크 접근」 권한을 물음 | 사이트(`right100479-gif.github.io`)가 이 PC의 브리지에 접근하도록 **허용**을 누릅니다. 이 브리지에는 로컬 주소만 들어 있고 외부로 나가는 통신은 없습니다 |
| auto-slide를 새로 고친 뒤 배지가 ⚪ 미연결 | 🔌 THE STUDIO 연동 탭을 열거나 [연결 및 슬라이드 가져오기]를 누르면 그때부터 상태를 확인합니다(쓰지 않을 때는 브리지를 찾지 않음) |

---

## 5. 개발자용: 테스트 · 빌드

```bash
# 브리지 통합 테스트 (가짜 THE STUDIO 47615·47616 + 임시 wps-workspace.json, 실제 HTTP 호출)
cd tests/verify
python3 bridge_test.py

# 브리지 + 실제 웹앱(Playwright) 연동 테스트
python3 bridge_browser_test.py
```

- GitHub Actions `.github/workflows/build-bridge.yml` : `bridge/**` 변경이 main에 올라오면 Windows 러너에서 PyInstaller로 `THE-STUDIO-AutoSlide-Bridge.exe` 를 만들어 Artifact로 올립니다(`workflow_dispatch` 수동 실행 가능).
- 로컬에서 직접 빌드: `pyinstaller --onefile --console --name THE-STUDIO-AutoSlide-Bridge bridge/the_studio_bridge.py`
