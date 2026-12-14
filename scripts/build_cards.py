"""도구 ③ 카드 빌더(G단계). 사람이 승인한 원고만 HTML·PNG로 만든다.

실행: python -I scripts/build_cards.py runs/<버전>  → runs/<버전>/07_build/
  승인이 없거나 승인 뒤 원고가 바뀌었으면 거부한다(종료 코드 1). 원고는 건드리지 않는다.
PNG는 설치된 Chrome/Edge 헤드리스로 찍는다(CHROME_PATH 로 경로 지정 가능). 없으면 HTML만 만든다.
"""
import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load, setup_stdout, sha256  # noqa: E402

W, H = 1080, 1350
CDN = "https://ddragon.leagueoflegends.com/cdn"
BROWSERS = (
    os.environ.get("CHROME_PATH", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "chromium-browser",
)
BADGE = {"신규": "#3b82f6", "상향": "#2fb36d", "하향": "#e0464e", "조정": "#d9a326", "체계": "#06b6d4",
         "제거": "#8b5cf6", "확인 필요": "#7a8294"}
CSS = f"""
*{{box-sizing:border-box;margin:0}}
body{{width:{W}px;height:{H}px;overflow:hidden;background:#0a1428;color:#f0e6d2;
 font-family:"Malgun Gothic","Apple SD Gothic Neo","Noto Sans KR",sans-serif}}
.card{{position:relative;overflow:hidden;width:{W}px;height:{H}px;padding:72px 64px;display:flex;flex-direction:column;gap:28px}}
.bg{{position:absolute;inset:0;background-size:cover;background-position:center;opacity:.28}}
.bg::after{{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(10,20,40,.3),#0a1428 70%)}}
.card>*:not(.bg){{position:relative}}
.kicker{{font-size:calc(26px*var(--k,1));letter-spacing:4px;color:#c89b3c}}
h1{{font-size:calc(92px*var(--k,1));letter-spacing:-1px;line-height:1.2;color:#f0e6d2}}
h2{{font-size:calc(52px*var(--k,1));line-height:1.25;border-bottom:2px solid #c89b3c;padding-bottom:18px}}
.lead{{font-size:calc(36px*var(--k,1));line-height:1.55;color:#cdd6e0}}
.item{{display:flex;flex-direction:column;gap:10px}}
.name{{display:flex;align-items:center;gap:16px;font-size:calc(36px*var(--k,1));font-weight:700}}
.name img{{width:64px;height:64px;border:2px solid #c89b3c}}
.badge{{font-size:calc(24px*var(--k,1));padding:4px 14px;white-space:nowrap;border-radius:6px;color:#fff;font-weight:700}}
.desc{{font-size:calc(24px*var(--k,1));line-height:1.5;color:#cdd6e0}}
.quote{{font-size:calc(22px*var(--k,1));line-height:1.5;color:#a09b8c;border-left:3px solid #785a28;padding-left:14px}}
.num{{font-size:calc(23px*var(--k,1));line-height:1.45;font-variant-numeric:tabular-nums;background:rgba(1,10,19,.7);
 border:1px solid #1e2d3d;padding:10px 14px;border-radius:6px}}
.num b{{color:#c89b3c}}
.sgroup{{border:1px solid #1e2d3d;border-radius:10px;padding:18px 22px;background:rgba(1,10,19,.55)}}
.sgroup h3{{font-size:calc(30px*var(--k,1));color:#c89b3c;margin-bottom:4px}}
.vrow{{display:flex;gap:18px;align-items:flex-start;padding:14px 0;border-top:1px solid #1e2d3d}}
.vrow:first-of-type{{border-top:0}}
.shead{{flex:0 0 calc(118px*var(--k,1));display:flex;flex-direction:column;align-items:flex-start;gap:4px;
 border-left:4px solid;padding-left:10px}}
.scount{{font-size:calc(22px*var(--k,1));color:#a09b8c}}
.tiles{{flex:1;display:flex;flex-wrap:wrap;gap:12px 8px}}
.tile{{width:calc(100px*var(--k,1));display:flex;flex-direction:column;align-items:center;gap:6px;
 font-size:calc(17px*var(--k,1));line-height:1.25;text-align:center;color:#cdd6e0;word-break:keep-all}}
.tile img,.noicon{{width:calc(76px*var(--k,1));height:calc(76px*var(--k,1));border:3px solid;border-radius:4px}}
.badge.partial{{background:transparent;color:#d9a326;border:2px solid #d9a326;margin-left:8px}}
.tile em{{font-style:normal;font-size:calc(14px*var(--k,1));color:#d9a326;border:1px solid #d9a326;border-radius:3px;
 padding:0 4px;white-space:nowrap}}
.noicon{{display:flex;align-items:center;justify-content:center;font-size:calc(30px*var(--k,1));background:#1e2d3d}}
.hero{{position:relative;margin:-72px -64px 0;height:calc(400px*var(--k,1));min-height:300px;padding:0 64px 34px;
 display:flex;flex-direction:column;justify-content:flex-end;gap:10px;background:#0a1428 center 20%/cover no-repeat}}
.hero::before{{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(10,20,40,.05) 0%,rgba(10,20,40,.55) 55%,#0a1428 100%)}}
.hero>*{{position:relative}}
.hero.plain{{height:auto;min-height:0;padding-top:96px;background:linear-gradient(160deg,#10243d,#0a1428)}}
.kick{{font-size:calc(26px*var(--k,1));color:#c89b3c;font-weight:700}}
.who{{display:flex;align-items:center;gap:26px}}
.who img{{width:calc(132px*var(--k,1));height:calc(132px*var(--k,1));border:4px solid #c89b3c;border-radius:6px;box-shadow:0 8px 24px rgba(0,0,0,.5)}}
.nm{{font-size:calc(72px*var(--k,1));font-weight:900;line-height:1.05;letter-spacing:-1px;text-shadow:0 2px 12px rgba(0,0,0,.6)}}
.vb{{display:flex;gap:10px;margin-top:12px}}
.vb .badge{{font-size:calc(30px*var(--k,1));padding:6px 18px}}
.desc2{{font-size:calc(34px*var(--k,1));line-height:1.45;font-weight:500;color:#f0e6d2;word-break:keep-all}}
.quote2{{font-size:calc(25px*var(--k,1));line-height:1.5;color:#a09b8c;border-left:4px solid #785a28;padding-left:18px;word-break:keep-all}}
.rows{{display:flex;flex-direction:column;gap:16px}}
.row{{background:rgba(1,10,19,.72);border:1px solid #1e2d3d;border-radius:10px;padding:18px 22px;display:flex;flex-direction:column;gap:8px}}
.lab{{font-size:calc(25px*var(--k,1));color:#c89b3c;font-weight:700}}
.ba{{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;align-items:baseline}}
.tag{{font-size:calc(20px*var(--k,1));font-weight:700;padding:2px 10px;border-radius:4px;white-space:nowrap}}
.tag.b{{color:#a09b8c;border:1px solid #3c4a5c}}
.tag.a{{color:#0a1428}}
.b4{{font-size:calc(28px*var(--k,1));line-height:1.4;color:#8c96a3;font-variant-numeric:tabular-nums;word-break:keep-all}}
.af{{font-size:calc(34px*var(--k,1));line-height:1.35;color:#f0e6d2;font-weight:700;font-variant-numeric:tabular-nums;word-break:keep-all}}
.tx{{font-size:calc(28px*var(--k,1));line-height:1.45;color:#dfe6ee;word-break:keep-all}}
.af mark{{background:none;color:#f5c542;border-bottom:3px solid #f5c542}}
.cover-b{{margin-top:auto;display:flex;flex-direction:column;gap:28px}}
.ccs{{display:flex;gap:44px}}
.cc{{display:flex;flex-direction:column}}
.cc b{{font-size:calc(110px*var(--k,1));line-height:1;font-weight:900}}
.cc span{{font-size:calc(30px*var(--k,1));color:#cdd6e0;font-weight:700}}
.faces{{display:flex;flex-wrap:wrap;gap:10px}}
.faces img,.faces .noicon{{width:calc(88px*var(--k,1));height:calc(88px*var(--k,1));border:3px solid;border-radius:6px}}
.pair{{display:flex;flex-direction:column;gap:22px}}
.pair .hero{{height:auto;min-height:0;padding:56px 64px 22px;background-position:center 25%}}
.pair .hero+*{{margin-top:0}}
.pair .rows+.hero{{margin:10px -64px 0;padding-top:30px}}
.pair .rows+.hero .kick{{display:none}}
.pair .rows{{gap:12px}}
.pair .row{{padding:12px 20px;gap:4px}}
.pair .who img{{width:calc(100px*var(--k,1));height:calc(100px*var(--k,1))}}
.pair .nm{{font-size:calc(58px*var(--k,1))}}
.pair .desc2{{font-size:calc(30px*var(--k,1))}}
.cont{{font-size:calc(22px*var(--k,1));color:#a09b8c}}
.foot{{margin-top:auto;font-size:calc(22px*var(--k,1));color:#5b6b7d;display:flex;justify-content:space-between}}
"""


def esc(s):
    return html.escape(str(s or ""))


PARTIAL = " - 일부 조정"


SUB = " · "  # '체계 · 상향': 공식 체계 구역 + 개발자 설명·규칙표 방향(보조)


def base_verdict(v):
    """'하향 - 일부 조정' → '하향', '체계 · 상향' → '체계' (색과 묶음은 큰 판정 기준)."""
    return (v or "").split(PARTIAL)[0].split(SUB)[0]


def badge(v):
    if not v:
        return ""
    main = f'<span class="badge" style="background:{BADGE.get(base_verdict(v), "#444")}">{esc(base_verdict(v))}</span>'
    sub = v.split(SUB)[1] if SUB in v else ""
    return (main + ('<span class="badge partial">일부 조정</span>' if PARTIAL in v else "")
            + (f'<span class="badge partial" style="color:{BADGE.get(sub)};border-color:{BADGE.get(sub)}">{esc(sub)}</span>'
               if sub else ""))


def image(item, dd):
    """Data Dragon 아이콘·스플래시 주소. 02_ddragon.json 에 실패가 기록돼 있으면 이미지 없이 간다."""
    ver = dd.get("ddragon_version")
    if not ver:
        return None, None
    name = item.get("name", "")
    if name in dd.get("champions", {}):
        cid = dd["champions"][name]
        return f"{CDN}/{ver}/img/champion/{cid}.png", f"{CDN}/img/champion/splash/{cid}_0.jpg"
    if name in dd.get("items", {}):
        return f"{CDN}/{ver}/img/item/{dd['items'][name]}.png", None
    if name in dd.get("runes", {}):
        return f"{CDN}/img/{dd['runes'][name]}", None
    return None, None


# 카드에 안 들어가면 글자 크기(--k)를 MIN_SCALE까지 줄인다. 그래도 넘치면 body[data-fit=overflow] → 빌드 실패.
# 본문(changes) 카드는 한 번 재 본 뒤 가장 작은 배율로 통일한다(카드마다 글자 크기가 다르지 않게). 시작 배율은 K_TOKEN.
MIN_SCALE = 0.7
K_TOKEN = "__K0__"
FIT_JS = ("(()=>{const c=document.querySelector('.card'),r=document.documentElement;"
          f"let k={K_TOKEN};r.style.setProperty('--k',k);"
          "const over=()=>c.scrollHeight>c.clientHeight+1;"
          f"while(over()&&k>{MIN_SCALE}){{k=Math.round((k-0.02)*100)/100;r.style.setProperty('--k',k)}}"
          "document.body.dataset.fit=over()?'overflow':'ok';document.body.dataset.k=k})()")
FIT_RE = re.compile(r'data-fit="(\w+)"[^>]*data-k="([\d.]+)"|data-k="([\d.]+)"[^>]*data-fit="(\w+)"')


def page(inner, bg=None):
    bg_div = f'<div class="bg" style="background-image:url(\'{esc(bg)}\')"></div>' if bg else ""
    return (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head>'
            f'<body><div class="card">{bg_div}{inner}</div><script>{FIT_JS}</script></body></html>')


SUMMARY_GROUPS = (("champion", "챔피언"), ("item_rune", "아이템·룬"))
VERDICT_ORDER = tuple(BADGE)  # 신규, 상향, 하향, 조정, 제거, 확인 필요 순


def summary_body(card, dd, cats):
    """한눈에 보기: 챔피언 / 아이템·룬 구역 → 구역 안에서 판정별로 위아래 줄 → 줄 안은 아이콘 타일(초상화 + 아래 작은 이름)."""
    sections = []
    for cat, title in SUMMARY_GROUPS:
        items = [it for it in card.get("items", []) if cats.get(it.get("id"), "champion") == cat]
        if not items:
            continue
        rows = []
        for v in VERDICT_ORDER:
            group = [it for it in items if base_verdict(it.get("verdict")) == v]
            if not group:
                continue
            tiles = "".join(f'<div class="tile">{tile_icon(it, dd, BADGE[v])}<span>{esc(it.get("name"))}</span>{"<em>일부 조정</em>" if PARTIAL in (it.get("verdict") or "") else ""}{sub_tag(it.get("verdict"))}</div>'
                            for it in group)
            rows.append(f'<div class="vrow"><div class="shead" style="border-color:{BADGE[v]}">{badge(v)}'
                        f'<span class="scount">{len(group)}개</span></div><div class="tiles">{tiles}</div></div>')
        sections.append(f'<section class="sgroup"><h3>{title}</h3>{"".join(rows)}</section>')
    return "".join(sections)


def cover_counts(items, dd):
    """표지: 판정별 개수를 크게 + 바뀐 챔피언·아이템 초상화 줄(공식 패치 요약 이미지처럼 그림이 먼저 보이게)."""
    if not items:
        return ""
    groups = [(v, [it for it in items if base_verdict(it.get("verdict")) == v]) for v in VERDICT_ORDER]
    groups = [(v, g) for v, g in groups if g]
    counts = "".join(f'<div class="cc"><b style="color:{BADGE[v]}">{len(g)}</b><span>{esc(v)}</span></div>' for v, g in groups)
    faces = "".join(tile_icon(it, dd, BADGE[v]) for v, g in groups for it in g)
    return f'<div class="cover-b"><div class="ccs">{counts}</div><div class="faces">{faces}</div></div>'


def sub_tag(v):
    """'체계 · 상향'의 보조 방향을 그 방향 색으로."""
    if SUB not in (v or ""):
        return ""
    sub = v.split(SUB)[1]
    return f'<em style="color:{BADGE.get(sub)};border-color:{BADGE.get(sub)}">{esc(sub)}</em>'


def tile_icon(item, dd, color):
    icon = image(item, dd)[0]
    if icon:
        return f'<img src="{esc(icon)}" style="border-color:{color}">'
    return f'<div class="noicon" style="border-color:{color}">{esc(item.get("name", "?")[:1])}</div>'  # 이미지 없을 때


def render(card, meta, dd, foot, cats=None):
    cats = cats or {}
    t = card["type"]
    if t == "cover":
        items = card.get("_summary", [])
        bg = next((image(it, dd)[1] for it in items if image(it, dd)[1]), None)
        return page(f'<div class="kicker">PATCH {esc(meta["version"])} · {esc(meta["date"])}</div>'
                    f'<h1>{esc(card.get("headline"))}</h1><p class="lead">{esc(card.get("body"))}</p>'
                    f'{cover_counts(items, dd)}{foot}', bg)
    if t == "summary":
        return page(f'<h2>{esc(card.get("headline") or "한눈에 보기")}</h2>{summary_body(card, dd, cats)}{foot}')
    raise ValueError("changes 카드는 change_pages()로 나눠 그린다")


ARROW = "⇒"
PAGE_CHAR_BUDGET = 560  # ponytail: 한 장에 넣을 수치 줄 글자 수 어림. 넘으면 다음 장으로 잇는다(실제 넘침은 FIT_JS가 줄여 맞춤)


def num_row(n, color):
    """원문 줄을 글자 그대로 나눠 보여 준다: '능력치: 이전 ⇒ 이후' → 라벨 + 이전/이후. ⇒가 없으면 한 줄."""
    label, line = n.get("label") or "", n.get("line") or ""
    if ARROW not in line:
        return f'<div class="row"><div class="lab">{esc(label)}</div><div class="tx">{esc(line)}</div></div>' if label else \
               f'<div class="row"><div class="tx">{esc(line)}</div></div>'
    head, _, after = line.partition(ARROW)
    stat, sep, before = head.partition(": ")
    if not sep:
        stat, before = "", head
    lab = " · ".join(x for x in (label, stat) if x)
    return (f'<div class="row">{f"<div class={chr(34)}lab{chr(34)}>{esc(lab)}</div>" if lab else ""}<div class="ba">'
            f'<span class="tag b">이전</span><span class="b4">{esc(before.strip())}</span>'
            f'<span class="tag a" style="background:{color}">이후</span><span class="af">{mark_changes(before, after)}</span></div></div>')


NUM_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?")


def mark_changes(before, after):
    """이후 값에서 이전과 달라진 숫자만 강조한다(자리끼리 비교, 새로 생긴 숫자도 강조). 글자는 그대로."""
    old = NUM_TOKEN.findall(before)
    out, pos = [], 0
    for i, m in enumerate(NUM_TOKEN.finditer(after.strip())):
        out.append(esc(after.strip()[pos:m.start()]))
        tok = m.group(0)
        out.append(esc(tok) if i < len(old) and old[i] == tok else f"<mark>{esc(tok)}</mark>")
        pos = m.end()
    out.append(esc(after.strip()[pos:]))
    return "".join(out)


ROW_COST = 70  # 줄 하나의 고정 높이(라벨·이전/이후 태그·여백)를 글자 수로 환산한 값


def chunk_numbers(nums, head=0):
    """수치 줄을 장마다 나눈다. head = 첫 장의 설명·인용 글자 수(그만큼 첫 장 자리가 적다)."""
    pages, cur, size = [], [], head
    for n in nums:
        ln = len(n.get("line", "")) + len(n.get("label", "")) + ROW_COST
        if cur and size + ln > PAGE_CHAR_BUDGET:
            pages.append(cur); cur, size = [], 0
        cur.append(n); size += ln
    return pages + [cur] if cur or not pages else pages


PAIR_BUDGET = 540  # 수치 줄 2개 이하인 이웃 항목 둘의 글자 합이 이 안이면 한 장에 담는다(원고 순서 유지)
PAIR_MAX_ROWS = 2


def item_cost(it):
    return len(it.get("body") or "") + len(it.get("evidence") or "") + sum(
        len(n.get("line", "")) + len(n.get("label", "")) + ROW_COST for n in it.get("numbers", []))


def is_small(it):
    return len(it.get("numbers", [])) <= PAIR_MAX_ROWS


def item_block(card, it, dd, nums, first=True, kick_extra=""):
    """항목 하나: 스플래시 머리(초상화·이름·판정) + 설명·인용(첫 장만) + 이전/이후 줄."""
    icon, splash = image(it, dd)
    color = BADGE.get(base_verdict(it.get("verdict")), "#c89b3c")
    hero_bg = f' style="background-image:url(\'{esc(splash)}\')"' if splash else ""
    who = (f'<div class="who">{f"<img src={chr(34)}{esc(icon)}{chr(34)}>" if icon else ""}'
           f'<div><div class="nm">{esc(it.get("name"))}</div><div class="vb">{badge(it.get("verdict"))}</div></div></div>')
    inner = (f'<div class="hero{"" if splash else " plain"}"{hero_bg}><div class="kick">{esc(card.get("headline"))}'
             f'{kick_extra}</div>{who}</div>')
    if first and it.get("body"):
        inner += f'<p class="desc2">{esc(it.get("body"))}</p>'
    if first and it.get("evidence"):
        inner += f'<p class="quote2">“{esc(it.get("evidence"))}”</p>'
    return inner + f'<div class="rows">{"".join(num_row(n, color) for n in nums)}</div>'


def change_pages(card, dd):
    """본문 카드 하나 → 큰 항목은 한 장(길면 이어지는 장), 작은 항목은 이웃한 작은 항목과 두 개씩 한 장. 내용은 원고 그대로."""
    out, pending = [], None
    for it in card.get("items", []):
        if is_small(it):
            if pending is None or item_cost(pending) + item_cost(it) > PAIR_BUDGET:
                if pending is not None:
                    out.append(item_block(card, pending, dd, pending.get("numbers", [])))
                pending = it
                continue
            out.append(f'<div class="pair">{item_block(card, pending, dd, pending.get("numbers", []))}'
                       f'{item_block(card, it, dd, it.get("numbers", []))}</div>')
            pending = None
            continue
        if pending is not None:  # 짝이 없던 작은 항목은 혼자 한 장
            out.append(item_block(card, pending, dd, pending.get("numbers", [])))
            pending = None
        chunks = chunk_numbers(it.get("numbers", []), len(it.get("body") or "") + len(it.get("evidence") or ""))
        for i, nums in enumerate(chunks):
            inner = item_block(card, it, dd, nums, i == 0, " · 이어서" if i else "")
            if len(chunks) > 1:
                inner += f'<div class="cont">{i + 1} / {len(chunks)}</div>'
            out.append(inner)
    if pending is not None:
        out.append(item_block(card, pending, dd, pending.get("numbers", [])))
    return out


def source_card(meta, dd):
    dd_line = f"Data Dragon {esc(dd['ddragon_version'])}" if dd.get("ddragon_version") else "이미지 없음"
    return page(f'<h2>출처</h2><p class="lead">{esc(meta["title"])}<br>{esc(meta["url"])}</p>'
                f'<p class="desc">수치와 인용은 공식 패치 노트 원문 그대로입니다. 이미지: {dd_line}.</p>'
                # Riot 팬 콘텐츠 정책(Legal Jibber Jabber)이 요구하는 고지문의 우리말 옮김
                f'<p class="desc">비상업 팬 콘텐츠입니다. 이 카드뉴스는 Riot Games의 보증을 받지 않았으며 Riot Games 또는 '
                f'Riot Games 자산의 제작·관리에 공식 참여한 누구의 견해도 반영하지 않습니다. Riot Games 및 모든 관련 자산은 '
                f'Riot Games, Inc.의 상표 또는 등록 상표입니다.</p>')


# 카드 묶음 보기(캐러셀): 가운데 카드가 앞, 이전·다음 카드는 뒤에 작게 겹쳐 보인다. 넘기는 버튼은 가운데 카드 양옆.
# 웹 앱(web/app.js의 carousel)과 같은 모양이다.
CAROUSEL_CSS = (
    "body{margin:0;height:100vh;background:#111;color:#a9b4c2;font-family:sans-serif;display:flex;flex-direction:column;overflow:hidden}"
    ".stage{position:relative;flex:1;min-height:0}"
    ".track{position:absolute;inset:0;display:flex;align-items:center;overflow-x:auto;scroll-snap-type:x mandatory;"
    "scroll-behavior:smooth;scrollbar-width:none;outline:none;padding-inline:calc(50% - var(--cw)*.3)}"
    ".track::-webkit-scrollbar{display:none}"
    ".slide{position:relative;overflow:hidden;border-radius:4px;box-shadow:0 20px 50px rgba(0,0,0,.6);flex:0 0 var(--cw);height:var(--ch);margin-inline:calc(var(--cw)*-.2);scroll-snap-align:center;"
    "scroll-snap-stop:always;cursor:pointer;transition:transform .4s,opacity .4s,filter .4s;transform:scale(.78);opacity:0;z-index:1}"
    ".slide.near{opacity:.75;filter:brightness(.45);z-index:2}"
    ".slide.on{transform:none;opacity:1;filter:none;z-index:3;cursor:default}"
    f"iframe{{position:absolute;left:0;top:0;border:0;width:{W}px;height:{H}px;transform-origin:0 0;pointer-events:none}}"
    ".nav{position:absolute;top:50%;z-index:4;width:52px;height:52px;margin-top:-26px;border-radius:50%;border:0;"
    "background:#c89b3c;color:#0a1428;font-size:30px;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.5)}"
    ".nav:disabled{opacity:.25;cursor:default}"
    "#pv{right:calc(50% + var(--cw)/2 + 14px)}#nx{left:calc(50% + var(--cw)/2 + 14px)}"
    "#n{text-align:center;padding:10px}"
    "@media (prefers-reduced-motion:reduce){.track{scroll-behavior:auto}.slide{transition:none}}")
CAROUSEL_JS = (
    "const st=document.querySelector('.stage'),t=document.querySelector('.track'),ss=[...t.querySelectorAll('.slide')],"
    "n=document.getElementById('n'),pv=document.getElementById('pv'),nx=document.getElementById('nx');"
    "let cur=0,tm;const step=()=>ss.length>1?ss[1].offsetLeft-ss[0].offsetLeft:1,idx=()=>Math.round(t.scrollLeft/step());"
    f"function fit(){{const s=Math.min(1,(st.clientHeight-30)/{H},st.clientWidth*.62/{W});"
    f"st.style.setProperty('--cw',{W}*s+'px');st.style.setProperty('--ch',{H}*s+'px');"
    "ss.forEach(e=>e.firstChild.style.transform=`scale(${s})`);t.scrollLeft=cur*step();upd()}"
    "function upd(){const i=idx();ss.forEach((e,k)=>{e.classList.toggle('on',k===i);e.classList.toggle('near',Math.abs(k-i)===1)});"
    "n.textContent=`${i+1} / ${ss.length}`;pv.disabled=i<=0;nx.disabled=i>=ss.length-1}"
    "const go=d=>{cur=Math.max(0,Math.min(ss.length-1,cur+d));t.scrollTo({left:cur*step()})};"
    "pv.onclick=()=>go(-1);nx.onclick=()=>go(1);ss.forEach((e,k)=>e.onclick=()=>go(k-cur));"
    "t.addEventListener('scroll',()=>{upd();clearTimeout(tm);tm=setTimeout(()=>cur=idx(),150)},{passive:true});"
    "addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();go(e.key==='ArrowLeft'?-1:1)}});"
    "addEventListener('resize',fit);fit();t.focus()")


def carousel_page(title, count):
    """카드 묶음 보기: 좌우로 넘기는 캐러셀(CSS 스크롤 스냅 + 버튼·방향키·터치, 옆 카드 누르면 그 카드로)."""
    slides = "".join(f'<div class="slide"><iframe src="card_{i:02d}.html" title="카드 {i}" loading="lazy"></iframe></div>'
                     for i in range(1, count + 1))
    return (f'<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><style>{CAROUSEL_CSS}</style>'
            f'<body><div class="stage"><div class="track" tabindex="0" aria-label="카드뉴스, 좌우로 넘기기">{slides}</div>'
            f'<button class="nav" id="pv" aria-label="이전 카드">‹</button><button class="nav" id="nx" aria-label="다음 카드">›</button></div>'
            f'<div id="n" aria-live="polite"></div><script>{CAROUSEL_JS}</script></body></html>')


def find_browser():
    for b in BROWSERS:
        if b and (Path(b).exists() or shutil.which(b)):
            return b
    return None


def screenshot(browser, html_path, png_path):
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--window-size={W},{H}", "--virtual-time-budget=8000",
                    f"--screenshot={png_path}", html_path.as_uri()],
                   check=True, capture_output=True, timeout=90)


def fit_status(browser, html_path):
    """헤드리스로 맞춤 스크립트를 돌린 DOM을 받아 (ok|overflow, 글자 배율)."""
    dom = subprocess.run([browser, "--headless=new", "--disable-gpu", f"--window-size={W},{H}",
                          "--virtual-time-budget=8000", "--dump-dom", html_path.as_uri()],
                         check=True, capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
    m = FIT_RE.search(dom)
    if not m:
        return "unknown", 1.0
    fit, k = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    return fit, float(k)


def main():
    setup_stdout()
    run = Path(sys.argv[1])
    st = load(run / "state.json", {})
    draft_path = run / "05_draft.json"
    if not st.get("approved"):
        print("거부: 사람 승인이 없다. 승인 화면을 먼저 거칠 것.")
        return 1
    if st["approved"]["draft_sha256"] != sha256(draft_path):
        print("거부: 승인 뒤 원고가 바뀌었다. 다시 대조하고 승인받을 것.")
        return 1
    draft, meta = load(draft_path), load(run / "01_collect.json")
    dd = load(run / "02_ddragon.json", {})
    out = run / "07_build"
    out.mkdir(exist_ok=True)
    cats = {e["id"]: e["category"] for e in load(run / "04_judge.json", {"entries": []})["entries"]}
    inners, is_body = [], []  # (내용, 본문 카드 묶음: "single"·"pair"·None)
    for c in draft["cards"]:
        if c.get("type") == "changes":
            for inner in change_pages(c, dd):
                inners.append(("body", inner)); is_body.append("pair" if inner.startswith('<div class="pair">') else "single")
        elif c.get("type") == "cover":  # 표지에 판정별 개수·초상화를 쓰려고 한눈에 보기 항목을 함께 넘긴다(원고는 그대로)
            summ = next((x.get("items", []) for x in draft["cards"] if x.get("type") == "summary"), [])
            inners.append(({**c, "_summary": summ}, None)); is_body.append(None)
        else:
            inners.append((c, None)); is_body.append(None)
    total = len(inners) + 1
    foot = lambda i: f'<div class="foot"><span>LoL {esc(meta["version"])} 패치</span><span>{i} / {total}</span></div>'
    pages = [page(inner + foot(i)) if kind == "body" else render(kind, meta, dd, foot(i), cats)
             for i, (kind, inner) in enumerate(inners, 1)] + [source_card(meta, dd)]
    is_body.append(None)
    browser = find_browser()
    errors = []
    files = [out / f"card_{i:02d}.html" for i in range(1, len(pages) + 1)]

    def write(k0s):
        for f, p, k0 in zip(files, pages, k0s):
            f.write_text(p.replace(K_TOKEN, str(k0)), encoding="utf-8")

    write([1] * len(pages))
    if browser:
        try:
            # 1차: 본문 카드마다 맞는 배율을 재고, 같은 모양(한 항목·두 항목) 안에서 가장 작은 값으로 통일
            body_k = {}
            for f, b in zip(files, is_body):
                if b:
                    body_k[b] = min(body_k.get(b, 1), fit_status(browser, f.resolve())[1])
            write([body_k[b] if b else 1 for b in is_body])
            for b, k in body_k.items():
                if k < 1:
                    print(f"본문 카드({'두 항목' if b == 'pair' else '한 항목'}) 글자 {k}배로 통일")
            for i, f in enumerate(files, 1):
                screenshot(browser, f.resolve(), (out / f"card_{i:02d}.png").resolve())
                fit, k = fit_status(browser, f.resolve())
                if fit != "ok":
                    errors.append(f"card_{i:02d}: 글자를 {MIN_SCALE}배까지 줄여도 넘침({fit}). 원고에서 카드를 나눌 것")
                elif k < 1 and not is_body[i - 1]:
                    print(f"card_{i:02d}: 글자 {k}배로 줄여 맞춤")
        except (subprocess.SubprocessError, OSError) as e:
            errors.append(f"PNG: {e}")
    (out / "index.html").write_text(carousel_page(f"{meta['title']} 카드뉴스", len(pages)), encoding="utf-8")
    print(f"카드 {len(pages)}장 → {out}  (PNG: {'없음, 브라우저 못 찾음' if not browser else len(pages) - len(errors)})")
    for e in errors:
        print(f"PNG 실패: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
