// The page for the friends: only to look at, and to download the mods. It talks to pitwall/friends.py and to nothing else.
import { TrackMap } from "/map.js";
import pt from "/friends-pt.js";
import { DriverCard } from "/driver.js";
import { h, lap, clock, fold, plural, popover } from "/ui.js";
import { RaceView, unpack } from "/races.js";
import { comparable, hashOf, lapsView } from "/laps.js";
import { accentPicker, paint } from "/accent.js";
import { about as periodHint, driverList, driverPage, periods, podium, raceRows, records, sessionsPage, shareButton, SPANS, spanName, status as statusOf, trackBoard, versus } from "/people.js";

const LANGS = { en: "English", pt: "Português" };
const recall = (key, other) => { try { return localStorage.getItem(key) ?? other; } catch { return other; } };
const remember = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private window */ } };
let lang = recall("pitwall-friends-lang", (navigator.language || "").toLowerCase().startsWith("pt") ? "pt" : "en");
if (!LANGS[lang]) lang = "en";
document.documentElement.lang = lang;
paint(recall("pitwall-friends-accent", ""));
const words = lang === "pt" ? pt : {};
const T = (text, ...parts) => (words[text] ?? text).replace(/\{(\d)\}/g, (all, i) => parts[i] ?? all);
const $ = s => document.querySelector(s);
const pause = ms => new Promise(done => setTimeout(done, ms));
const size = n => n >= 1e9 ? (n / 1e9).toFixed(1).replace(".", lang === "pt" ? "," : ".") + " GB" : n >= 1e6 ? Math.round(n / 1e6) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB";
const day = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "long" });

async function get(path) {
  const r = await fetch("/api/" + path);
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

// ---------------------------------------------------------------- the message from whoever runs it

/** It stands in a corner until somebody closes it: until the next visit, or for good. Another text is another message. */
const noteText = h("p"), noteBox = h("section", { class: "notebox", hidden: true, "aria-label": T("Message") }, noteText,
  h("div", { class: "row end" }, h("button", { type: "button", class: "btn", onclick: () => { remember("pitwall-friends-note", site.note); closeNote(); } }, T("Do not show again")), h("button", { type: "button", class: "btn main", onclick: () => closeNote() }, T("Close"))));
const noteButton = h("button", { type: "button", class: "btn noteopen", hidden: true, title: T("Message"), "aria-label": T("Message"), "aria-expanded": "false", onclick: () => noteBox.hidden ? openNote() : closeNote() }, "i");
let noted = "";
const openNote = () => { noteBox.hidden = false; noteButton.setAttribute("aria-expanded", "true"); };
function closeNote() { if (noteBox.contains(document.activeElement)) noteButton.focus(); noteBox.hidden = true; noteButton.setAttribute("aria-expanded", "false"); try { sessionStorage.setItem("pitwall-friends-note", noted); } catch { /* private window */ } }
function showNote(text) {
  noteButton.hidden = !text;
  if (text === noted) return;
  noted = text;
  noteText.replaceChildren(...text.split(/(https?:\/\/[^\s]+)/).map((x, i) => i % 2 ? h("a", { href: x, target: "_blank", rel: "noopener noreferrer" }, x) : x));
  let closed = "";
  try { closed = sessionStorage.getItem("pitwall-friends-note"); } catch { /* private window */ }
  if (text && recall("pitwall-friends-note", "") !== text && closed !== text) openNote(); else noteBox.hidden = true;
}

const status = h("div", { class: "status", role: "status" }), brand = h("a", { class: "brand", href: "#race" }, T("Public Pitwall")), nav = h("nav", { "aria-label": T("Pages"), hidden: true });
const join = h("a", { class: "btn main join", target: "_blank", rel: "noopener noreferrer", hidden: true, title: T("Opens Content Manager. You need the password of the server.") }, T("Join the race"));
const say = (kind, title, text) => status.replaceChildren(h("span", { class: "dot " + kind }), h("span", {}, h("strong", {}, title), text && h("small", {}, text)));

/** Off: a way to start it from the top bar, for whoever knows the password of the game. */
const word = h("input", { type: "password", id: "start-word", required: true, maxLength: 200, autocomplete: "current-password" }), startError = h("p", { class: "error", role: "alert" }), startGo = h("button", { class: "btn main", type: "submit" }, T("Start")), startHint = h("p", { class: "hint" });
let asked = 0;  // when this browser asked the server to start
const starter = popover(h("button", { type: "button", class: "btn main" }, T("Start the server")), h("form", { class: "startbox", onsubmit: async e => {
  e.preventDefault();
  startGo.disabled = true; startError.textContent = "";
  try {
    const r = await fetch("/api/start", { method: "POST", headers: { "Content-Type": "application/json", "X-Pitwall": "1" }, body: JSON.stringify({ password: word.value }) });
    if (r.ok) { asked = Date.now(); word.value = ""; if (last) show(last); return; }
    startError.textContent = T((await r.json()).error); word.select();
  } catch { startError.textContent = T("No connection. Try again."); } finally { startGo.disabled = false; }
} }, h("label", { htmlFor: "start-word" }, T("Password of the server, the same as in the game")), h("div", { class: "row" }, word, startGo), startError, startHint), () => word.focus());
starter.hidden = true;

$("#root").replaceChildren(h("header", { class: "top" }, brand, status, starter, join, noteButton, h("div", { class: "row looks" }, accentPicker(T, name => remember("pitwall-friends-accent", name)),
  h("select", { class: "lang", "aria-label": "Language / Idioma", onchange: e => { remember("pitwall-friends-lang", e.target.value); location.reload(); } }, Object.entries(LANGS).map(([k, name]) => h("option", { value: k, selected: k === lang }, name))))), nav, h("main", { id: "page" }), noteBox);

// ---------------------------------------------------------------- the code

function codeForm(text, id = "code") {
  const code = h("input", { type: "text", id, required: true, maxLength: 60, autocomplete: "off", autocapitalize: "none", spellcheck: false }), err = h("p", { class: "error", role: "alert" });
  const go = h("button", { class: "btn main", type: "submit" }, T("Open"));
  return h("form", { class: "panel codebox", onsubmit: async e => {
    e.preventDefault();
    go.disabled = true; err.textContent = "";
    try {
      const r = await fetch("/api/code", { method: "POST", headers: { "Content-Type": "application/json", "X-Pitwall": "1" }, body: JSON.stringify({ code: code.value }) });
      if (r.ok) return await loadSite();
      err.textContent = T((await r.json()).error); code.select();
    } catch { err.textContent = T("No connection. Try again."); } finally { go.disabled = false; }
  } }, h("label", { htmlFor: id }, text), h("div", { class: "row" }, code, go), err);
}

// ---------------------------------------------------------------- the downloads

/** What this browser already has. It is a note for the visitor only: nobody else sees it. */
const have = new Set(JSON.parse(recall("pitwall-friends-have", "[]")));
const stamp = x => `${x.id}|${x.size || x.url}`;

function downloads(site) {
  if (!site.downloads) return "";
  if (!site.in) return h("section", {}, h("h1", {}, T("Mods to download")), codeForm(site.count ? T("There are {0} downloads. Type the code to see them.", site.count) : T("Type the code to see the downloads.")));
  const fresh = site.items.filter(x => !have.has(stamp(x))).length;
  const mark = (x, on) => { on ? have.add(stamp(x)) : have.delete(stamp(x)); remember("pitwall-friends-have", JSON.stringify([...have])); draw(); };
  return h("section", {}, h("h1", {}, T("Mods to download")),
    h("p", { class: "muted" }, !site.items.length ? T("Nothing to download yet.") : fresh ? plural(fresh, T("is missing on this device."), T("are missing on this device.")) : T("You have everything.")),
    site.items.length > 0 && h("ul", { class: "downloads" }, site.items.map(x => {
      const got = have.has(stamp(x));
      return h("li", { class: got ? "got" : "" },
        h("div", {}, h("strong", {}, x.name), h("small", {}, [x.url ? T("From the site of the author") : `${size(x.size)} · ${x.file.split(".").pop().toLowerCase()}`, T("added on {0}", day.format(x.at * 1000))].join(" · "))),
        h("label", { class: "row" }, h("input", { type: "checkbox", checked: got, onchange: e => mark(x, e.target.checked) }), T("I have it")),
        x.url ? h("a", { class: "btn" + (got ? "" : " main"), href: x.url, target: "_blank", rel: "noopener noreferrer", onclick: () => mark(x, true) }, T("Open the site"))
          : h("a", { class: "btn" + (got ? "" : " main"), href: "/files/" + encodeURIComponent(x.file), download: x.file, onclick: () => setTimeout(() => mark(x, true), 300) }, T("Download")));
    })),
    site.items.length > 0 && h("p", { class: "hint" }, T("Drag each file onto Content Manager to install it. The ticks stay in this browser only.")));
}

// ---------------------------------------------------------------- the period of the numbers

/** The same one on every page with numbers, and another one for the best laps next to the map. This browser remembers both. */
const spanOf = key => { const x = recall(key, "all"); return SPANS.includes(x) ? x : "all"; };
let span = spanOf("pitwall-friends-span"), hereSpan = spanOf("pitwall-friends-here");
const spanned = {};  // what the drivers did in each period that somebody picked
async function loadSpan(k) {
  if (k === "all" || !site?.on || site.shut || !site.stats) return;
  try { spanned[k] = await get("drivers/" + k); } catch { /* later */ }
}
function setSpan(k) {
  span = k; remember("pitwall-friends-span", k); period = k;
  if (at?.tab === "league" && !at.id) return void loadBoard(true);
  view?.update?.();
  const again = shownPage.querySelector(".spans [aria-pressed=true]");
  again?.focus({ preventScroll: true });
  loadSpan(k).then(() => { if (k === span) view?.update?.(); });
}

// ---------------------------------------------------------------- the race

/** Who the visitor is, by name, and what is known of everybody who drove here. */
let me = recall("pitwall-friends-me", ""), players = null, onTrack = [], shut = false, last = null;
let kept = null;  // the laps that can be compared (laps.js)
let map = null, stage = null, home = null, running = false, mapFor = null;  // the map, and where it stands on the front page
const card = new DriverCard({
  T, get, players: () => players,
  onclose: () => leaveLive(),
  onpick: id => pickCar(id),
  onme: name => setMe(me === name ? "" : name),
  map: () => map, against: recall("pitwall-friends-against", "own"), onagainst: k => remember("pitwall-friends-against", k),
});
let voted = recall("pitwall-friends-vote", "");
const toVote = h("a", { class: "btn main", hidden: true, href: "#vote" }, T("Vote for the next race"));
card.me.before(toVote);

/** What the pages about people need (people.js). */
const about = { T, lang, get me() { return me; }, get players() { return players; }, get span() { return span; }, get now() { return spanned[span]; }, setSpan, get laps() { return kept; }, loadLaps: () => loadLaps(), live: who => onTrack.find(c => c.who === who), setMe: name => setMe(name) };
const known = name => players?.drivers.find(p => p.name === name);

function setMe(name) {
  me = name; remember("pitwall-friends-me", me);
  swap("stay", () => { card.mine(!!me && me === card.name); drawHere(); if (last) show(last); view?.update?.(); tabs(); if (at?.tab === "league" && !at.id) { boardKey = ""; loadBoard(true); } });
}

/** A car was pressed, on a map or in a list. */
function pickCar(id) {
  const c = onTrack.find(x => x.id === id);
  if (!c || at.tab === "live" && at.id === id) return;
  if (at.tab === "live") return replace("#live/" + id);
  location.hash = at.tab === "drivers" && players?.drivers.some(p => p.id === c.who) ? "#drivers/" + c.who : "#live/" + id;
}

async function loadLaps() { try { kept = await get("laps"); } catch { /* later */ } }
async function loadPlayers() {
  if (site?.on && !site.shut && site.stats) {
    await Promise.all([get("drivers").then(d => (players = d), () => { /* later */ }), loadLaps(), ...new Set([span, hereSpan])].map(x => typeof x === "string" ? loadSpan(x) : x));
  } else players = kept = null;
  tabs(); card.history(); drawHere(); view?.update?.();
}
setInterval(() => { if (!document.hidden) loadPlayers().then(() => view?.refresh?.()); }, 30000);

const SESSION = { Practice: T("Practice"), Qualifying: T("Qualifying"), Race: T("Race"), Booking: T("Booking") };
const sky = type => T((type || "").replace(/([a-z])([A-Z])/g, (all, a, b) => a + " " + b.toLowerCase()));
let site = null;

// ---------------------------------------------------------------- the points

const board = h("div");
let period = span === "all" ? "" : span, shelf = "", boardKey = "", boardTimer = 0, rise = true;
const monthName = m => { const d = new Date(m + "-15T12:00"), s = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { month: "long", year: "numeric" }).format(d); return s[0].toUpperCase() + s.slice(1); };

async function loadBoard(fresh) {
  clearTimeout(boardTimer);
  boardTimer = setTimeout(loadBoard, 15000);
  if (!site?.on || !site.league || document.hidden || location.hash.split("/")[0] !== "#league" || !board.isConnected && !rise) return;
  const today = new Date(), thisMonth = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`, asked = period || (period = thisMonth);
  let d;
  try { d = await get("league/" + asked); } catch { if (!boardKey) board.replaceChildren(h("p", { class: "muted" }, T("No connection. Try again."))); return; }
  if (asked !== period || !fresh && JSON.stringify(d) === boardKey) return;
  boardKey = JSON.stringify(d);
  const picked = SPANS.includes(period) ? "" : period, months = picked.length > 4 && !d.months.includes(picked) ? [picked, ...d.months] : d.months;
  const calendar = h("select", { "aria-label": T("One month or one year"), class: picked ? "picked" : "", onchange: e => { if (e.target.value) { period = e.target.value; loadBoard(true); } } }, h("option", { value: "", selected: !picked, disabled: true }, T("One month or one year")),
    [...months, ...d.years].map(p => h("option", { value: p, selected: p === picked }, p.length > 4 ? monthName(p) : p)));
  /** Places won or lost since the period before. */
  const moved = (p, i, b) => b.before && (p.was == null ? h("small", { class: "diff" }, T("new")) : p.was === i + 1 ? "" : h("small", { class: "diff " + (p.was > i + 1 ? "better" : "worse"), title: T("{0}. in the period before", p.was) }, (p.was > i + 1 ? "▲" : "▼") + Math.abs(p.was - i - 1)));
  const day = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "short" });
  const label = b => d.split === "kind" ? T(b.id) : b.id, b = d.boards.find(x => x.id === shelf) || d.boards.find(x => x.id === d.last);  // the one raced last, until somebody picks another
  const linked = p => p.known && site.stats, first = rise;
  rise = false;
  // h() leaves out what is not there, replaceChildren() would write it down
  const fill = () => board.replaceChildren(h("div", {},
    periods({ T, span: picked ? "" : period, setSpan }, calendar),
    d.boards.length > 1 && h("div", { class: "row periods kinds", role: "group", "aria-label": T("Kind of race") }, d.boards.map(x => h("button", { type: "button", class: "btn", "aria-pressed": String(x === b), onclick: () => { shelf = x.id; loadBoard(true); } }, label(x)))),
    b ? h("div", { class: "standings" }, h("section", { class: "stand" }, h("h2", {}, label(b)), podium(about, b.table, first, linked)),
      h("div", { class: "table league" }, h("table", {}, h("thead", {}, h("tr", {}, ["", T("Name"), T("Points"), T("Races"), T("Wins"), T("Podiums"), T("Best place")].map(x => h("th", {}, x)))),
        h("tbody", {}, b.table.map((p, i) => h("tr", { class: (linked(p) ? "go" : "") + (p.name === me ? " mine" : ""), style: `--vt:row-${p.id}` }, h("td", {}, h("b", {}, i + 1)), h("td", {}, linked(p) ? h("a", { href: "#drivers/" + p.id }, h("strong", { "data-share": "who:" + p.id }, p.name)) : h("strong", {}, p.name), p.name === me ? h("em", { class: "you" }, T("you")) : "", moved(p, i, b)),
          h("td", { class: "num" }, h("strong", { class: "pts" }, p.points)), h("td", { class: "num" }, p.races), h("td", { class: "num" }, p.wins), h("td", { class: "num" }, p.podiums), h("td", { class: "num" }, T("{0}.", p.best)))))))) 
      : h("p", { class: "lead" }, T("No races with people in this period yet. Finish one and the points show up here.")),
    b && !site.archive && h("section", {}, h("h2", {}, T("Last races")), h("ul", { class: "results" }, b.races.map(r => h("li", {}, h("div", {}, h("strong", {}, `${r.track} · ${r.class}`), h("small", {}, `${day.format(r.at * 1000)} · ${T("won by {0}", r.winner)}`)),
      h("div", { class: "got" }, r.people.map(p => h("span", {}, `${T("{0}.", p.place)} ${p.name} `, h("strong", {}, "+" + p.points))))))))));
  if (fresh && board.isConnected) swap("board", fill); else fill();
}

// ---------------------------------------------------------------- the drivers and the races so far

const nothing = (text, href, label) => h("div", {}, h("p", { class: "lead" }, text), h("a", { class: "btn", href }, label));

function driversView() {
  const laps = h("a", { class: "btn", href: "#laps" }, T("Where the time goes"));
  const list = h("div"), bar = h("div"), find = h("input", { type: "search", "aria-label": T("Search drivers"), placeholder: T("Search drivers"), autocomplete: "off", spellcheck: false, oninput: () => update() });
  const el = h("div", {}, h("div", { class: "row spread finder" }, h("h1", {}, T("Drivers")), h("div", { class: "row" }, laps, find)), bar, list);
  let key = "";
  const update = () => {
    laps.hidden = !comparable(kept).length;
    find.hidden = !(players?.drivers.length > 5);
    const k = JSON.stringify([players, me, onTrack.map(c => c.who), find.value, span, spanned[span]]);
    if (bar.dataset.span !== span) { bar.dataset.span = span; bar.replaceChildren(periods(about)); }
    if (k !== key) { key = k; list.replaceChildren(periodHint(about, true), driverList(about, find.value)); }
    for (const x of el.querySelectorAll("[data-seen]")) x.replaceChildren(statusOf(about, players.drivers.find(p => p.id === x.dataset.seen)));
  };
  update();
  return { el, update, ready: players ? null : loadPlayers() };
}

const lapsOf = id => get("session/" + id).then(d => d.laps);

/** #drivers/<id>, and with sessions #drivers/<id>/sessions: every practice and other session of theirs. */
function driverView(id, onlySessions = false) {
  const el = h("div", {}, h("p", { class: "muted" }, T("Loading…")));
  let races = null, sessions = null, all = false, key = "";
  const update = () => {
    const p = players?.drivers.find(x => x.id === id);
    if (!players) return;
    if (!p) return el.replaceChildren(nothing(T("There is nothing about that driver here."), "#drivers", T("All drivers")));
    if (el.querySelector(".compare .popover:not([hidden])")) return;  // they are typing a name: draw it again after that
    const k = JSON.stringify(onlySessions ? [p.name, me, sessions, span, !!spanned[span]] : [kept, p, players.track, me, races, sessions, all, about.live(id)?.id, span, spanned[span]]);  // an open session stays open for as long as nothing new came
    if (k !== key) { key = k; el.replaceChildren(onlySessions ? sessionsPage(about, p, sessions, lapsOf) : driverPage(about, p, races, { all, show: () => { all = true; update(); } }, sessions, lapsOf)); }
    el.querySelector("[data-seen]")?.replaceChildren(statusOf(about, p));
  };
  const refresh = () => get("person/" + id).then(d => { races = d.races; sessions = d.sessions || []; }, () => { races ||= []; sessions ||= []; }).then(update);
  return { el, update, refresh, ready: Promise.all([players || loadPlayers(), refresh()]) };
}

/** #drivers/<one>/<other> */
function versusView(ids) {
  const el = h("div", {}, h("p", { class: "muted" }, T("Loading…"))), [one, other] = ids.split("/");
  let races = null, key = "";
  const update = () => {
    if (!players) return;
    const [a, b] = [one, other].map(id => players.drivers.find(p => p.id === id));
    if (!a || !b || a === b) return el.replaceChildren(nothing(T("There is nothing about that driver here."), "#drivers", T("All drivers")));
    const k = JSON.stringify([kept, a, b, me, races, players.track, span, spanned[span]]);
    if (k !== key) { key = k; el.replaceChildren(versus(about, a, b, races)); }
  };
  const refresh = () => Promise.all([one, other].map(id => get("person/" + id).then(d => d.races))).then(x => (races = x), () => (races ||= [[], []])).then(update);
  return { el, update, refresh, ready: Promise.all([players || loadPlayers(), refresh()]) };
}

/** #laps/<track>/<lap or driver>/<lap or driver>. What was picked there goes to the address, without another page. */
const compareView = id => lapsView(about, id, { get, moved: id => { if (at?.tab !== "laps" || view?.key === id) return; history.replaceState(history.state, "", "#" + id); at.id = id.slice(5); view.key = id; } });

function racesView() {
  const el = h("div"), head = h("h1", {}, T("Past races"));
  let key = "";
  const refresh = async () => {
    try {
      const races = await get("archive"), k = JSON.stringify([races, me]);
      if (k !== key) { key = k; el.replaceChildren(head, raceRows(about, races)); }
    } catch { if (!key) el.replaceChildren(head, h("p", { class: "lead" }, T("No connection. Try again.")), h("button", { type: "button", class: "btn", onclick: refresh }, T("Try again"))); }
  };
  el.append(head, h("p", { class: "muted" }, T("Loading…")));
  return { el, refresh, ready: refresh() };
}

/** The two sides of the leaderboard, when there are two. */
const pointsOr = second => h("div", { class: "row spread titled" }, h("h1", {}, T("Leaderboard")), site.league && site.stats ? h("div", { class: "segments" }, [["#league", T("Points"), !second], ["#league/records", T("Track records"), second]].map(([href, label, on]) => h("a", { class: "btn", href, "aria-current": on ? "page" : null }, label))) : "");

function recordsView() {
  const el = h("div");
  let key = "";
  const update = () => { const k = JSON.stringify([players, me, span, spanned[span]]); if (k !== key) { key = k; el.replaceChildren(pointsOr(true), periods(about), h("p", { class: "lead" }, span === "all" ? T("The fastest lap of all time on each track, with any car.") : T("The fastest lap of the period on each track, with any car.")), periodHint(about, true), records(about)); } };
  update();
  return { el, update, ready: players ? null : loadPlayers() };
}

/** #races/<id> is one race, so that its link can be sent to somebody. */
function raceView(id) {
  const el = h("div", {}, h("p", { class: "muted" }, T("Loading…"))), back = h("a", { class: "up", href: "#races" }, T("All races"));
  let watched = null, gone = false;
  const page = name => { const p = known(name); return p ? "#drivers/" + p.id : null; };
  const compare = (trackKey, a, b) => site.stats && trackKey && a ? hashOf(trackKey, a, b || "") : null;
  const ready = get("archive/" + id).then(d => { if (!gone) { watched = new RaceView(unpack(d), { T, lang, me, page, compare, actions: [shareButton(about)] }); el.replaceChildren(back, watched.el); } }, () => el.replaceChildren(nothing(T("That race is no longer there."), "#races", T("All races"))));
  return { el, ready, destroy: () => { gone = true; watched?.destroy(); } };
}

// ---------------------------------------------------------------- the vote

let racingNow = null, ballot = null, everything = null, kind = "", look = "", all = false, state = "", voteTimer = 0;
const vLead = h("div", { class: "lead", role: "status" }), vQuick = h("div", { class: "tracks two" }), vKinds = h("div", { class: "groups", role: "group", "aria-label": T("Kind of race") }), vGrid = h("div", { class: "tracks" }), vMore = h("div", { class: "row" }), vFoot = h("p", { class: "hint" }), vError = h("p", { class: "error", role: "alert" });
const vSearch = h("input", { type: "search", "aria-label": T("Search tracks"), placeholder: T("Search tracks"), hidden: true, oninput: () => { look = vSearch.value; drawGrid(); } });
const vOpen = h("div", { class: "vote" }, h("section", { class: "panel" }, h("h1", {}, T("What do we race next?")), vLead, vError, vQuick), h("section", {}, vKinds, vSearch, vGrid, vMore), vFoot), voting = h("div");

/** What this browser voted, as [kind, race], in the vote that is open now. */
const mine = () => { const [id, k, r] = voted.split("|"); return ballot && id === ballot.id ? [k, r] : ["", ""]; };

async function loadVote() {
  clearTimeout(voteTimer);
  if (site?.on && site.vote && !document.hidden && location.hash === "#vote") {
    try { ballot = racingNow?.running ? await get("vote") : null; } catch { ballot = null; }
    drawVote();
  }
  voteTimer = setTimeout(loadVote, 2000);
}

async function cast(k, r) {
  const before = voted;
  voted = `${ballot.id}|${k}|${r}`; drawVote();
  let error = T("No connection. Try again.");
  try {
    const a = await fetch("/api/vote", { method: "POST", headers: { "Content-Type": "application/json", "X-Pitwall": "1" }, body: JSON.stringify({ id: ballot.id, kind: k, race: r }) });
    error = a.ok ? "" : T((await a.json()).error);
  } catch { /* said below */ }
  if (error) voted = before; else remember("pitwall-friends-vote", voted);
  vError.textContent = error;
  await loadVote();
}

/** The cards stay while only the votes change, so that pictures do not blink. */
const cards = new Map();
function cardOf(id, title, note, race, votes, on, go) {
  const key = `${id}|${title}|${note}`;
  let c = cards.get(key);
  if (!c) {
    const track = race && encodeURIComponent(race.id.split("+")[0]), votesOf = h("b", { class: "num" }), tag = h("em", {}, T("Your vote"));
    const pic = h("span", { class: "pic" + (race?.photo ? " photo" : "") }, race?.photo && h("img", { alt: "", loading: "lazy", src: `/api/track/photo/${track}` }), race ? h("img", { class: "shape", alt: "", loading: "lazy", src: `/api/track/shape/${track}`, onerror: e => e.target.remove() }) : h("i", {}, "?"), tag);
    c = { el: h("button", { type: "button", onclick: () => c.go() }, pic, h("span", { class: "say" }, h("span", {}, h("strong", {}, title), note && h("small", {}, note)), votesOf)), votesOf, tag };
    cards.set(key, c);
  }
  c.go = go;
  c.el.setAttribute("aria-pressed", String(on)); c.tag.hidden = !on;
  c.votesOf.textContent = votes || ""; if (votes) c.votesOf.setAttribute("aria-label", plural(votes, T("vote"), T("votes")));
  return c.el;
}
/** Put these in, without touching what is there already in the right order. */
const fill = (box, list) => { if (list.length !== box.children.length || list.some((x, i) => x !== box.children[i])) box.replaceChildren(...list); };

const goes = (t, c) => t.kart === c.kart && (t.ai || !c.bots) && `${t.id}+${c.id}` !== everything.here;
const votesFor = id => ballot.kinds.reduce((n, k) => n + (k.races.find(r => r.id === id)?.votes || 0), 0);

/** A track from the whole list: the class still has to be picked, when there is more than one. */
function pickClass(t) {
  const fit = everything.classes.filter(c => goes(t, c) && (!kind || c.kind === kind));
  if (fit.length === 1) return cast(fit[0].kind, `${t.id}+${fit[0].id}`);
  const kinds = [...new Set(fit.map(c => c.kind))].sort((a, b) => ballot.kinds.findIndex(k => k.id === a) - ballot.kinds.findIndex(k => k.id === b));
  const d = h("dialog", { class: "classes", onclose: () => d.remove() }, h("h2", {}, t.title), h("p", { class: "muted" }, T("With which cars?")),
    h("div", { class: "carkinds" }, kinds.map(k => h("section", {}, kinds.length > 1 && h("h3", {}, T(k)), h("div", { class: "chips" }, fit.filter(c => c.kind === k).map(c => h("button", { type: "button", class: "btn", onclick: () => { d.close(); cast(k, `${t.id}+${c.id}`); } }, c.title)))))),
    h("div", { class: "row end" }, h("button", { type: "button", class: "btn", onclick: () => d.close() }, T("Cancel"))));
  document.body.append(d); d.showModal();
}

function drawGrid() {
  const v = ballot, [myKind, myRace] = mine(), k = v.kinds.find(k => k.id === kind);
  let list;
  if (all && everything) {
    const classes = everything.classes.filter(c => !kind || c.kind === kind), q = fold(look.trim()), id = myRace.split("+")[0];
    list = everything.tracks.filter(t => fold(`${t.title} ${t.country}`).includes(q) && classes.some(c => goes(t, c))).map(t =>
      cardOf("t:" + t.id, t.title, t.country, { id: t.id, photo: t.photo }, v.kinds.reduce((n, k) => n + k.races.filter(r => r.id.split("+")[0] === t.id).reduce((m, r) => m + r.votes, 0), 0), id === t.id, () => pickClass(t)));
    if (!list.length) list = [h("p", { class: "muted" }, T("No track with that name."))];
  } else {
    // of every kind the first two, unless one was picked. What has votes is always there
    const races = (k ? [k] : v.kinds).flatMap(x => x.races.filter((r, i) => k || i < 2 || r.votes).map(r => [x.id, r]));
    list = races.map(([x, r]) => cardOf("r:" + r.id, r.title, r.note, r, r.votes, r.id === myRace, () => r.id !== myRace && cast(x, r.id)));
    if (k) list.push(cardOf("any:" + k.id, T("Any track"), T(k.id), null, k.any, myKind === k.id && myRace === "any", () => cast(k.id, "any")));
  }
  fill(vGrid, list);
}

/** One page: what is in front, stay or surprise, and the tracks. One vote for each internet address, and it can be changed. */
function drawVote() {
  const v = ballot, live = racingNow?.vote, open = live && !live.next;
  toVote.hidden = !site?.vote || !site.mayVote || !open || voted.startsWith(live.id + "|");
  if (location.hash !== "#vote") return;
  const before = state;
  state = !racingNow?.running ? "off" : !site.mayVote ? "code" : !v ? "wait" : v.next ? "next:" + v.next : "open";
  if (state !== "open") {
    if (state === before && voting.children.length) return;
    const box = (title, ...rest) => voting.replaceChildren(h("section", { class: "panel vote" }, h("h1", {}, title), ...rest));
    if (state === "off") return box(T("The server is off"), h("p", { class: "muted" }, T("You can vote as soon as it is on.")), site.start ? h("button", { type: "button", class: "btn main", onclick: () => { starter.show(true); word.focus(); } }, T("Start the server")) : "");
    if (state === "code") return box(T("What do we race next?"), codeForm(T("Type the code to vote."), "vote-code"));
    if (state === "wait") return box(T("What do we race next?"), h("p", { class: "muted" }, T("The vote opens in a few seconds.")));
    return box(T("Next: {0}", v.next), h("p", { class: "muted" }, T("The server is changing. Join again in about a minute.")));
  }
  if (voting.firstChild !== vOpen) voting.replaceChildren(vOpen);
  if (everything?.id !== v.id) { everything = null; if (all) loadAll(); }
  if (kind && !v.kinds.some(k => k.id === kind)) kind = "";

  const [myKind, myRace] = mine(), total = v.any + v.here.votes + v.kinds.reduce((n, k) => n + k.votes, 0);
  const sides = [...v.kinds.map(k => ({ votes: k.votes, k })), { votes: v.here.votes, here: true }, { votes: v.any }].sort((a, b) => b.votes - a.votes), first = sides[0];
  const best = first.k && [...first.k.races].sort((a, b) => b.votes - a.votes)[0], tie = sides[1]?.votes === first.votes;
  const name = first.here ? T("stay on {0}", v.here.title) : first.k ? (best.votes && best.votes > first.k.any ? `${best.title} · ${best.note}` : `${T(first.k.id)}, ${T("any track")}`) : T("a surprise");
  vLead.replaceChildren(...(!total ? [T("No votes yet. If nobody votes, everything stays as it is.")] : tie ? [h("strong", {}, T("It is a draw.")), " ", T("If it stays like this, chance decides.")] : [T("In front:"), " ", h("strong", {}, name), ` · ${plural(first.votes, T("vote"), T("votes"))}`]));
  fill(vQuick, [cardOf("stay", T("Stay on this one"), `${v.here.title} · ${v.here.note}`, v.here, v.here.votes, myKind === "stay", () => cast("stay", "any")), cardOf("any", T("Surprise me"), T("Any kind, any track"), null, v.any, myKind === "any", () => cast("any", "any"))]);
  const chips = [["", T("All"), 0], ...v.kinds.map(k => [k.id, T(k.id), k.votes])];
  const key = JSON.stringify([chips, kind]);
  if (vKinds.dataset.key !== key) {
    const focus = vKinds.contains(document.activeElement);
    vKinds.dataset.key = key;
    vKinds.replaceChildren(...chips.map(([id, label, n]) => h("button", { type: "button", class: "btn", "aria-pressed": String(id === kind), onclick: () => { kind = id; drawVote(); } }, label, n > 0 && h("small", {}, n))));
    if (focus) vKinds.querySelector("[aria-pressed=true]")?.focus();
  }
  drawGrid();
  vSearch.hidden = !all;
  if (!vMore.children.length || vMore.dataset.all !== String(all)) {
    vMore.dataset.all = String(all);
    vMore.replaceChildren(h("button", { type: "button", class: "btn", onclick: () => { all = !all; look = vSearch.value = ""; if (all) loadAll(); drawVote(); } }, all ? T("Back to the suggestions") : T("Choose from every track")));
  }
  vFoot.textContent = [v.left > 1 ? T("The server changes after {0} more races, when the last one is over.", v.left) : T("The server only changes when the race is over."), T("The kind with the most votes wins, and then its track with the most votes."), T("One vote for each internet connection. You can change it.")].join(" ");
}
async function loadAll() {
  try { everything = await get("races"); } catch { everything = null; }
  if (state === "open") drawGrid();
}

// ---------------------------------------------------------------- the race now

const head = h("div", { class: "session" }), list = h("ol", { class: "timing" }), empty = h("p", { class: "map-empty" }), frontRace = h("div", { class: "live" }), front = h("div", { class: "front" }, frontRace);

/** The best laps on this very track, in the period picked there. */
const hereBox = h("div", { class: "herelaps" }), herePick = h("select", { "aria-label": T("Period"), onchange: e => { hereSpan = e.target.value; remember("pitwall-friends-here", hereSpan); drawHere(); loadSpan(hereSpan).then(drawHere); } }, SPANS.map(k => h("option", { value: k, selected: k === hereSpan }, spanName(T, k)))),
  hereLink = h("a", { class: "btn small herelink", hidden: true }, T("Where the time goes")), here = h("section", { class: "here", hidden: true }, h("div", { class: "row spread" }, h("h2", {}, T("Best laps here")), herePick), hereLink, hereBox);
function drawHere() {
  const data = hereSpan === "all" ? players : spanned[hereSpan], both = comparable(kept).find(t => t.key === players?.track), key = JSON.stringify([data, me, hereSpan, !!both]);
  here.hidden = !players?.track || !site?.stats;
  if (hereBox.dataset.key === key) return;
  hereBox.dataset.key = key;
  hereBox.replaceChildren(data ? trackBoard(about, data, data.track) : h("p", { class: "muted" }, T("Loading…")));
  hereLink.hidden = !both;
  if (both) hereLink.href = hashOf(both.key);
}
const sideHead = h("div", { class: "session" }), sideMap = h("div", { class: "sidemap" }), sideList = h("ol", { class: "timing" }), side = h("aside", { class: "beside", hidden: true, "aria-label": T("The race now") }, sideHead, sideMap, sideList);

const row = (c, best, run) => h("li", { class: (c.bot ? "" : "person ") + (!c.bot && c.name === me ? "mine " : "") + (c.id === map.selected ? "on" : "") },
  h("button", { type: "button", onclick: () => pickCar(c.id) }, h("b", {}, c.pos), h("span", { class: "who" }, c.name, !c.bot && c.name === me ? h("em", {}, T("you")) : "", h("small", {}, c.inPit ? T("In the pits") : c.car)),
    h("span", { class: "num laps" }, h("span", { class: c.best && c.best === best ? "best" : "" }, lap(c.best)), h("small", {}, run ? plural(c.laps, T("lap"), T("laps")) : T("last {0}", lap(c.last))))));

/** One quiet line below the map: the tracks that come next, and what is winning the vote. */
const coming = h("div", { class: "coming" });
let comingKey = "", hereTrack = null;
function comingUp(d) {
  const lead = site.vote && d.running && d.vote && !d.vote.next && d.vote.lead, key = JSON.stringify([d.running, d.next, d.vote?.next, lead]);
  if (key === comingKey) return;
  comingKey = key;
  const next = d.running && !d.vote?.next && d.next;
  const wins = lead && (!lead.kind ? T("a draw") : lead.kind === "any" ? T("a surprise") : lead.kind === "stay" ? T("stay on {0}", lead.race) : lead.race || `${T(lead.kind)}, ${T("any track")}`);
  coming.replaceChildren(h("p", {}, d.running && d.vote?.next ? [h("small", {}, T("Next")), h("strong", {}, d.vote.next)]
    : next ? [h("small", {}, next.left > 1 ? T("Next, after {0} races", next.left) : T("Next")), next.random ? T("a track by chance") : h("ol", {}, next.tracks.map(t => h("li", {}, t)))] : ""),
    lead ? h("a", { href: "#vote" }, h("small", {}, T("Winning the vote")), h("strong", {}, wins), ` ${plural(lead.votes, T("vote"), T("votes"))}`) : "");
  coming.hidden = !coming.textContent;
}

/** What the server says about the race, on every page that shows some of it. */
function show(d) {
  const first = !last;
  last = racingNow = d; running = d.running;
  if (running && d.key !== hereTrack) { hereTrack = d.key; loadPlayers(); }
  if (running) asked = 0;
  const starting = !running && (d.starting || Date.now() - asked < 45000);
  starter.hidden = running || starting || !site.start;
  if (starter.hidden) starter.show(false);
  startHint.textContent = site.idle ? T("It turns off by itself after {0} minutes without anybody.", site.idle) : "";
  drawVote();
  join.hidden = !running || !site.join;
  if (site.join) join.href = site.join;
  const cars = onTrack = d.cars || [], people = cars.filter(c => !c.bot).length, bots = cars.length - people, best = Math.min(...cars.map(c => c.best ?? Infinity));
  say(running ? "on" : starting ? "wait" : "off", `${d.track} · ${d.class}`, running ? `${plural(people, T("person"), T("people"))}${bots ? ", " + plural(bots, "bot", "bots") : ""}${d.stopIn == null ? "" : " · " + T("stops in {0} min if nobody joins", Math.ceil(d.stopIn / 60))}` : starting ? T("The server is starting, about half a minute…") : T("The server is off"));
  map.me = cars.find(c => !c.bot && c.name === me)?.id ?? null;
  frontRace.classList.toggle("off", !running);
  comingUp(d);
  if (!running) {
    mapFor = null; map.setTrack(null); list.replaceChildren();
    head.replaceChildren(h("strong", {}, T("Nobody is racing now")));
    empty.textContent = T("The map appears by itself when the server is on.");
  } else {
    const s = d.session, w = d.weather, run = s.type === "Race", name = SESSION[s.type] || s.name || "";
    const gone = run && s.laps ? T("Lap {0} of {1}", Math.min((s.leaderLap || 0) + 1, s.laps), s.laps) : clock(Math.max(0, s.timeLeft ?? 0)), out = d.safetyCar ? h("span", { class: "sc" }, `Safety car · ${d.safetyCar} km/h`) : "";
    head.replaceChildren(h("strong", {}, name), out, h("span", { class: "num" }, gone),
      h("span", {}, [w.time, w.type && w.type !== "None" && sky(w.type), T("air {0}° · track {1}° · grip {2}%", Math.round(w.ambient), Math.round(w.road), Math.round(w.grip * 100))].filter(Boolean).join(" · ")));
    sideHead.replaceChildren(h("strong", {}, name), h("span", { class: "num" }, gone));
    card.board(cars, [h("strong", {}, `${d.track} · ${d.class}`), h("span", {}, [name, gone, d.safetyCar && "Safety car", w.time, T("track {0}°", Math.round(w.road))].filter(Boolean).join(" · "))]);
    const box = at?.tab === "drivers" ? sideList : list;
    if (!box.querySelector("button:active")) {  // a button that is about to be pressed must not be taken away
      const focus = [...box.children].findIndex(x => x.contains(document.activeElement));
      box.replaceChildren(...(cars.length ? cars.map(c => row(c, best, run)) : [h("li", { class: "none" }, T("No cars on track yet."))]));
      if (focus >= 0) box.children[focus]?.firstChild.focus?.({ preventScroll: true });
    }
  }
  if (!at) return;
  if (first && location.hash.startsWith("#live/")) return void route();
  if (at.tab === "live") {  // the driver of the dashboard came back in another slot, or after a change of track
    const back = cars.find(c => c.name === card.name && c.id !== card.id);
    if (back && !cars.some(c => c.name === card.name && c.id === card.id)) return replace("#live/" + back.id);
  }
  const own = me && !shut && at.tab === "race" && cars.find(c => !c.bot && c.name === me);
  if (own) return void (location.hash = "#live/" + own.id);
  if (beside() !== !side.hidden) swap("stay", arrange);
  view?.update?.();
}

/** The map and what keeps it going. It lives as long as the page is open, wherever the map stands at the moment. */
function watch() {
  const canvas = h("canvas", { role: "img", "aria-label": T("Track map with the position of the cars") }), mine = map = new TrackMap(canvas, pickCar);
  let trying = 0, asleep = false;
  async function slow() {
    while (map === mine) {
      if (!document.hidden) {
        try {
          const d = await get("live");
          if (map !== mine) return;
          show(d);
          if (d.running && mapFor !== d.key && Date.now() > trying) {
            trying = Date.now() + 4000;
            const t = await get("map").catch(() => null);
            if (t?.available) { mapFor = d.key; map.setTrack(t); empty.textContent = ""; } else { mapFor = null; map.setTrack(null); empty.textContent = T("This track has no map, or it is still being prepared."); }
          }
        } catch (e) {
          if (e.message === "403") { return loadSite(); }
          running = false; say("off", T("No connection"), T("Trying again…"));
        }
      }
      await pause(1500);
    }
  }
  async function quick() {
    while (map === mine) {
      const began = performance.now();
      if (running && mapFor && !document.hidden && canvas.clientWidth) {
        if (asleep) { map.cars.clear(); asleep = false; }  // from before: the cars would cut across the track
        try { map.setCars(await get("cars"), Math.max(200, performance.now() - began)); } catch { await pause(1500); }
      } else asleep = true;
      await pause(Math.max(50, 200 - (performance.now() - began)));
    }
  }
  stage = h("div", { class: "stage" }, canvas, empty); home = h("div", { class: "canvas" }, stage);
  frontRace.replaceChildren(h("section", { class: "mapbox" }, h("div", { class: "maphead" }, head), home, coming), h("section", { class: "board" }, list, h("p", { class: "hint" }, T("Press a driver, here or on the map, to see everything about them.")), here));
  slow(); quick();
}

/** On the pages about drivers the race goes on next to them, as long as there is one. */
const beside = () => at?.tab === "drivers" && running && !!mapFor && onTrack.length > 0;

/** Put the map where this page wants it. */
function arrange() {
  if (!stage) return;
  const two = beside(), place = at.tab === "live" ? card.map : two ? sideMap : home;
  side.hidden = !two; deck.classList.toggle("two", two);
  map.selected = at.tab === "live" ? at.id : at.tab === "drivers" && at.id ? about.live(at.id.replace("/sessions", ""))?.id ?? null : null;
  if (stage.parentNode !== place) { place.append(stage); map.redraw(); }
}

// ---------------------------------------------------------------- from one page to the next

const rest = h("div"), shownPage = h("div", { class: "view" }), deck = h("div", { class: "deck" }, shownPage, side);
$("#page").append(deck, card.el);
const ORDER = ["race", "drivers", "league", "races", "vote", "mods"];
const VIEWS = {
  race: () => ({ el: front }), shut: () => ({ el: rest }), mods: () => ({ el: rest }),
  drivers: id => !id ? driversView() : id.endsWith("/sessions") ? driverView(id.split("/")[0], true) : id.includes("/") ? versusView(id) : driverView(id), laps: compareView, races: id => id ? raceView(id) : racesView(),
  league: id => id === "records" ? recordsView() : ((rise = true), (boardKey = ""), { el: h("div", {}, pointsOr(false), board), ready: loadBoard() }),
  vote: () => { state = ""; voting.replaceChildren(); return { el: voting, ready: loadVote() }; },
};
const still = matchMedia("(prefers-reduced-motion: reduce)");
let at = null, view = null, turn = 0, visits = 0, entered = false, moving = null, named = [];
const scrolls = {};  // how far down each visited page was, to come back to the same place

const has = tab => ({ race: true, drivers: site.stats, laps: site.stats, league: site.league || site.stats, races: site.archive, vote: site.vote, mods: site.downloads })[tab];
function where() {
  const [tab, ...more] = location.hash.slice(1).split("/"), id = more.join("/");
  if (!site.on || site.shut) return { tab: "shut", id: "" };
  if (tab === "live" && /^\d+$/.test(id)) return { tab, id: Number(id) };
  if (tab === "league" && has(tab)) return { tab, id: site.stats && (!site.league || id === "records") ? "records" : "" };
  return has(tab) ? { tab, id: ["drivers", "races", "laps"].includes(tab) ? id : "" } : { tab: "race", id: "" };
}
const replace = hash => { history.replaceState(history.state, "", hash); route(); };
const leaveLive = () => entered ? history.back() : replace("#race");

/**
 * Change what is on the page, with a movement that says where it went: sideways between tabs, forward into a driver or a race and
 * back out of it. The map and the name that was pressed travel to their new place. Browsers that cannot do it just change the page.
 */
function swap(move, change, share = "") {
  if (!document.startViewTransition || still.matches || document.hidden) return void change();
  const root = document.documentElement, find = () => share && [...document.querySelectorAll(`#page [data-share="${CSS.escape(share)}"]`)].find(x => { const b = x.getBoundingClientRect(); return b.width && b.bottom > 0 && b.top < innerHeight; });
  const name = x => { for (const y of named) y.style.viewTransitionName = ""; named = x ? [x] : []; if (x) x.style.viewTransitionName = "shared"; };
  root.dataset.move = move;
  name(find());
  const from = shownPage.getBoundingClientRect().top;
  const now = moving = document.startViewTransition(() => {
    change(); name(find());
    root.style.setProperty("--from", `${Math.round(from - shownPage.getBoundingClientRect().top)}px`);
  });
  now.ready.catch(() => { /* another one came in between */ });
  now.finished.finally(() => { if (moving === now) { delete root.dataset.move; name(null); moving = null; } });
}

async function route() {
  if (!site) return;
  const mine = ++turn, from = at;
  let to = where();
  if (to.tab === "live" && !(card.id === to.id && !card.el.hidden) && !onTrack.some(c => c.id === to.id)) {
    if (last) return replace("#race");
    to = { tab: "race", id: "" };  // not known yet: show() comes back here
  }
  let n = history.state?.n;
  const back = n != null && from && n < from.n;
  if (n == null) history.replaceState({ n: n = visits + 1 }, "");
  visits = Math.max(visits, n);
  if (from && from.tab === to.tab && from.id === to.id) { at.n = n; arrange(); return tabs(); }
  if (from && n !== from.n) scrolls[from.n] = scrollY;
  const key = `${to.tab}/${to.id}`, next = to.tab === "live" ? view || { ...VIEWS.race(), key: "race/" } : view?.key === key ? view : { ...VIEWS[to.tab](to.id), key };
  if (next !== view && next.ready) await Promise.race([next.ready, pause(400)]);  // what comes quickly is there before the page moves
  if (mine !== turn || !site) { if (next !== view) next.destroy?.(); return; }

  const inside = r => r.id ? `${r.tab === "drivers" ? "who" : "race"}:${r.id.split("/")[0]}` : "";
  const move = !from || from.tab === "shut" || to.tab === "shut" ? "stay" : to.tab === "live" ? "dash" : from.tab === "live" ? "undash" : from.tab === "league" && to.tab === "league" ? (to.id ? "next" : "prev") : to.tab !== "league" && from.id && (back || from.tab === to.tab && (!to.id || from.id.startsWith(to.id + "/"))) ? "up" : to.id && to.tab !== "league" ? "deep" : ORDER.indexOf(to.tab) < ORDER.indexOf(from.tab) ? "prev" : "next";
  if (move === "dash" && from.tab !== "live") entered = n !== from.n;
  const change = () => {
    at = { ...to, n };
    if (next !== view) { view?.destroy?.(); view = next; shownPage.replaceChildren(view.el); }
    if (to.tab === "live") {
      const c = onTrack.find(x => x.id === to.id);
      if (c) card.open(c.id, c.who, c.name, !!me && !c.bot && me === c.name);
    } else if (!card.el.hidden) { card.close(); shut = true; }
    arrange(); if (last && to.tab !== "shut") show(last);
    view.update?.(); tabs();
    scrollTo(0, back ? scrolls[n] || 0 : 0);
    if (to.tab === "live") card.title.focus({ preventScroll: true }); else if (to.id && to.tab !== "league") shownPage.querySelector("h1[tabindex]")?.focus({ preventScroll: true });
  };
  swap(move, change, move === "deep" ? inside(to) : move === "up" ? inside(from) : "");
}

/** The tabs, and one more for whoever said who they are. */
function tabs() {
  if (!at || !site) return;
  const own = site.on && !site.shut && me && site.stats ? known(me) : null, fresh = site.on && !site.shut && site.downloads && site.in ? site.items.filter(x => !have.has(stamp(x))).length : 0;
  const names = { race: T("Live"), drivers: T("Drivers"), league: T("Leaderboard"), races: T("Past races"), vote: T("Vote"), mods: T("Mods to download") };
  const pages = at.tab === "shut" ? [] : ORDER.filter(has), now = own && at.tab === "drivers" && at.id.replace("/sessions", "") === own.id ? "me" : at.tab === "live" ? "race" : at.tab === "laps" ? "drivers" : at.tab, key = JSON.stringify([pages, fresh, own?.id, own?.name]);
  nav.hidden = pages.length < 2;
  if (nav.dataset.key !== key) {
    nav.dataset.key = key;
    nav.replaceChildren(...pages.map(p => h("a", { href: "#" + p, "data-tab": p }, names[p], p === "mods" && fresh > 0 && h("span", { class: "mark", title: T("Missing on this device") }, fresh))),
      ...(own ? [h("a", { href: "#drivers/" + own.id, "data-tab": "me", class: "own", title: T("Your page") }, h("i", { "aria-hidden": "true" }, [...own.name.trim()][0]?.toUpperCase()), h("span", {}, own.name))] : []));
  }
  for (const a of nav.children) {
    const on = a.dataset.tab === now;
    if (on && !a.hasAttribute("aria-current") && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = a.offsetLeft - (nav.clientWidth - a.offsetWidth) / 2;
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
}
history.scrollRestoration = "manual";
addEventListener("hashchange", route);
document.addEventListener("visibilitychange", () => { if (!document.hidden && site) { loadBoard(); loadVote(); } });

function draw() {
  showNote(site.on && !site.shut && site.note || "");
  const name = site.title || T("Public Pitwall"), open = site.on && !site.shut;
  brand.textContent = document.title = name;
  if (!open) {
    join.hidden = starter.hidden = true; frontRace.replaceChildren(); map?.destroy(); map = stage = last = mapFor = null; onTrack = []; running = false;
    say("off", site.lost ? T("No connection") : site.shut ? T("Closed") : T("Closed for now"));
    rest.replaceChildren(site.shut ? codeForm(T("Type the code you were given to come in.")) : h("p", { class: "lead" }, site.lost ? T("The page cannot reach the server right now. It tries again by itself.") : T("This page is turned off. Come back later.")));
  } else {
    if (!map) watch();
    rest.replaceChildren(downloads(site));
  }
  if (at?.tab === "vote") { state = ""; drawVote(); }  // the code may have been typed just now
  route();
}

let next = 0;
async function loadSite() {
  clearTimeout(next);
  let d = null;
  try { d = await get("site"); } catch { d = site || { on: false, lost: true }; }
  const typing = ["code", "vote-code"].includes(document.activeElement?.id) && document.activeElement.value;
  if (JSON.stringify(d) !== JSON.stringify(site) && !(typing && !d.in)) { site = d; draw(); loadPlayers(); }
  next = setTimeout(loadSite, site.on ? 30000 : 10000);
}
loadSite();
