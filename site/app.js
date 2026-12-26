"use strict";

const $ = (id) => document.getElementById(id);
const DONE_KEY = "apptech.done.v1";
const LOG_KEY = "apptech.log.v1";
const APPLIED_KEY = "apptech.applied.v1";
const SAFE_HOST = /^(?:campaign2|home\.pay|point\.pay|new-m\.pay|insurance\.pay|mycar|mkt|external-token\.pay)\.naver\.com$/;

let data = null;      // data.json 내용
let loadFailed = false;
let shownDay = "";    // 화면에 그려진 날짜

// ---------- 시간과 저장 ----------

// 핸드폰 시간대와 상관없이 한국 날짜와 시각을 쓴다.
function now() {
  const p = {};
  for (const { type, value } of new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul", hourCycle: "h23",
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).formatToParts(new Date())) p[type] = value;
  return { day: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}

function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) || fallback;
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    toast("이 브라우저에는 저장할 수 없어요");
    return false;
  }
}

function doneSet() {
  const saved = read(DONE_KEY, {});
  return new Set(saved.day === now().day && Array.isArray(saved.ids) ? saved.ids : []);
}

function setDone(id, on) {
  const ids = doneSet();
  if (on) ids.add(id); else ids.delete(id);
  write(DONE_KEY, { day: now().day, ids: [...ids] });
}

// ---------- 도구 ----------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function show(node, text) {
  node.textContent = text || "";
  node.hidden = !text;
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 1800);
}

async function copy(text, message) {
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch {
    const area = el("textarea");
    area.value = text;
    area.style.cssText = "position:fixed;top:0;opacity:0";
    document.body.append(area);
    area.select();
    ok = document.execCommand("copy");
    area.remove();
  }
  toast(ok ? message : "복사하지 못했어요. 길게 눌러 복사해 주세요");
}

function safe(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && (SAFE_HOST.test(u.hostname) ||
      (u.hostname === "ofw.adison.co" && u.pathname.startsWith("/u/naverpay/ads/")));
  } catch {
    return false;
  }
}

const shortDay = (day) => `${+day.slice(5, 7)}월 ${+day.slice(8, 10)}일`;
const number = (n) => n.toLocaleString("ko-KR", { maximumFractionDigits: 1 });

// ---------- 적립 링크 ----------

const isToday = () => Boolean(data) && data.date === now().day;
const isComplete = () => isToday() && data.links.ok && data.quiz.ok;
const isLater = (x) => Boolean(x.openAt) && x.openAt > now().time;
const linkItems = () => (isToday() && data.links.ok ? data.links.items.filter((i) => safe(i.url)) : []);

// 링크가 열린 뒤에 화면을 바꿔야 누른 주소가 바뀌지 않는다.
function opened(id) {
  setTimeout(() => {
    setDone(id, true);
    renderLinks();
  }, 0);
}

function linkRow(item, done) {
  const li = el("li", [done && "done", isLater(item) && "later"].filter(Boolean).join(" "));

  const tick = el("button", "tick");
  tick.type = "button";
  tick.setAttribute("aria-pressed", String(done));
  tick.setAttribute("aria-label", `${item.name} 완료 표시`);
  tick.append(el("span", "", "✓"));
  tick.onclick = () => {
    setDone(item.id, !done);
    renderLinks();
  };

  const body = el("div", "item");
  const a = el("a", "open");
  a.href = item.url;
  a.target = "_blank";
  a.rel = "noopener";
  a.onclick = () => opened(item.id);
  a.append(el("b", "", item.name), el("span", "amount", item.amount));
  body.append(a);
  const meta = [item.openAt && (isLater(item) ? `${item.openAt}에 열려요` : `${item.openAt}부터`), ...item.notes];
  for (const text of meta) if (text) body.append(el("span", "meta", text));
  item.alt.filter(safe).forEach((url, i) => {
    const alt = el("a", "alt", item.alt.length > 1 ? `안 되면 다른 주소 ${i + 1}` : "안 되면 다른 주소로 열기");
    alt.href = url;
    alt.target = "_blank";
    alt.rel = "noopener";
    alt.onclick = () => opened(item.id);
    body.append(alt, " ");
  });
  li.append(tick, body);
  return li;
}

function renderLinks() {
  const done = doneSet();
  const items = linkItems();
  // 아직 안 열린 항목은 뒤로 보낸다.
  const ordered = [...items].sort((a, b) => isLater(a) - isLater(b));
  const main = ordered.filter((i) => !i.optional);
  const extra = ordered.filter((i) => i.optional);

  $("links").replaceChildren(...main.map((i) => linkRow(i, done.has(i.id))));
  $("extra-links").replaceChildren(...extra.map((i) => linkRow(i, done.has(i.id))));
  $("extra").hidden = !extra.length;

  const count = main.filter((i) => done.has(i.id)).length;
  $("progress-text").textContent = `${main.length}개 중 ${count}개 완료`;
  $("progress").max = main.length || 1;
  $("progress").value = count;

  const left = main.filter((i) => !done.has(i.id));
  const next = left.find((i) => !isLater(i));
  const button = $("next");
  button.onclick = null;
  button.removeAttribute("href");
  if (next) {
    button.href = next.url;
    button.textContent = `${next.name} 열기 (${next.amount})`;
    button.onclick = () => opened(next.id);
  } else if (left.length) {
    const first = left.reduce((a, b) => (a.openAt < b.openAt ? a : b));
    button.textContent = `지금 할 건 끝. ${first.name}은(는) ${first.openAt}에 열려요`;
  } else if (main.length) {
    button.textContent = "오늘 링크를 다 열었어요";
  } else {
    button.textContent = data || loadFailed ? "지금 열 수 있는 링크가 없어요" : "불러오는 중";
  }
}

// ---------- 퀴즈 ----------

function quizRow(row) {
  const box = el("div", "q");
  box.append(el("div", "", row.question));
  if (row.openAt) box.append(el("span", "meta", isLater(row) ? `${row.openAt}에 열려요` : `${row.openAt}부터`));
  if (row.check) box.append(el("span", "flag", "확인 필요: 정답 후보가 여러 개"));
  for (const answer of row.answers) {
    const line = el("div", "answer");
    const button = el("button", "", "복사");
    button.type = "button";
    button.setAttribute("aria-label", `정답 ${answer.copy} 복사`);
    button.onclick = () => copy(answer.copy, "정답을 복사했어요");
    line.append(el("b", "", answer.text), button);
    box.append(line);
  }
  if (!row.answers.length) {
    const hint = el("p", "hint", "아침 갱신 때 정답이 없었어요. ");
    const a = el("a", "", "출처에서 확인");
    a.href = "https://quiz.jjyu.co.kr/today/";
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    hint.append(a);
    box.append(hint);
  }
  return box;
}

function renderQuiz() {
  const groups = isToday() && data.quiz.ok ? data.quiz.items : [];
  const waiting = (g) => g.rows.every(isLater);
  $("quiz").replaceChildren(...[...groups].sort((a, b) => waiting(a) - waiting(b)).map((g) => {
    const box = el("div", "quiz");
    const head = el("h3", "", g.name);
    head.append(el("span", "", g.amount === "미확인" ? "금액 미확인" : `하루 ${g.amount} (출처 추정)`));
    box.append(head, ...[...g.rows].sort((a, b) => isLater(a) - isLater(b)).map(quizRow));
    return box;
  }));
}

// ---------- 비대면 조사 공고 ----------

function renderPanels() {
  const items = isToday() && data.panels?.ok
    ? data.panels.items.filter((i) => i.url.startsWith("https://fgdalba.com/")) : [];
  const saved = read(APPLIED_KEY, []);
  const applied = new Set(Array.isArray(saved) ? saved : []);
  $("panels-empty").hidden = !(isToday() && data.panels?.ok && !items.length);
  // 신청한 공고는 날짜가 바뀌어도 표시를 남기고 뒤로 보낸다.
  $("panels").replaceChildren(...[...items].sort((a, b) => applied.has(a.id) - applied.has(b.id)).map((item) => {
    const on = applied.has(item.id);
    const li = el("li", on ? "done" : "");
    const tick = el("button", "tick");
    tick.type = "button";
    tick.setAttribute("aria-pressed", String(on));
    tick.setAttribute("aria-label", `${item.name} 신청함 표시`);
    tick.append(el("span", "", "✓"));
    tick.onclick = () => {
      if (on) applied.delete(item.id); else applied.add(item.id);
      write(APPLIED_KEY, [...applied].slice(-200));
      renderPanels();
    };
    const body = el("div", "item");
    const a = el("a", "open");
    a.href = item.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.append(el("b", "", item.name), el("span", "amount", item.amount));
    body.append(a, ...item.notes.map((text) => el("span", "meta", text)));
    li.append(tick, body);
    return li;
  }));
}

// ---------- 상태 ----------

function renderStatus() {
  const { day, time } = now();
  if (!data) {
    $("updated").textContent = loadFailed ? "갱신 시각을 알 수 없음" : "불러오는 중";
    show($("alert"), loadFailed ? "자료를 불러오지 못했어요. 인터넷을 확인하고 새로 고쳐 주세요." : "");
  } else {
    $("updated").textContent = `마지막 갱신 ${shortDay(data.date)} ${data.updatedAt.slice(11, 16)}`;
    show($("alert"), isToday() ? "" : time < "09:30"
      ? "오늘 자료가 아직 없어요. 매일 아침 8시 40분쯤 갱신돼요."
      : "오늘 자료 갱신에 실패했어요. 지난 자료는 보여주지 않아요.");
  }
  const today = isToday();
  $("links-section").hidden = !today;
  $("quiz-section").hidden = !today;
  $("panels-section").hidden = !today || !data.panels;
  show($("links-error"), today && !data.links.ok ? `링크 갱신 실패: ${data.links.error}` : "");
  show($("quiz-error"), today && !data.quiz.ok ? `퀴즈 갱신 실패: ${data.quiz.error}` : "");
  show($("panels-error"), today && data.panels && !data.panels.ok ? `공고 갱신 실패: ${data.panels.error}` : "");
}

function render() {
  const { day } = now();
  if (day !== shownDay) {
    shownDay = day;
    $("log-date").max = day;
    $("log-date").value = day;
    fillLog();
  }
  renderStatus();
  renderLinks();
  renderQuiz();
  renderPanels();
}

async function load() {
  try {
    const res = await fetch(`data.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
    loadFailed = false;
  } catch {
    loadFailed = !data;
  }
  render();
}

// ---------- 기록 ----------

const isNumber = (v) => typeof v === "number" && Number.isFinite(v);

function average(log, key) {
  const values = Object.values(log).map((r) => r[key]).filter(isNumber);
  return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
}

function fillLog() {
  const row = read(LOG_KEY, {})[$("log-date").value] || {};
  $("log-won").value = row.won ?? "";
  $("log-min").value = row.min ?? "";
}

const cell = (value, unit) => (isNumber(value) ? `${number(value)}${unit}` : "기록 없음");

function renderLog() {
  const log = read(LOG_KEY, {});
  const days = Object.keys(log).sort();
  const won = average(log, "won");
  const min = average(log, "min");
  $("avg-won").textContent = won === null ? "-" : `${number(won)}원`;
  $("avg-min").textContent = min === null ? "-" : `${number(min)}분`;
  $("log-days").textContent = `${days.length}일`;
  $("log-list").replaceChildren(...days.slice(-7).reverse().map((day) => {
    const li = el("li");
    li.append(el("span", "", shortDay(day)), el("span", "", `${cell(log[day].won, "원")}, ${cell(log[day].min, "분")}`));
    return li;
  }));
}

function saveLog() {
  const day = $("log-date").value;
  const parse = (id) => ($(id).value === "" ? null : Number($(id).value));
  const won = parse("log-won");
  const min = parse("log-min");
  if (!day || day > now().day) return toast("날짜를 확인해 주세요");
  if (won === null && min === null) return toast("금액이나 시간을 입력해 주세요");
  if ([won, min].some((v) => v !== null && !(v >= 0))) return toast("0 이상의 숫자로 입력해 주세요");
  const log = read(LOG_KEY, {});
  log[day] = { won, min };
  if (write(LOG_KEY, log)) toast("저장했어요");
  renderLog();
}

function copyLog() {
  const log = read(LOG_KEY, {});
  const days = Object.keys(log).sort();
  if (!days.length) return toast("아직 기록이 없어요");
  const lines = days.map((d) => `${d}, ${cell(log[d].won, "원")}, ${cell(log[d].min, "분")}`);
  copy(["[앱테크 기록]", "날짜, 금액, 시간", ...lines,
    `하루 평균, ${cell(average(log, "won"), "원")}, ${cell(average(log, "min"), "분")}`].join("\n"), "기록을 복사했어요");
}

$("log-date").onchange = fillLog;
$("log-save").onclick = saveLog;
$("log-copy").onclick = copyLog;
document.addEventListener("focusin", (e) => document.body.classList.toggle("typing", e.target.matches("input")));
document.addEventListener("focusout", () => document.body.classList.remove("typing"));

// 다른 앱에 다녀오거나 날짜가 바뀌면 다시 확인한다.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (isComplete()) render(); else load();
});
setInterval(() => {
  const active = document.activeElement;
  if (document.hidden || (active && active.matches("input"))) return;
  if (isComplete()) render(); else load();
}, 60000);

render();
renderLog();
load();
