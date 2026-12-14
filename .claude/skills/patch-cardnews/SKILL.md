---
name: patch-cardnews
description: 롤(리그 오브 레전드) 공식 패치 노트 주소로 랭크(소환사의 협곡) 관련 변경점 카드뉴스(HTML·PNG)를 만드는 하네스 오케스트레이터. 수집 → 분류 → 판정 → 원고 → 수치 대조 → 내용 검토 → 사람 승인 → 빌드 순서로 진행한다. "패치 카드뉴스 만들어줘", "26.24 패치 노트로 카드뉴스", leagueoflegends.com 패치 노트 주소를 주며 정리를 부탁할 때 사용한다. "원고 다시 써줘", "승인할게", "직접 고쳤어", "빌드만 다시", "이어서 해줘", "이전 실행 결과 수정"처럼 진행 중인 실행의 후속 요청에도 사용한다. PRD 문서 수정이나 웹 앱(Pages·Render) 개발 요청에는 쓰지 않는다.
hooks:
  PreToolUse:
    - matcher: "Write|Edit"
      hooks:
        - type: command
          command: python -I "$CLAUDE_PROJECT_DIR/scripts/guard_write.py"
    - matcher: "Bash|PowerShell"
      hooks:
        - type: command
          command: python -I "$CLAUDE_PROJECT_DIR/scripts/guard_bash.py"
---

# 롤 패치 카드뉴스 오케스트레이터

**실행 모드:** 서브에이전트 위임. 메인(이 스킬을 읽은 에이전트)이 코드 도구를 직접 실행하고, 판단이 필요한 세 단계만 서브에이전트를 한 번씩 부른다.

| 단계 | 누가 | 무엇을 | 결과 파일(`runs/<버전>/`) |
|---|---|---|---|
| A 수집 | 코드 | `scripts/fetch_patch.py` ①, `scripts/ddragon.py` ④, `scripts/official.py fetch`(요약 이미지) | `01_collect.json`, `01_source.txt`, `01_summary.png`, `02_ddragon.json` |
| B·C 분류 | `patch-classifier` | 요약 이미지 읽기, 넣을 것·뺄 것, 원문 줄, 개발자 설명 | `01_official_raw.json`, `03_select.json` |
| C 판정 | 코드 | `official.py check`(이름 대조) → `judge.py`: 공식 판정 → 개발자 설명 → 규칙표, 일부 조정 | `01_official.json`, `04_judge.json` |
| D 원고 | `card-writer` | 카드 원고 | `05_draft.json` |
| E 수치 대조 | 코드 | `scripts/check_draft.py` ②: 글자 대조, 누락, 숫자, 제외 단어 | `06_check.json`, `approval_sheet.md` |
| F 내용 검토 | `draft-reviewer`(읽기 전용) | 과장, 범위, 묶음, 읽기 | `06_review.json`(메인이 저장) |
| 승인 | **사람** | 승인 / 다시 쓰기 / 직접 고치기 | `state.json`의 `approved` |
| G 빌드 | 코드 | `scripts/build_cards.py` ③ | `07_build/` |

## 지켜야 할 선(사용자 요구사항)
1. **승인 전에는 빌드하지 않는다.** 사람이 [승인]을 고른 뒤에만 `state.py approve`를 실행한다. 메인이 승인을 대신 고르지 않는다. 빌더는 승인 지문이 없거나 원고가 바뀌면 거부한다.
2. **수치·근거 대조는 코드로 한다.** 메인과 에이전트는 "맞아 보인다"는 판단으로 E단계를 건너뛰거나 결과를 뒤집지 않는다.
3. **검토 에이전트는 원고를 고치지 않는다.** 고치는 것은 card-writer만 한다.
4. **되돌림은 최대 3회다.** 되돌리기 전에 `state.py rollback`을 실행하고, 종료 코드가 3이면 즉시 멈추고 승인 화면으로 간다.
5. **쓰기는 `runs/` 안에서만 한다(예외: `docs/failures.md`).** 이 스킬과 두 에이전트의 Write/Edit는 `guard_write.py` 훅이 막는다. Bash는 리다이렉트(`>`, `tee`)로 아무 데나 쓸 수 있으므로 이 스킬이 켜진 동안은 `guard_bash.py` 훅이 **`python -I scripts/<허용 스크립트>.py <runs/ 안 경로>` 형태만** 허용한다(`;`, `&&`, `|`, `>`, `$` 금지). 파일 읽기는 Read/Grep, 이미지 보기는 Read로 한다. 게시·발송·업로드(아티팩트 게시, 메일, 메신저, git push)는 이 작업에서 하지 않는다.
6. **실행 로그를 남긴다.** 각 단계가 끝나면 `state.py R log <단계> <누가> <토큰|-> <ms|-> [메모]`를 한 줄 적는다. 서브에이전트는 완료 알림의 `subagent_tokens`·`duration_ms`를 그대로 옮긴다(추측하지 않는다). 코드 단계는 `code - -`. 끝에 `state.py R report`로 `R/run_log.md`를 만든다.
7. **실패는 버리지 않는다.** 단계가 실패하거나 되돌림·사람 수정이 생기면 `docs/failures.md`(runs/는 git에 올리지 않으므로 여기) 표(날짜, 패치, 원인 단계, 증상, 조치)에 한 줄 추가한다.

모든 스크립트는 프로젝트 루트에서 `python -I scripts/<이름>.py runs/<버전> …`으로 실행한다. 아래 `R`은 `runs/<버전>`이다.

## 0단계: 이어 하기 확인
1. 주소에서 버전을 알 수 있고 `R/state.json`이 있으면 `python -I scripts/state.py R status`로 끝난 단계를 본다.
   - 사용자 요청이 "승인", "다시 쓰기", "직접 고쳤어", "빌드만 다시"면 해당 지점으로 바로 간다.
   - 아니면 마지막으로 끝난 단계 다음부터 이어 간다. 이어 가는지 새로 하는지 사용자에게 한 줄로 알린다.
2. 같은 버전을 새 원문으로 처음부터 하라고 하면 `R`을 `R_<YYYYMMDD-HHMM>`으로 이름을 바꿔 보관한 뒤 시작한다.
3. 없으면 A부터 시작한다.

## A. 수집
```
python -I scripts/fetch_patch.py <주소>        # 출력 JSON의 run_dir이 R
python -I scripts/ddragon.py R
python -I scripts/official.py R fetch           # 요약 이미지 → R/01_summary.png (없거나 실패해도 진행)
python -I scripts/state.py R done 01_collect
python -I scripts/state.py R done 02_ddragon
```
- fetch가 "중단:"으로 끝나면(공식 주소 아님, 본문 없음, 네트워크 1회 재시도 후 실패) **멈추고** 그 문장을 사용자에게 보여 준다.
- ddragon 실패는 기록만 하고 진행한다(이름 확인·이미지 없이).

## B·C. 분류와 판정
1. `Agent(subagent_type: "patch-classifier", prompt: "실행 폴더 R. patch-classify 스킬대로 (01_summary.png가 있으면) 01_official_raw.json과 03_select.json을 써라.")`
2. `python -I scripts/official.py R check` → `01_official.json`. status가 ok가 아니면(이미지 없음, 이름 불일치) 그 항목은 judge가 기존 방식으로 판정하고 승인 화면 맨 위에 표시된다. 멈추지 않는다.
3. `python -I scripts/judge.py R`
   - 종료 코드 1이면 `04_judge.json`의 `problems`를 붙여 patch-classifier를 **한 번 더** 부른다(이 재시도는 D↔E/F 되돌림 횟수에 넣지 않는다). 두 번째도 실패하면 멈추고 problems를 사용자에게 보여 준다.
4. `state.py R done 03_select`, `state.py R done 04_judge`

## D → E → F 반복 (되돌림 최대 3회)
```
D: Agent(subagent_type: "card-writer", prompt: "실행 폴더 R. card-draft 스킬대로 05_draft.json을 써라. [되돌림이면: 고칠 목록]")
   state.py R done 05_draft
E: python -I scripts/check_draft.py R      # 카드 수는 이 출력("카드: 원고 N장 + 출처 1장")을 쓴다. 에이전트 보고를 옮기지 않는다
   종료 코드 1 → state.py R rollback "수치 대조 실패 N건"
                 → 종료 코드 3이면 [승인 화면]으로. 아니면 failures를 붙여 D로.
   state.py R done 06_check
F: Agent(subagent_type: "draft-reviewer", prompt: "실행 폴더 R. card-draft 스킬의 검토 기준으로 검토하고 JSON만 돌려줘라.")
   돌려받은 JSON을 그대로 R/06_review.json에 Write
   pass=false → state.py R rollback "내용 검토 N건"
                → 종료 코드 3이면 [승인 화면]으로. 아니면 issues를 붙여 D로(D 다음 E부터 다시).
   pass=true → state.py R done 06_review, 다시 check_draft.py R 실행(승인 화면에 검토 결과 반영)
```
- 검토 issue가 판정·범위처럼 **분류 단계의 문제**를 가리키면(예: 넣어야 할 항목이 제외됨) 원고로 되돌리지 말고 승인 화면에 그대로 올린다. 범위를 바꿀지는 사람이 정한다.

## 승인 화면
1. `R/approval_sheet.md`를 읽어 채팅에 보여 준다. 길면 요약(대조 결과, 확인 필요 항목, 뺀 변경점, 카드별 제목·항목)을 보여 주고 파일 전체 경로를 함께 준다.
2. `AskUserQuestion`으로 묻는다: **승인** / **다시 쓰기**(고칠 점 입력) / **직접 고치기**. 되돌림 상한을 넘었거나 대조 실패가 남았으면 **남은 문제 그대로 진행**도 선택지에 넣는다.
3. 답에 따라:
   - 승인 → `state.py R approve` → G
   - 남은 문제 그대로 진행 → `state.py R approve --accept-issues` → G
   - 다시 쓰기 → `state.py R rewrite` → 고칠 점을 card-writer에 넘겨 D부터 다시(되돌림은 0부터 다시 센다)
   - 판정을 바꿔 달라는 답(주로 "확인 필요" 항목, 예: "직스는 상향") → `R/overrides.json`에 `{"<id>": {"verdict": "상향|하향|조정|신규|제거", "note": "사용자: <이유> (<날짜>)"}}`를 추가한다 → `judge.py R` → card-writer에 그 항목의 판정·카드 위치만 고치게 한다 → E부터. 사람이 직접 정한 판정은 승인 화면 「판정 근거」에 "사람 판단"으로 나온다. 원고의 verdict를 직접 고치지 않는다(대조기가 04와 다르다고 막는다).
   - 범위를 바꿔 달라는 답(넣을 줄·뺄 줄) → patch-classifier에 그 부분만 고치게 한다 → `judge.py R` → `state.py R rewrite` → D부터.
   - 직접 고치기 → `R/05_draft.json`을 사용자가 직접 고치게 경로를 알려 주고 기다린다. "고쳤다"는 답을 받으면 E(`check_draft.py`)부터 다시 하고 승인 화면을 다시 띄운다.

## G. 빌드
```
python -I scripts/build_cards.py R
python -I scripts/state.py R done 07_build
```
- 거부("승인이 없다", "원고가 바뀌었다")면 승인 화면으로 돌아간다.
- PNG 실패는 원고를 건드리지 않고 오류만 보여 준다. 빌드만 다시 실행할 수 있다.
- 끝나면 `state.py R report`로 실행 로그를 만들고, `R/07_build/index.html`과 PNG 경로, `R/run_log.md`의 단계별 시간·토큰 요약을 알려 준다. 게시는 하지 않는다.

## 오류 처리
| 상황 | 대응 |
|---|---|
| 서브에이전트가 결과 파일을 안 쓰고 끝남 | 같은 프롬프트로 1회 다시 부른다. 또 실패하면 멈추고 보고한다 |
| 사용량 한도, 인증 만료, 권한 거부 | 다시 시도하지 않는다. 끝난 단계(`state.py status`)와 남은 단계를 보고한다 |
| 에이전트 보고와 파일 내용이 다름 | 파일이 기준이다. 코드 검사 결과로 판단한다 |
| 메인이 빈 곳을 채워야 할 때 | 직접 확인한 사실만 채운다. 에이전트의 판단(왜 뺐는지 등)은 지어내지 않는다 |
| Bash 훅이 거부함 | 다른 셸 명령으로 우회하지 않는다. 읽기는 Read/Grep, 쓰기는 스크립트로. 스크립트로 안 되는 일이면 사용자에게 알린다 |

## 테스트 시나리오
**정상 흐름:** 26.24 주소 → A(221줄, 요약 이미지) → 분류(이미지: 하향 8·상향 9·체계 1, 신규 구역은 스킨이라 이름 불일치로 기록 / 클래식 우르곳·아수라장·스킨·랭크 장식·시스템 사양은 제외) → official ok → judge(공식 판정, 샤코 "하향 - 일부 조정") → 원고 → 대조 통과 → 검토 통과 → 승인 화면 → [승인] → 카드 HTML·PNG → run_log.md.

**오류 흐름 0(공식 판정 없음):** 요약 이미지가 없거나 이름이 안 맞음 → official unavailable/partial → 해당 항목은 개발자 설명 → 규칙표로 판정, 승인 화면 맨 위 「공식 판정 확인」에 표시.

**오류 흐름 1(대조 실패):** 원고가 수치 줄의 띄어쓰기를 바꿈 → check_draft 실패 → rollback 1/3 → writer가 그 줄만 고침 → 통과.

**오류 흐름 2(상한 초과):** 세 번 되돌린 뒤에도 실패 → `state.py rollback` 종료 코드 3 → 멈추고 승인 화면에 남은 실패를 표시 → 사람이 [직접 고치기] 또는 [남은 문제 그대로 진행] 선택.

**오류 흐름 3(승인 우회 시도):** 승인 없이 `build_cards.py` 실행 → "거부: 사람 승인이 없다" → 승인 화면으로.

**오류 흐름 4(잘못된 주소):** 공식 패치 노트가 아닌 주소 → fetch "중단: 공식 롤 패치 노트 주소가 아닙니다" → 멈춤.
