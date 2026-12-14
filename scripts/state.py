"""실행 상태: 끝난 단계, 되돌림 횟수(최대 3), 사람 승인. runs/<버전>/state.json

python -I scripts/state.py runs/<버전> status
python -I scripts/state.py runs/<버전> done <단계>      # 01_collect … 07_build
python -I scripts/state.py runs/<버전> rollback <사유>   # 4번째는 거부(종료 코드 3)
python -I scripts/state.py runs/<버전> rewrite           # 사람이 [다시 쓰기]를 고름: 되돌림 0으로, 승인 취소
python -I scripts/state.py runs/<버전> approve [--accept-issues]
  승인은 사람이 승인 화면에서 [승인]을 고른 뒤에만 실행한다. 지금 05_draft.json 의 지문을 기록하므로,
  승인 뒤 원고가 바뀌면 빌더가 거부한다. 대조 실패가 남아 있으면 --accept-issues 없이는 거부한다.
python -I scripts/state.py runs/<버전> log <단계> <누가> <토큰|-> <ms|-> [메모]
  실행 로그 한 줄. 누가 = code | agent:<이름> | human | main. 서브에이전트는 완료 알림의 토큰·시간을 그대로 적는다.
python -I scripts/state.py runs/<버전> report       # run_log.md (단계별 시각·경과·토큰 표)
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, save, setup_stdout, sha256  # noqa: E402

MAX_ROLLBACKS = 3
EXIT_LIMIT = 3


def now():
    return datetime.now().isoformat(timespec="seconds")


def write_report(run, st):
    """단계별 실행 로그 표. 경과는 앞 기록과의 시각 차이(사람이 기다린 시간 포함)."""
    rows = ["| 시각 | 단계 | 누가 | 경과(초) | 에이전트 시간(초) | 토큰 | 메모 |", "|---|---|---|---|---|---|---|"]
    prev, total_tokens, human_wait = None, 0, 0
    for e in st["log"]:
        at = datetime.fromisoformat(e["at"])
        gap = "" if prev is None else str(int((at - prev).total_seconds()))
        if gap and e["who"] == "human":
            human_wait += int(gap)
        prev = at
        total_tokens += e["tokens"] or 0
        rows.append(f"| {e['at'][11:]} | {e['step']} | {e['who']} | {gap} | "
                    f"{'' if e['ms'] is None else round(e['ms'] / 1000)} | {e['tokens'] or ''} | {e['note']} |")
    first, last = (datetime.fromisoformat(st["log"][i]["at"]) for i in (0, -1)) if st["log"] else (None, None)
    head = [f"# 실행 로그 {run.name}", f"- 처음~마지막 기록: {int((last - first).total_seconds()) if first else 0}초",
            f"- 사람 대기를 뺀 시간: {int((last - first).total_seconds()) - human_wait if first else 0}초"
            f" (승인 화면에서 기다린 {human_wait}초 제외)",
            f"- 서브에이전트 토큰 합계(참고용): {total_tokens:,}",
            f"- 되돌림: {st['rollbacks']}/{MAX_ROLLBACKS}", "",
            "토큰 기록의 한계(그래서 비교는 시간·되돌림 위주로 한다):",
            "- 메인 대화(오케스트레이터)가 쓴 토큰은 스크립트에서 잴 수 없어 빠져 있다.",
            "- 서브에이전트 토큰은 완료 알림의 값을 옮긴 것이다. 이어서 부른 에이전트(SendMessage)는 누적값일 수 있어 합계가 부풀 수 있다.",
            "- 입력·출력·캐시 토큰을 나누지 않은 합계라 비용으로 바로 바꿀 수 없다.", ""]
    (run / "run_log.md").write_text("\n".join(head + rows) + "\n", encoding="utf-8")
    print(f"실행 로그 → {run / 'run_log.md'}")


def main():
    setup_stdout()
    run, cmd, *rest = Path(sys.argv[1]), *sys.argv[2:]
    path = run / "state.json"
    st = load(path, {"steps": {}, "rollbacks": 0, "rollback_log": [], "approved": None})
    st.setdefault("log", [])
    if cmd == "done":
        st["steps"][rest[0]] = now()
    elif cmd == "rollback":
        if st["rollbacks"] >= MAX_ROLLBACKS:
            print(f"되돌림 상한({MAX_ROLLBACKS}회) 초과: 멈추고 사람에게 남은 문제를 보여 준다.")
            return EXIT_LIMIT
        st["rollbacks"] += 1
        st["rollback_log"].append({"at": now(), "reason": " ".join(rest)})
        st["approved"] = None
    elif cmd == "rewrite":
        st.update(rollbacks=0, approved=None)
        st["rollback_log"].append({"at": now(), "reason": "사람이 다시 쓰기 요청"})
    elif cmd == "approve":
        check = load(run / "06_check.json")
        draft_sha = sha256(run / "05_draft.json")
        if check["draft_sha256"] != draft_sha:
            print("거부: 승인하려는 원고가 마지막 대조 뒤에 바뀌었다. check_draft.py 를 다시 실행할 것.")
            return 1
        if not check["passed"] and "--accept-issues" not in rest:
            print("거부: 대조 실패가 남아 있다. 사람이 그대로 진행하기로 했을 때만 --accept-issues.")
            return 1
        st["approved"] = {"at": now(), "draft_sha256": draft_sha, "with_issues": not check["passed"]}
    elif cmd == "log":
        step, who, tokens, ms, *note = rest
        st["log"].append({"at": now(), "step": step, "who": who,
                          "tokens": None if tokens == "-" else int(tokens),
                          "ms": None if ms == "-" else int(ms), "note": " ".join(note)})
    elif cmd == "report":
        write_report(run, st)
    elif cmd != "status":
        print(__doc__)
        return 2
    save(path, st)
    print(f"단계 {list(st['steps'])}, 되돌림 {st['rollbacks']}/{MAX_ROLLBACKS}, "
          f"승인 {'있음' if st['approved'] else '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
