"""Render 중계 서버(표준 라이브러리만). 하네스 scripts/ 를 도구로 그대로 쓴다.

브라우저(GitHub Pages)가 에이전트 루프와 승인 화면을 맡고, 서버는 세 가지만 한다(PRD D03).
 ① 도구 실행: 패치 노트 가져오기, Data Dragon, 요약 이미지 읽기, 분류 판정(judge.py), 원고 대조(check_draft.py), 빌드
 ② 모델 호출: Gemini 키는 서버 환경 변수에만. 도구 목록과 지시문도 서버가 정한다(브라우저가 도구를 늘릴 수 없음)
 ③ 하루 실행·모델 호출 횟수 제한

실행: GEMINI_API_KEY=... python -I server/app.py   (PORT 기본 8000)
"""
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from fetch_patch import PatchFetchError, fetch_patch  # noqa: E402

RUNS = Path(os.environ.get("RUNS_DIR", "/tmp/cardnews-runs"))
# 무료 키는 모델마다 하루 20회(2026-12-14 429로 확인). 한 모델이 하루 한도에 닿으면 다음 모델로 넘어간다.
MODELS = os.environ.get("GEMINI_MODELS", "gemini-flash-latest,gemini-3.5-flash,gemini-3.6-flash,gemini-3.5-flash-lite").split(",")
exhausted = {"day": "", "models": set()}
GEMINI = "https://generativelanguage.googleapis.com/v1beta"
ORIGINS = {o.strip() for o in os.environ.get(
    "ALLOWED_ORIGINS", "https://gkerala.github.io,http://localhost:8081,http://127.0.0.1:8081").split(",")}
MAX_RUNS_PER_DAY = int(os.environ.get("MAX_RUNS_PER_DAY", "10"))
MAX_MODEL_CALLS_PER_DAY = int(os.environ.get("MAX_MODEL_CALLS_PER_DAY", "200"))
MAX_BODY = 2 * 1024 * 1024
MODEL_TIMEOUT = 300  # 초. 원고처럼 긴 응답은 3분을 넘기기도 함
BUILD_TIMEOUT = 1500  # 초. 무료 인스턴스에서 13장 PNG에 7~10분
RUN_ID_RE = re.compile(r"^\d+\.\d+-[0-9a-f]{8}$")
SERVED = re.compile(r"^(07_build/card_\d\d\.(html|png)|07_build/index\.html|07_build/meta\.json|approval_sheet\.md|run_log\.md|"
                    r"05_draft\.json|04_judge\.json|01_official\.json|01_summary\.png)$")
TYPES = {".html": "text/html; charset=utf-8", ".png": "image/png", ".md": "text/markdown; charset=utf-8",
         ".json": "application/json; charset=utf-8"}
# ponytail: 횟수 제한을 메모리에 둔다. 재시작하면 0부터(무료 인스턴스 1대 기준). 여러 대면 저장소로 옮길 것.
usage = {"day": "", "runs": 0, "model_calls": 0}


def strip_front(md):
    return re.sub(r"^---\n.*?\n---\n", "", md, flags=re.S)


SKILLS = ROOT / ".claude" / "skills"
SYSTEM_PROMPT = "\n\n".join([
    (ROOT / "server" / "agent_prompt.md").read_text(encoding="utf-8"),
    strip_front((SKILLS / "patch-classify" / "SKILL.md").read_text(encoding="utf-8")),
    strip_front((SKILLS / "card-draft" / "SKILL.md").read_text(encoding="utf-8")),
])
REVIEW_PROMPT = (strip_front((SKILLS / "card-draft" / "SKILL.md").read_text(encoding="utf-8"))
                 + "\n\n너는 draft-reviewer다. '검토 기준(F단계)'만 적용해 반환 형식 JSON 하나로만 답한다.")


def tool(name, desc, props=None, required=()):
    return {"name": name, "description": desc,
            "parameters": {"type": "OBJECT", "properties": props or {}, "required": list(required)}}


STR = {"type": "STRING"}
TOOLS = [{"functionDeclarations": [
    tool("fetch_patch_notes", "A단계. 공식 패치 노트 주소에서 본문 텍스트·버전·요약 이미지 주소를 가져온다(공식 도메인만).",
         {"url": STR}, ["url"]),
    tool("load_ddragon", "Data Dragon 공식 챔피언·아이템·룬 이름을 받는다. fetch_patch_notes 다음에 부른다."),
    tool("read_official_summary", "B단계 1순위 근거. 패치 요약 이미지를 읽어 하향/상향/체계/신규 구역 이름을 Data Dragon과 대조한 결과를 돌려준다."),
    tool("submit_selection", "B·C단계. 03_select.json 내용을 JSON 문자열로 낸다. 코드(judge.py)가 원문 대조 후 판정(display)을 돌려준다. problems가 있으면 고쳐서 다시 낸다.",
         {"select_json": STR}, ["select_json"]),
    tool("submit_draft", "D·E·F단계. 05_draft.json 내용을 JSON 문자열로 낸다. 수치 대조기(코드)와 검토 에이전트 결과를 돌려준다. 실패나 issues가 있으면 고쳐서 다시 낸다.",
         {"draft_json": STR}, ["draft_json"]),
    tool("request_approval", "원고가 대조·검토를 통과했거나 되돌림 상한에 닿았을 때 사람에게 승인을 요청하고 멈춘다.",
         {"note": STR}, ["note"]),
]}]


# ---------- 공통 ----------
def run_script(name, run, *args, timeout=240):
    t = time.time()
    p = subprocess.run([sys.executable, "-I", str(SCRIPTS / name), str(run), *args],
                       capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip()[-3000:], int((time.time() - t) * 1000)


def log(run, step, who, tokens="-", ms="-", note=""):
    run_script("state.py", run, "log", step, who, str(tokens), str(ms), note[:80].replace("/", "·").replace(">", ""))


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def count(kind, limit):
    today = date.today().isoformat()
    if usage["day"] != today:
        usage.update(day=today, runs=0, model_calls=0)
    if usage[kind] >= limit:
        raise ValueError(f"오늘 한도({limit})를 다 썼습니다. 내일 다시 시도해 주세요.")
    usage[kind] += 1


def gemini(body):
    """하루 한도(429 PerDay)면 다음 모델로, 503·분당 429는 잠깐 기다렸다가 1회 다시 시도."""
    count("model_calls", MAX_MODEL_CALLS_PER_DAY)
    today = date.today().isoformat()
    if exhausted["day"] != today:
        exhausted.update(day=today, models=set())
    for model in [m for m in MODELS if m not in exhausted["models"]]:
        req = urllib.request.Request(f"{GEMINI}/models/{model}:generateContent", data=json.dumps(body).encode(),
                                     headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"],
                                              "Content-Type": "application/json"})
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(req, timeout=MODEL_TIMEOUT) as r:
                    resp = json.load(r)
                    resp["_model"] = model
                    return resp
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")
                if e.code == 429 and "PerDay" in detail:
                    exhausted["models"].add(model)
                    print(f"{model}: 오늘 무료 한도 소진 → 다음 모델", flush=True)
                    break
                if e.code not in (429, 503) or attempt == 2:
                    raise ValueError(f"모델 호출 실패 HTTP {e.code}: {detail[:200]}") from e
                time.sleep(20 if e.code == 429 else 5)
            except (TimeoutError, urllib.error.URLError) as e:
                # 긴 원고에서 응답이 180초를 넘긴 적 있음(2026-12-14 배포 26.22) → 1회 다시, 또 실패면 다음 모델
                print(f"{model}: 시간 초과·연결 오류({attempt}회) {e!r}", flush=True)
    raise ValueError("오늘 모든 무료 모델 한도를 다 썼습니다. 내일 다시 시도해 주세요.")


def text_of(resp):
    parts = resp.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def parse_json_text(s):
    m = re.search(r"\{.*\}", s, re.S)
    return json.loads(m.group(0)) if m else None


def rollback(run, reason):
    code, out, _ = run_script("state.py", run, "rollback", reason[:60])
    return code == 3  # 상한 초과 → 멈춤


# ---------- 도구 ----------
def t_fetch(run_id, args):
    count("runs", MAX_RUNS_PER_DAY)
    t = time.time()
    data = fetch_patch(args.get("url", ""))
    run_id = f"{data['version'] or '0.0'}-{secrets.token_hex(4)}"
    run = RUNS / run_id
    run.mkdir(parents=True)
    (run / "01_source.txt").write_text(data["text"], encoding="utf-8")
    meta = {k: v for k, v in data.items() if k != "text"}
    (run / "01_collect.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    run_script("state.py", run, "done", "01_collect")
    log(run, "A 수집", "code", ms=int((time.time() - t) * 1000), note=f"{len(data['text'])}자")
    return run_id, {"ok": True, **meta, "text": data["text"]}


def t_ddragon(run, args):
    code, out, ms = run_script("ddragon.py", run)
    log(run, "Data Dragon", "code", ms=ms)
    dd = read_json(run / "02_ddragon.json", {})
    if dd.get("error"):
        return {"ok": False, "error": dd["error"], "note": "이름 검사·이미지 없이 진행"}
    return {"ok": True, "champions": len(dd.get("champions", {})), "items": len(dd.get("items", {})),
            "runes": len(dd.get("runes", {}))}


def t_official(run, args):
    if not (run / "02_ddragon.json").exists():
        t_ddragon(run, {})
    code, out, ms = run_script("official.py", run, "fetch")
    png = run / "01_summary.png"
    if png.exists():
        import base64
        t = time.time()
        resp = gemini({"contents": [{"role": "user", "parts": [
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(png.read_bytes()).decode()}},
            {"text": "롤 패치 요약 이미지다. 구역(하향/상향/조정/체계/신규)별 아이콘 아래 이름을 이미지 글자 그대로 옮겨 "
                     '{"regions": {"하향": [...], "상향": [...], "조정": [...], "체계": [...], "신규": [...]}} JSON 하나로만 답해. '
                     "영어 이미지면 구역은 한국어로 바꾸고 이름은 영어 그대로. 읽을 수 없는 이름은 빼."}]}]})
        raw = parse_json_text(text_of(resp)) or {}
        (run / "01_official_raw.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        log(run, "B 요약 이미지 읽기", "agent:gemini-vision", resp.get("usageMetadata", {}).get("totalTokenCount", "-"),
            int((time.time() - t) * 1000))
    code, out, ms = run_script("official.py", run, "check")
    return read_json(run / "01_official.json", {"status": "unavailable", "reason": out})


def t_selection(run, args):
    sel = json.loads(args.get("select_json", "{}"))
    (run / "03_select.json").write_text(json.dumps(sel, ensure_ascii=False, indent=2), encoding="utf-8")
    code, out, ms = run_script("judge.py", run)
    judge = read_json(run / "04_judge.json", {})
    log(run, "C 판정", "code", ms=ms, note="통과" if code == 0 else f"문제 {len(judge.get('problems', []))}")
    res = {"passed": code == 0, "problems": judge.get("problems", []), "official_status": judge.get("official_status"),
           "entries": [{k: e.get(k) for k in ("id", "name", "category", "verdict", "display", "basis", "dev_note", "lines")}
                       for e in judge.get("entries", [])]}
    if code != 0:
        res["stop"] = rollback(run, "분류 문제")
    else:
        run_script("state.py", run, "done", "04_judge")
    return res


def review(run, draft):
    t = time.time()
    resp = gemini({"systemInstruction": {"parts": [{"text": REVIEW_PROMPT}]},
                   "contents": [{"role": "user", "parts": [{"text": "03_select.json:\n" + (run / "03_select.json").read_text(encoding="utf-8")
                                                            + "\n\n05_draft.json:\n" + json.dumps(draft, ensure_ascii=False)}]}]})
    rv = parse_json_text(text_of(resp)) or {"pass": True, "issues": [], "note": "검토 응답을 읽지 못함"}
    (run / "06_review.json").write_text(json.dumps(rv, ensure_ascii=False, indent=2), encoding="utf-8")
    log(run, "F 내용 검토", "agent:reviewer", resp.get("usageMetadata", {}).get("totalTokenCount", "-"),
        int((time.time() - t) * 1000), f"issues {len(rv.get('issues', []))}")
    return rv


def check(run, draft, with_review=True):
    (run / "05_draft.json").write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
    code, out, ms = run_script("check_draft.py", run)
    chk = read_json(run / "06_check.json", {})
    log(run, "E 수치 대조", "code", ms=ms, note="통과" if code == 0 else f"실패 {len(chk.get('failures', []))}")
    res = {"passed": code == 0, "failures": chk.get("failures", []), "warnings": chk.get("warnings", [])}
    if code == 0 and with_review:
        rv = review(run, draft)
        res["review"] = rv
        res["passed"] = bool(rv.get("pass", True)) or not rv.get("issues")
    return res


def t_draft(run, args):
    res = check(run, json.loads(args.get("draft_json", "{}")))
    if not res["passed"]:
        res["stop"] = rollback(run, "대조 실패" if res["failures"] else "검토 지적")
    return res


def t_approval(run, args):
    log(run, "승인 요청", "main", note=args.get("note", ""))
    return {"ok": True, "waiting_for_human": True}


TOOL_FUNCS = {"load_ddragon": t_ddragon, "read_official_summary": t_official, "submit_selection": t_selection,
              "submit_draft": t_draft, "request_approval": t_approval}


def get_run(run_id):
    if not RUN_ID_RE.match(run_id or "") or not (RUNS / run_id).is_dir():
        raise ValueError("실행 id가 없습니다. 먼저 fetch_patch_notes로 시작하세요.")
    return RUNS / run_id


# ---------- 사람 동작(승인 화면) ----------
def h_approve(body):
    run = get_run(body.get("run_id"))
    args = ["--accept-issues"] if body.get("accept_issues") else []
    code, out, _ = run_script("state.py", run, "approve", *args)
    if code != 0:
        return {"ok": False, "error": out}
    log(run, "승인", "human")
    try:  # 무료 인스턴스에서 Chromium으로 13장을 찍는 데 10분 가까이 걸림(2026-12-14 배포 26.22)
        code, out, ms = run_script("build_cards.py", run, timeout=BUILD_TIMEOUT)
    except subprocess.TimeoutExpired:
        code, out, ms = 1, f"빌드가 {BUILD_TIMEOUT}초를 넘겨 멈췄습니다. 만들어진 카드만 보여 줍니다.", BUILD_TIMEOUT * 1000
    log(run, "G 빌드", "code", ms=ms, note="통과" if code == 0 else "실패")
    run_script("state.py", run, "done", "07_build")
    run_script("state.py", run, "report")
    files = sorted(p.name for p in (run / "07_build").glob("card_*")) if (run / "07_build").exists() else []
    if files:  # 저장본(examples/)으로 옮길 때 쓰는 정보. 열쇠는 패치 버전 + 원문 지문
        meta = read_json(run / "01_collect.json", {})
        st = read_json(run / "state.json", {})
        (run / "07_build" / "meta.json").write_text(json.dumps({
            "version": meta.get("version"), "url": meta.get("url"), "title": meta.get("title"),
            "source_sha256": source_sha(run), "approved_at": (st.get("approved") or {}).get("at"),
            "files": files}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": code == 0, "output": out, "files": files, "run_id": run.name}


def source_sha(run):
    return hashlib.sha256((run / "01_source.txt").read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def h_source(body):
    """저장본 확인용: 원문만 받아 버전과 지문을 돌려준다. 모델·실행 횟수를 쓰지 않는다."""
    try:
        data = fetch_patch(body.get("url", ""))
    except PatchFetchError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "version": data["version"], "source_sha256": hashlib.sha256(data["text"].encode("utf-8")).hexdigest()}


def h_edit(body):
    run = get_run(body.get("run_id"))
    log(run, "직접 고치기", "human")
    return check(run, body.get("draft") or {}, with_review=False)


def h_rewrite(body):
    run = get_run(body.get("run_id"))
    run_script("state.py", run, "rewrite")
    log(run, "다시 쓰기 요청", "human", note=body.get("reason", ""))
    return {"ok": True}


def h_model(body):
    run_id = body.get("run_id")
    t = time.time()
    resp = gemini({"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]}, "tools": TOOLS,
                   "contents": body.get("contents", [])})
    cand = resp.get("candidates", [{}])[0]
    tokens = resp.get("usageMetadata", {}).get("totalTokenCount")
    if run_id and RUN_ID_RE.match(run_id) and (RUNS / run_id).is_dir():
        log(RUNS / run_id, "모델(계획·원고)", f"agent:{resp.get('_model', 'gemini')}", tokens or "-", int((time.time() - t) * 1000))
    return {"content": cand.get("content", {"role": "model", "parts": []}),
            "finish": cand.get("finishReason"), "tokens": tokens, "model": resp.get("_model")}


def h_tool(body):
    name, args = body.get("name"), body.get("args") or {}
    try:
        if name == "fetch_patch_notes":
            run_id, res = t_fetch(None, args)
            return {"run_id": run_id, "result": res}
        if name not in TOOL_FUNCS:
            return {"result": {"ok": False, "error": f"없는 도구: {name}"}}
        run = get_run(body.get("run_id"))
        return {"run_id": run.name, "result": TOOL_FUNCS[name](run, args)}
    except PatchFetchError as e:  # PRD 도구 ①: 공식 주소 아님·본문 없음 → 즉시 중단하고 안내
        return {"result": {"ok": False, "stop": True, "error": str(e)}}
    except json.JSONDecodeError as e:
        return {"result": {"ok": False, "error": f"JSON 문자열을 읽지 못함: {e}"}}


POSTS = {"/api/source": h_source, "/api/model": h_model, "/api/tool": h_tool, "/api/approve": h_approve, "/api/edit": h_edit,
         "/api/rewrite": h_rewrite}


class Handler(BaseHTTPRequestHandler):
    def cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def send(self, code, data, ctype="application/json; charset=utf-8"):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send(204, b"")

    def do_GET(self):
        if self.path == "/healthz":
            return self.send(200, {"ok": True, "models": MODELS, "exhausted": sorted(exhausted["models"]), "usage": usage})
        m = re.match(r"^/api/file/([^/]+)/(.+)$", self.path)
        if not m or not RUN_ID_RE.match(m.group(1)) or not SERVED.match(m.group(2)):
            return self.send(404, {"error": "없음"})
        p = RUNS / m.group(1) / m.group(2)
        if not p.is_file():
            return self.send(404, {"error": "없음"})
        self.send(200, p.read_bytes(), TYPES.get(p.suffix, "application/octet-stream"))

    def do_POST(self):
        handler = POSTS.get(self.path)
        size = int(self.headers.get("Content-Length") or 0)
        if not handler or size > MAX_BODY:
            return self.send(404 if not handler else 413, {"error": "잘못된 요청"})
        if self.headers.get("Origin", "") not in ORIGINS:
            return self.send(403, {"error": "허용되지 않은 출처"})
        try:
            self.send(200, handler(json.loads(self.rfile.read(size) or b"{}")))
        except ValueError as e:
            self.send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001 - 서버 로그에 남기고 사용자에게는 짧게
            print(f"오류 {self.path}: {e!r}", flush=True)
            self.send(500, {"error": "서버 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY 환경 변수가 없습니다.")
    RUNS.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("PORT", "8000"))
    print(f"listening :{port} models={MODELS} origins={sorted(ORIGINS)}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
