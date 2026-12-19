# 성경 본문 데이터 출처 및 라이선스 (개역한글)

이 저장소의 `data/bible-krv.js`는 예배 중 말씀 봉독 슬라이드를 만들기 위한 **개역한글(1961년 판)** 성경 본문입니다.

## 본문 저작권

- **성경전서 개역한글판** — 대한성서공회, 1961
- 대한성서공회는 개역한글판의 저작재산권 보호기간이 만료되어 **저작권료 없이 사용할 수 있다**고 안내하고 있으며, **성명표시권과 동일성유지권**을 존중해 주기를 요청합니다.
- 따라서 이 저장소는 본문을 고치거나 윤문하지 않고 디지털 원문 그대로 수록했으며, 아래와 같이 출처를 밝힙니다.

> Scripture text used in this publication are from The Holy Bible in The Korean Revised Version (개역한글판)
> translated by the Korean Bible Society in 1961. (Public Domain)

## 디지털 본문 출처

- 저장소: [thiagobodruk/bible](https://github.com/thiagobodruk/bible) — `json/ko_krv.json`
- 원본 커밋 시점 SHA: `2ff12aae1c22e653d4323502ab1e63009f74a47c` (2026-12-19 내려받음)
- 프로젝트 구조·포맷 라이선스: **MIT License** — Copyright (c) 2024 Thiago Bodruk
  (MIT 고지는 데이터 파일의 구조·포맷에 적용되며, 성경 본문 자체의 권리는 위 저작권 항목을 따릅니다.)

## 수록 내용

- 66권(구약 39 · 신약 27), 31,103절 (원문의 합본 절 포함)
- `data/bible-krv.js`: `(typeof window !== 'undefined' ? window : globalThis).BIBLE_KRV_DATA = [{name, chapters: [[절,...], ...]}, ...];`
- 앱에서는 `data/bible-krv.js`를 첫 검색 때 읽어 들이며, 오프라인·로컬 파일에서는 내장 샘플(`js/v8/bible.js`)로 내려갑니다.

## 다른 성경 데이터로 바꾸기

앱의 「성경 검색」 탭에서 **다른 성경 JSON 불러오기**로 다음 형식 중 하나를 올려 이번 세션에만 사용할 수 있습니다.

```json
[{"name": "창세기", "chapters": [["태초에...", "땅이..."], ["...", "..."]]}]
```
```json
{"창세기": {"1": {"1": "태초에...", "2": "땅이..."}}}
```
```json
{"books": [{"name": "창세기", "chapters": [["..."]]}]}
```

> 이 저장소는 `downloads/THE STUDIO Setup 1.0.16 BETA.exe` 등 제작사 유료 프로그램의 파일(`krv.json` 등)이나 코드를 전혀 복제·사용하지 않았습니다.
> 성경 데이터는 위에 밝힌 공개 저장소에서 가져온 퍼블릭 도메인 본문이며, 앱 코드는 모두 새로 작성했습니다.
