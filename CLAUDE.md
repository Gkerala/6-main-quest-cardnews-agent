# 메인퀘스트05 cardnews-agent

요구사항 기준 문서는 `PRD.md`다.

## 하네스: 롤 패치 카드뉴스

**목표:** 공식 패치 노트 주소 하나로 협곡 랭크 관련 변경점을 원문 수치 그대로 담은 카드뉴스(HTML·PNG)를 만든다. 원고는 사람이 승인한 뒤에만 빌드한다.

**호출 조건:** 롤 패치 노트로 카드뉴스를 만들거나, 진행 중인 실행을 승인·다시 쓰기·직접 고치기·재빌드할 때 `patch-cardnews` 스킬을 사용한다. PRD 수정이나 웹 앱(Pages·Render) 개발에는 쓰지 않는다. 단순 질문에는 직접 답한다.

**변경 이력:**
| 날짜 | 변경 내용 | 대상 | 사유 |
| --- | --- | --- | --- |
| 2026-12-14 | Harness v2로 처음 구성(서브에이전트 위임: 분류·원고·검토 3명 + 코드 도구) | 전체 | 사용자 선택 안 1 |
| 2026-12-14 | 협곡 랭크에 영향을 주는 버그 수정 줄을 system으로 넣는다 | patch-classify | 26.24 시험 실행에서 사용자 결정 |
| 2026-12-14 | 사람 판정(`overrides.json`) 추가, "확인 필요"는 사람이 정한다 | judge.py, patch-cardnews | 직스 판정(사용자: 상향) |
| 2026-12-14 | 카드 넘침 자동 축소(최소 0.7배)·넘치면 빌드 실패, 수치 줄 고정폭 글꼴 제거 | build_cards.py | 26.24 빌드에서 4번 카드 잘림 |
| 2026-12-14 | 본문 카드 글자 배율을 가장 작은 값 하나로 통일 | build_cards.py | 사용자: 3·4페이지 글자 크기 다름 |
| 2026-12-14 | 한눈에 보기: 초상화 표시, 챔피언/아이템·룬 구역 분리, 구역 안 판정별 열 | build_cards.py | 사용자 수정 요청 |
| 2026-12-14 | 한눈에 보기를 아이콘 타일(초상화 아래 이름)로, 판정 그룹은 위아래 배치 | build_cards.py | 사용자 수정 요청 |
| 2026-12-14 | 판정에 신규·제거 추가(원문 근거 문장 `change_note` 필수, 코드가 키워드·원문 대조) | judge.py, build_cards.py, patch-classify, card-draft | 사용자: 추가되는 경우 고려 |
| 2026-12-14 | 판정 1순위를 공식 판정(패치 요약 이미지)으로. `official.py`(이미지 받기·Data Dragon 한/영 이름 대조, 오독 힌트), 판정 뒤 "- 일부 조정" 표시 | official.py, judge.py, check_draft.py, build_cards.py, patch-classify, card-draft | PRD 판정 규칙 수정(사용자) |
| 2026-12-14 | Bash·PowerShell 훅(`guard_bash.py`): 하네스 중에는 `python -I scripts/<허용>.py <runs/ 경로>`만 | patch-cardnews | Write/Edit 훅으로는 셸 리다이렉트 쓰기를 못 막음 |
| 2026-12-14 | 단계별 시간·토큰 로그(`state.py log/report` → run_log.md), 실패 사례 표(`docs/failures.md`) | state.py, patch-cardnews | PRD 6장 실행 로그, 7장 실패 사례 |
| 2026-12-14 | 실패 사례 표를 `docs/failures.md`로 이동(쓰기 훅 예외 1개) | guard_write.py, patch-cardnews | runs/는 git에 안 올라감(사용자) |
| 2026-12-14 | 카드 수는 check_draft.py가 센다(06_check.json `cards`, 승인 화면) | check_draft.py, card-writer | 원고 담당의 장수 보고가 두 번 틀림 |
| 2026-12-14 | 규칙표에 최대 마나·보호막 추가(마나 소모는 상향 쪽 그대로) | judge.py | PRD 규칙표 수정(사용자) |
| 2026-12-14 | run_log.md에 사람 대기 뺀 시간, 토큰 기록의 한계 | state.py | 사용자: 시간·되돌림 위주 비교 |
| 2026-12-14 | 공식 '조정' 구역 지원, 규칙표 'N당' 역수 비교 | official.py, judge.py | 26.21·26.22 반복 실패(하네스 세션은 쓰기 훅이 막아 밖에서 수정) |
| 2026-12-14 | 웹 앱(Pages) + Render 중계 서버(server/app.py)가 같은 scripts/를 도구로 사용 | server/, web/ | PRD D03·D08 |
| 2026-12-14 | 규칙표를 롤의 모든 능력치 옵션으로 확장(+충전 시간, 소모가 있으면 소모 쪽), 공식 '조정' 판정 테스트 | judge.py, PRD.md, test_tools.py | 사용자 결정(모든 능력치 옵션) |
| 2026-12-14 | 저장본: 승인·빌드 결과를 examples/<버전>/ 에 원문 SHA-256과 저장, 웹 앱은 지문이 같으면 모델 없이 표시 | save_example.py, server/app.py(/api/source, meta.json), web/app.js, pages.yml | 사용자: 수정이 아니면 다시 호출할 필요 없음(무료 한도 절약) |
| 2026-12-14 | 카드 디자인 개선: 항목마다 스플래시 머리·이전/이후 줄·바뀐 숫자 강조, 표지 판정별 개수, 작은 항목 두 개씩 한 장 | build_cards.py, examples/ | 사용자: 카드뉴스 보기 불편 → 업계 방식 조사 후 적용, 장수는 안 2(작은 항목 묶기) |
| 2026-12-14 | 카드 보기를 캐러셀로(좌우로 넘기기: CSS 스크롤 스냅 + 버튼·방향키·터치, 라이브러리 없음) | build_cards.py(index.html), web/ | 사용자: 휠로 내려 보지 말고 카드 넘기듯 |
