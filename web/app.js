// 에이전트 루프(브라우저): 모델이 계획 → 도구 호출 → 결과 관찰 → 다음 행동. 상태는 S 하나에 둔다.
const API = new URLSearchParams(location.search).get("api") || window.CARDNEWS_API;
const MAX_TURNS = 24;            // 종료 조건 ①: 모델 호출 상한
const MAX_MS = 15 * 60 * 1000;   // 종료 조건 ②: 시간 상한(서버 쪽 무료 인스턴스 기상 시간 포함)
const STEP_OF = {fetch_patch_notes: "A", load_ddragon: "B", read_official_summary: "B", submit_selection: "C",
                 submit_draft: "E", request_approval: "H"};
const $ = (id) => document.getElementById(id);
let S = null;

function newState(url) {
  return {url, runId: null, contents: [{role: "user", parts: [{text:
    `패치 노트 주소: ${url}\n진행 순서대로 카드뉴스 원고를 만들고 승인 요청까지 진행해.`}]}],
    calls: 0, tokens: 0, rollbacks: 0, started: Date.now(), timer: null};
}

async function post(path, body) {
  const r = await fetch(API + path, {method: "POST", headers: {"Content-Type": "application/json"},
                                     body: JSON.stringify({run_id: S && S.runId, ...body})});
  const data = await r.json().catch(() => ({error: `HTTP ${r.status}`}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

// ---------- 화면 ----------
function log(kind, title, detail) {
  const li = document.createElement("li");
  li.className = kind;
  const t = document.createElement("div");
  t.textContent = `[${new Date().toLocaleTimeString()}] ${title}`;
  li.append(t);
  if (detail !== undefined) {
    const d = document.createElement("details");
    const s = document.createElement("summary");
    s.textContent = "자세히";
    const pre = document.createElement("pre");
    pre.textContent = typeof detail === "string" ? detail : JSON.stringify(detail, null, 2).slice(0, 6000);
    d.append(s, pre);
    li.append(d);
  }
  $("log").append(li);
  li.scrollIntoView({block: "nearest"});
}

function step(s, cls) {
  const li = document.querySelector(`#steps li[data-s="${s}"]`);
  if (li) li.className = cls;
}

function meters() {
  $("m-calls").textContent = S.calls;
  $("m-tokens").textContent = S.tokens.toLocaleString();
  $("m-rb").textContent = `${S.rollbacks} / 3`;
  $("m-time").textContent = `${Math.round((Date.now() - S.started) / 1000)}초`;
}

const md = (text) => marked.parse(text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/~/g, "\\~"));  // 13~30의 ~가 취소선이 되지 않게

function summarize(name, res) {
  if (res.error) return `실패: ${res.error}`;
  if (name === "fetch_patch_notes") return `${res.title} (${res.date}), 본문 ${res.text.length.toLocaleString()}자, 요약 이미지 ${res.summary_image_url ? "있음" : "없음"}`;
  if (name === "load_ddragon") return `챔피언 ${res.champions}, 아이템 ${res.items}, 룬 ${res.runes}`;
  if (name === "read_official_summary") return `공식 판정 ${res.status}` + (res.unmatched && res.unmatched.length ? `, 이름 불일치 ${res.unmatched.length}` : "");
  if (name === "submit_selection") return res.passed ? `판정 통과: 항목 ${res.entries.length}개` : `분류 문제 ${res.problems.length}개 → 되돌림`;
  if (name === "submit_draft") {
    if (res.failures && res.failures.length) return `수치 대조 실패 ${res.failures.length}개 → 되돌림`;
    if (res.review && res.review.issues && res.review.issues.length && !res.passed) return `검토 지적 ${res.review.issues.length}개 → 되돌림`;
    return "수치 대조·내용 검토 통과";
  }
  return "완료";
}

// 모델에게는 화면용 긴 본문을 줄이지 않고 그대로 준다. 화면 로그에만 줄여서 보인다.
function forLog(name, res) {
  if (name === "fetch_patch_notes" && res.text) return {...res, text: res.text.slice(0, 1500) + " …(생략)"};
  return res;
}

// ---------- 루프 ----------
async function loop() {
  for (;;) {
    if (S.calls >= MAX_TURNS) return stop(`모델 호출 상한(${MAX_TURNS}회)에 닿아 멈췄습니다.`);
    if (Date.now() - S.started > MAX_MS) return stop("시간 상한(15분)에 닿아 멈췄습니다.");
    step(S.calls === 0 ? "A" : "D", "doing");
    let r;
    try { r = await post("/api/model", {contents: S.contents}); }
    catch (e) {  // 모델 호출 한 번 실패는 1회 다시 시도(배포 26.22에서 시간 초과로 멈춘 뒤 추가)
      log("bad", `모델 호출 실패, 1회 다시 시도: ${e.message}`);
      r = await post("/api/model", {contents: S.contents});
    }
    S.calls += 1; S.tokens += r.tokens || 0; meters();
    S.contents.push(r.content);  // 모델 응답은 손대지 않고 그대로 이어 붙인다(사고 서명 유지)
    const parts = r.content.parts || [];
    const plan = parts.filter((p) => p.text && !p.thought).map((p) => p.text).join("").trim();
    if (plan) log("plan", `계획(${r.model}): ${plan.slice(0, 300)}`);
    const calls = parts.filter((p) => p.functionCall).map((p) => p.functionCall);
    if (!calls.length) return stop(`모델이 도구를 부르지 않고 멈췄습니다(${r.finish}).`);
    const responses = [];
    for (const c of calls) {
      const s = STEP_OF[c.name] || "D";
      step(s, "doing");
      log("tool", `도구 호출: ${c.name}`, c.name.startsWith("submit") ? c.args : c.args);
      if (c.name === "request_approval") {
        await post("/api/tool", {name: c.name, args: c.args});
        return showApproval(c.args.note);
      }
      const out = await post("/api/tool", {name: c.name, args: c.args});
      if (out.run_id) S.runId = out.run_id;
      const res = out.result;
      const bad = res.error || res.passed === false || res.ok === false;
      if (res.passed === false) { S.rollbacks += 1; meters(); }
      if (c.name === "submit_draft" && !bad) { step("E", "done"); step("F", "done"); }
      step(s, bad ? "fail" : "done");
      log(bad ? "bad" : "ok", `결과: ${summarize(c.name, res)}`, forLog(c.name, res));
      if (res.stop && c.name === "fetch_patch_notes") return stop(`중단: ${res.error}`);
      if (res.stop) { log("bad", "되돌림 상한(3회)에 닿았습니다. 남은 문제를 승인 화면에 띄웁니다."); return showApproval("되돌림 상한"); }
      responses.push({functionResponse: {name: c.name, response: res}});
    }
    S.contents.push({role: "user", parts: responses});
  }
}

function stop(msg) {
  log("bad", msg);
  finish();
}

function finish() {
  clearInterval(S.timer);
  meters();
  $("go").disabled = false;
}

// ---------- 사람 개입 ----------
async function showApproval(note) {
  step("H", "doing");
  log("human", `승인 대기: ${note || ""}`);
  const r = await fetch(`${API}/api/file/${S.runId}/approval_sheet.md`);
  $("sheet").innerHTML = r.ok ? md(await r.text()) : "<p>승인 화면 파일이 없습니다(원고 대조 전 단계에서 멈춤).</p>";
  $("approval").hidden = false;
  $("approval").scrollIntoView();
  clearInterval(S.timer);
}

async function approve() {
  busy(true);
  try {
    log("human", "사람이 [승인]을 눌렀습니다. 카드를 만듭니다.");
    step("H", "done"); step("G", "doing");
    const r = await post("/api/approve", {accept_issues: $("accept-issues").checked});
    if (!r.ok && !r.files) throw new Error(r.error || r.output);
    step("G", r.ok ? "done" : "fail");
    log(r.ok ? "ok" : "bad", `빌드: ${r.ok ? "완료" : "일부 실패"}`, r.output);
    $("approval").hidden = true;
    showResult(r);
  } catch (e) { log("bad", `승인 실패: ${e.message}`); }
  busy(false);
  finish();
}

function showResult(r) {
  renderCards(`${API}/api/file/${S.runId}/07_build`, r.files.filter((f) => f.endsWith(".png")),
              `${API}/api/file/${S.runId}/run_log.md`);
  $("result-msg").textContent = `카드 ${r.files.filter((f) => f.endsWith(".html")).length}장, PNG ${r.files.filter((f) => f.endsWith(".png")).length}장`;
}

function renderCards(base, pngs, logUrl) {
  $("pngs").replaceChildren(...pngs.map((f) => {
    const a = document.createElement("a"); a.href = `${base}/${f}`; a.target = "_blank";
    const img = document.createElement("img"); img.src = a.href; img.alt = f; img.loading = "lazy";
    a.append(img); return a;
  }));
  carCur = 0;
  $("open-index").href = `${base}/index.html`;
  $("open-log").href = logUrl;
  $("result").hidden = false;
  carFit();
  $("result").scrollIntoView();
}

// 캐러셀: 가운데 카드가 앞, 이전·다음 카드는 뒤에 작게 겹쳐 보인다(CSS 스크롤 스냅 + 버튼·방향키·터치, 옆 카드 누르면 그 카드로).
// 빌드 index.html(build_cards.py의 carousel_page)과 같은 모양이다.
let carCur = 0, carTm;  // 빠르게 여러 번 눌러도 누른 만큼 넘어가게 목표 장을 따로 센다
const carSlides = () => [...$("pngs").children];
function carStep() { const s = carSlides(); return s.length > 1 ? s[1].offsetLeft - s[0].offsetLeft : 1; }
function carIndex() { return Math.round($("pngs").scrollLeft / carStep()); }
function carFit() {
  const car = document.querySelector(".car");
  car.style.setProperty("--cw", `${Math.min(car.clientHeight * 0.8, car.clientWidth * 0.62)}px`);  // 카드 비율 1080:1350
  $("pngs").scrollLeft = carCur * carStep(); carUpdate();
}
function carUpdate() {
  const s = carSlides(), i = carIndex();
  s.forEach((a, k) => { a.classList.toggle("on", k === i); a.classList.toggle("near", Math.abs(k - i) === 1); });
  $("car-n").textContent = s.length ? `${i + 1} / ${s.length}` : "";
  document.querySelector(".car .prev").disabled = i <= 0;
  document.querySelector(".car .next").disabled = i >= s.length - 1;
}
function carGo(d) {
  carCur = Math.max(0, Math.min(carSlides().length - 1, carCur + d));
  $("pngs").scrollTo({ left: carCur * carStep() });
}
document.querySelector(".car .prev").onclick = () => carGo(-1);
document.querySelector(".car .next").onclick = () => carGo(1);
$("pngs").addEventListener("click", (e) => {  // 뒤에 있는 카드를 누르면 그 카드로 넘어가고, 가운데 카드는 원본을 연다
  const k = carSlides().indexOf(e.target.closest("a"));
  if (k >= 0 && k !== carCur) { e.preventDefault(); carGo(k - carCur); }
});
$("pngs").addEventListener("scroll", () => {
  carUpdate(); clearTimeout(carTm); carTm = setTimeout(() => { carCur = carIndex(); }, 150);
}, { passive: true });
$("pngs").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); carGo(e.key === "ArrowLeft" ? -1 : 1); }
});
window.addEventListener("resize", carFit);

// 저장본: 이미 승인·빌드한 패치는 원문 지문이 같으면 모델을 부르지 않고 그대로 보여 준다.
// 원문이 바뀌었으면(핫픽스가 같은 페이지에 덧붙음) 새로 만든다.
async function tryCache() {
  const idx = await fetch("examples/index.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  if (!Object.keys(idx).length) return false;
  const src = await post("/api/source", {url: S.url}).catch(() => ({ok: false}));
  if (!src.ok) return false;
  const saved = idx[src.version];
  if (!saved) return false;
  if (saved.source_sha256 !== src.source_sha256) {
    log("plan", `${src.version} 저장본이 있지만 원문이 바뀌었습니다(핫픽스 등). 새로 만듭니다.`);
    return false;
  }
  document.querySelectorAll("#steps li").forEach((li) => { li.className = "done"; });
  log("ok", `저장본 사용: ${src.version} (승인 ${saved.approved_at}, ${saved.source === "web" ? "웹 앱" : "하네스"}). 원문 지문이 같아 모델을 부르지 않았습니다(모델 호출 0회).`);
  renderCards(`examples/${src.version}`, saved.cards, `examples/${src.version}/run_log.md`);
  $("result-msg").textContent = `저장본 카드 ${saved.cards.length}장 (다시 만들려면 원문이 바뀌어야 합니다)`;
  return true;
}

async function rewrite() {
  const reason = prompt("무엇이 틀렸나요? (원고 전체를 다시 씁니다)") || "전체적으로 틀림";
  busy(true);
  await post("/api/rewrite", {reason});
  log("human", `사람이 [다시 쓰기]를 요청: ${reason}`);
  $("approval").hidden = true;
  S.rollbacks = 0; S.timer = setInterval(meters, 1000);
  S.contents.push({role: "user", parts: [{text: `사람이 원고 다시 쓰기를 요청했다. 이유: ${reason}\n원고를 처음부터 다시 써서 submit_draft 하고, 통과하면 request_approval 해.`}]});
  busy(false);
  loop().catch((e) => stop(`오류: ${e.message}`));
}

async function openEdit() {
  const r = await fetch(`${API}/api/file/${S.runId}/05_draft.json`);
  $("draft-text").value = r.ok ? await r.text() : "";
  $("edit-box").hidden = false;
}

async function saveEdit() {
  let draft;
  try { draft = JSON.parse($("draft-text").value); } catch (e) { return alert(`JSON 형식 오류: ${e.message}`); }
  busy(true);
  log("human", "사람이 원고를 직접 고쳤습니다. 다시 대조합니다.");
  const r = await post("/api/edit", {draft});
  log(r.passed ? "ok" : "bad", `직접 고친 원고 대조: ${r.passed ? "통과" : `실패 ${r.failures.length}개`}`, r);
  $("edit-box").hidden = true;
  busy(false);
  showApproval("직접 고친 뒤 다시 확인");
}

function busy(on) {
  for (const id of ["btn-approve", "btn-rewrite", "btn-edit", "btn-save"]) $(id).disabled = on;
}

$("start").addEventListener("submit", (e) => {
  e.preventDefault();
  S = newState($("url").value.trim());
  $("log").replaceChildren();
  document.querySelectorAll("#steps li").forEach((li) => { li.className = ""; });
  $("status").hidden = false; $("approval").hidden = true; $("result").hidden = true;
  $("go").disabled = true;
  S.timer = setInterval(meters, 1000);
  log("plan", `시작: ${S.url} (서버가 잠들어 있으면 첫 응답까지 1분쯤 걸립니다)`);
  tryCache().then((hit) => (hit ? finish() : loop())).catch((err) => stop(`오류: ${err.message}`));
});
$("btn-approve").onclick = approve;
$("btn-rewrite").onclick = rewrite;
$("btn-edit").onclick = openEdit;
$("btn-save").onclick = saveEdit;

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", async () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("on", x === b));
  $("tab-run").hidden = b.dataset.tab !== "run";
  $("tab-records").hidden = b.dataset.tab !== "records";
  if (b.dataset.tab === "records") {
    const docs = await Promise.all(["experiments.md", "failures.md"].map((f) =>
      fetch(`docs/${f}`).then((r) => (r.ok ? r.text() : `# ${f}\n아직 없음`))));
    $("records").innerHTML = docs.map(md).join("<hr>");
  }
}));
