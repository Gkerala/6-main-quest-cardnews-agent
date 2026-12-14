"""도구 자체 검사(네트워크 없음). 실행: python -I scripts/test_tools.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_draft  # noqa: E402
import judge  # noqa: E402
from common import RUNS, source_lines  # noqa: E402
from fetch_patch import PatchFetchError, html_to_text, validate_url  # noqa: E402
from guard_write import allowed  # noqa: E402
import guard_bash  # noqa: E402
import official  # noqa: E402

SOURCE = """## 챔피언
### 카이사
> 카이사를 소폭 하향했습니다.
#### Q - 이케시아 폭우
- 피해량: 40/55 (+주문력의 20%) ⇒ 35/50 (+주문력의 15%)
### 우르곳
#### R - 초동역학 위치전환기
- 재사용 대기시간: 120초 ⇒ 120/100/80초
- 보호막 흡수량: 80 ⇒ 60 + 최대 마나의 8%
## 아이템
### 얼어붙은 건틀릿
- 스킬 가속: 15 ⇒ 20
## 무작위 총력전: 아수라장
- 궁극의 히드라 피해량: 10 ⇒ 5
"""


def test_line_direction():
    assert judge.line_direction("피해량: 40/55 ⇒ 35/50")[0] == "하향"
    assert judge.line_direction("재사용 대기시간: 120초 ⇒ 120/100/80초")[0] == "상향"
    assert judge.line_direction("방어력: 43 ⇒ 38")[0] == "하향"
    assert judge.line_direction("받는 피해량 감소: 10% ⇒ 15%")[0] == "규칙표 없음"
    assert judge.line_direction("스킬 가속: 15 ⇒ 20")[0] == "상향"
    assert judge.line_direction("버그 수정: 고쳤습니다.")[0] == "표시 없음"
    assert judge.line_direction("마나 소모량: 120 ⇒ 100")[0] == "상향"
    assert judge.line_direction("기본 공격 투사체 속도: 1,300 ⇒ 1,600")[0] == "상향"
    assert judge.line_direction("마나: 300 ⇒ 280")[0] == "하향"  # 최대 마나
    assert judge.line_direction("마나: 480 + 레벨당 23.5 ⇒ 420 + 레벨당 40")[0] == "조정"  # 레벨 구간별로 엇갈림
    assert judge.line_direction("보호막 흡수량: 75/115 ⇒ 75/130")[0] == "상향"
    assert judge.line_direction("체력 소모: 10% ⇒ 8%")[0] == "상향"  # 체력 소모 → 소모 쪽
    assert judge.line_direction("성장 공격력: 3 ⇒ 3.5")[0] == "상향"
    assert judge.line_direction("둔화율: 30% ⇒ 25%")[0] == "하향"
    assert judge.line_direction("충전 시간: 1.5초 ⇒ 1.25초")[0] == "상향"
    assert judge.line_direction("이동 속도 감소: 20% ⇒ 30%")[0] == "규칙표 없음"
    assert judge.line_direction("추가 공격 속도: 추가 공격 속도 5%당 1% ⇒ 4%당 1%")[0] == "상향"  # 26.21 신 짜오


def test_judge_entry():
    down = {"line": "피해량: 1 ⇒ 0.5"}
    unknown = {"line": "기절 시간: 1초 ⇒ 1.25초"}  # 규칙표에 없는 능력치
    assert judge.judge_entry({"dev_direction": "하향", "changes": [down]})[0] == "하향"
    assert judge.judge_entry({"dev_direction": "상향", "changes": [down]})[0] == "확인 필요"
    assert judge.judge_entry({"dev_direction": "상향", "changes": [unknown]})[0] == "상향"
    assert judge.judge_entry({"changes": [unknown]})[0] == "확인 필요"
    assert judge.judge_entry({"changes": [down, {"line": "재사용 대기시간: 10 ⇒ 8"}]})[0] == "조정"
    assert judge.judge_entry({"change_type": "신규", "changes": []})[:2] == ("신규", "원문 표기")


def test_official_and_partial():
    lines = [{"label": "", "line": "E - 양날 독 추가 피해량: 15~50 + 주문력의 10% ⇒ 15~30 + 주문력의 10% + 추가 공격력의 10%"},
             {"label": "", "line": "단일 대상 주문력 계수: 18% ⇒ 15%"}]
    e = {"changes": lines, "dev_direction": "하향"}
    v, basis, _, ls = judge.judge_entry(e, "하향")
    assert (v, basis) == ("하향", "공식 판정") and judge.partial_adjust(v, ls)
    assert judge.display(v, True) == "하향 - 일부 조정"
    assert judge.judge_entry({"changes": [{"line": "피해량: 1 ⇒ 2"}]}, "하향")[0] == "하향"  # 공식이 1순위
    assert judge.judge_entry({"changes": [{"line": "피해량: 1 ⇒ 2"}]}, "체계")[0] == "상향"  # 보조 방향(main에서 '체계'로 바꿈)
    assert not judge.partial_adjust("상향", [{"direction": "상향"}, {"direction": "표시 없음"}])
    dd = {"champions": {"샤코": "Shaco"}, "items": {"얼어붙은 건틀릿": "6662"}, "runes": {}}
    assert official.lookup("얼어붙은건틀릿", dd)["kind"] == "item"
    assert official.lookup("산타 요릭", dd) is None
    dd["champions"].update({"크산테": "KSante", "마스터 이": "MasterYi", "케넨": "Kennen"})
    dd["en_to_ko"] = {"K'Sante": "크산테", "Master Yi": "마스터 이"}
    assert official.lookup("K’SANTE", dd)["name"] == "크산테"  # 영어 이미지(26.23)
    assert official.lookup("MASTER YI", dd)["name"] == "마스터 이"
    assert official.closest("케넌", list(dd["champions"])) == "케넨"  # 오독 힌트
    assert "조정" in official.REGIONS and "조정" in judge.OFFICIAL_VERDICT
    assert judge.judge_entry({"changes": [{"line": "피해량: 1 ⇒ 2"}]}, "조정")[0] == "조정"
    assert official.closest("산타 요릭", list(dd["champions"])) is None


def test_guard_bash():
    root = str(RUNS.parent)
    ok = ["python -I scripts/judge.py runs/26.24", "python -I scripts/state.py runs/26.24 log 04_judge code - - 메모",
          "python -I scripts/fetch_patch.py https://www.leagueoflegends.com/ko-kr/news/game-updates/x-patch-1-notes/"]
    bad = ["python -I scripts/judge.py runs/26.24 > PRD.md", "cat PRD.md", "python -I scripts/judge.py ../x",
           "python -I scripts/fetch_patch.py https://x/ /tmp/out", "python scripts/judge.py runs/26.24",
           "python -I other/evil.py runs/26.24", "python -I scripts/judge.py runs/26.24 && rm -rf runs"]
    for c in ok:
        assert guard_bash.check(c, root) is None, (c, guard_bash.check(c, root))
    for c in bad:
        assert guard_bash.check(c, root) is not None, c


def test_change_type():
    rows = [("아이템", "## 아이템"), ("아이템", "> 새로운 아이템 별빛 검이 추가됩니다."),
            ("아이템", "> 낡은 방패를 상점에서 제거합니다.")]
    src = "## 아이템 > 새로운 아이템 별빛 검이 추가됩니다. > 낡은 방패를 상점에서 제거합니다."
    ok = {"entries": [
        {"id": "star", "category": "item_rune", "name": "별빛 검", "section": "아이템",
         "change_type": "신규", "change_note": "새로운 아이템 별빛 검이 추가됩니다."},
        {"id": "shield", "category": "item_rune", "name": "낡은 방패", "section": "아이템",
         "change_type": "제거", "change_note": "낡은 방패를 상점에서 제거합니다."}]}
    assert judge.validate(ok, rows, src) == []
    bad = {"entries": [  # 근거 문장에 '추가/새로운' 말이 없으면 신규로 인정하지 않는다
        {"id": "shield", "category": "item_rune", "name": "낡은 방패", "section": "아이템",
         "change_type": "신규", "change_note": "낡은 방패를 상점에서 제거합니다."}]}
    assert any("change_note" in p for p in judge.validate(bad, rows, src))


def entries():
    return [
        {"id": "kaisa", "category": "champion", "name": "카이사", "section": "챔피언",
         "dev_note": "카이사를 소폭 하향했습니다.", "dev_direction": "하향",
         "changes": [{"label": "Q - 이케시아 폭우", "line": "피해량: 40/55 (+주문력의 20%) ⇒ 35/50 (+주문력의 15%)"}]},
        {"id": "urgot", "category": "champion", "name": "우르곳", "section": "챔피언", "dev_direction": None,
         "changes": [{"label": "R - 초동역학 위치전환기", "line": "재사용 대기시간: 120초 ⇒ 120/100/80초"},
                     {"label": "R - 초동역학 위치전환기", "line": "보호막 흡수량: 80 ⇒ 60 + 최대 마나의 8%"}]},
        {"id": "gauntlet", "category": "item_rune", "name": "얼어붙은 건틀릿", "section": "아이템",
         "dev_direction": None, "changes": [{"label": "", "line": "스킬 가속: 15 ⇒ 20"}]},
        {"id": "arena", "category": "excluded", "name": "무작위 총력전: 아수라장", "section": "무작위 총력전: 아수라장",
         "whole_section": True, "exclude_reason": "아수라장", "changes": []},
    ]


def judged(run):
    rows, src = source_lines(run)
    sel = {"entries": entries()}
    assert judge.validate(sel, rows, src) == [], judge.validate(sel, rows, src)
    # 줄 하나를 빠뜨리면 잡아야 한다
    short = {"entries": entries()[:2] + entries()[3:]}
    assert any("빠진 변경 줄" in p for p in judge.validate(short, rows, src))
    out = []
    for e in sel["entries"]:
        if e["category"] == "excluded":
            out.append({"id": e["id"], "name": e["name"], "category": "excluded", "verdict": None})
            continue
        v, basis, reason, lines = judge.judge_entry(e)
        out.append({"id": e["id"], "name": e["name"], "category": e["category"], "verdict": v,
                    "basis": basis, "reason": reason, "dev_note": e.get("dev_note"), "lines": lines})
    return {"entries": out}, rows, src


def good_draft():
    return {"cards": [
        {"type": "cover", "headline": "26.24 패치 랭크 변경점", "body": "카이사 하향, 건틀릿 상향"},
        {"type": "summary", "items": [{"id": "kaisa", "verdict": "하향"}, {"id": "urgot", "verdict": "조정"},
                                      {"id": "gauntlet", "verdict": "상향"}]},
        {"type": "changes", "headline": "바뀐 챔피언", "items": [
            {"id": "kaisa", "name": "카이사", "verdict": "하향", "evidence": "카이사를 소폭 하향했습니다.",
             "numbers": [{"label": "Q - 이케시아 폭우", "line": "피해량: 40/55 (+주문력의 20%) ⇒ 35/50 (+주문력의 15%)"}]},
            {"id": "urgot", "name": "우르곳", "verdict": "조정", "numbers": [
                {"label": "R - 초동역학 위치전환기", "line": "재사용 대기시간: 120초 ⇒ 120/100/80초"},
                {"label": "R - 초동역학 위치전환기", "line": "보호막 흡수량: 80 ⇒ 60 + 최대 마나의 8%"}]}]},
        {"type": "changes", "headline": "아이템", "items": [
            {"id": "gauntlet", "name": "얼어붙은 건틀릿", "verdict": "상향",
             "numbers": [{"label": "", "line": "스킬 가속: 15 ⇒ 20"}]}]},
    ]}


def test_check_draft(run):
    j, rows, src = judged(run)
    assert [e["verdict"] for e in j["entries"][:3]] == ["하향", "조정", "상향"]  # 우르곳: 대기시간 상향 + 보호막 하향, 건틀릿: 스킬 가속(규칙표)
    fail, _ = check_draft.check(good_draft(), j, rows, src, "26.24")
    assert fail == [], fail

    d = good_draft()  # 수치를 한 글자 바꾸면 실패
    d["cards"][2]["items"][0]["numbers"][0]["line"] = "피해량: 40/55 (+주문력의 20%) ⇒ 35/51 (+주문력의 15%)"
    assert any("원문과 다름" in f for f in check_draft.check(d, j, rows, src, "26.24")[0])

    d = good_draft()  # 본문에 수치를 풀어 쓰면 실패
    d["cards"][0]["body"] = "카이사 Q 피해량 5 감소"
    assert any("numbers 줄에만" in f for f in check_draft.check(d, j, rows, src, "26.24")[0])

    d = good_draft()  # 항목을 빼면 누락, 판정을 바꾸면 불일치
    d["cards"][3]["items"] = []
    d["cards"][2]["items"][0]["verdict"] = "상향"
    fail = check_draft.check(d, j, rows, src, "26.24")[0]
    assert any("누락: 얼어붙은 건틀릿" in f for f in fail) and any("≠ 판정표" in f for f in fail)

    d = good_draft()  # 제외 단어
    d["cards"][0]["body"] = "아수라장 소식도"
    assert any("아수라장" in f for f in check_draft.check(d, j, rows, src, "26.24")[0])


def test_fetch_and_guard():
    validate_url("https://www.leagueoflegends.com/ko-kr/news/game-updates/league-of-legends-patch-26-24-notes/")
    for bad in ("http://www.leagueoflegends.com/ko-kr/news/game-updates/league-of-legends-patch-26-24-notes/",
                "https://evil.com/ko-kr/news/game-updates/league-of-legends-patch-26-24-notes/",
                "https://www.leagueoflegends.com/ko-kr/news/dev/some-blog/"):
        try:
            validate_url(bad)
            raise AssertionError(bad)
        except PatchFetchError:
            pass
    assert html_to_text("<h3>카이사</h3><blockquote><p>하향</p></blockquote><ul><li><strong>피해량</strong>: 1 ⇒ <strong>2</strong></li></ul>") \
        == "### 카이사\n> 하향\n- 피해량: 1 ⇒ 2"
    assert allowed(str(RUNS / "26.24" / "05_draft.json"))
    assert not allowed(str(RUNS.parent / "PRD.md"))
    assert not allowed(str(RUNS / ".." / ".claude" / "x.md"))
    assert allowed(str(RUNS.parent / "docs" / "failures.md"))
    assert not allowed(str(RUNS.parent / "docs" / "other.md"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    test_line_direction()
    test_judge_entry()
    test_change_type()
    test_official_and_partial()
    test_guard_bash()
    test_fetch_and_guard()
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "01_source.txt").write_text(SOURCE, encoding="utf-8")
        test_check_draft(Path(d))
    print("모든 검사 통과")
