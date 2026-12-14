"""승인·빌드가 끝난 결과를 examples/<버전>/ 에 저장본으로 남긴다. 웹 앱은 같은 원문이면 모델 없이 이걸 보여 준다.

python -I scripts/save_example.py runs/<버전>                          # 하네스 실행 폴더
python -I scripts/save_example.py https://cardnews-agent.onrender.com <run_id>   # 배포 서버 실행

저장본의 열쇠는 (패치 버전, 원문 SHA-256). 핫픽스는 같은 페이지에 덧붙으므로 원문이 바뀌면 지문이 달라져 새로 만든다.
"""
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load, save, setup_stdout  # noqa: E402

EXAMPLES = ROOT / "examples"
KEEP = ("approval_sheet.md", "run_log.md")


def source_sha(text):
    """서버(fetch_patch 의 text)와 같은 기준: 줄바꿈 \\n 의 UTF-8 바이트."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def from_local(run):
    st, meta = load(run / "state.json"), load(run / "01_collect.json")
    if not st.get("approved") or not (run / "07_build").is_dir():
        sys.exit("중단: 승인·빌드가 끝난 실행만 저장한다.")
    out = EXAMPLES / meta["version"]
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for f in (run / "07_build").iterdir():
        if f.suffix in (".html", ".png"):
            shutil.copy2(f, out / f.name)
    for name in KEEP:
        if (run / name).exists():
            shutil.copy2(run / name, out / name)
    text = (run / "01_source.txt").read_text(encoding="utf-8")
    return out, {"version": meta["version"], "url": meta["url"], "title": meta["title"],
                 "source_sha256": source_sha(text), "approved_at": st["approved"]["at"], "source": "harness"}


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def from_server(api, run_id):
    base = f"{api.rstrip('/')}/api/file/{run_id}"
    meta = json.loads(get(f"{base}/07_build/meta.json"))
    out = EXAMPLES / meta["version"]
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for name in meta["files"] + ["index.html"]:
        (out / name).write_bytes(get(f"{base}/07_build/{name}"))
    for name in KEEP:
        try:
            (out / name).write_bytes(get(f"{base}/{name}"))
        except OSError:
            pass
    return out, {k: meta[k] for k in ("version", "url", "title", "source_sha256", "approved_at")} | {"source": "web"}


def main():
    setup_stdout()
    if len(sys.argv) == 2:
        out, meta = from_local(Path(sys.argv[1]))
    elif len(sys.argv) == 3:
        out, meta = from_server(sys.argv[1], sys.argv[2])
    else:
        print(__doc__)
        return 2
    meta["cards"] = sorted(p.name for p in out.glob("card_*.png"))
    save(out / "meta.json", meta)
    index = load(EXAMPLES / "index.json", {})
    index[meta["version"]] = meta
    save(EXAMPLES / "index.json", dict(sorted(index.items())))
    print(f"저장본 {meta['version']}: 카드 {len(meta['cards'])}장, 원문 지문 {meta['source_sha256'][:12]}… → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
