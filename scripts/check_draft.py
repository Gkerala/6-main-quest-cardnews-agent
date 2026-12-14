"""도구 ② 수치 대조기 + 범위 검사(E단계, F단계의 코드 부분). 모델 판단 없이 글자로만 비교한다.

실행: python -I scripts/check_draft.py runs/<버전>
  → 06_check.json (passed, failures, warnings), approval_sheet.md (승인 화면)
종료 코드 0 = 통과, 1 = 실패(원고 단계로 되돌림).
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, norm, save, setup_stdout, sha256, source_lines, strip_marker  # noqa: E402

EXCLUDE_HARD = ("아수라장", "로딩 화면", "시스템 사양", "시스템 요구사항", "크로마", "랭크 장식")
EXCLUDE_SOFT = ("스킨",)  # '음성 스킨'처럼 협곡 내용에도 나와서 경고만 한다
# ponytail: 글자 수로 카드 넘침을 어림한다(1080×1350, 본문 24px 기준). 실제 넘침은 빌드 화면에서 확인.
CARD_CHAR_BUDGET = 650
OFFICIAL_LABEL = {"ok": "사용", "partial": "일부만 사용(이름 불일치 있음)", "unavailable": "없음"}
CARD_TYPES = ("cover", "summary", "changes")
JUDGED = ("champion", "item_rune")


def shown_verdict(e):
    """카드에 쓸 판정 글자: '하향', '하향 - 일부 조정' 등(04의 display)."""
    return e.get("display") or e.get("verdict")


def freeform_texts(draft):
    for i, c in enumerate(draft.get("cards", []), 1):
        for key in ("headline", "body"):
            if c.get(key):
                yield f"카드 {i} {key}", c[key]
        for it in c.get("items", []):
            if it.get("body"):
                yield f"카드 {i} {it.get('name')} body", it["body"]


def all_text(draft):
    parts = [t for _, t in freeform_texts(draft)]
    for c in draft.get("cards", []):
        for it in c.get("items", []):
            parts += [it.get("name", ""), it.get("evidence") or ""]
            parts += [f"{n.get('label', '')} {n.get('line', '')}" for n in it.get("numbers", [])]
    return "\n".join(parts)


def check(draft, judge, rows, src, version):
    fail, warn = [], []
    cards = draft.get("cards", [])
    types = [c.get("type") for c in cards]
    if types[:2] != ["cover", "summary"]:
        fail.append("1장은 cover(표지), 2장은 summary(한눈에 보기)여야 함")
    for i, t in enumerate(types, 1):
        if t not in CARD_TYPES:
            fail.append(f"카드 {i}: type '{t}' 은 쓸 수 없음 (cover/summary/changes, 출처 카드는 빌더가 붙임)")

    entries = {e["id"]: e for e in judge["entries"]}
    included = {i: e for i, e in entries.items() if e["category"] != "excluded"}
    shown = {}
    for ci, c in enumerate(cards, 1):
        if c.get("type") != "changes":
            continue
        chars = sum(len(norm(n.get("line", ""))) for it in c.get("items", []) for n in it.get("numbers", []))
        chars += sum(len(it.get("body") or "") + len(it.get("evidence") or "") for it in c.get("items", []))
        if chars > CARD_CHAR_BUDGET:
            fail.append(f"카드 {ci}: 글자 {chars}자 > {CARD_CHAR_BUDGET}자, 카드를 나눌 것")
        for it in c.get("items", []):
            tag = f"카드 {ci} {it.get('name')}"
            e = included.get(it.get("id"))
            if not e:
                fail.append(f"{tag}: id '{it.get('id')}' 은 넣기로 한 항목이 아님")
                continue
            shown.setdefault(it["id"], []).append(it)
            if e["category"] in JUDGED and it.get("verdict") != shown_verdict(e):
                fail.append(f"{tag}: 판정 '{it.get('verdict')}' ≠ 판정표 '{shown_verdict(e)}'")
            if e.get("dev_note") and not it.get("evidence"):
                fail.append(f"{tag}: 개발자 설명(04 dev_note)이 있는데 근거 인용(evidence)이 없음")
            if it.get("evidence") and norm(it["evidence"]) not in src:
                fail.append(f"{tag}: 근거 문장이 원문에 글자 그대로 없음 → {it['evidence'][:60]}")
            for n in it.get("numbers", []):
                if norm(n.get("line", "")) not in src:
                    fail.append(f"{tag}: 수치 줄이 원문과 다름 → {n.get('line', '')[:70]}")
                if n.get("label") and norm(n["label"]) not in src:
                    fail.append(f"{tag}: 스킬·항목 이름이 원문에 없음 → {n['label']}")

    for i, e in included.items():
        items = shown.get(i)
        if not items:
            fail.append(f"누락: {e['name']} ({e['category']}) 카드에 없음")
            continue
        if e.get("lines"):  # 챔피언·아이템·룬·시스템 모두: 03의 줄이 원고에 빠짐없이
            have = {norm(strip_marker(n.get("line", ""))) for it in items for n in it.get("numbers", [])}
            for l in e.get("lines", []):
                if norm(strip_marker(l["line"])) not in have:
                    fail.append(f"누락: {e['name']} 변경 줄 → {l['line'][:60]}")

    summary = next((c for c in cards if c.get("type") == "summary"), {"items": []})
    s_items = {it.get("id"): it.get("verdict") for it in summary.get("items", [])}
    for i, e in included.items():
        if e["category"] in JUDGED and s_items.get(i) != shown_verdict(e):
            fail.append(f"요약 카드: {e['name']} 이 없거나 판정이 다름 ({s_items.get(i)} ≠ {shown_verdict(e)})")

    for where, text in freeform_texts(draft):
        if re.search(r"\d", text.replace(version, "")):
            fail.append(f"{where}: 수치는 numbers 줄에만 원문 그대로 쓴다 → {text[:50]}")

    text = all_text(draft)
    fail += [f"제외 대상 단어 '{k}' 가 원고에 있음" for k in EXCLUDE_HARD if k in text]
    warn += [f"'{k}' 가 원고에 있음: 협곡 내용인지 확인" for k in EXCLUDE_SOFT if k in text]
    names_in = {e["name"] for e in included.values()}
    for e in entries.values():
        if e["category"] == "excluded" and e["name"] not in names_in and e["name"] in [
                it.get("name") for c in cards for it in c.get("items", [])]:
            fail.append(f"뺀 항목 '{e['name']}' 이 카드에 있음")
    return fail, warn


def sheet(run, draft, judge, result, state):
    """승인 화면용 원고 묶음. 사람이 이것만 보고 승인할 수 있게 만든다."""
    out = [f"# 원고 승인: {load(run / '01_collect.json')['title']}",
           f"- 수치 대조·범위 검사: **{'통과' if result['passed'] else '실패'}**"
           f" (실패 {len(result['failures'])}, 경고 {len(result['warnings'])})",
           f"- 카드: 원고 {result['cards']['draft']}장 + 출처 1장 = **{result['cards']['build']}장** (코드가 셈)",
           f"- 되돌림: {state.get('rollbacks', 0)}/3",
           f"- 공식 판정(패치 요약 이미지): **{OFFICIAL_LABEL.get(judge.get('official_status'), '없음')}**"
           + (f" - {judge['official_reason']}" if judge.get("official_reason") else ""), ""]
    unmatched = judge.get("official_unmatched", [])
    if judge.get("official_status") != "ok" or unmatched:
        out += ["## 공식 판정 확인"]
        if judge.get("official_status") != "ok":
            out.append("- 공식 판정을 못 쓴 항목은 기존 방식(개발자 설명 → 규칙표)으로 판정했다.")
        out += [f"- 이름 불일치({u['region']}): {u['name']} - {u['reason']}" for u in unmatched] + [""]
    system_zone = [e for e in judge["entries"] if e.get("official") == "체계"]
    if system_zone:
        out += ["## 공식 '체계' 구역"] + [f"- {e['name']}: {shown_verdict(e)} (보조 방향: {e.get('sub') or '없음'})"
                                         for e in system_zone] + [""]
    partial = [e for e in judge["entries"] if e.get("partial")]
    if partial:
        out += ["## 일부 조정 (큰 판정과 반대 방향 줄이 섞임)"]
        out += [f"- {e['name']}: {e['display']} ← " + ", ".join(
            f"{l['label']} {l['stat']}→{l['direction']}" for l in e["lines"]
            if l["direction"] in ("조정", {"상향": "하향", "하향": "상향"}[e["verdict"]])) for e in partial] + [""]
    review = run / "06_review.json"
    if review.exists() and review.stat().st_mtime >= (run / "05_draft.json").stat().st_mtime:
        r = load(review)
        out += ["## 내용 검토(draft-reviewer)", f"- 결과: {'통과' if r.get('pass') else '문제 있음'}"]
        out += [f"- [{x.get('kind')}] {x.get('where')}: {x.get('detail')}" for x in r.get("issues", [])] + [""]
    if result["failures"] or result["warnings"]:
        out += ["## 대조 결과"] + [f"- 실패: {f}" for f in result["failures"]]
        out += [f"- 경고: {w}" for w in result["warnings"]] + [""]
    check_needed = [e for e in judge["entries"] if e.get("verdict") == "확인 필요"]
    if check_needed:
        out += ["## 확인 필요 (판정하지 않음)"] + [f"- {e['name']}: {e['reason']}" for e in check_needed] + [""]
    out += ["## 판정 근거"]
    for e in judge["entries"]:
        if e.get("verdict"):
            src = f"\"{e['dev_note']}\"" if e["basis"] in ("개발자 설명", "원문 표기") else e["reason"] \
                if e["basis"] == "사람 판단" else "패치 요약 이미지" if e["basis"] == "공식 판정" \
                else ", ".join(f"{l['stat']}→{l['direction']}" for l in e["lines"] if l.get("stat"))
            out.append(f"- {e['name']}: **{shown_verdict(e)}** ({e['basis']}) {src}")
    out += ["", "## 카드 원고"]
    for i, c in enumerate(draft.get("cards", []), 1):
        out.append(f"### {i}. [{c.get('type')}] {c.get('headline', '')}")
        if c.get("body"):
            out.append(c["body"])
        for it in c.get("items", []):
            out.append(f"- **{it.get('name')}** {it.get('verdict') or ''} {it.get('body') or ''}".rstrip())
            if it.get("evidence"):
                out.append(f"  - 근거: \"{it['evidence']}\"")
            out += [f"  - {n.get('label', '')} | {n.get('line', '')}" for n in it.get("numbers", [])]
        out.append("")
    out += ["## 뺀 변경점"] + [f"- {e['name']}: {e.get('exclude_reason') or ''}"
                               for e in judge["entries"] if e["category"] == "excluded"]
    (run / "approval_sheet.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    setup_stdout()
    run = Path(sys.argv[1])
    draft = load(run / "05_draft.json")
    judge = load(run / "04_judge.json")
    rows, src = source_lines(run)
    version = load(run / "01_collect.json")["version"]
    fail, warn = check(draft, judge, rows, src, version)
    # 카드 수는 모델 보고가 아니라 여기서 센다(원고 담당이 두 번 틀리게 보고함, docs/failures.md). 빌드는 출처 카드 1장을 더 붙인다.
    n = len(draft.get("cards", []))
    result = {"passed": not fail, "failures": fail, "warnings": warn, "draft_sha256": sha256(run / "05_draft.json"),
              "cards": {"draft": n, "build": n + 1}}
    save(run / "06_check.json", result)
    sheet(run, draft, judge, result, load(run / "state.json", {}))
    print(f"수치 대조: {'통과' if not fail else '실패'} (실패 {len(fail)}, 경고 {len(warn)})")
    print(f"카드: 원고 {n}장 + 출처 1장 = {n + 1}장")
    for f in fail:
        print(f"실패: {f}")
    for w in warn:
        print(f"경고: {w}")
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
