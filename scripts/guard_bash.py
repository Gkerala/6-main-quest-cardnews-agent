"""PreToolUse 훅(Bash·PowerShell): 하네스 실행 중 Bash 로는 이 프로젝트의 정해진 스크립트만 돌린다.

Write/Edit 훅(guard_write.py)은 Bash 의 리다이렉트(>, tee, cp …)를 막지 못한다. 그래서 오케스트레이터 스킬이
켜져 있는 동안은 Bash 명령을 아래 형태 하나로 제한한다(종료 코드 2 = 거부, 사유는 stderr 로 모델에게).

  python -I scripts/<허용 스크립트>.py <인자…>
  - 셸 연결·리다이렉트·치환 문자(; & | > < ` $ 줄바꿈)는 쓸 수 없다.
  - 경로처럼 보이는 인자(/ 또는 \\ 포함, https:// 제외)는 runs/ 안이어야 한다.
읽기는 Read/Grep/Glob 도구로 한다.
"""
import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, RUNS  # noqa: E402

ALLOWED = {"fetch_patch", "ddragon", "official", "judge", "check_draft", "state", "build_cards", "test_tools"}
SHELL_META = re.compile(r"[;&|<>`$\n\r]")


def check(command, cwd="."):
    """허용이면 None, 거부면 사유."""
    if SHELL_META.search(command):
        return "셸 연결·리다이렉트·치환(; & | > < ` $)은 쓸 수 없다"
    try:
        args = shlex.split(command)
    except ValueError as e:
        return f"명령을 읽을 수 없다: {e}"
    if len(args) < 3 or args[0] not in ("python", "python3", "py") or args[1] != "-I":
        return "형태는 'python -I scripts/<스크립트>.py …' 하나뿐이다"
    script = (Path(cwd) / args[2]).resolve() if not Path(args[2]).is_absolute() else Path(args[2]).resolve()
    if script.parent != (ROOT / "scripts").resolve() or script.stem not in ALLOWED or script.suffix != ".py":
        return f"허용 스크립트가 아니다: {args[2]} (허용: {', '.join(sorted(ALLOWED))})"
    for a in args[3:]:
        if a.startswith("https://") or not re.search(r"[/\\]", a):
            continue
        p = (Path(cwd) / a).resolve() if not Path(a).is_absolute() else Path(a).resolve()
        if not p.is_relative_to(RUNS.resolve()):
            return f"경로 인자는 runs/ 안이어야 한다: {a}"
    return None


def main():
    sys.stderr.reconfigure(encoding="utf-8")
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    reason = check(data.get("tool_input", {}).get("command", ""), data.get("cwd", "."))
    if reason is None:
        return 0
    sys.stderr.write(f"거부(하네스 Bash 제한): {reason}. 읽기는 Read/Grep 도구를 쓴다.\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
