"""공식 판정(패치 요약 이미지). 판정 규칙 1순위(PRD 3장, 2026-12-14 수정).

python -I scripts/official.py runs/<버전> fetch
  → 01_collect.json 의 summary_image_url 을 받아 01_summary.png 로 저장(Riot CMS 주소만 허용).
python -I scripts/official.py runs/<버전> check
  → 모델이 이미지를 읽어 쓴 01_official_raw.json 의 이름을 Data Dragon·원문과 대조해 01_official.json.

01_official_raw.json(모델이 씀): {"regions": {"하향": ["브라이어", ...], "상향": [...], "체계": [...], "신규": [...]}}
01_official.json(코드가 씀):
  status: ok(하향·상향 이름이 모두 맞음) | partial(일부 안 맞음, 맞은 이름만 씀) | unavailable(이미지·읽기·Data Dragon 없음)
  regions: {구역: [{"name", "kind": champion|item|rune, "ddragon_id"}]}, unmatched: [{"region", "name", "reason"}]
이미지가 없거나 이름이 안 맞는 항목은 judge.py 가 기존 방식(개발자 설명 → 규칙표)으로 판정하고 승인 화면에 표시한다.
"""
import difflib
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, norm, save, setup_stdout  # noqa: E402
from fetch_patch import _ssl_context  # noqa: E402

REGIONS = ("하향", "상향", "조정", "체계", "신규")  # 조정: 26.21·26.22 이미지에 있음
# 영어 이미지(26.23)의 구역 제목 → 한국어 구역
REGION_ALIASES = {"NERFS": "하향", "BUFFS": "상향", "SYSTEMS": "체계", "SYSTEM": "체계", "NEW": "신규", "ADJUSTMENTS": "조정", "ADJUSTED": "조정", "ADJUST": "조정"}
JUDGING = ("하향", "상향", "조정")  # 이 구역 이름이 안 맞으면 status 가 ok 가 아니다
IMAGE_HOST = "cmsassets.rgpub.io"
MAX_BYTES = 10 * 1024 * 1024


def unavailable(run, reason, **extra):
    data = {"status": "unavailable", "reason": reason, "regions": {}, "unmatched": [], **extra}
    save(run / "01_official.json", data)
    print(f"공식 판정 없음 → 기존 방식으로 판정: {reason}")
    return data


def fetch(run):
    url = load(run / "01_collect.json").get("summary_image_url", "")
    if not url:
        return unavailable(run, "패치 노트에서 요약 이미지(1920x1080 PNG)를 찾지 못함")
    u = urlparse(url)
    if u.scheme != "https" or u.hostname != IMAGE_HOST:
        return unavailable(run, f"요약 이미지 주소가 Riot CMS가 아님: {url}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (patch-cardnews)"})
        with urllib.request.urlopen(req, timeout=30, context=_ssl_context()) as res:
            body = res.read(MAX_BYTES + 1)
    except Exception as e:  # 네트워크·HTTP 오류 모두 기존 방식으로
        return unavailable(run, f"요약 이미지를 받지 못함: {type(e).__name__}: {e}", image_url=url)
    if len(body) > MAX_BYTES or not body.startswith(b"\x89PNG"):
        return unavailable(run, "요약 이미지가 PNG가 아니거나 너무 큼", image_url=url)
    (run / "01_summary.png").write_bytes(body)
    print(f"요약 이미지 저장: {run / '01_summary.png'} ({len(body):,} bytes)")
    return {"status": "fetched"}


def loose(s):
    """영어 이름 비교용: 대소문자·공백·따옴표·마침표 무시(K’SANTE = K'Sante, MASTER YI = Master Yi)."""
    return re.sub(r"[\s'’`.\-]", "", s).casefold()


def lookup(name, dd):
    en = {loose(k): v for k, v in dd.get("en_to_ko", {}).items()}
    if loose(name) in en:  # 영어 이름이면 한국어 공식 이름으로 바꿔 아래에서 찾는다
        name = en[loose(name)]
    key = norm(name).replace(" ", "")
    for kind, table in (("champion", "champions"), ("item", "items"), ("rune", "runes")):
        for official, ddid in dd.get(table, {}).items():
            if official.replace(" ", "") == key:
                return {"name": official, "kind": kind, "ddragon_id": ddid}
    return None


def closest(name, candidates, cutoff=0.75):
    """한글을 자모로 풀어(NFD) 비교한다. 음절 단위로 비교하면 '케넌'과 '케넨'이 50%밖에 안 닮아 보인다."""
    jamo = {unicodedata.normalize("NFD", c): c for c in candidates}
    hit = difflib.get_close_matches(unicodedata.normalize("NFD", name), list(jamo), n=1, cutoff=cutoff)
    return jamo[hit[0]] if hit else None


def check(run):
    raw = load(run / "01_official_raw.json", {})
    dd = load(run / "02_ddragon.json", {})
    extra = {"image_url": load(run / "01_collect.json").get("summary_image_url", "")}
    if not (run / "01_summary.png").exists():
        return unavailable(run, "요약 이미지 파일 없음", **extra)
    if not raw.get("regions"):
        return unavailable(run, "이미지를 읽은 결과(01_official_raw.json)가 없음", **extra)
    if dd.get("error") or not dd.get("champions"):
        return unavailable(run, "Data Dragon 이름 목록이 없어 대조할 수 없음", **extra)
    src = norm((run / "01_source.txt").read_text(encoding="utf-8"))
    regions, unmatched = {}, []
    for region, names in raw["regions"].items():
        region = REGION_ALIASES.get(region.strip().upper(), region)
        if region not in REGIONS:
            unmatched += [{"region": region, "name": n, "reason": f"모르는 구역(허용: {'/'.join(REGIONS)})"} for n in names]
            continue
        for n in names:
            hit = lookup(n, dd)
            if not hit:
                # 이미지 오독(예: 케넨 → 케넌)을 사람이 바로 알아보도록 비슷한 공식 이름을 붙인다. 자동으로 고치지는 않는다.
                near = closest(n, [*dd["champions"], *dd.get("items", {})])
                reason = "Data Dragon에 없음(스킨 등)" + (f", '{near}'의 오독일 수 있음" if near else "")
                unmatched.append({"region": region, "name": n, "reason": reason})
            elif hit["name"] not in src:
                unmatched.append({"region": region, "name": n, "reason": "원문 본문에 없는 이름"})
            else:
                regions.setdefault(region, []).append(hit)
    bad = [u for u in unmatched if u["region"] in JUDGING]
    status = "ok" if not bad and any(regions.get(r) for r in JUDGING) else "partial"
    data = {"status": status, "regions": regions, "unmatched": unmatched, **extra}
    save(run / "01_official.json", data)
    print(f"공식 판정 {status}: " + ", ".join(f"{r} {len(v)}" for r, v in regions.items()))
    for u in unmatched:
        print(f"이름 불일치({u['region']}): {u['name']} - {u['reason']}")
    return data


def main():
    setup_stdout()
    run, cmd = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else ""
    if cmd == "fetch":
        fetch(run)
    elif cmd == "check":
        check(run)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
