"""C단계 코드: 분류 결과(03_select.json)를 원문과 맞춰 보고 판정한다.

실행: python -I scripts/judge.py runs/<버전>  → 04_judge.json
종료 코드 0 = 통과, 1 = 분류 결과에 문제(분류 단계로 되돌림). 문제 목록은 04_judge.json "problems".

판정 규칙(PRD 3장, 2026-12-14 수정):
 1. 공식 판정(01_official.json, 패치 요약 이미지의 하향·상향·신규 구역)이 있으면 그대로 쓴다.
 2. 없으면 개발자 설명(dev_note, 원문 그대로) → 그것도 없으면 바뀐 줄마다 방향 규칙표.
 3. 큰 판정이 상향·하향인데 규칙표로 반대 방향인 줄이 섞여 있으면 "- 일부 조정"을 붙인다(display).
 4. 공식 판정이 없는데 설명과 규칙표가 정반대이거나, 설명 없이 규칙표에 없는 능력치가 있으면 "확인 필요".
 사람 판정(overrides.json)은 모든 것보다 앞선다. '체계' 구역은 판정 '체계' + 보조 방향(sub)으로 표시한다.
 마나: 소모가 줄면 상향, 최대 마나가 줄면 하향, 레벨 구간별로 엇갈리면 조정. 보호막량: 계수와 같게(늘면 상향).
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, norm, save, setup_stdout, source_lines, strip_marker  # noqa: E402

# 능력치별 방향 규칙표 「(AI 제안, 검토 필요)」 — PRD 표 그대로. 바꿀 때는 PRD도 같이 고친다.
LOWER_IS_BUFF = ("재사용 대기시간", "소모", "시전 시간", "가격", "충전 시간")
# 롤의 능력치 옵션 전체(사용자 결정, 2026-12-14). 키는 이름 안의 부분 문자열로 찾는다:
# '공격력'은 추가·성장 공격력, '관통력'은 물리·마법·방어구 관통력, '재생'은 체력·마나 재생, '피해량'은 치명타 피해량도 잡는다.
HIGHER_IS_BUFF = ("공격력", "주문력", "공격 속도", "체력", "마나", "방어력", "마법 저항력", "이동 속도", "사거리",
                  "치명타 확률", "피해량", "생명력 흡수", "흡혈", "관통력", "강인함", "재생", "스킬 가속", "계수",
                  "보호막", "회복량", "지속시간", "둔화", "투사체 속도", "범위", "반경")
# ponytail: 이름에 이런 말이 붙으면 방향이 뒤집힐 수 있어(예: 받는 피해량 감소) 규칙표 판정을 하지 않는다.
REVERSERS = ("감소", "받는")
ARROW = "⇒"
CATEGORIES = ("champion", "item_rune", "system", "excluded")
DIRECTIONS = ("상향", "하향")
# 신규·제거: 원문이 추가/삭제를 알리는 문장(change_note)에 아래 말이 있어야 인정한다.
CHANGE_TYPES = {"신규": ("신규", "새로운", "새로", "추가"), "제거": ("제거", "삭제")}
SYSTEM_ZONE = "체계"  # 공식 '체계' 구역: 판정은 '체계', 개발자 설명·규칙표 방향은 보조 표시(사용자 선택 A, 2026-12-14)
VERDICTS = ("상향", "하향", "조정", SYSTEM_ZONE, *CHANGE_TYPES)
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
# 'N당' 표현(예: 추가 공격 속도 5%당 1%)은 N이 작을수록 강하다 → 역수로 바꿔 비교(26.21 신 짜오 오판정)
PER_RE = re.compile(r"(\d+(?:\.\d+)?)%?\s*당")


def numbers(s):
    s = PER_RE.sub(lambda m: f"{1000 / float(m.group(1)):.4f}", s)
    return [float(n.replace(",", "")) for n in NUM_RE.findall(s)]


def line_direction(line):
    """한 줄 → ('상향'|'하향'|'조정', 능력치 키) / ('변화 없음'|'표시 없음'|'규칙표 없음', ...)."""
    if ARROW not in line:
        return "표시 없음", None
    label, _, change = line.partition(":")
    before, _, after = change.partition(ARROW)
    lower = [k for k in LOWER_IS_BUFF if k in label]
    higher = [] if "소모" in lower else [k for k in HIGHER_IS_BUFF if k in label]  # 마나·체력 소모 → 소모 쪽
    if bool(lower) == bool(higher) or any(r in label for r in REVERSERS):
        return "규칙표 없음", None
    b, a = numbers(before), numbers(after)
    if len(b) == 1 and len(a) > 1:
        b = b * len(a)
    if len(a) == 1 and len(b) > 1:
        a = a * len(b)
    if not b or not a:
        return "규칙표 없음", None
    # ponytail: 숫자를 앞에서부터 자리끼리 맞춘다. 뒤에 붙은 항(예: '+ 추가 공격력의 10%')은 늘어난 것,
    # 사라진 항은 줄어든 것으로 본다. 항이 중간에 끼면 자리가 어긋날 수 있다 → 그런 패치가 나오면 항 단위 파싱으로.
    up = any(y > x for x, y in zip(b, a)) or len(a) > len(b)
    down = any(y < x for x, y in zip(b, a)) or len(b) > len(a)
    if not up and not down:
        return "변화 없음", None
    if up and down:
        return "조정", (lower or higher)[0]
    buff = up if higher else down
    return ("상향" if buff else "하향"), (lower or higher)[0]


OPPOSITE = {"상향": "하향", "하향": "상향"}
OFFICIAL_VERDICT = ("하향", "상향", "조정", "신규")  # 판정에 쓰는 공식 구역


def partial_adjust(verdict, lines):
    """큰 판정과 반대 방향(또는 한 줄 안에서 섞인) 변경 줄이 있으면 True."""
    # 마나가 레벨 구간별로 엇갈리는 줄(초반↓ 후반↑)은 판정이 '상향'이면 상향으로 둔다(사용자 2026-12-14, 26.24 직스)
    def counts(l):
        return not (verdict == "상향" and l["direction"] == "조정" and l.get("stat") == "마나")
    return verdict in OPPOSITE and any(l["direction"] in (OPPOSITE[verdict], "조정") and counts(l) for l in lines)


def display(verdict, partial):
    return f"{verdict} - 일부 조정" if partial else verdict


def judge_entry(e, official=None):
    lines = [{"label": c.get("label", ""), "line": c["line"], **dict(zip(("direction", "stat"), line_direction(c["line"])))}
             for c in e.get("changes", [])]
    decided = {l["direction"] for l in lines if l["direction"] in ("상향", "하향", "조정")}
    unknown = [l["line"] for l in lines if l["direction"] == "규칙표 없음"]
    table = None if not decided else (decided.pop() if len(decided) == 1 else "조정")
    if official in OFFICIAL_VERDICT:
        return official, "공식 판정", None, lines
    if e.get("change_type"):
        return e["change_type"], "원문 표기", None, lines
    dev = e.get("dev_direction")
    if dev:
        if table in OPPOSITE and table != dev:  # 정반대일 때만. 섞인 경우(조정)는 '일부 조정'으로 표시
            return "확인 필요", "개발자 설명", f"개발자 설명은 {dev}, 규칙표는 {table}", lines
        return dev, "개발자 설명", None, lines
    if unknown:
        return "확인 필요", "규칙표", f"규칙표에 없는 능력치 {len(unknown)}줄", lines
    if not table:
        return "확인 필요", "규칙표", "방향을 정할 수치 변경이 없음", lines
    return table, "규칙표", None, lines


def validate(sel, rows, src):
    """분류 결과가 원문과 맞는지. 모델이 줄을 바꾸거나 빠뜨리면 여기서 잡는다."""
    problems = []
    sections = {s for s, _ in rows if s}
    entries = sel.get("entries", [])
    ids = [e.get("id") for e in entries]
    if len(ids) != len(set(ids)):
        problems.append("id가 중복된 항목이 있음")
    for e in entries:
        tag = f"[{e.get('id')}] {e.get('name')}"
        if e.get("category") not in CATEGORIES:
            problems.append(f"{tag}: category 값이 잘못됨 ({e.get('category')})")
        if e.get("section") not in sections:
            problems.append(f"{tag}: section '{e.get('section')}' 이 원문의 ## 제목에 없음")
        if e.get("dev_direction") not in (None, *DIRECTIONS):
            problems.append(f"{tag}: dev_direction 은 상향/하향/null 만 가능")
        if e.get("dev_direction") and not e.get("dev_note"):
            problems.append(f"{tag}: dev_direction 이 있는데 근거 문장(dev_note)이 없음")
        if e.get("dev_note") and norm(e["dev_note"]) not in src:
            problems.append(f"{tag}: dev_note 가 원문에 글자 그대로 없음")
        ct, cn = e.get("change_type"), e.get("change_note")
        if ct not in (None, *CHANGE_TYPES):
            problems.append(f"{tag}: change_type 은 {'/'.join(CHANGE_TYPES)}/null 만 가능")
        elif ct and not (cn and norm(cn) in src and any(k in cn for k in CHANGE_TYPES[ct])):
            problems.append(f"{tag}: change_type '{ct}' 의 근거 문장(change_note)이 원문에 없거나 "
                            f"'{'/'.join(CHANGE_TYPES[ct])}' 말이 없음")
        for c in e.get("changes", []):
            if norm(c["line"]) not in src:
                problems.append(f"{tag}: 변경 줄이 원문에 글자 그대로 없음 → {c['line'][:60]}")
    # 빠짐 검사: 수치가 바뀐 원문 줄(⇒)은 모두 어떤 항목의 changes 에 있거나, 통째로 뺀 절에 있어야 한다.
    listed = {norm(strip_marker(c["line"])) for e in entries for c in e.get("changes", [])}
    dropped = {e.get("section") for e in entries if e.get("category") == "excluded" and e.get("whole_section")}
    for section, line in rows:
        body = norm(strip_marker(line))
        if ARROW in line and section not in dropped and body not in listed:
            problems.append(f"분류에서 빠진 변경 줄 ({section}): {body[:60]}")
    return problems


def main():
    setup_stdout()
    run = Path(sys.argv[1])
    sel = load(run / "03_select.json")
    rows, src = source_lines(run)
    problems = validate(sel, rows, src)
    # 사람 판정: 승인 화면에서 사람이 정한 판정(주로 "확인 필요" 항목). {"<id>": {"verdict": "상향", "note": "이유"}}
    overrides = load(run / "overrides.json", {})
    off = load(run / "01_official.json", {"status": "unavailable", "reason": "official.py 를 실행하지 않음"})
    by_name = {h["name"].replace(" ", ""): region for region, hits in off.get("regions", {}).items() for h in hits}
    out = []
    for e in sel.get("entries", []):
        if e.get("category") in ("excluded", "system"):
            out.append({"id": e["id"], "name": e["name"], "category": e["category"], "verdict": None,
                        "exclude_reason": e.get("exclude_reason"),
                        # system 줄도 원고에 빠짐없이 들어가야 하므로 넘긴다(분류가 이미 랭크 관련 줄만 골랐다)
                        "lines": [{"label": c.get("label", ""), "line": c["line"]} for c in e.get("changes", [])]
                        if e.get("category") == "system" else []})
            continue
        # 요약 이미지는 본 패치 기준이다. '추가 패치'(핫픽스) 항목은 공식 판정을 붙이지 않고 개발자 설명·규칙표로 판정(사용자 2026-12-14, 26.21 바루스)
        hotfix = norm(e.get("section", "")).startswith("추가 패치")
        official = None if hotfix else by_name.get(norm(e["name"]).replace(" ", ""))
        verdict, basis, reason, lines = judge_entry(e, official)
        sub = None
        if official == SYSTEM_ZONE:  # 보조 방향은 공식 판정이 없을 때의 방식(개발자 설명 → 규칙표)으로 구한다
            sub = verdict if verdict in ("상향", "하향", "조정") else None
            verdict, basis = SYSTEM_ZONE, "공식 판정"
        if e["id"] in overrides:
            o = overrides[e["id"]]
            if o.get("verdict") not in VERDICTS:
                problems.append(f"overrides.json [{e['id']}]: verdict 는 {VERDICTS} 중 하나")
            else:
                reason = f"코드 판정 '{verdict}' → 사람 판정. {o.get('note', '')}".strip()
                verdict, basis = o["verdict"], "사람 판단"
        partial = partial_adjust(verdict, lines)
        shown = f"{verdict} · {sub}" if sub and verdict == SYSTEM_ZONE else display(verdict, partial)
        out.append({"id": e["id"], "name": e["name"], "category": e["category"], "verdict": verdict,
                    "partial": partial, "display": shown, "sub": sub, "official": official,
                    "basis": basis, "reason": reason, "lines": lines,
                    # 카드의 인용(evidence)으로 쓸 원문 문장: 신규·제거면 change_note, 아니면 개발자 설명
                    "dev_note": e.get("change_note") if basis == "원문 표기" else e.get("dev_note")})
    # 공식 판정 구역에 있는데 분류 결과에 없는 이름(분류 누락 의심)
    names = {norm(e["name"]).replace(" ", "") for e in sel.get("entries", [])}
    for n, region in by_name.items():
        if n not in names:
            problems.append(f"공식 판정 '{region}' 구역의 {n} 이 분류 결과에 없음")
    save(run / "04_judge.json", {"problems": problems, "official_status": off.get("status"),
                                 "official_reason": off.get("reason"), "official_unmatched": off.get("unmatched", []),
                                 "entries": out})
    counts = {}
    for o in out:
        key = o.get("display") or o["category"]
        counts[key] = counts.get(key, 0) + 1
    print(f"판정: {counts}")
    for p in problems:
        print(f"문제: {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
