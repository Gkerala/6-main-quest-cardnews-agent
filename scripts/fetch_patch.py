"""도구 ① 패치 노트 가져오기. 표준 라이브러리만 쓴다(Render 서버에서 그대로 import).

서버:  from fetch_patch import fetch_patch, PatchFetchError
       data = fetch_patch(url)   # {"url","title","version","publish_date","date","summary_image_url","text"}
하네스: python -I scripts/fetch_patch.py <주소> [runs 폴더]
       → runs/<버전>/01_collect.json, 01_source.txt
"""
import html.parser
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_HOST = "www.leagueoflegends.com"
PATH_RE = re.compile(r"^/[a-z]{2}-[a-z]{2}/news/game-updates/[a-z0-9-]*patch[a-z0-9-]*-notes/?$")
# 패치 요약 이미지: Riot CMS(cmsassets.rgpub.io)의 1920x1080 PNG. 본문에서 처음 나오는 것.
SUMMARY_IMG_RE = re.compile(r"https://cmsassets\.rgpub\.io/[^\"'\s]*-1920x1080\.png")
NEXT_DATA_RE =re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
TIMEOUT = 20
RETRY_WAIT = 2


def _ssl_context():
    # Windows 인증서 저장소의 만료된 교차 서명 때문에 검증이 실패하는 PC가 있다(2026-12-14 확인).
    # certifi가 있으면 그 묶음으로 검증하고, 없으면(Render 등 Linux) 시스템 기본값을 쓴다.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class PatchFetchError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패 사유."""


def validate_url(url):
    u = urlparse(url.strip())
    if u.scheme != "https" or u.hostname != ALLOWED_HOST or not PATH_RE.match(u.path):
        raise PatchFetchError("공식 롤 패치 노트 주소가 아닙니다 (https://www.leagueoflegends.com/<언어>/news/game-updates/...patch...-notes/).")
    return u.geturl()


def _download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (patch-cardnews)"})
    for attempt in (1, 2):  # 네트워크 오류는 1회만 재시도
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as res:
                return res.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == 2:
                raise PatchFetchError(f"패치 노트를 받지 못했습니다: HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == 2:
                raise PatchFetchError(f"네트워크 오류: {getattr(e, 'reason', e)}") from e
        time.sleep(RETRY_WAIT)


class _TextBuilder(html.parser.HTMLParser):
    """본문 HTML → 줄 단위 텍스트. 글자는 바꾸지 않고 공백만 정리한다."""
    PREFIX = {"h2": "## ", "h3": "### ", "h4": "#### ", "li": "- "}
    BLOCKS = {"h2", "h3", "h4", "p", "li", "div", "blockquote", "ul", "hr", "br", "header"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.buf, self.prefix, self.quote = [], [], "", 0

    def _flush(self):
        text = " ".join("".join(self.buf).split())
        if text:
            self.lines.append(("> " if self.quote and not self.prefix else "") + self.prefix + text)
        self.buf, self.prefix = [], ""

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self._flush()
        self.prefix = self.PREFIX.get(tag, self.prefix)
        self.quote += tag == "blockquote"

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self._flush()
        self.quote -= tag == "blockquote"

    def handle_data(self, data):
        self.buf.append(data)


def html_to_text(body):
    b = _TextBuilder()
    b.feed(body)
    b.close()
    b._flush()
    return "\n".join(b.lines)


def parse_page(page_html, url):
    m = NEXT_DATA_RE.search(page_html)
    if not m:
        raise PatchFetchError("페이지에서 본문 데이터를 찾지 못했습니다.")
    page = json.loads(m.group(1)).get("props", {}).get("pageProps", {}).get("page", {})
    if page.get("type") != "patchNote":
        raise PatchFetchError("패치 노트 페이지가 아닙니다.")
    body = next((b.get("richText", {}).get("body", "") for b in page.get("blades", [])
                 if b.get("type") == "patchNotesRichText"), "")
    text = html_to_text(body)
    if not text:
        raise PatchFetchError("패치 노트 본문이 비어 있습니다.")
    summary = SUMMARY_IMG_RE.search(body)  # 첫머리의 패치 요약 이미지(공식 판정). 없으면 빈 문자열
    title = page.get("title", "")
    ver = re.search(r"\d+\.\d+", title)
    published = page.get("displayedPublishDate") or page.get("analytics", {}).get("publishDate", "")
    date_kst = ""
    if published:
        utc = datetime.fromisoformat(published.replace("Z", "+00:00"))
        date_kst = (utc + timedelta(hours=9)).date().isoformat()
    return {"url": url, "title": title, "version": ver.group(0) if ver else "",
            "publish_date": published, "date": date_kst,
            "summary_image_url": summary.group(0) if summary else "", "text": text}


def fetch_patch(url):
    url = validate_url(url)
    return parse_page(_download(url), url)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        print("사용법: python -I scripts/fetch_patch.py <패치 노트 주소> [runs 폴더]")
        return 2
    runs = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "runs"
    try:
        data = fetch_patch(sys.argv[1])
    except PatchFetchError as e:
        print(f"중단: {e}")
        return 1
    out = runs / (data["version"] or "unknown")
    out.mkdir(parents=True, exist_ok=True)
    (out / "01_source.txt").write_text(data["text"], encoding="utf-8")
    meta = {k: v for k, v in data.items() if k != "text"}
    (out / "01_collect.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({**meta, "run_dir": str(out), "chars": len(data["text"]),
                      "lines": data["text"].count("\n") + 1}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
