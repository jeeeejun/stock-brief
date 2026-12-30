import { deriveKey, forgetKey, open, saveKey, savedKey } from "./lock.js";

const app = document.getElementById("app");
const HOUR = 3600e3;
const MOODS = { good: "호재", bad: "악재", neutral: "중립" };
let box = null, key = null, data = null;
let loadedAt = 0, offline = false, filter = "all";

/* ---------- 화면 조각 만들기 ---------- */

function build(node, props, kids) {
  for (const [name, value] of Object.entries(props ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "style") Object.assign(node.style, value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...kids.flat(2).filter((k) => k !== undefined && k !== null && k !== false && k !== ""));
  return node;
}
const h = (tag, props, ...kids) => build(document.createElement(tag), props, kids);
const s = (tag, props, ...kids) => build(document.createElementNS("http://www.w3.org/2000/svg", tag), props, kids);
const icon = (d) => s("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" },
  s("path", { d, fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" }));

/* ---------- 숫자와 시간 ---------- */

const korean = (options) => new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hourCycle: "h23", ...options });
const dayFormat = korean({ month: "long", day: "numeric" });
const clockFormat = korean({ hour: "2-digit", minute: "2-digit" });
const clock = (at) => clockFormat.format(new Date(at));
const moment = (at) => `${dayFormat.format(new Date(at))} ${clock(at)}`;
const sessionDay = () => dayFormat.format(new Date(`${data.session.day}T12:00:00+09:00`));

function ago(at) {
  const minutes = Math.floor((Date.now() - new Date(at)) / 60e3);
  if (minutes < 1) return "방금";
  if (minutes < 60) return `${minutes}분 전`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)}시간 전`;
  return `${Math.floor(minutes / 60 / 24)}일 전`;
}

const sign = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
const tone = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
const has = (v) => typeof v === "number";
const usd = (v) => `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
/** 1억 달러 단위 */
function amount(v) {
  const n = Math.abs(v) / 1e8;
  if (n === 0) return "0";
  return `${n >= 10 ? Math.round(n).toLocaleString("ko-KR") : n.toFixed(1)}억`;
}
const signed = (v) => h("span", { class: `num ${tone(v)}` }, sign(v) + amount(v));
const percent = (v, digits = 2) => (has(v) ? h("span", { class: `num ${tone(v)}` }, `${sign(v)}${Math.abs(v * 100).toFixed(digits)}%`) : null);

/** 합이 100이 되도록 반올림한다. */
function shares(counts) {
  const total = counts.reduce((a, b) => a + b, 0);
  const exact = counts.map((c) => (c / total) * 100);
  const out = exact.map(Math.floor);
  const order = exact.map((v, i) => [v - out[i], i]).sort((a, b) => b[0] - a[0]);
  for (let i = 0, left = 100 - out.reduce((a, b) => a + b, 0); i < left; i++) out[order[i][1]]++;
  return out;
}

/* ---------- 공통 줄 ---------- */

function top(back) {
  const state = !data.session ? "" : data.session.closed ? `미국 ${sessionDay()} 장 마감` : `미국 장중, ${clock(data.session.as_of)}까지 반영`;
  return [
    h("div", { class: "top" },
      back ? h("a", { class: "back", href: back.href }, icon("M15 5l-7 7 7 7"), back.label) : null,
      h("p", { class: "small" }, back ? "" : [moment(data.updated), " 갱신", state && ` · ${state}`]),
      h("button", { class: "icon", id: "refresh", "aria-label": "새로고침", onclick: refresh }, icon("M20 11a8 8 0 1 0-2.3 6.3M20 4v7h-7"))),
    data.demo && h("p", { class: "notice" }, "샘플 화면이에요. 숫자와 기사는 모두 지어낸 거예요."),
    offline && h("p", { class: "notice", role: "status" }, "지금은 새 데이터를 받을 수 없어 마지막에 받은 내용을 보여드려요."),
    !data.demo && Date.now() - new Date(data.updated) > 3 * HOUR &&
      h("p", { class: "notice" }, `마지막 갱신이 ${ago(data.updated)}이에요. 저장소의 Actions에서 실패한 실행이 있는지 확인해 주세요.`),
  ];
}

const inout = (v) => (v > 0 ? "순유입" : v < 0 ? "순유출" : "변화 없음");

/* ---------- 홈 ---------- */

function home() {
  const m = data.market;
  return [
    top(),
    h("header", { class: "head" },
      h("h1", { tabindex: "-1" }, data.summary || "자금 흐름을 아직 받지 못했어요"),
      m && h("p", { class: "small" }, "시장 전체 ", signed(m.net), " 달러", has(m.change) && [" · S&P 500 ", percent(m.change)])),
    m && flows(),
    footer(),
  ];
}

function flows() {
  const rows = data.sectors.filter((x) => has(x.net)).sort((a, b) => b.net - a.net);
  const most = Math.max(...rows.map((x) => Math.abs(x.net)), 1);
  return h("section", { class: "card" },
    h("h2", null, "섹터별 자금 흐름", h("span", { class: "small" }, "추정, 달러")),
    h("ul", { class: "flows" }, rows.map((x) =>
      h("li", null, h("a", { href: `#/s/${x.id}` },
        h("span", null, h("strong", null, x.name), h("span", { class: "small" }, x.hint)),
        h("span", { class: "track", "aria-hidden": "true" },
          h("span", { class: `bar ${x.net < 0 ? "down" : "up"}`, style: { width: `${(Math.abs(x.net) / most) * 50}%` } })),
        h("span", { class: "value" }, signed(x.net), h("span", { class: "small" }, percent(x.change))))))));
}

const SOURCES = [["flow", "주가·자금 흐름", "Alpaca"], ["news", "한국어 뉴스", "언론사 RSS"], ["news_en", "영어 뉴스", "Alpaca"],
  ["judge", "뉴스 판정·번역", "Gemma"], ["analyst", "목표주가·의견", "Alpha Vantage"], ["range", "예상 범위", "FMP"]];

function footer() {
  const rows = SOURCES.filter(([id]) => data.sources[id]);
  return h("footer", { class: "small" },
    h("p", null, "자금 흐름은 실제 입출금이 아니라 거래대금과 가격 움직임으로 계산한 추정치예요. S&P 500 종목을 15분 단위로 더했어요."),
    h("p", null, "뉴스 판정과 번역은 자동이라 틀릴 수 있어요. 투자 권유가 아니에요."),
    rows.length > 0 && h("details", null, h("summary", null, "데이터 상태"),
      h("table", null, h("tbody", null, rows.map(([id, name, from]) => {
        const x = data.sources[id];
        return h("tr", null, h("td", null, name, h("br"), from),
          h("td", null, x.error ? h("span", { class: "down" }, x.error) : x.note, h("br"), x.at ? moment(x.at) : "아직 없음"));
      })))),
    h("button", { onclick: async () => { await forgetKey(); key = data = null; lockScreen(); } }, "이 기기에서 잠그기"));
}

/* ---------- 섹터 ---------- */

function sector(id) {
  const x = data.sectors.find((v) => v.id === id);
  if (!x) return home();
  return [
    top({ href: "#/", label: "홈" }),
    h("header", { class: "head" },
      h("h1", { tabindex: "-1" }, x.name),
      has(x.net) && h("p", { class: "price" }, h("b", { class: `num ${tone(x.net)}` }, sign(x.net) + amount(x.net)), ` 달러 ${inout(x.net)}`),
      h("p", { class: "small" }, has(x.change) && ["섹터 ", percent(x.change), " · "], has(x.turnover) && `거래대금 ${amount(x.turnover)} 달러`)),
    x.series?.length > 0 && h("section", { class: "card" },
      h("h2", null, `${sessionDay()} 자금 흐름`, h("span", { class: "small" }, "장 시작부터 쌓인 금액, 추정")),
      lineChart(x.series, `${x.name} 자금 흐름, 마지막 값 ${sign(x.net)}${amount(x.net)} 달러`)),
    h("section", { class: "card" },
      h("h2", null, "대표 종목", h("span", { class: "small" }, "뉴스는 최근 24시간")),
      h("ul", { class: "stocks" }, x.stocks.map(stockRow))),
  ];
}

function stockRow(symbol) {
  const d = data.stocks[symbol];
  const day = d.news.filter((n) => Date.now() - new Date(n.at) < 24 * HOUR);
  const count = (mood) => day.filter((n) => n.mood === mood).length;
  const target = d.analyst?.target;
  return h("li", null, h("a", { href: `#/t/${symbol}` },
    h("span", null, h("strong", null, d.name), " ", h("span", { class: "small" }, symbol)),
    h("span", { class: "value" }, has(d.price) && h("strong", { class: "num" }, usd(d.price)), " ", percent(d.change)),
    h("span", { class: "small marks" }, count("good") > 0 && h("span", { class: "up" }, `호재 ${count("good")}`),
      count("bad") > 0 && h("span", { class: "down" }, `악재 ${count("bad")}`),
      count("good") + count("bad") === 0 && (day.length ? `중립 뉴스 ${day.length}` : "새 뉴스 없음")),
    h("span", { class: "small value" }, has(target) && has(d.price) && ["목표가까지 ", percent(target / d.price - 1, 0)])));
}

/* ---------- 선 그래프 ---------- */

function niceStep(span) {
  const raw = span / 3, unit = 10 ** Math.floor(Math.log10(raw));
  return unit * [1, 2, 5, 10].find((m) => m * unit >= raw);
}

function lineChart(series, label) {
  const open = +new Date(data.session.open), slots = (new Date(data.session.close) - open) / (15 * 60e3);
  const values = [0, ...series], timeAt = (i) => clock(open + i * 15 * 60e3);
  const low = Math.min(...values), high = Math.max(...values), step = niceStep(high - low || 1e8);
  const bottom = Math.floor(low / step) * step, ceiling = Math.ceil(high / step) * step || step;
  const H = 200, TOP = 8, FOOT = 26, LEFT = 48; // 왼쪽 48px은 눈금 글자 자리
  const y = (v) => TOP + ((ceiling - v) / (ceiling - bottom)) * (H - TOP - FOOT);
  const wrap = h("div", { class: "chart", tabindex: "0", role: "img", "aria-label": `${label}. 화살표 키로 시간별 값을 볼 수 있어요.` });
  const tip = h("div", { class: "tip", hidden: true });
  let W = 0, at = values.length - 1, cross, dot;
  const x = (i) => LEFT + (i / slots) * (W - LEFT - 6);

  function show(i) {
    at = Math.max(0, Math.min(values.length - 1, i));
    cross.setAttribute("x1", x(at)); cross.setAttribute("x2", x(at)); cross.style.display = "";
    dot.setAttribute("cx", x(at)); dot.setAttribute("cy", y(values[at])); dot.setAttribute("class", `dot ${values[at] < 0 ? "down" : "up"}`);
    tip.replaceChildren(h("b", null, `${sign(values[at])}${amount(values[at])} 달러`), timeAt(at));
    tip.hidden = false;
    tip.style.left = `${Math.max(0, Math.min(W - tip.offsetWidth, x(at) - tip.offsetWidth / 2))}px`;
  }
  function hide() { tip.hidden = true; if (cross) draw(); }

  function draw() {
    const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("");
    const area = `${line}L${x(values.length - 1).toFixed(1)} ${y(0)}L${x(0)} ${y(0)}Z`;
    const ticks = [];
    for (let v = bottom; v <= ceiling + step / 2; v += step) ticks.push(Math.round(v / step) * step);
    const last = values.length - 1;
    cross = s("line", { class: "cross", y1: TOP, y2: H - FOOT }); cross.style.display = "none";
    dot = s("circle", { class: `dot ${values[last] < 0 ? "down" : "up"}`, r: 5, cx: x(last), cy: y(values[last]) });
    wrap.replaceChildren(s("svg", { viewBox: `0 0 ${W} ${H}`, height: H, "aria-hidden": "true" },
      s("defs", null, s("clipPath", { id: "above" }, s("rect", { x: 0, y: 0, width: W, height: y(0) })),
        s("clipPath", { id: "below" }, s("rect", { x: 0, y: y(0), width: W, height: H - y(0) }))),
      ticks.map((v) => [s("line", { class: v === 0 ? "zero" : "grid", x1: LEFT, x2: W, y1: y(v), y2: y(v) }),
        s("text", { x: 0, y: y(v) + 4 }, sign(v) + amount(v))]),
      s("path", { class: "up-area", d: area, "clip-path": "url(#above)" }), s("path", { class: "down-area", d: area, "clip-path": "url(#below)" }),
      s("path", { class: "line up-line", d: line, "clip-path": "url(#above)" }), s("path", { class: "line down-line", d: line, "clip-path": "url(#below)" }),
      cross, dot,
      [[0, "start"], [slots / 2, "middle"], [slots, "end"]].map(([i, anchor]) =>
        s("text", { x: anchor === "start" ? LEFT : anchor === "end" ? W : x(i), y: H - 6, "text-anchor": anchor }, timeAt(i)))), tip);
  }

  const move = (e) => show(Math.round(((e.clientX - wrap.getBoundingClientRect().left - LEFT) / (W - LEFT - 6)) * slots));
  wrap.addEventListener("pointermove", move);
  wrap.addEventListener("pointerdown", move);
  wrap.addEventListener("pointerleave", (e) => e.pointerType === "mouse" && hide()); // 손가락은 떼도 값이 남아야 읽을 수 있다
  wrap.addEventListener("blur", hide);
  wrap.addEventListener("focus", () => wrap.matches(":focus-visible") && show(at));
  wrap.addEventListener("keydown", (e) => {
    const go = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: values.length - 1 }[e.key];
    if (go !== undefined) { e.preventDefault(); show(go); }
  });
  new ResizeObserver(([entry]) => {
    const width = Math.round(entry.contentRect.width);
    if (width && width !== W) { W = width; tip.hidden = true; draw(); }
  }).observe(wrap);

  return [wrap, h("details", null, h("summary", null, "표로 보기"),
    h("table", null, h("thead", null, h("tr", null, h("th", null, "한국 시간"), h("th", null, "쌓인 금액(달러)"))),
      h("tbody", null, values.map((v, i) => h("tr", null, h("td", { class: "num" }, timeAt(i)), h("td", null, signed(v)))))))];
}

/* ---------- 종목 ---------- */

function stock(symbol) {
  const d = data.stocks[symbol];
  if (!d) return home();
  const sec = data.sectors.find((x) => x.id === d.sector);
  return [
    top({ href: `#/s/${sec.id}`, label: sec.name }),
    h("header", { class: "head" },
      h("h1", { tabindex: "-1" }, d.name, " ", h("span", { class: "small" }, symbol)),
      has(d.price) && h("p", { class: "price" }, h("b", null, usd(d.price)), percent(d.change)),
      has(d.net) && h("p", { class: "small" }, "자금 흐름 ", signed(d.net), ` 달러 · 거래대금 ${amount(d.turnover)} 달러`)),
    analyst(d),
    h("section", { id: "news" }, newsList(d)),
  ];
}

function analyst(d) {
  const a = d.analyst ?? {}, r = d.range ?? {};
  const title = h("h2", null, "애널리스트 전망", a.at && h("span", { class: "small" }, `${dayFormat.format(new Date(a.at))} 기준`));
  const counts = [(a.strong_buy ?? 0) + (a.buy ?? 0), a.hold ?? 0, (a.sell ?? 0) + (a.strong_sell ?? 0)];
  const people = counts.reduce((x, y) => x + y, 0);
  if (!has(a.target) && !people) {
    return h("section", { class: "card" }, title,
      h("p", { class: "small" }, a.at ? "이 종목은 무료로 볼 수 있는 목표주가가 없어요." : "아직 받지 못했어요. 무료 한도 때문에 하루에 25종목씩 채워져요."));
  }
  const share = people ? shares(counts) : [];
  return h("section", { class: "card" }, title,
    has(a.target) && [
      h("p", null, "평균 목표주가"),
      h("p", { class: "target" }, h("b", { class: "num" }, usd(a.target)), has(d.price) && upside(a.target / d.price - 1)),
      has(d.price) && scale(d.price, a.target, r)],
    has(r.low) && h("p", null, "예상 주가 범위 ", h("span", { class: "num" }, `${usd(r.low)} ~ ${usd(r.high)}`)),
    has(a.target) && people > 0 && h("hr"),
    people > 0 && [
      h("p", null, "매수·매도 의견 ", h("span", { class: "small" }, `애널리스트 ${people}명`)),
      h("div", { class: "votes", "aria-hidden": "true" },
        ["up", "flat", "down"].map((c, i) => counts[i] > 0 && h("i", { class: `bg-${c}`, style: { flex: `${counts[i]} 0 0` } }))),
      h("dl", { class: "legend" }, [["up", "매수"], ["flat", "보유"], ["down", "매도"]].map(([c, name], i) =>
        h("div", null, h("i", { class: `bg-${c}` }), h("dt", null, name), h("dd", { class: "num" }, `${share[i]}%`))))]);
}

function upside(gap) {
  const n = Math.round(Math.abs(gap) * 100);
  if (n === 0) return h("span", { class: "small" }, "지금 주가와 비슷해요");
  return h("span", { class: tone(gap) }, `지금보다 ${n}% ${gap > 0 ? "높아요" : "낮아요"}`);
}

/** 현재가와 평균 목표주가의 거리. 예상 범위가 있으면 그 폭을 회색 띠로 그린다. */
function scale(price, target, range) {
  const all = [price, target, range.low, range.high].filter(has);
  const pad = (Math.max(...all) - Math.min(...all)) * 0.06 || price * 0.05;
  const from = Math.min(...all) - pad, to = Math.max(...all) + pad;
  const x = (v) => ((v - from) / (to - from)) * 100;
  const label = (v, row, text) => h("span", {
    class: row, style: x(v) < 25 ? { left: `calc(${x(v)}% - .5rem)` } : x(v) > 75 ? { right: `calc(${100 - x(v)}% - .5rem)` } : { left: `${x(v)}%`, transform: "translateX(-50%)" },
  }, text);
  return h("div", { class: "scale", role: "img", "aria-label": `현재 ${usd(price)}, 평균 목표 ${usd(target)}` },
    h("i", { class: "rail", style: has(range.low) ? { left: `${x(range.low)}%`, right: `${100 - x(range.high)}%` } : {} }),
    h("i", { class: `gap ${target >= price ? "up" : "down"}`, style: { left: `${x(Math.min(price, target))}%`, right: `${100 - x(Math.max(price, target))}%` } }),
    h("i", { class: "pin goal", style: { left: `${x(target)}%` } }), h("i", { class: "pin", style: { left: `${x(price)}%` } }),
    label(target, "above", "평균 목표"), label(price, "below", "현재"));
}

function newsList(d) {
  const count = (mood) => d.news.filter((n) => n.mood === mood).length;
  const tabs = [["all", "전체", d.news.length], ...Object.entries(MOODS).map(([id, name]) => [id, name, count(id)])];
  const rows = d.news.filter((n) => filter === "all" || n.mood === filter);
  const choose = (id) => () => {
    filter = id;
    const place = document.getElementById("news");
    place.replaceChildren(...newsList(d));
    place.querySelector('[aria-pressed="true"]').focus({ preventScroll: true });
  };
  return [
    h("h2", null, "뉴스", h("span", { class: "small" }, "최근 7일, 자동 판정")),
    d.news.length > 0 && h("div", { class: "filter", role: "group", "aria-label": "뉴스 거르기" }, tabs.map(([id, name, n]) =>
      h("button", { "aria-pressed": String(filter === id), onclick: choose(id) }, `${name} ${n}`))),
    rows.length ? h("ul", { class: "news" }, rows.map(newsRow))
      : h("p", { class: "empty" }, d.news.length ? "여기에 해당하는 뉴스가 없어요" : "최근 7일 동안 나온 뉴스가 없어요"),
  ].filter(Boolean);
}

function newsRow(n) {
  const safe = /^https?:\/\//.test(n.url) ? n.url : null;
  return h("li", null, h("a", { class: n.mood, href: safe, target: "_blank", rel: "noopener noreferrer", title: moment(n.at) },
    h("span", { class: "mood" }, MOODS[n.mood] ?? "판정 전"),
    h("strong", null, n.ko || n.title),
    h("span", { class: "small" }, [n.press, ago(n.at), n.ko && "자동 번역"].filter(Boolean).join(" · ")),
    n.ko && h("span", { class: "small", lang: "en" }, n.title)));
}

/* ---------- 화면 이동과 불러오기 ---------- */

const visited = [];
function render() {
  const [, page, id] = location.hash.split("/");
  const view = page === "s" ? sector(id) : page === "t" ? stock(id) : home();
  app.replaceChildren(...view.flat(2).filter(Boolean));
  const name = app.querySelector("h1")?.firstChild?.textContent;
  document.title = page && name ? `${name} · 주식 브리핑` : "주식 브리핑";
}

function navigate() {
  if (!data) return;
  const back = visited.length > 1 && visited.at(-2).hash === location.hash;
  const scroll = back ? visited.at(-2).scroll : 0;
  if (back) visited.pop(); else visited.push({ hash: location.hash, scroll: 0 });
  filter = "all";
  render();
  app.querySelector("h1")?.focus({ preventScroll: true });
  scrollTo(0, scroll);
}

function message(title, text, action) {
  app.replaceChildren(h("div", { class: "lock" }, h("h1", null, title), h("p", null, text), action && h("button", { onclick: refresh }, "다시 시도")));
}

function lockScreen(notice = "") {
  const error = h("p", { role: "alert" }, notice);
  const password = h("input", { type: "password", autocomplete: "current-password", "aria-label": "비밀번호", placeholder: "비밀번호", required: true });
  const remember = h("input", { type: "checkbox", checked: true });
  const button = h("button", null, "열기");
  app.replaceChildren(h("form", { class: "lock", onsubmit: async (e) => {
    e.preventDefault();
    button.disabled = true; button.textContent = "여는 중…"; error.textContent = "";
    const tried = await deriveKey(password.value, box);
    const opened = await open(box, tried);
    if (!opened) {
      button.disabled = false; button.textContent = "열기"; error.textContent = "비밀번호가 달라요"; password.select();
      return;
    }
    key = tried;
    if (remember.checked) await saveKey(key);
    ready(opened);
  } }, h("h1", null, "주식 브리핑"), password, h("label", null, remember, "이 기기에서 기억하기"), button, error));
}

function ready(opened) {
  const first = !data;
  data = opened;
  loadedAt = Date.now();
  if (first) navigate(); else render();
}

async function refresh() {
  document.getElementById("refresh")?.setAttribute("aria-busy", "true");
  let res;
  try {
    res = await fetch(`data.json?t=${Date.now()}`, { cache: "no-store" });
    if (res.status === 404 && !data) return message("아직 첫 갱신 전이에요", "저장소의 Actions에서 Run workflow를 누르고 몇 분 뒤에 다시 열어 주세요.", true);
    if (!res.ok) throw new Error(res.status);
    box = await res.json();
    offline = false;
  } catch {
    if (!data) return message("연결할 수 없어요", "인터넷 연결을 확인해 주세요.", true);
    offline = true;
    return render();
  }
  key ??= await savedKey();
  if (!key) return lockScreen();
  const opened = await open(box, key);
  if (opened) return ready(opened);
  key = null;
  lockScreen("비밀번호를 다시 입력해 주세요");
}

addEventListener("hashchange", navigate);
addEventListener("scroll", () => { if (visited.length) visited.at(-1).scroll = scrollY; }, { passive: true });
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && data && Date.now() - loadedAt > 5 * 60e3) refresh();
});
history.scrollRestoration = "manual";
refresh();
