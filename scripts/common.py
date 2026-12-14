"""스크립트끼리 같은 규칙(공백 정리, 원문 구조)을 쓰도록 모아 둔 작은 도구."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"


def norm(s):
    """대조 기준: 글자는 그대로, 공백만 한 칸으로."""
    return " ".join(str(s).split())


def load(path, default=None):
    p = Path(path)
    if not p.exists():
        if default is not None:
            return default
        sys.exit(f"중단: {p.name} 이 없습니다 ({p})")
    return json.loads(p.read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_lines(run):
    """01_source.txt → [(## 절 제목, 본문 줄)] 와 대조용 원문(공백 정리)."""
    text = (Path(run) / "01_source.txt").read_text(encoding="utf-8")
    rows, section = [], ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        rows.append((section, line))
    return rows, norm(text)


def strip_marker(line):
    """원문 줄 앞의 표시(-, >, #)를 뗀 본문."""
    for p in ("- ", "> ", "#### ", "### ", "## "):
        if line.startswith(p):
            return line[len(p):]
    return line


def setup_stdout():
    sys.stdout.reconfigure(encoding="utf-8")
