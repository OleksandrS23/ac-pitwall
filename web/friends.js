// The page for the friends: only to look at, and to download the mods. It talks to pitwall/friends.py and to nothing else.
import { TrackMap } from "/map.js";
import pt from "/friends-pt.js";
import { DriverCard } from "/driver.js";
import { h, lap, clock, plural } from "/ui.js";
import { RaceView, raceList, unpack } from "/races.js";

const LANGS = { en: "English", pt: "Português" };
const recall = (key, other) => { try { return localStorage.getItem(key) ?? other; } catch { return other; } };
const remember = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private window */ } };
let lang = recall("pitwall-friends-lang", (navigator.language || "").toLowerCase().startsWith("pt") ? "pt" : "en");
if (!LANGS[lang]) lang = "en";
document.documentElement.lang = lang;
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

const status = h("div", { class: "status", role: "status" }), brand = h("a", { class: "brand", href: "/" }, "Pitwall"), join = h("a", { class: "btn main join", target: "_blank", rel: "noopener noreferrer", hidden: true, title: T("Opens Content Manager. You need the password of the server.") }, T("Join the race")), main = h("main", { id: "page" }), nav = h("nav", { "aria-label": T("Pages"), hidden: true });
$("#root").replaceChildren(h("header", { class: "top" }, brand, status, join,
  h("select", { class: "lang", "aria-label": "Language / Idioma", onchange: e => { remember("pitwall-friends-lang", e.target.value); location.reload(); } }, Object.entries(LANGS).map(([k, name]) => h("option", { value: k, selected: k === lang }, name)))), nav, main);
const say = (kind, title, text) => status.replaceChildren(h("span", { class: "dot " + kind }), h("span", {}, h("strong", {}, title), text && h("small", {}, text)));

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
  if (!site.in) return h("section", {}, h("h2", {}, T("Mods to download")), codeForm(site.count ? T("There are {0} downloads. Type the code to see them.", site.count) : T("Type the code to see the downloads.")));
  const fresh = site.items.filter(x => !have.has(stamp(x))).length;
  const mark = (x, on) => { on ? have.add(stamp(x)) : have.delete(stamp(x)); remember("pitwall-friends-have", JSON.stringify([...have])); draw(); };
  return h("section", {}, h("h2", {}, T("Mods to download")),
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

// ---------------------------------------------------------------- the race

/** Who the visitor is, by name, and what is known of everybody who drove here. */
let me = recall("pitwall-friends-me", ""), players = null, onTrack = [], shut = false;
const card = new DriverCard({
  T, lang, get, players: () => players,
  onclose: () => { shut = true; choose(null); },
  onpick: id => choose(id),
  onme: name => { me = me === name ? "" : name; remember("pitwall-friends-me", me); card.mine(me === name); drawPlayers(); },
});
let voted = recall("pitwall-friends-vote", "");
const toVote = h("button", { type: "button", class: "btn main", hidden: true, onclick: () => { card.onclose(); location.hash = "#vote"; } }, T("Vote for the next race"));
card.me.before(toVote);
let mark = () => {};  // tells the map and the list which car is picked
let stage = null, home = null;  // the map, and where it stands while no dashboard is open

/** Open the card of a car on track, or of a player who is not there now. Without either it closes. */
function choose(id, who = null, name = "", look = true) {
  if (who && id == null) { const here = onTrack.find(c => c.who === who); if (here) id = here.id; }
  const c = onTrack.find(x => x.id === id);
  if (c) { who = c.who; name = c.name; }
  if (id == null && !who) { card.close(); if (stage && home) home.append(stage); } else {
    card.open(id, who, name, me && me === name, stage);
    if (id != null) card.title.focus({ preventScroll: true }); else if (stage && home) home.append(stage);
    if (look && id == null) { card.el.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); card.title.focus({ preventScroll: true }); }
  }
  mark(id);
}

const people = h("div");
async function loadPlayers() {
  if (site?.on && !site.shut && site.stats) {
    try { players = await get("drivers"); } catch { /* later */ }
  } else players = null;
  drawPlayers();
  card.history();
}
setInterval(() => document.hidden || loadPlayers(), 30000);

function drawPlayers() {
  const list = players?.drivers || [];
  if (!list.length) return people.replaceChildren();
  const best = p => Math.min(...p.times.filter(t => t.key === players.track && t.ms).map(t => t.ms));
  people.replaceChildren(h("section", {}, h("h2", {}, T("Drivers")), h("p", { class: "muted" }, T("Everybody who raced here. Press a name to see it all.")),
    h("div", { class: "table people" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Name"), T("Races"), T("Wins"), T("Podiums"), T("Laps"), T("Best lap on this track")].map(x => h("th", {}, x)))),
      h("tbody", {}, list.map(p => h("tr", {}, h("td", {}, h("button", { type: "button", class: "link", onclick: () => choose(null, p.id, p.name) }, p.name), p.name === me ? h("small", {}, T("you")) : ""),
        h("td", { class: "num" }, p.races), h("td", { class: "num" }, p.wins), h("td", { class: "num" }, p.podiums), h("td", { class: "num" }, p.laps), h("td", { class: "num" }, isFinite(best(p)) ? lap(best(p) / 1000) : "–"))))))));
}

const SESSION = { Practice: T("Practice"), Qualifying: T("Qualifying"), Race: T("Race"), Booking: T("Booking") };
const sky = type => T((type || "").replace(/([a-z])([A-Z])/g, (all, a, b) => a + " " + b.toLowerCase()));
let site = null, watching = false, current = null;

// ---------------------------------------------------------------- the points

const board = h("div");
let period = "", shelf = "", boardKey = "", boardTimer = 0;
const monthName = m => { const d = new Date(m + "-15T12:00"), s = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { month: "long", year: "numeric" }).format(d); return s[0].toUpperCase() + s.slice(1); };

async function loadBoard(fresh) {
  clearTimeout(boardTimer);
  boardTimer = setTimeout(loadBoard, 15000);
  if (!site?.on || !site.league || document.hidden || location.hash !== "#league") return;
  const today = new Date(), month = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`, asked = period || (period = month);
  let d;
  try { d = await get("league/" + asked); } catch { if (!boardKey) board.replaceChildren(h("p", { class: "muted" }, T("No connection. Try again."))); return; }
  if (asked !== period || !fresh && JSON.stringify(d) === boardKey) return;
  boardKey = JSON.stringify(d);
  const kind = period === "all" ? "all" : period.length === 4 ? "year" : "month", go = p => { period = p; loadBoard(true); };
  const tab = (k, label, p) => h("button", { type: "button", class: "btn", "aria-pressed": String(kind === k), onclick: () => kind !== k && go(p) }, label), list = kind === "month" ? d.months : d.years;
  const at = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "short" });
  const label = b => d.split === "kind" ? T(b.id) : b.id, b = d.boards.find(x => x.id === shelf) || d.boards.find(x => x.id === d.last);  // the one raced last, until somebody picks another
  board.replaceChildren(h("div", {},  // h() leaves out what is not there, replaceChildren() would write it down
    h("div", { class: "row periods" }, tab("month", T("Month"), month), tab("year", T("Year"), month.slice(0, 4)), tab("all", T("All time"), "all"),
      kind !== "all" && h("select", { "aria-label": kind === "month" ? T("Month") : T("Year"), onchange: e => go(e.target.value) }, (list.includes(period) ? list : [period, ...list]).map(p => h("option", { value: p, selected: p === period }, kind === "month" ? monthName(p) : p)))),
    d.boards.length > 0 && h("div", { class: "row periods kinds", role: "group", "aria-label": T("Kind of race") }, d.boards.map(x => h("button", { type: "button", class: "btn", "aria-pressed": String(x === b), onclick: () => { shelf = x.id; loadBoard(true); } }, label(x)))),
    b && h("h2", {}, label(b)),
    b ? h("div", { class: "table league" }, h("table", {}, h("thead", {}, h("tr", {}, ["", T("Name"), T("Points"), T("Races"), T("Wins"), T("Podiums"), T("Best place")].map(x => h("th", {}, x)))),
      h("tbody", {}, b.table.map((p, i) => h("tr", { class: i < 3 ? "first" : "" }, h("td", {}, h("b", {}, i + 1)), h("td", {}, p.known && site.stats ? h("button", { type: "button", class: "link", onclick: () => { location.hash = "#race"; setTimeout(() => choose(null, p.id, p.name)); } }, p.name) : p.name, p.name === me ? h("small", {}, T("you")) : ""),
        h("td", { class: "num" }, h("strong", {}, p.points)), h("td", { class: "num" }, p.races), h("td", { class: "num" }, p.wins), h("td", { class: "num" }, p.podiums), h("td", { class: "num" }, p.best + "."))))))
      : h("p", { class: "lead" }, T("No races with people in this period yet. Finish one and the points show up here.")),
    b && h("section", {}, h("h2", {}, T("Last races")), h("ul", { class: "results" }, b.races.map(r => h("li", {}, h("div", {}, h("strong", {}, `${r.track} · ${r.class}`), h("small", {}, `${at.format(r.at * 1000)} · ${T("won by {0}", r.winner)}`)),
      h("div", { class: "got" }, r.people.map(p => h("span", {}, `${p.place}. ${p.name} `, h("strong", {}, "+" + p.points))))))))));
}

// ---------------------------------------------------------------- the races so far

const past = h("div"), onPast = () => /^#races(\/|$)/.test(location.hash);
let watched = null, pastKey = "", pastTurn = 0;
const closeRace = () => { watched?.destroy(); watched = null; };

/** #races is the list and #races/<id> one race, so that the link of a race can be sent to somebody. */
async function drawPast() {
  const id = location.hash.split("/")[1] || "", key = "at " + id;
  if (key === pastKey) return;
  pastKey = key; closeRace();
  const turn = ++pastTurn, back = () => h("a", { class: "btn", href: "#races" }, T("All races"));
  past.replaceChildren(h("p", { class: "muted" }, T("Loading…")));
  try {
    if (id) {
      const race = unpack(await get("archive/" + id));
      if (turn !== pastTurn) return;
      watched = new RaceView(race, { T, lang, me, actions: [back()] });
      return past.replaceChildren(watched.el);
    }
    const races = await get("archive");
    if (turn !== pastTurn) return;
    past.replaceChildren(raceList({ T, lang, races, open: r => h("a", { class: "btn main", href: "#races/" + r.id }, T("Open")), empty: T("No races yet. The next one with people in it shows up here when it ends.") }));
  } catch {
    if (turn !== pastTurn) return;
    pastKey = "";
    past.replaceChildren(h("p", { class: "lead" }, id ? T("That race is no longer there.") : T("No connection. Try again.")), id ? back() : h("button", { type: "button", class: "btn", onclick: drawPast }, T("Try again")));
  }
}

// ---------------------------------------------------------------- the vote

let racingNow = null, ballot = null, everything = null, kind = "", look = "", all = false, state = "", voteTimer = 0;
const vLead = h("div", { class: "lead", role: "status" }), vQuick = h("div", { class: "tracks two" }), vKinds = h("div", { class: "groups", role: "group", "aria-label": T("Kind of race") }), vGrid = h("div", { class: "tracks" }), vMore = h("div", { class: "row" }), vFoot = h("p", { class: "hint" }), vError = h("p", { class: "error", role: "alert" });
const vSearch = h("input", { type: "search", "aria-label": T("Search tracks"), placeholder: T("Search tracks"), hidden: true, oninput: () => { look = vSearch.value; drawGrid(); } });
const vOpen = h("div", { class: "vote" }, h("section", { class: "panel" }, h("h1", {}, T("What do we race next?")), vLead, vError, vQuick), h("section", {}, vKinds, vSearch, vGrid, vMore), vFoot), voting = h("div");
const fold = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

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
    const box = (title, ...rest) => voting.replaceChildren(h("section", { class: "panel vote" }, h("h2", {}, title), ...rest));
    if (state === "off") return box(T("The server is off"), h("p", { class: "muted" }, T("You can vote as soon as it is on.")), site.start ? h("a", { class: "btn main", href: "#race" }, T("Start the server")) : "");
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

function race() {
  const canvas = h("canvas", { role: "img", "aria-label": T("Track map with the position of the cars") }), empty = h("p", { class: "map-empty" }), head = h("div", { class: "session" }), list = h("ol", { class: "timing" });
  let picked = null, mapFor = null, on = false, last = null, trying = 0;
  const pick = id => { if (id != null && picked === id) shut = true; choose(picked === id ? null : id); };
  mark = id => { picked = id; map.selected = id; if (last) show(last); };
  const map = new TrackMap(canvas, pick), starter = h("div");
  let asked = 0, shown = "";

  /** Off: a way to start it, for whoever knows the password of the game. */
  function power(d) {
    const now = d.running || !site.start ? "" : d.starting || Date.now() - asked < 45000 ? "wait" : "form";
    if (now === shown) return;
    shown = now;
    if (!now) return starter.replaceChildren();
    if (now === "wait") return starter.replaceChildren(h("section", { class: "panel codebox", role: "status" }, h("strong", {}, T("The server is starting…")), h("p", { class: "muted" }, T("It takes about half a minute. This page shows when it is ready."))));
    const word = h("input", { type: "password", id: "start-word", required: true, maxLength: 200, autocomplete: "current-password" }), err = h("p", { class: "error", role: "alert" }), go = h("button", { class: "btn main", type: "submit" }, T("Start the server"));
    starter.replaceChildren(h("form", { class: "panel codebox", onsubmit: async e => {
      e.preventDefault();
      go.disabled = true; err.textContent = "";
      try {
        const r = await fetch("/api/start", { method: "POST", headers: { "Content-Type": "application/json", "X-Pitwall": "1" }, body: JSON.stringify({ password: word.value }) });
        if (r.ok) { asked = Date.now(); return power({ starting: true }); }
        err.textContent = T((await r.json()).error); word.select();
      } catch { err.textContent = T("No connection. Try again."); } finally { go.disabled = false; }
    } }, h("strong", {}, T("The server is off. Want to race?")), h("label", { htmlFor: "start-word" }, T("Password of the server, the same as in the game")), h("div", { class: "row" }, word, go), err,
      site.idle ? h("p", { class: "hint" }, T("It turns off by itself after {0} minutes without anybody.", site.idle)) : ""));
  }

  function show(d) {
    last = d; on = d.running;
    if (on) asked = 0;
    power(d);
    racingNow = d; drawVote();
    join.hidden = !on || !site.join;
    if (site.join) join.href = site.join;
    const cars = onTrack = d.cars || [], people = cars.filter(c => !c.bot).length, bots = cars.length - people;
    say(on ? "on" : "off", `${d.track} · ${d.class}`, on ? `${plural(people, T("person"), T("people"))}${bots ? ", " + plural(bots, "bot", "bots") : ""}${d.stopIn == null ? "" : " · " + T("stops in {0} min if nobody joins", Math.ceil(d.stopIn / 60))}` : d.starting ? T("The server is starting…") : T("The server is off"));
    if (!on) {
      mapFor = null; map.setTrack(null); list.replaceChildren(); head.replaceChildren(h("strong", {}, T("Nobody is racing now")));
      empty.textContent = T("The map appears by itself when the server is on.");
      return;
    }
    const own = me && !shut && card.el.hidden && cars.find(c => !c.bot && c.name === me);
    if (own) { picked = map.selected = own.id; choose(own.id, null, "", false); return; }
    // the driver of the dashboard came back in another slot, or after a change of track
    const back = card.id != null && !card.el.hidden && cars.find(c => c.name === card.name && c.id !== card.id);
    if (back && !cars.some(c => c.name === card.name && c.id === card.id)) { choose(back.id, null, "", false); return; }
    const s = d.session, w = d.weather, run = s.type === "Race", best = Math.min(...cars.map(c => c.best ?? Infinity));
    head.replaceChildren(h("strong", {}, SESSION[s.type] || s.name || ""), d.safetyCar ? h("span", { class: "sc" }, `Safety car · ${d.safetyCar} km/h`) : "",
      h("span", { class: "num" }, run && s.laps ? T("Lap {0} of {1}", Math.min((s.leaderLap || 0) + 1, s.laps), s.laps) : clock(Math.max(0, s.timeLeft ?? 0))),
      h("span", {}, [w.time, w.type && w.type !== "None" && sky(w.type), T("air {0}° · track {1}° · grip {2}%", Math.round(w.ambient), Math.round(w.road), Math.round(w.grip * 100))].filter(Boolean).join(" · ")));
    card.board(cars, [h("strong", {}, `${d.track} · ${d.class}`), h("span", {}, [SESSION[s.type] || s.name, run && s.laps ? T("Lap {0} of {1}", Math.min((s.leaderLap || 0) + 1, s.laps), s.laps) : clock(Math.max(0, s.timeLeft ?? 0)), d.safetyCar && "Safety car", w.time, T("track {0}°", Math.round(w.road))].filter(Boolean).join(" · "))]);
    list.replaceChildren(...(cars.length ? cars.map(c => h("li", { class: (c.bot ? "" : "person ") + (c.id === picked ? "on" : "") },
      h("button", { type: "button", onclick: () => pick(c.id), "aria-pressed": String(c.id === picked) }, h("b", {}, c.pos), h("span", { class: "who" }, c.name, !c.bot && c.name === me ? h("em", {}, T("you")) : "", h("small", {}, c.inPit ? T("In the pits") : c.car)),
        h("span", { class: "num laps" }, h("span", { class: c.best && c.best === best ? "best" : "" }, lap(c.best)), h("small", {}, run ? plural(c.laps, T("lap"), T("laps")) : T("last {0}", lap(c.last))))))) : [h("li", { class: "none" }, T("No cars on track yet."))]));
  }

  async function slow() {
    while (map === current) {
      if (!document.hidden) {
        try {
          const d = await get("live");
          show(d);
          if (d.running && mapFor !== d.key && Date.now() > trying) {
            trying = Date.now() + 4000;
            const t = await get("map").catch(() => null);
            if (t?.available) { mapFor = d.key; map.setTrack(t); empty.textContent = ""; } else { map.setTrack(null); empty.textContent = T("This track has no map, or it is still being prepared."); }
          }
        } catch (e) {
          if (e.message === "403") { return loadSite(); }
          on = false; say("off", T("No connection"), T("Trying again…"));
        }
      }
      await pause(1500);
    }
  }
  async function quick() {
    while (map === current) {
      const began = performance.now();
      if (on && mapFor && !document.hidden) try { map.setCars(await get("cars"), Math.max(200, performance.now() - began)); } catch { await pause(1500); }
      await pause(Math.max(50, 200 - (performance.now() - began)));
    }
  }
  watching = true; current = map;
  slow(); quick();
  stage = h("div", { class: "stage" }, canvas, empty); home = h("div", { class: "canvas" }, stage);
  return h("div", {}, starter, h("div", { class: "live" }, h("section", { class: "mapbox" }, h("div", { class: "maphead" }, head), home), h("section", { class: "board" }, list, h("p", { class: "hint" }, T("Press a driver, here or on the map, to see everything about them.")))));
}

// ---------------------------------------------------------------- the page

const live = h("div"), rest = h("div"), note = h("div"), racing = h("div", { class: "tabbed" }, live, card.el, note, people);

/** Two pages, the race and the downloads. The race stays alive behind the other one. */
function tabs() {
  const open = site.on && !site.shut, mods = open && site.downloads && location.hash === "#mods", votes = open && site.vote && location.hash === "#vote", league = open && site.league && location.hash === "#league", races = open && site.archive && onPast();
  const fresh = open && site.downloads && site.in ? site.items.filter(x => !have.has(stamp(x))).length : 0;
  const pages = open ? [["#race", T("Race"), !mods && !votes && !league && !races], site.vote && ["#vote", T("Vote"), votes], site.league && ["#league", T("Leaderboard"), league], site.archive && ["#races", T("Past races"), races], site.downloads && ["#mods", T("Mods to download"), mods]].filter(Boolean) : [];
  nav.hidden = pages.length < 2;
  nav.replaceChildren(...(pages.length > 1 ? pages.map(([href, label, on]) =>
    h("a", { href, "aria-current": on ? "page" : null }, label, href === "#mods" && fresh > 0 && h("span", { class: "mark", title: T("Missing on this device") }, fresh))) : []));
  racing.hidden = mods || votes || league || races; past.hidden = !races; voting.hidden = !votes; board.hidden = !league; rest.hidden = open && !mods;
  if (league) loadBoard();
  if (races) drawPast(); else { pastTurn++; pastKey = ""; closeRace(); past.replaceChildren(); }
  if (votes) { state = ""; drawVote(); loadVote(); }
}
addEventListener("hashchange", () => { if (site) { tabs(); scrollTo(0, 0); } });
document.addEventListener("visibilitychange", () => { if (!document.hidden && site) { loadBoard(); loadVote(); } });
function draw() {
  const name = site.title || "Pitwall";
  brand.textContent = document.title = name;
  if (!site.on || site.shut) {
    join.hidden = true; live.replaceChildren(); note.replaceChildren(); people.replaceChildren(); card.close(); watching = false; current?.destroy(); current = null;
    say("off", site.lost ? T("No connection") : site.shut ? T("Closed") : T("Closed for now"));
    tabs();
    return rest.replaceChildren(site.shut ? codeForm(T("Type the code you were given to come in.")) : h("p", { class: "lead" }, site.lost ? T("The page cannot reach the server right now. It tries again by itself.") : T("This page is turned off. Come back later.")));
  }
  if (!watching) live.replaceChildren(race());
  note.replaceChildren(...(site.note ? [h("section", { class: "panel note" }, site.note.split(/(https?:\/\/[^\s]+)/).map((x, i) => i % 2 ? h("a", { href: x, target: "_blank", rel: "noopener noreferrer" }, x) : x))] : []));
  rest.replaceChildren(downloads(site));
  tabs();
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
main.replaceChildren(racing, voting, board, past, rest);
loadSite();
