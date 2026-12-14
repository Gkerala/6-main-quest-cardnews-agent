# 롤 패치 카드뉴스 에이전트 (메인 퀘스트 5)

공식 롤 패치 노트 주소 하나를 넣으면, **소환사의 협곡 랭크에 영향을 주는 변경점만** 골라 **원문 수치 그대로** 담은 카드뉴스(HTML·PNG)를 만드는 에이전트입니다. 원고는 **사람이 승인해야** 카드로 만듭니다.

- 웹 앱: https://gkerala.github.io/6-main-quest-cardnews-agent/ (GitHub Actions → Pages)
- 중계 서버: Render(Docker, Python 표준 라이브러리) — 무료 인스턴스라 첫 요청은 1분쯤 걸립니다.
- 요구사항 문서: [PRD.md](PRD.md)
- 실험 결과: [docs/experiments.md](docs/experiments.md) · 실패 사례: [docs/failures.md](docs/failures.md)
- 결과 예시(26.24, 하네스): [examples/26.24](examples/26.24)

## 구조: 같은 도구를 쓰는 두 겹

| 겹 | 누가 계획하나 | 도구 | 사람 개입 |
|---|---|---|---|
| 하네스 (Claude Code) | 오케스트레이터 스킬 + 서브에이전트 3명(분류·원고·검토) | `scripts/*.py` | 승인 화면(`approval_sheet.md`) |
| 웹 앱 | 브라우저의 에이전트 루프 + Gemini(계획·분류·원고) + 검토 에이전트 | 같은 `scripts/*.py`를 서버가 실행 | 웹 승인 화면 [승인] [다시 쓰기] [직접 고치기] |

```
브라우저(Pages)                      Render 서버(server/app.py)
 에이전트 루프 ── /api/model ──▶ Gemini (키는 서버 환경 변수에만, 도구 목록도 서버가 정함)
   │   ▲
   │   └─ 결과 관찰 → 다음 행동
   └── /api/tool ─────────▶ fetch_patch.py · ddragon.py · official.py · judge.py · check_draft.py
 승인 화면 ── /api/approve ─▶ state.py approve → build_cards.py (헤드리스 Chromium → PNG)
```

Riot 패치 노트는 CORS 헤더가 없어 브라우저에서 직접 읽을 수 없어서(2026-12-14 확인) 서버를 거칩니다. Data Dragon은 브라우저에서도 읽힙니다.

## 평가 문항별로 보는 곳

### 1. PRD
[PRD.md](PRD.md): 문제, 타겟 유저(롤 랭크 유저), 내용 범위, 워크플로 단계(A 수집 → B 분류 → C 판정 → D 원고 → E 수치 대조 → F 내용 검토 → 승인 → G 빌드), 도구 계획, 사람 개입 지점, 수용 기준, 결정 기록(D01~D09).

### 2. 도구 연결(입출력 스키마, 실패 처리, 권한 최소화)
| 도구 | 입력 → 출력 | 실패하면 | 권한 |
|---|---|---|---|
| ① `fetch_patch_notes` | `{url}` → `{title, version, date, summary_image_url, text}` | 공식 주소 아님·본문 없음 → 즉시 중단·안내, 네트워크·5xx는 1회 재시도 | 읽기, `www.leagueoflegends.com` 패치 노트 경로만 |
| ② `load_ddragon` | 버전 → 챔피언·아이템·룬 이름 | 이름 검사·이미지 없이 진행 | 읽기 |
| ③ `read_official_summary` | 요약 이미지 → `{status, regions, unmatched}` | 이미지 없음·이름 불일치 → 그 항목만 개발자 설명·규칙표로 판정, 승인 화면 표시 | 읽기, Riot CMS 이미지만 |
| ④ `submit_selection` | `select_json` → 판정(`display`)·`problems` | 문제 있으면 되돌림(최대 3) | 실행 폴더 쓰기만 |
| ⑤ `submit_draft` | `draft_json` → 수치 대조 `failures` + 검토 `issues` | 실패면 되돌림(최대 3), 상한이면 멈추고 승인 화면 | 실행 폴더 쓰기만 |
| ⑥ 빌드(사람 승인 뒤만) | 승인된 원고 → HTML·PNG | 승인 없음·승인 뒤 원고 변경 → 거부 | 실행 폴더 쓰기만 |

- 게시·발송·삭제 도구는 없습니다. 브라우저는 서버가 정한 도구만 부를 수 있고, 모델 키는 서버 환경 변수에만 있습니다.
- 하네스에서는 쓰기 훅(`guard_write.py`, `guard_bash.py`)이 `runs/` 밖 쓰기를 막습니다(실제로 막은 기록: 실패 사례 표).

### 3. 에이전트 루프, 상태, 종료 조건
- 루프(`web/app.js`): 모델이 계획 한 문장 + 도구 호출 → 서버가 실행 → 결과를 모델에게 돌려줌 → 모델이 다음 행동 결정. 대조 실패를 보고 스스로 고친 기록이 실행 로그에 남습니다.
- 상태: 브라우저는 대화 기록·호출 수·토큰·되돌림을, 서버는 실행 폴더의 단계 파일(`01_collect` … `07_build`)과 `state.json`(끝난 단계, 되돌림 횟수, 승인 지문)을 가집니다.
- 종료 조건: 승인 요청, 되돌림 3회 초과(`state.py`가 거부 → 승인 화면), 모델 호출 24회, 15분, 수집 실패(즉시 중단).

### 4. 승인 지점, 실행 로그, 세팅 비교, 실패 사례
- 승인 화면: 수치 대조 결과, 판정 근거(공식 판정 / 개발자 설명 / 규칙표), 일부 조정 이유, 뺀 변경점, 확인 필요 항목. 승인은 원고의 SHA-256을 기록하고, 승인 뒤 원고가 바뀌면 빌드를 거부합니다.
- 실행 로그: 화면에 단계별 계획·도구·결과, 서버에 `run_log.md`(단계별 시각·시간·토큰).
- [세팅 변화 비교](docs/experiments.md): 공식 요약 이미지 판정 켬/끔(공식과 일치 77/77 vs 57/77), 하네스(Claude) vs 웹(Gemini), 'N당' 규칙 전후.
- [실패 사례 표](docs/failures.md): 원인 단계·증상·조치.

### 5. 배포, 수용 기준 재확인, 확장
- 배포: 화면은 GitHub Actions → Pages(`.github/workflows/pages.yml`), 서버는 Render(`Dockerfile`, `render.yaml`).
- 수용 기준 재확인: 아래 표.
- 확장: **멀티 에이전트**. 하네스는 분류·원고·검토 서브에이전트 3명, 웹 앱은 계획·원고 에이전트와 별도 검토 에이전트(F단계, 다른 지시문으로 원고를 평가)로 나뉩니다. 자동 트리거(새 패치 노트 감지)는 하지 않았습니다.

## 수용 기준 재확인
<!-- ACCEPTANCE_TABLE -->

## 직접 돌려 보기
```bash
# 서버 (키는 .env에, 저장소에는 .env.example만)
GEMINI_API_KEY=... ALLOWED_ORIGINS=http://localhost:8081 python -I server/app.py
# 화면
python -m http.server 8081 --directory web   # http://localhost:8081/?api=http://localhost:8000
# 도구 자체 검사
python -I scripts/test_tools.py
```
하네스는 이 폴더에서 Claude Code를 열고 "patch-cardnews 스킬로 26.24 카드뉴스 만들어 줘"라고 하면 됩니다.

## 출처와 권리
비상업 팬 프로젝트입니다. 패치 노트 본문·요약 이미지·챔피언 이미지는 Riot Games의 것입니다(League of Legends 공식 사이트, Data Dragon). League of Legends는 Riot Games, Inc.의 상표이며, 이 프로젝트는 Riot Games가 보증하지 않습니다. 저장소에는 패치 노트 원문 전체를 올리지 않습니다(`runs/` 제외).

## 회고
<!-- 직접 작성: 잘된 점, 아쉬운 점, 다음에 바꿀 점 -->
