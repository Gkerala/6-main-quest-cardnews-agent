"""PreToolUse 훅: Write/Edit 대상이 runs/ 밖이면 막는다(종료 코드 2 = 거부, 사유는 stderr로 모델에게).

하네스 에이전트(patch-classifier, card-writer)와 오케스트레이터 스킬의 frontmatter 훅에서 부른다.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, RUNS  # noqa: E402

# runs/ 밖 예외는 실패 사례 표 하나(runs/는 git에 안 올라가서 docs/에 둔다, 사용자 지시 2026-12-14)
EXTRA = (ROOT / "docs" / "failures.md").resolve()


def allowed(file_path, cwd="."):
    if not file_path:
        return False
    p = Path(file_path)
    p = (p if p.is_absolute() else Path(cwd) / p).resolve()
    return p.is_relative_to(RUNS.resolve()) or p == EXTRA


def main():
    sys.stderr.reconfigure(encoding="utf-8")
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))  # Windows 기본 cp949로 읽으면 한글 경로가 깨진다
    path = data.get("tool_input", {}).get("file_path", "")
    if allowed(path, data.get("cwd", ".")):
        return 0
    sys.stderr.write(f"거부: 이 하네스는 결과 폴더(runs/)와 docs/failures.md에만 쓸 수 있다. 대상: {path}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
