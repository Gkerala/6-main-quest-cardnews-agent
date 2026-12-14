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
h1{{font-size:calc(76px*var(--k,1));line-height:1.2;color:#f0e6d2}}
h2{{font-size:calc(52px*var(--k,1));line-height:1.25;border-bottom:2px solid #c89b3c;padding-bottom:18px}}
.lead{{font-size:calc(32px*var(--k,1));line-height:1.6;color:#cdd6e0}}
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
.foot{{margin-top:auto;font-size:calc(20px*var(--k,1));color:#5b6b7d}}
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
        bg = next((image(it, dd)[1] for it in card.get("items", []) if image(it, dd)[1]), None)
        return page(f'<div class="kicker">PATCH {esc(meta["version"])} · {esc(meta["date"])}</div>'
                    f'<h1>{esc(card.get("headline"))}</h1><p class="lead">{esc(card.get("body"))}</p>{foot}', bg)
    if t == "summary":
        return page(f'<h2>{esc(card.get("headline") or "한눈에 보기")}</h2>{summary_body(card, dd, cats)}{foot}')
    blocks, bg = [], None
    for it in card.get("items", []):
        icon, splash = image(it, dd)
        bg = bg or splash
        nums = "".join(f'<div class="num"><b>{esc(n.get("label"))}</b> {esc(n.get("line"))}</div>'
                       if n.get("label") else f'<div class="num">{esc(n.get("line"))}</div>'
                       for n in it.get("numbers", []))
        blocks.append(
            f'<div class="item"><div class="name">{f"<img src={chr(34)}{esc(icon)}{chr(34)}>" if icon else ""}'
            f'{esc(it.get("name"))} {badge(it.get("verdict"))}</div>'
            + (f'<p class="desc">{esc(it.get("body"))}</p>' if it.get("body") else "")
            + (f'<p class="quote">“{esc(it.get("evidence"))}”</p>' if it.get("evidence") else "")
            + nums + "</div>")
    return page(f'<h2>{esc(card.get("headline"))}</h2>{"".join(blocks)}{foot}', bg)


def source_card(meta, dd):
    dd_line = f"Data Dragon {esc(dd['ddragon_version'])}" if dd.get("ddragon_version") else "이미지 없음"
    return page(f'<h2>출처</h2><p class="lead">{esc(meta["title"])}<br>{esc(meta["url"])}</p>'
                f'<p class="desc">수치와 인용은 공식 패치 노트 원문 그대로입니다. 이미지: {dd_line}.</p>'
                # Riot 팬 콘텐츠 정책(Legal Jibber Jabber)이 요구하는 고지문의 우리말 옮김
                f'<p class="desc">비상업 팬 콘텐츠입니다. 이 카드뉴스는 Riot Games의 보증을 받지 않았으며 Riot Games 또는 '
                f'Riot Games 자산의 제작·관리에 공식 참여한 누구의 견해도 반영하지 않습니다. Riot Games 및 모든 관련 자산은 '
                f'Riot Games, Inc.의 상표 또는 등록 상표입니다.</p>')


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
    pages = [render(c, meta, dd, f'<div class="foot">LoL {esc(meta["version"])} 패치 · {i}</div>', cats)
             for i, c in enumerate(draft["cards"], 1)] + [source_card(meta, dd)]
    is_body = [c.get("type") == "changes" for c in draft["cards"]] + [False]
    browser = find_browser()
    errors = []
    files = [out / f"card_{i:02d}.html" for i in range(1, len(pages) + 1)]

    def write(k0s):
        for f, p, k0 in zip(files, pages, k0s):
            f.write_text(p.replace(K_TOKEN, str(k0)), encoding="utf-8")

    write([1] * len(pages))
    if browser:
        try:
            # 1차: 본문 카드마다 맞는 배율을 재고, 가장 작은 값으로 통일
            body_k = min([fit_status(browser, f.resolve())[1] for f, b in zip(files, is_body) if b] or [1])
            write([body_k if b else 1 for b in is_body])
            if body_k < 1:
                print(f"본문 카드 글자 {body_k}배로 통일")
            for i, f in enumerate(files, 1):
                screenshot(browser, f.resolve(), (out / f"card_{i:02d}.png").resolve())
                fit, k = fit_status(browser, f.resolve())
                if fit != "ok":
                    errors.append(f"card_{i:02d}: 글자를 {MIN_SCALE}배까지 줄여도 넘침({fit}). 원고에서 카드를 나눌 것")
                elif k < 1 and not is_body[i - 1]:
                    print(f"card_{i:02d}: 글자 {k}배로 줄여 맞춤")
        except (subprocess.SubprocessError, OSError) as e:
            errors.append(f"PNG: {e}")
    frames = "".join(f'<iframe src="card_{i:02d}.html" width="{W}" height="{H}" style="border:0;display:block;'
                     f'margin:0 auto 24px;transform-origin:top"></iframe>' for i in range(1, len(pages) + 1))
    (out / "index.html").write_text(f'<!DOCTYPE html><html lang="ko"><meta charset="utf-8">'
                                    f'<title>{esc(meta["title"])} 카드뉴스</title>'
                                    f'<body style="background:#111;padding:24px">{frames}</body></html>', encoding="utf-8")
    print(f"카드 {len(pages)}장 → {out}  (PNG: {'없음, 브라우저 못 찾음' if not browser else len(pages) - len(errors)})")
    for e in errors:
        print(f"PNG 실패: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
