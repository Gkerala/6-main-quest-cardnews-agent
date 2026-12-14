"""도구 ④ Data Dragon: 패치 버전에 맞는 챔피언·아이템·룬 공식 이름과 이미지 id.

실행: python -I scripts/ddragon.py runs/<버전>  → 02_ddragon.json
실패해도 멈추지 않는다: {"error": ...}를 저장하고 이름 검사·이미지 없이 진행한다(PRD 도구 ④).
"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, save, setup_stdout  # noqa: E402
from fetch_patch import _ssl_context  # noqa: E402

CDN = "https://ddragon.leagueoflegends.com"
GAME_TO_DDRAGON_MAJOR = 10  # 게임 패치 26.24 ↔ Data Dragon 16.24.x (2026-12-14 확인)


def get(url):
    with urllib.request.urlopen(url, timeout=20, context=_ssl_context()) as res:
        return json.loads(res.read())


def pick_version(patch, versions):
    major, minor = patch.split(".")
    prefix = f"{int(major) - GAME_TO_DDRAGON_MAJOR}.{int(minor)}."
    return next((v for v in versions if v.startswith(prefix)), versions[0])


def collect(patch):
    ver = pick_version(patch, get(f"{CDN}/api/versions.json"))
    base = f"{CDN}/cdn/{ver}/data/ko_KR"
    champs = get(f"{base}/champion.json")["data"]
    items = get(f"{base}/item.json")["data"]
    runes = get(f"{base}/runesReforged.json")
    # 영어 이름: 패치 요약 이미지가 영어로 나오는 패치가 있다(26.23). 영어 이름 → 한국어 공식 이름
    en = f"{CDN}/cdn/{ver}/data/en_US"
    ko_champ_by_id = {c["id"]: c["name"] for c in champs.values()}
    en_champs = {c["name"]: ko_champ_by_id[c["id"]] for c in get(f"{en}/champion.json")["data"].values()
                 if c["id"] in ko_champ_by_id}
    en_items = {i["name"]: items[k]["name"] for k, i in get(f"{en}/item.json")["data"].items() if k in items}
    rune_names = {r["name"]: r["icon"] for tree in runes for slot in tree["slots"] for r in slot["runes"]}
    return {
        "ddragon_version": ver,
        "exact_match": ver.split(".")[1] == patch.split(".")[1],
        "champions": {c["name"]: c["id"] for c in champs.values()},
        "items": {i["name"]: k for k, i in items.items()},
        "runes": rune_names,
        "en_to_ko": {**en_items, **en_champs},
    }


def main():
    setup_stdout()
    run = Path(sys.argv[1])
    patch = load(run / "01_collect.json")["version"]
    try:
        data = collect(patch)
        print(f"Data Dragon {data['ddragon_version']} (패치 일치: {data['exact_match']}), "
              f"챔피언 {len(data['champions'])}, 아이템 {len(data['items'])}, 룬 {len(data['runes'])}")
    except Exception as e:  # 네트워크·형식 오류 모두: 기록하고 진행
        data = {"error": f"{type(e).__name__}: {e}"}
        print(f"Data Dragon 실패, 이름 검사·이미지 없이 진행: {data['error']}")
    save(run / "02_ddragon.json", data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
