import { TrackMap } from "/map.js";
import pt from "/pt.js";
import { h, lap, clock, plural } from "/ui.js";
import { accentPicker, paint } from "/accent.js";
import { RaceView, raceList, unpack } from "/races.js";

// ---------------------------------------------------------------- language

/** The texts in the code are English. Another language is a file with the English text as key and {0}, {1}... for the parts that change. */
const LANGS = { en: "English", pt: "Português" };
let lang = "en";
try { lang = localStorage.getItem("pitwall-lang") || "en"; } catch { /* private window */ }
if (!LANGS[lang]) lang = "en";
const words = lang === "pt" ? pt : {};
document.documentElement.lang = lang;

const T = (text, ...parts) => (words[text] ?? text).replace(/\{(\d)\}/g, (all, i) => parts[i] ?? all);
document.title = T("Admin Pitwall");

const patterns = Object.keys(words).filter(k => /\{\d\}/.test(k)).sort((a, b) => b.length - a.length)
  .map(k => [k, new RegExp("^" + k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{\d\}/g, "(.+)") + "$", "s")]);
/** A finished sentence from the server, with names and numbers already in it. */
function said(text) {
  if (lang === "en" || !text) return text;
  if (words[text]) return words[text];
  for (const [key, re] of patterns) {
    const m = re.exec(text);
    if (m) return T(key, ...m.slice(1).map(said));
  }
  return text.includes(", ") ? text.split(", ").map(x => words[x] || x).join(", ") : text;
}

const langPicker = () => h("select", { class: "lang", "aria-label": "Language / Idioma", onchange: e => {
  try { localStorage.setItem("pitwall-lang", e.target.value); } catch { /* private window */ }
  location.reload();
} }, Object.entries(LANGS).map(([k, name]) => h("option", { value: k, selected: k === lang }, name)));

// ---------------------------------------------------------------- small helpers

const $ = s => document.querySelector(s);

class ApiError extends Error {}

async function api(path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json", "X-Pitwall": "1" }, body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(T("No connection to the page. Check that Tailscale is on."));
  }
  const d = await r.json().catch(() => ({ error: T("Unexpected reply.") }));
  if (r.status === 401) { start(); throw new ApiError(T("Your session ended. Sign in again.")); }
  if (!r.ok) throw new ApiError(said(d.error) || T("That did not work."));
  return d;
}

function toast(text, bad) {
  const el = h("div", { class: "toast" + (bad ? " bad" : "") }, text);
  $("#toasts").replaceChildren(el);
  setTimeout(() => el.remove(), bad ? 8000 : 4500);
}

/** Run something from a button: one click at a time, errors shown, message shown. */
async function act(btn, work) {
  if (btn) btn.disabled = true;
  try {
    const d = await work();
    if (d?.message) toast(said(d.message));
    return d ?? true;
  } catch (e) {
    toast(e instanceof ApiError ? e.message : T("Something went wrong on the page."), true);
    if (!(e instanceof ApiError)) console.error(e);
    return null;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function button(label, onclick, kind = "", props = {}) {
  const b = h("button", { type: "button", class: "btn " + kind, ...props }, label);
  b.addEventListener("click", () => onclick(b));
  return b;
}

function ask(title, text, yes, danger) {
  return new Promise(done => {
    const d = $("#dialog");
    d.replaceChildren(h("h2", {}, title), text && h("p", {}, text),
      h("div", { class: "row end" }, button(T("Cancel"), () => d.close("no")), button(yes, () => d.close("yes"), danger ? "danger" : "main")));
    d.onclose = () => done(d.returnValue === "yes");
    d.returnValue = "no";
    d.showModal();
  });
}

// ---------------------------------------------------------------- state

let view = null;          // the page shown: { leave(), live(data) }
let live = null;          // last answer of /api/live
let game = null;          // tracks and classes
let schema = null;
let timer = 0, polling = false, dirty = () => false;

/** The normal AssettoServer has no race bots and no safety car. */
const plain = () => !!schema?.plain;
/** The server that comes with the game: nothing about time and weather changes while it runs. */
const original = () => !!schema?.original;
const botsText = n => plain() && !n ? "" : plural(n, "bot", "bots");

const PAGES = [
  ["live", T("Live"), livePage], ["race", T("Race"), racePage], ["settings", T("Settings"), settingsPage], ["bots", "Bots", botsPage],
  ["classes", T("Classes"), classesPage], ["tracks", T("Tracks"), tracksPage], ["mods", "Mods", modsPage], ["past", T("Past races"), pastPage], ["friends", T("Public Pitwall"), friendsPage], ["advanced", T("Advanced"), advancedPage],
];

const titleOf = (list, key) => list?.find(x => x.key === key)?.title || key || "?";
const comboTitle = c => c ? `${titleOf(game?.tracks, c.track)} · ${titleOf(game?.classes, c.class)}` : "";
const carName = m => game?.carNames[m] || m;
const loadGame = async () => (game = await api("game"));

// ---------------------------------------------------------------- login

async function start() {
  clearTimeout(timer);
  view?.leave?.(); view = null;
  let s;
  try { s = await api("session"); } catch (e) { return loginScreen({ error: e.message }); }
  paint(s.accent);
  if (!s.in) return loginScreen(s);
  try { [schema] = await Promise.all([api("schema"), loadGame()]); } catch (e) { return loginScreen({ error: e.message }); }
  for (const g of [...schema.server, ...schema.bots, { fields: schema.traits }]) {
    if (g.title) g.title = T(g.title);
    for (const f of g.fields) {
      f.label = T(f.label); f.help = T(f.help || ""); f.unit = T(f.unit || "");
      f.options = f.options?.map(([v, l]) => [v, T(l)]);
    }
  }
  shell();
}

function loginScreen(s) {
  const pw = h("input", { type: "password", id: "pw", autocomplete: s.setup ? "new-password" : "current-password", required: true, maxLength: 200 });
  const again = s.setup && h("input", { type: "password", id: "pw2", autocomplete: "new-password", required: true });
  const err = h("p", { class: "error", role: "alert" }, s.error || "");
  const go = h("button", { class: "btn main wide", type: "submit" }, s.setup ? T("Create password") : T("Sign in"));
  const form = h("form", {
    class: "login", onsubmit: async e => {
      e.preventDefault();
      if (again && pw.value !== again.value) { err.textContent = T("The two passwords are not the same."); return; }
      go.disabled = true;
      try { await api(s.setup ? "setup" : "login", { password: pw.value }); await start(); } catch (x) { err.textContent = x.message; go.disabled = false; pw.select(); }
    },
  }, h("div", { class: "brand big" }, T("Admin Pitwall")),
    s.setup === undefined ? [err, button(T("Try again"), start, "main wide")]
      : s.setup && !s.setupOpen ? h("p", {}, T("For safety, the password can only be created in the first hour after the app starts. Restart the Pitwall app and come back here."))
        : [s.setup && h("p", {}, T("First time here. Create the password for this page. It can be anything you like.")),
          h("label", { htmlFor: "pw" }, "Password"), pw, again && [h("label", { htmlFor: "pw2" }, T("Repeat the password")), again], err, go]);
  $("#root").replaceChildren(h("main", { class: "center" }, form, langPicker()));
  if (s.setup !== undefined) pw.focus();
}

// ---------------------------------------------------------------- frame

function shell() {
  const nav = h("nav", { "aria-label": T("Pages") }, PAGES.filter(p => p[0] !== "bots" || !plain()).map(([id, label]) => h("a", { href: "#" + id, id: "nav-" + id }, label)));
  $("#root").replaceChildren(
    h("header", { class: "top" }, h("a", { class: "brand", href: "#live" }, T("Admin Pitwall"), h("small", { title: T("Installed version") }, schema.version)), h("div", { id: "status", class: "status" }, T("Connecting…")), h("div", { id: "power", class: "row" }), h("div", { class: "row looks" }, accentPicker(T, name => api("accent", { name }).catch(e => toast(e.message, true))), langPicker())),
    nav, h("div", { id: "pending" }), h("div", { id: "ballot" }), h("main", { id: "page" }));
  onhashchange = show;
  show();
  poll();
}

let shown = "";
async function show() {
  const id = PAGES.some(p => p[0] === location.hash.slice(1) && $("#nav-" + p[0])) ? location.hash.slice(1) : "live";
  if (shown && id !== shown && dirty()) {
    if (!await ask(T("Leave without saving?"), T("You have unsaved changes on this page."), T("Leave without saving"), true)) {
      history.replaceState(null, "", "#" + shown);
      return;
    }
  }
  dirty = () => false;
  view?.leave?.(); view = null; shown = id;
  for (const [p] of PAGES) $("#nav-" + p)?.toggleAttribute("aria-current", p === id);
  $("#nav-" + id)?.scrollIntoView({ block: "nearest", inline: "center" });
  const page = $("#page");
  page.replaceChildren(h("p", { class: "muted" }, T("Loading…")));
  try {
    const v = await PAGES.find(p => p[0] === id)[2](page);
    if (shown !== id) return v?.leave?.();
    view = v;
    if (live) view?.live?.(live);
  } catch (e) {
    page.replaceChildren(h("p", { class: "error" }, e.message), button(T("Try again"), show));
    if (!(e instanceof ApiError)) console.error(e);
  }
  scrollTo(0, 0);
}

async function poll() {
  clearTimeout(timer);
  if (polling) return;
  polling = true;
  try {
    if (!document.hidden) {
      const d = await api("live");
      const before = live?.current;
      live = d;
      if (before && (before.track !== d.current.track || before.class !== d.current.class)) await loadGame();
      if ($("#status")) { drawStatus(d); view?.live?.(d); }
    }
  } catch (e) {
    if ($("#status")) $("#status").replaceChildren(h("span", { class: "dot off" }), e.message);
  } finally {
    polling = false;
    if ($("#status")) timer = setTimeout(poll, shown === "live" ? 1000 : 3500);
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && $("#status")) poll(); });

let powerKey = "";
function drawStatus(d) {
  const on = d.docker.running, ready = !!d.state, cars = d.state?.cars || [];
  const people = cars.filter(c => !c.bot).length, bots = cars.length - people;
  $("#status").replaceChildren(h("span", { class: "dot " + (ready ? "on" : on ? "wait" : "off") }),
    h("span", {}, h("strong", {}, ready ? comboTitle(d.current) : on ? T("Starting…") : d.problem && !d.docker.found ? T("No control over Docker") : T("Off")),
      h("small", {}, ready ? `${[plural(people, T("person"), T("people")), botsText(bots)].filter(Boolean).join(", ")}${d.stopIn == null ? "" : " · " + T("stops in {0} min if nobody joins", Math.ceil(d.stopIn / 60))}` : said(d.problem) || (on ? T("It usually takes a few seconds") : T("Starts in {0}", comboTitle(d.current))))));
  const key = `${on}|${!!$("#power")?.children.length}`;
  if (key !== powerKey || !$("#power").children.length) {
    $("#power").replaceChildren(...(on
      ? [button(T("Restart"), b => power(b, "restart")), button(T("Stop"), b => power(b, "stop"), "danger")]
      : [button(T("Start"), b => power(b, "start"), "main")]));
    powerKey = `${on}|true`;
  }
  const p = $("#pending"), why = !on ? "" : d.deaf ? T("The server does not tell Pitwall where the cars are. A restart from here should fix it. If it does not, both containers have to be in the same Docker network.") : d.pending ? T("Some saved changes only apply after a restart.") : "";
  if (p.dataset.now !== why) {
    p.dataset.now = why;
    p.replaceChildren(...(why ? [h("div", { class: "notice" }, h("span", {}, why), button(T("Restart now"), b => power(b, "restart"), "main"))] : []));
  }
  const v = d.vote && (d.vote.next || d.vote.kinds.length) ? d.vote : null, b = $("#ballot"), votes = v && (v.next ? T("Next: {0}", v.next) : v.kinds.map(k => `${k.id === "any" ? T("Surprise") : k.id === "stay" ? T("Stay on this one") : T(k.id)} ${k.votes}`).join(", "));
  if (!v) b.replaceChildren();
  else if (b.dataset.now !== votes || !b.children.length) {
    b.dataset.now = votes;
    b.replaceChildren(h("div", { class: "notice" }, h("span", {}, v.next ? votes : T("Votes for the next race: {0}", votes)), !v.next && button(T("Clear the votes"), x => act(x, () => api("vote-cancel", {})))));
  }
}

async function power(btn, action) {
  const people = (live?.state?.cars || []).filter(c => !c.bot).length;
  if (action !== "start" && people &&
    !await ask(action === "stop" ? T("Stop the server?") : T("Restart the server?"), plural(people, T("person is connected and will be dropped."), T("people are connected and will be dropped.")), action === "stop" ? T("Stop") : T("Restart"), true)) return;
  await act(btn, () => api("power", { action }));
  poll();
}

// ---------------------------------------------------------------- live

const SESSION = { Practice: T("Practice"), Qualifying: T("Qualifying"), Race: T("Race"), Booking: T("Booking") };
const SKY = {
  None: T("Default sky"),
  Clear: T("Clear"), FewClouds: T("Few clouds"), ScatteredClouds: T("Scattered clouds"), BrokenClouds: T("Broken clouds"), OvercastClouds: T("Overcast"), Fog: T("Fog"), Mist: T("Mist"),
  LightDrizzle: T("Light drizzle"), Drizzle: T("Drizzle"), HeavyDrizzle: T("Heavy drizzle"), LightRain: T("Light rain"), Rain: T("Rain"), HeavyRain: T("Heavy rain"), LightThunderstorm: T("Light thunderstorm"), Thunderstorm: T("Thunderstorm"),
  HeavyThunderstorm: T("Heavy thunderstorm"), LightSnow: T("Light snow"), Snow: T("Snow"), HeavySnow: T("Heavy snow"), LightSleet: T("Light sleet"), Sleet: T("Sleet"), HeavySleet: T("Heavy sleet"),
  Smoke: T("Smoke"), Haze: T("Haze"), Sand: T("Sand"), Dust: T("Dust"), Squalls: T("Squalls"), Tornado: "Tornado", Hurricane: T("Hurricane"), Cold: T("Cold"), Hot: T("Hot"), Windy: T("Windy"), Hail: T("Hail"),
};

async function livePage(page) {
  const canvas = h("canvas", { role: "img", "aria-label": T("Track map with the position of the cars") });
  const empty = h("p", { class: "map-empty" });
  const session = h("div", { class: "session" }), list = h("ol", { class: "timing" }), side = h("div", { class: "carbox" });
  let picked = null, mapFor = null, trying = 0, shownCar = null, weatherReady = false;
  const pick = id => { picked = picked === id ? null : id; map.selected = picked; shownCar = null; if (live) view?.live?.(live); };
  const map = new TrackMap(canvas, pick);

  // The map is drawn at the chosen rate. The positions come on their own, 5 times a second: the way between two is worked out.
  const FPS = [10, 20, 30, 60];
  let left = false, ticker = 0;
  try { map.fps = FPS.find(r => r === Number(localStorage.getItem("pitwall-map-fps"))) || 60; } catch { /* private window */ }
  const speed = h("select", { id: "fps", onchange: () => {
    map.fps = Number(speed.value);
    try { localStorage.setItem("pitwall-map-fps", map.fps); } catch { /* private window */ }
  } }, FPS.map(r => h("option", { value: r, selected: r === map.fps }, `${r} fps`)));
  async function tick() {
    while (!left) {
      const began = performance.now();
      let wait = 200;
      if (document.hidden || !mapFor || !live?.state) wait = 500;
      else {
        try {
          const cars = await api("cars_now");
          if (left) return;
          if (mapFor) map.setCars(cars, Math.max(wait, performance.now() - began));
        } catch { wait = 2000; }
      }
      await new Promise(done => { ticker = setTimeout(done, Math.max(0, wait - (performance.now() - began))); });
    }
  }

  const send = (label, body, kind) => button(label, b => act(b, () => api("action", body())), kind);
  const time = h("input", { type: "time", id: "tod", value: "14:00" });
  const sky = h("select", { id: "sky" }, h("option", { value: "" }, T("With the server running")));
  const rain = h("input", { type: "range", id: "rain", min: 0, max: 100, step: 5, value: 0 });
  const chat = h("input", { type: "text", id: "chat", maxLength: 200, placeholder: T("Message to everyone") });
  let scOut = 0;
  const scSpeed = h("input", { type: "number", id: "sc", min: 31, max: 299, value: 100 });
  const scButton = button(T("Send out"), async b => {
    if (!scOut && !scSpeed.reportValidity()) return;
    await act(b, () => api("action", { action: "safetycar", on: !scOut, a: scSpeed.value })); poll();
  });
  const controls = h("section", { class: "panel controls" }, h("h2", {}, T("Quick controls")),
    h("div", { class: "row" }, send(T("Next session"), () => ({ action: "next" })), send(T("Restart session"), () => ({ action: "restart" }))),
    h("div", { class: "quick" },
      !plain() && [h("label", { htmlFor: "sc" }, T("Safety car (km/h)")), scSpeed, scButton],
      !original() && [h("label", { htmlFor: "tod" }, T("Time on track")), time, send(T("Change"), () => ({ action: "time", text: time.value })),
      h("label", { htmlFor: "sky" }, T("Sky")), sky, send(T("Change"), () => ({ action: "cspweather", text: sky.value, a: 30 })),
      h("label", { htmlFor: "rain" }, T("Rain")), rain, send(T("Change"), () => ({ action: "rain", a: rain.value / 100, b: rain.value / 100, c: rain.value / 150 }))],
      h("label", { htmlFor: "chat" }, "Chat"), chat, button(T("Send"), async b => { if (await act(b, () => api("action", { action: "chat", text: chat.value }))) chat.value = ""; })),
    !plain() && h("p", { class: "hint" }, T("Safety car: no car appears on track. The bots drop to that speed and stop overtaking, in any session, until you call it in.")),
    !original() && h("p", { class: "hint" }, T("This changes at once and is lost when the server restarts. To keep it, use Settings.")));

  page.replaceChildren(h("div", { class: "live" }, h("section", { class: "mapbox" }, h("div", { class: "maphead" }, session, h("div", { class: "fps" }, h("label", { htmlFor: "fps" }, T("Map")), speed)), h("div", { class: "canvas" }, canvas, empty)), h("section", { class: "board" }, side, list)), controls);

  function carBox(c, bot) {
    const key = `${c.id}|${c.bot}`;
    const facts = side.querySelector(".facts");
    const rows = c.bot && bot
      ? [[T("Speed"), `${c.speed} km/h`], [T("Last"), lap(c.last)], [T("Best"), lap(c.best)], [T("Fuel"), `${bot.fuel} l`], [T("Tyres"), `${bot.compound || ""} ${bot.tyres}%`], [T("Damage"), `${bot.damage}%`]]
      : [[T("Speed"), `${c.speed} km/h`], [T("Last"), lap(c.last)], [T("Best"), lap(c.best)], ...(plain() ? [] : [["Ping", c.ping != null ? `${c.ping} ms` : "–"]])];
    const fill = () => rows.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)));
    if (shownCar === key && facts) return facts.replaceChildren(...fill());
    shownCar = key;
    const level = bot && h("input", { type: "number", id: "b-l", min: 50, max: 110, step: 1, value: Math.round(bot.strength) });
    const aggr = bot && h("input", { type: "number", id: "b-a", min: 0, max: 100, step: 5, value: bot.aggression });
    const kind = bot && h("select", { id: "b-p" }, (live.bots?.ai?.personalities || []).map(p => h("option", { value: p, selected: p === bot.personality }, p)));
    side.replaceChildren(h("div", { class: "panel" }, h("div", { class: "row spread" }, h("h2", {}, c.name), button(T("Close"), () => pick(null), "quiet")), h("p", { class: "muted" }, carName(c.model)),
      h("dl", { class: "facts" }, fill()),
      bot ? [h("div", { class: "quick two" }, h("label", { htmlFor: "b-l" }, T("Strength (%)")), level, h("label", { htmlFor: "b-a" }, T("Aggression (%)")), aggr, h("label", { htmlFor: "b-p" }, T("Personality")), kind),
        h("div", { class: "row" }, button(T("Apply"), b => act(b, () => api("bot", { id: c.id, strength: level.value, aggression: aggr.value, personality: kind.value })), "main"),
          button(T("Call to the pits"), b => act(b, () => api("bot", { id: c.id, pit: true }))))]
        : h("div", { class: "row" }, button(T("Kick"), async b => { if (await ask(T("Kick {0}?", c.name), T("They can join again afterwards."), T("Kick"), true)) act(b, () => api("action", { action: "kick", id: c.id })); }, "danger"),
          c.guid && button(T("Block"), async b => { if (await ask(T("Block {0}?", c.name), T("They leave now and cannot join again, until you unblock them on the Advanced page."), T("Block"), true)) act(b, () => api("block", { id: c.guid })); }, "danger"))));
  }

  tick();
  return {
    leave: () => { left = true; clearTimeout(ticker); map.destroy(); },
    async live(d) {
      const s = d.state, cars = s?.cars || [];
      controls.toggleAttribute("inert", !s);
      if (!s) {
        mapFor = null; map.setTrack(null); list.replaceChildren(); side.replaceChildren(); shownCar = null; weatherReady = false;
        session.replaceChildren(h("strong", {}, comboTitle(d.current)));
        empty.textContent = d.docker.running ? T("The map appears once the server has started.") : T("Start the server to see the track live.");
        return;
      }
      if (mapFor !== s.track && Date.now() > trying) {
        trying = Date.now() + 4000;
        const t = await api("map").catch(() => null);
        if (t?.available) { mapFor = s.track; map.setTrack(t); empty.textContent = ""; } else {
          map.setTrack(null);
          empty.textContent = game?.tracks.find(x => x.key === d.current.track)?.ai === false ? T("This track has no AI line, so there is no map.") : T("Preparing the map…");
        }
      }
      if (!weatherReady && !original()) {
        weatherReady = true;
        api("weather").then(types => sky.replaceChildren(...types.map(t => h("option", { value: t, selected: t === s.weather.type }, SKY[t] || t)))).catch(() => { weatherReady = false; });
        time.value = s.weather.time; rain.value = Math.round(s.weather.rain * 100);
      }
      if (!map.cars.size) map.setCars(cars);
      const race = s.session.type === "Race", w = s.weather;
      scOut = d.safetyCar;
      scButton.textContent = scOut ? T("Call in") : T("Send out");
      scSpeed.disabled = !!scOut;
      if (scOut) scSpeed.value = scOut;
      session.replaceChildren(h("strong", {}, SESSION[s.session.type] || s.session.name), scOut ? h("span", { class: "sc" }, `Safety car · ${scOut} km/h`) : "",
        h("span", { class: "num" }, race && s.session.laps ? T("Lap {0} of {1}", Math.min(s.session.leaderLap + 1, s.session.laps), s.session.laps) : clock(Math.max(0, s.session.timeLeft ?? 0))),
        h("span", {}, `${w.time} · ${SKY[w.type] || w.type} · ` + T("air {0}° · track {1}° · grip {2}%", Math.round(w.ambient), Math.round(w.road), (w.grip * 100).toFixed(0))));
      const best = Math.min(...cars.map(c => c.best ?? Infinity));
      list.replaceChildren(...(cars.length ? cars.map(c => h("li", { class: (c.bot ? "" : "person ") + (c.id === picked ? "on" : "") },
        h("button", { type: "button", onclick: () => pick(c.id), "aria-pressed": String(c.id === picked) }, h("b", {}, c.pos), h("span", { class: "who" }, c.name, h("small", {}, c.inPit ? T("In the pits") : carName(c.model))),
          h("span", { class: "num" + (!race && c.best && c.best === best ? " best" : "") }, race ? plural(c.laps, T("lap"), T("laps")) : lap(c.best))))) : [h("li", { class: "none" }, T("No cars on track yet."))]));
      const sel = cars.find(c => c.id === picked);
      if (sel) carBox(sel, d.bots?.bots?.[sel.id]); else { side.replaceChildren(); shownCar = null; }
    },
  };
}

// ---------------------------------------------------------------- race: track and class

function filterBox(label, id, onfilter) {
  return h("input", { type: "search", id, "aria-label": label, placeholder: label, oninput: e => onfilter(e.target.value.trim().toLowerCase()) });
}
const fold = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

async function racePage(page) {
  await loadGame();
  let track = game.current.track, cls = game.current.class, qt = "", qc = "";
  const tl = h("div", { class: "options", role: "radiogroup", "aria-label": T("Track") }), cl = h("div", { class: "options", role: "radiogroup", "aria-label": T("Class") });
  const sum = h("div", { class: "savebar always" }), ready = h("div", { class: "chips" }), kinds = h("div", { class: "groups", role: "group", "aria-label": T("Groups of saved races") });
  const groupOf = r => game.classes.find(c => c.key === r.split("+")[1])?.group || "Other";
  let group = game.races.includes(`${track}+${cls}`) ? groupOf(`${track}+${cls}`) : "";
  const rules = rulesBox(() => { summary(); }), about = h("summary"), box = h("details", { class: "panel rulesof", open: true }, about, h("p", { class: "hint" }, T("Change what you like for this race. Then change without saving, save it in the class, or make a new class out of it.")), rules.root);
  // the cars of this race: those of the class, less the ones taken out, plus others
  let line = null, qcar = "";
  const own = () => { const c = game.classes.find(c => c.key === cls); return { models: c?.models || [], people: c?.people ?? 1, bots: c?.bots ?? 0 }; };
  const same = (a, b) => JSON.stringify([a.models, a.people, a.bots]) === JSON.stringify([b.models, b.people, b.bots]);
  const setCars = l => { line = l ? { models: [...l.models], people: l.people, bots: l.bots } : { ...own(), models: [...own().models] }; shown = [...new Set([...own().models, ...line.models])]; drawCars(); };
  const cars = () => same(line, own()) ? null : line;
  let shown = [];
  const aboutCars = h("summary"), carList = h("div", { class: "options cars" }), found = h("div", { class: "chips" }), forPeople = h("p", { class: "hint" });
  const slotsP = h("input", { type: "number", id: "r-p", min: 1, max: 60 }), slotsB = h("input", { type: "number", id: "r-b", min: 0, max: 60 });
  slotsP.oninput = () => { line.people = slotsP.valueAsNumber || 0; carLine(); summary(); };
  slotsB.oninput = () => { line.bots = slotsB.valueAsNumber || 0; carLine(); summary(); };
  /** Everybody gets the car of their slot, so say which ones there are. */
  function carLine() {
    const n = {};
    for (let i = 0; i < Math.min(line.people, 60) && line.models.length; i++) { const m = line.models[i % line.models.length]; n[m] = (n[m] || 0) + 1; }
    const left = line.models.filter(m => !n[m]).map(carName);
    forPeople.replaceChildren(T("To drive: {0}.", Object.entries(n).map(([m, x]) => carName(m) + (x > 1 ? ` ×${x}` : "")).join(", ") || "–"), left.length && line.bots > 0 ? " " + T("Only for the bots: {0}. To have them to drive too, add slots for people.", left.join(", ")) : "");
  }
  function drawCars() {
    slotsP.value = line.people; slotsB.value = line.bots;
    carList.replaceChildren(...shown.map(m => h("label", { class: "option" }, h("input", { type: "checkbox", checked: line.models.includes(m), onchange: e => { line.models = shown.filter(x => x === m ? e.target.checked : line.models.includes(x)); carLine(); summary(); } }), h("span", {}, h("strong", {}, carName(m)), !own().models.includes(m) && h("small", {}, T("Not in the class"))))));
    carLine(); drawFound();
  }
  function drawFound() {
    const hits = qcar ? Object.entries(game.carNames).filter(([m, name]) => !shown.includes(m) && fold(`${name} ${m}`).includes(fold(qcar))).sort((a, b) => a[1].localeCompare(b[1])) : [];
    found.replaceChildren(...hits.slice(0, 12).map(([m, name]) => button("+ " + name, () => { shown.push(m); line.models = [...line.models, m]; qcar = $("#rc").value = ""; drawCars(); summary(); $("#rc").focus(); }, "chip")), qcar && !hits.length ? h("p", { class: "muted" }, T("No other car with that name.")) : "", hits.length > 12 ? h("p", { class: "muted" }, T("{0} more. Write more of the name.", hits.length - 12)) : "");
  }
  const carBox = h("details", { class: "panel rulesof", open: true }, aboutCars, h("p", { class: "hint" }, T("Untick the cars you do not want in this race, or add others.")), carList, h("div", { class: "addcar" }, filterBox(T("Add another car"), "rc", v => { qcar = v; drawFound(); }), found),
    h("div", { class: "slots" }, h("label", {}, T("Slots for people"), slotsP), !plain() && h("label", {}, T("Slots for bots"), slotsB)), forPeople);
  const count = () => rules.count() + (cars() ? 1 : 0);
  const onNow = () => { const o = game.current.onceCars; return o ? same(line, o) : !cars(); };
  const running = () => onNow() && track === game.current.track && cls === game.current.class && JSON.stringify(Object.entries(rules.changes()).sort()) === JSON.stringify(Object.entries(game.current.once || {}).sort());  // these changes are what is on now
  dirty = () => count() > 0 && !running();
  const reload = keep => rules.load(track, cls, keep).catch(e => toast(e.message, true));
  const find = () => { const c = game.classes.find(c => c.key === cls); return [game.tracks.find(t => t.key === track), c && { ...c, ...line, missing: c.missing.filter(m => line.models.includes(m)) }]; };
  const problem = () => {
    const [t, c] = find();
    if (!t || !c) return T("Pick a track and a class.");
    if (!t.installed) return T("The files of this track are missing on the server.");
    if (!c.models.length) return T("Pick at least one car.");
    if (!(c.people >= 1) || c.people + c.bots > 60) return T("From 1 slot for people, up to 60 slots in total.");
    if (c.missing.length) return T("Cars of this class are missing on the server: {0}", c.missing.join(", "));
    if (c.bots && !t.ai && !plain()) return T("This track has no AI line. Pick a class without bots.");
    return "";
  };
  const option = (group, item, on, small, choose) => h("label", { class: "option" }, h("input", { type: "radio", name: group, checked: on, onchange: () => { const was = cls; choose(item.key); if (cls !== was) setCars(); summary(); reload(true); } }), h("span", {}, h("strong", {}, item.title), h("small", {}, small)));
  const drawT = () => tl.replaceChildren(...game.tracks.filter(t => fold(t.title + " " + t.country + " " + t.key).includes(fold(qt))).map(t =>
    option("track", t, t.key === track, [t.country, t.boxes && T("{0} pit boxes", t.boxes), !t.ai && !plain() && T("no bots")].filter(Boolean).join(" · "), k => (track = k))));
  const drawC = () => cl.replaceChildren(...game.classes.filter(c => fold(c.title + " " + c.description + " " + c.key).includes(fold(qc))).map(c =>
    option("class", c, c.key === cls, `${[plural(c.people, T("slot"), T("slots")), botsText(c.bots)].filter(Boolean).join(", ")}${c.description ? " · " + c.description : ""}`, k => (cls = k))));
  const drawR = () => {
    const rank = g => (game.groups.indexOf(g) + 1 || 99), count = new Map();
    for (const r of game.races) count.set(groupOf(r), (count.get(groupOf(r)) || 0) + 1);
    if (!count.has(group)) group = "";
    const pick = (g, name, n) => h("button", { type: "button", class: "btn", "aria-pressed": String(g === group), onclick: () => { group = g; drawR(); kinds.querySelector("[aria-pressed=true]").focus(); } }, name, h("small", {}, n));
    kinds.replaceChildren(...(count.size > 1 ? [pick("", T("All"), game.races.length), ...[...count].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b)).map(([g, n]) => pick(g, T(g), n))] : []));
    const shown = game.races.filter(r => !group || groupOf(r) === group).map(r => [r, titleOf(game.classes, r.split("+")[1]), titleOf(game.tracks, r.split("+")[0])])
      .sort((a, b) => rank(groupOf(a[0])) - rank(groupOf(b[0])) || a[1].localeCompare(b[1]) || a[2].localeCompare(b[2]));
    ready.replaceChildren(...(shown.length ? shown.map(([r]) => {
    const [t, c] = r.split("+");
    return button(`${titleOf(game.tracks, t)} · ${titleOf(game.classes, c)}`, () => { track = t; cls = c; setCars(); drawT(); drawC(); summary(); reload(true); sum.scrollIntoView({ block: "end" }); }, "chip");
    }) : [h("p", { class: "muted" }, T("None saved yet. Pick a track and a class and press Save race."))]));
  };
  async function keepRules(b) {
    if (!rules.ok()) return false;
    const c = game.classes.find(c => c.key === cls), values = rules.changes();
    const r = await act(b, () => cars() ? api("class", { key: cls, title: c.title, description: c.description, ...line, track, values }) : api("settings", { scope: "class", key: cls, track, values }));
    if (r) { await loadGame(); setCars(); drawC(); await reload(false); poll(); }
    return !!r;
  }
  async function newRules(b) {
    if (!rules.ok()) return false;
    const name = await askName(T("New class"), T("It starts with the cars and rules of {0}, and your changes.", titleOf(game.classes, cls)), T("{0} (copy)", titleOf(game.classes, cls)), T("Create"));
    if (!name) return false;
    const r = await act(b?.isConnected ? b : null, () => api("class-copy", { key: cls, title: name, track, values: rules.changes(), cars: cars() }));
    if (!r) return false;
    await loadGame(); cls = r.key; setCars(); qc = ""; if ($("#fc")) $("#fc").value = "";
    drawC(); drawR(); await reload(false); cl.querySelector("input:checked")?.closest("label").scrollIntoView({ block: "nearest" });
    return true;
  }
  /** Changing now with changed rules: they have to live somewhere. */
  function saveHow() {
    return new Promise(done => {
      const d = $("#dialog"), title = titleOf(game.classes, cls);
      d.replaceChildren(h("h2", {}, T("Where do these rules go?")), h("p", {}, T("In {0} they count every time you race it. A new class leaves {0} as it was.", title)),
        h("div", { class: "row end" }, button(T("Cancel"), () => d.close("")), button(T("New class with this"), () => d.close("new")), button(T("Save in {0}", title), () => d.close("here"), "main")));
      d.onclose = () => done(d.returnValue);
      d.returnValue = "";
      d.showModal();
    });
  }
  function summary() {
    const p = problem(), saved = game.races.includes(`${track}+${cls}`), [t, c] = find();
    const boxes = t?.boxes && c && c.people + c.bots > t.boxes ? plain() ? T("The track only has {0} pit boxes.", t.boxes) : T("The track only has {0} pit boxes, so fewer bots will join.", t.boxes) : "";
    const n = count();
    aboutCars.replaceChildren(T("Cars of {0}", c?.title || "?"), h("span", { class: "tag" }, cars() ? T("changed") : plural(line.models.length, T("car"), T("cars"))));
    about.replaceChildren(T("Rules of {0}", c?.title || "?"), rules.count() ? h("span", { class: "tag" }, plural(rules.count(), T("unsaved change"), T("unsaved changes"))) : "");
    sum.replaceChildren(h("span", {}, h("strong", {}, comboTitle({ track, class: cls })), (p || boxes) && h("small", { class: p ? "error" : "" }, p || boxes), n > 0 && h("small", {}, running() ? T("The race on now runs with these changes. They are not saved.") : plural(n, T("unsaved change"), T("unsaved changes")))),
      h("div", { class: "row" }, n > 0 && button(T("Undo changes"), () => { setCars(); reload(false); }, "quiet"), n > 0 && c && button(T("Save in {0}", c.title), keepRules), n > 0 && c && button(T("New class with this"), newRules), !n && button(saved ? T("Remove from saved") : T("Save race"), async b => { if (await act(b, () => api("race", { track, class: cls, keep: !saved }))) { await loadGame(); if (!saved) group = groupOf(`${track}+${cls}`); drawR(); summary(); } }, "", { disabled: !saved && !!p }),
        n > 0 && button(T("Save and change now"), b => go(b, true), "", { disabled: !!p }),
        button(n > 0 ? T("Change without saving") : T("Change now"), b => go(b, false), "main", { disabled: !!p })));
  }
  async function go(b, save) {
          let again = false;
          if (!rules.ok()) return;
          if (save && count()) {
            const how = await saveHow();
            if (!how || !await (how === "new" ? newRules(b) : keepRules(b))) return;
            again = true;
          }
          const n = (live?.state?.cars || []).filter(x => !x.bot).length;
          if (n && !await ask(T("Change the race now?"), plural(n, T("person has to join the server again."), T("people have to join the server again.")), T("Change now"), true)) return;
          const values = rules.changes(), other = cars();  // without saving, they count for this race only
          if (await act(b?.isConnected ? b : null, () => api("change", { track, class: cls, again, values, cars: other }))) { game.current = { track, class: cls, once: values, onceCars: other && { ...other, models: [...other.models] } }; summary(); }
          poll();
  }
  setCars(game.current.onceCars); drawT(); drawC(); drawR(); summary(); reload(false).then(() => rules.set(game.current.once || {}));
  page.replaceChildren(h("h1", {}, T("Race")), h("section", {}, h("h2", {}, T("Saved races")), kinds, ready),
    h("div", { class: "pair" }, h("section", {}, h("h2", {}, T("Track")), filterBox(T("Search tracks"), "ft", q => { qt = q; drawT(); }), tl),
      h("section", {}, h("h2", {}, T("Class")), filterBox(T("Search classes"), "fc", q => { qc = q; drawC(); }), cl)), carBox, box, sum);
  for (const box of [tl, cl]) { const on = box.querySelector("input:checked"); if (on) box.scrollTop = on.closest("label").offsetTop - box.offsetTop - 60; }
}

// ---------------------------------------------------------------- forms for settings and bots

/** One setting. get() gives the value to save; undefined means unchanged. */
function field(f, value, opts, changed) {
  const id = "f-" + (f.section || "") + f.key;
  let input, first = value, cleared = false;
  const onoff = opts.quick && f.type === "pick" && f.options.length === 2 && f.options[1][0] === "1", percent = opts.quick && f.type === "int" && f.unit === "%" && f.min === 0;
  if (f.type === "bool" || onoff) input = h("input", { type: "checkbox", class: "switch", role: "switch", id, checked: value === true || value === "1" });
  else if (f.type === "pick") {
    const known = value != null && f.options.some(o => o[0] === String(value));
    input = h("select", { id }, !known && h("option", { value: "" }, value ? T("Other: {0}", value) : opts.empty || T("Not set")), f.options.map(([v, l]) => h("option", { value: v }, l)));
    input.value = known ? String(value) : "";
  } else if (f.type === "secret") input = h("input", { type: "password", id, autocomplete: "new-password", placeholder: value ? T("Set. Type to change it") : opts.empty || T("No password") });
  else if (f.type === "long" || f.type === "names") {
    value = first = f.type === "names" ? value.join("\n") : value;
    input = h("textarea", { id, rows: 5, value: value ?? "", maxLength: f.max, spellcheck: false });
  } else if (f.type === "clock") input = h("input", { type: "time", id, value: value ?? "" });
  else if (f.type === "text") input = h("input", { type: "text", id, value: value ?? "", placeholder: opts.empty || "", maxLength: 200 });
  else input = h("input", { type: "number", id, min: f.min, max: f.max, step: f.type === "int" ? 1 : "any", value: value ?? "", placeholder: opts.empty || T("Not set"), inputMode: "decimal" });
  const read = () => onoff ? (input.checked ? "1" : "0") : f.type === "bool" ? input.checked : input.value;
  if (f.type === "secret") first = "";
  const initial = onoff ? (value === "1" ? "1" : "0") : f.type === "bool" ? value === true : String(f.type === "secret" ? "" : first ?? "");
  const mayBeEmpty = ["text", "long", "names"].includes(f.type) ? !f.required : f.type === "pick" && f.options.some(o => o[0] === "");
  const isChanged = () => cleared ? opts.canClear : (f.type === "bool" ? read() !== initial : read() !== initial && (read() !== "" || mayBeEmpty));
  const quick = percent && h("input", { type: "checkbox", class: "switch", role: "switch", "aria-label": f.label, checked: Number(value) > 0, onchange: () => { input.value = quick.checked ? Number(value) || 100 : 0; update(); } });
  const reset = opts.canClear && value != null && button(T("Use the base value"), () => { cleared = !cleared; input.disabled = cleared; reset.textContent = cleared ? T("Keep this one") : T("Use the base value"); update(); }, "quiet");
  const row = h("div", { class: "field" + (f.type === "bool" || onoff ? " bool" : input.localName === "textarea" ? " long" : "") }, h("div", { class: "about" }, h("label", { htmlFor: id }, f.label), opts.quick ? (opts.tag || reset) && h("div", { class: "own" }, opts.tag && h("span", { class: "tag" }, opts.tag), reset) : opts.tag && h("span", { class: "tag" }, opts.tag), f.help && h("small", {}, f.help), opts.note), h("div", { class: "input" }, quick, input, f.unit && h("span", { class: "unit" }, f.unit), opts.extra, !opts.quick && reset));
  function update() { if (quick) quick.checked = Number(input.value) > 0; row.classList.toggle("changed", isChanged()); changed(); }
  input.addEventListener("input", update);
  const set = v => { if (v === null) { if (reset && !cleared) reset.click(); return; } if (input.type === "checkbox") input.checked = v === true || v === "1"; else input.value = v; update(); };
  return { row, set, get: () => !isChanged() ? undefined : cleared ? null : f.type === "int" || f.type === "float" ? input.value : read(), valid: () => cleared || input.checkValidity(), check: () => input.reportValidity() };
}

/** The rules of a race in one place, with switches for what can be on or off. The same for a race, a class and for everything. */
function rulesBox(changed) {
  const root = h("div", { class: "rules" });
  let all = [], turn = 0;
  const changes = () => Object.fromEntries(all.map(x => [x.id, x.f.get()]).filter(x => x[1] !== undefined));
  /** keep: what was changed and not saved stays changed, on top of the other track or class. */
  async function load(track, cls, keep) {
    const now = ++turn, before = keep ? changes() : {}, d = await api(`rules?track=${encodeURIComponent(track)}&class=${encodeURIComponent(cls)}`);
    if (now !== turn) return;
    all = [];
    const order = ["rules", "aids", "sessions", "weather", "grip"];
    root.replaceChildren(...order.map(id => schema.server.find(g => g.id === id)).map(g => h("section", {}, h("h3", {}, g.title), g.fields.filter(f => schema.rules.includes(`${f.section}.${f.key}`)).map(f => {
      const id = `${f.section}.${f.key}`, v = d[id], tag = cls && v.own ? T("only in this class") : "";
      const x = { id, f: field({ ...f, section: "r-" + f.section }, v.value, { quick: true, canClear: v.own && v.below != null, empty: f.default ? T("Default: {0}", f.default) : "", tag }, changed) };
      all.push(x);
      return x.f.row;
    }))));
    for (const x of all) if (x.id in before) x.f.set(before[x.id]);
    changed();
  }
  const bad = () => all.find(x => x.f.get() !== undefined && !x.f.valid());
  const set = values => { for (const x of all) if (x.id in values) x.f.set(values[x.id]); };
  return { root, load, set, changes, count: () => Object.keys(changes()).length, ok: () => { const x = bad(); if (x) { x.f.row.scrollIntoView({ block: "center" }); x.f.check(); } return !x; }, forget: () => { turn++; all = []; } };
}

/** Ask for a name. Gives "" when it was cancelled. */
function askName(title, text, value, yes) {
  return new Promise(done => {
    const d = $("#dialog"), name = h("input", { type: "text", id: "d-name", value, maxLength: 60, required: true, "aria-label": T("Name") });
    d.replaceChildren(h("form", { onsubmit: e => { e.preventDefault(); d.close(name.value.trim() ? "yes" : "no"); } }, h("h2", {}, title), text && h("p", {}, text), name, h("div", { class: "row end gap" }, button(T("Cancel"), () => d.close("no")), h("button", { type: "submit", class: "btn main" }, yes))));
    d.onclose = () => done(d.returnValue === "yes" ? name.value.trim() : "");
    d.returnValue = "no";
    d.showModal(); name.select();
  });
}

function saveBar(fields, save, discard, reveal) {
  const bar = h("div", { class: "savebar" });
  const count = () => fields().filter(x => x.get() !== undefined).length;
  dirty = () => count() > 0;
  const go = async (b, restart) => {
    const wrong = fields().find(x => x.get() !== undefined && !x.valid());
    if (wrong) { reveal(wrong.row); return wrong.check(); }
    if (!await act(b, save)) return;
    dirty = () => false;
    if (restart) await power(null, "restart");
    poll(); await discard();
  };
  const draw = () => {
    const n = count();
    bar.classList.toggle("open", n > 0);
    bar.replaceChildren(h("strong", {}, plural(n, T("unsaved change"), T("unsaved changes"))), h("div", { class: "row" },
      button(T("Discard"), () => { dirty = () => false; discard(); }), live?.docker.running && button(T("Save and restart"), b => go(b, true)), button(T("Save"), b => go(b), "main")));
  };
  return { bar, draw };
}

/** Categories on the side, one at a time: the basics first, the rest under "Advanced". Searching looks in all of them. */
function categories(name) {
  const remember = "pitwall-advanced-" + name;
  const list = h("div", { class: "cats", role: "group", "aria-label": T("Categories") }), panels = h("div");
  const search = h("input", { type: "search", placeholder: T("Search settings"), "aria-label": T("Search settings"), oninput: () => draw() });
  const none = h("p", { class: "muted", hidden: true }, T("Nothing with that name."));
  const root = h("div", { class: "split" }, h("div", { class: "side" }, search, list), h("div", {}, panels, none));
  let groups = [], at = null, open = false;
  try { open = localStorage.getItem(remember) === "1"; } catch { /* private window */ }
  const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const pick = id => { at = id; search.value = ""; draw(); };

  /** Each group has items { x: { f: field }, adv }, and may bring its own nodes: extra (basic) and extraMore (advanced). */
  function fill(next) {
    groups = next.filter(g => g.items.length).map(g => {
      const rows = adv => g.items.filter(i => !!i.adv === adv).map(i => i.x.f.row);
      const deep = rows(true), count = deep.length + (g.extraMore?.length || 0);
      const more = count > 0 && h("details", { class: "more" }, h("summary", { onclick: e => {
        e.preventDefault();
        open = !open;
        try { localStorage.setItem(remember, open ? "1" : "0"); } catch { /* private window */ }
        draw();
      } }, T("Advanced ({0})", count)), deep, g.extraMore);
      const mark = h("span", { class: "mark" });
      return { id: g.id, title: g.title, more, mark, tab: h("button", { type: "button", class: "cat", onclick: () => pick(g.id) }, h("span", {}, g.title), mark),
        panel: h("section", { class: "panel" }, h("h2", {}, g.title), rows(false), g.extra, more) };
    });
    if (!groups.some(g => g.id === at)) at = groups[0].id;
    list.replaceChildren(...groups.map(g => g.tab));
    panels.replaceChildren(...groups.map(g => g.panel));
    draw(); marks();
  }
  function draw() {
    const q = plain(search.value.trim());
    for (const g of groups) {
      const rows = [...g.panel.querySelectorAll(".field")];
      for (const row of rows) row.hidden = !!q && !plain(g.title + " " + row.querySelector(".about").textContent).includes(q);
      for (const d of g.panel.querySelectorAll("details")) {
        const hit = [...d.querySelectorAll(".field")].some(r => !r.hidden);
        d.hidden = !hit;
        if (q) d.open = hit; else if (d === g.more) d.open = open;
      }
      g.panel.hidden = q ? rows.every(r => r.hidden) : g.id !== at;
      if (!q && g.id === at) g.tab.setAttribute("aria-current", "true"); else g.tab.removeAttribute("aria-current");
    }
    none.hidden = groups.some(g => !g.panel.hidden);
  }
  /** How many unsaved changes each category has. */
  function marks() {
    for (const g of groups) {
      const n = g.panel.querySelectorAll(".field.changed").length;
      g.mark.textContent = n || "";
      g.mark.title = n ? plural(n, T("unsaved change"), T("unsaved changes")) : "";
    }
  }
  /** Bring a field into view, wherever it is. */
  function reveal(row) {
    const g = groups.find(g => g.panel.contains(row));
    if (g.more?.contains(row)) open = true;
    pick(g.id);
    const inner = row.closest("details");
    if (inner) inner.open = true;
  }
  return { root, fill, marks, reveal };
}

async function settingsPage(page) {
  let scope = "base", key = "";
  const body = h("div"), view = categories("settings");
  const select = h("select", { "aria-label": T("Which one"), onchange: e => { key = e.target.value; load(); } });
  const tabs = h("div", { class: "segments", role: "group", "aria-label": T("Where to save") });
  async function to(s, k) {
    if (dirty() && !await ask(T("Switch without saving?"), T("You have unsaved changes."), T("Switch without saving"), true)) return drawTabs();
    dirty = () => false; scope = s;
    key = s === "base" ? "" : k || (s === "track" ? game.current.track : game.current.class);
    drawTabs(); await load();
  }
  function drawTabs() {
    tabs.replaceChildren(...[["base", T("For everything")], ["track", T("One track only")], ["class", T("One class only")]].map(([s, l]) => button(l, () => to(s), "", { "aria-pressed": String(s === scope) })));
    const list = scope === "track" ? game.tracks : scope === "class" ? game.classes : [];
    select.hidden = scope === "base";
    select.replaceChildren(...list.map(x => h("option", { value: x.key, selected: x.key === key }, x.title)));
  }
  const nice = (f, v) => f.type === "pick" ? f.options.find(o => o[0] === String(v))?.[1] || v : f.type === "secret" ? T("set") : `${v}${f.unit ? " " + f.unit : ""}`;
  async function load() {
    dirty = () => false;
    let d;
    try { d = await api(`settings?scope=${scope}&key=${encodeURIComponent(key)}`); } catch (e) { return body.replaceChildren(h("p", { class: "error" }, e.message)); }
    const all = [];
    const bar = saveBar(() => all.map(x => x.f), () => api("settings", { scope, key, values: Object.fromEntries(all.map(x => [x.id, x.f.get()]).filter(x => x[1] !== undefined)) }), load, view.reveal);
    const changed = () => { bar.draw(); view.marks(); };
    const here = { base: "", track: d.current.track, class: d.current.class };
    const groups = schema.server.map(g => ({ ...g, items: g.fields.map(f => {
      const id = `${f.section}.${f.key}`, v = d.values[id];
      if ((f.type === "secret" || f.file) && scope !== "base") return null; // one value for everything
      // a higher layer wins: say so where the value is edited, with the way to it
      const rank = { base: 0, track: 1, class: 2 }, inUse = scope === "base" || here[scope] === key;
      const beaten = inUse && v.origin && rank[v.origin] > rank[scope];
      const note = beaten && f.type !== "secret" ? h("small", { class: "warn" }, T(v.origin === "track" ? "Right now it is {0}, because of the track {1}." : "Right now it is {0}, because of the class {1}.", nice(f, v.active), titleOf(v.origin === "track" ? game.tracks : game.classes, here[v.origin])) + " ",
        h("button", { type: "button", class: "link", onclick: () => to(v.origin, here[v.origin]) }, T("Change it there"))) : null;
      const extra = id === "SERVER.PASSWORD" && v.own && button(T("Show"), async b => { const r = await act(b, () => api("reveal", {})); if (r) { b.replaceWith(h("code", {}, r.password)); } }, "quiet");
      const x = { id, f: field(f, v.own, { canClear: scope !== "base", empty: scope !== "base" && v.below != null ? `Base: ${f.type === "int" ? v.below : nice(f, v.below)}` : f.default ? T("Default: {0}", nice(f, f.default)) : "", note, extra }, changed) };
      all.push(x);
      return { x, adv: f.adv };
    }).filter(Boolean) }));
    view.fill(groups);
    body.replaceChildren(view.root, bar.bar);
    bar.draw();
  }
  page.replaceChildren(h("h1", {}, T("Settings")), h("p", { class: "lead" }, T("What you set for a track wins over the base, and what you set for a class wins over everything.")), h("div", { class: "row scope" }, tabs, select), body);
  drawTabs(); await load();
}

async function botsPage(page) {
  const body = h("div"), view = categories("bots");
  async function load() {
    dirty = () => false;
    const d = await api("bots"), all = [], shares = [], traits = [];
    const changed = () => { bar.draw(); view.marks(); };
    const bar = saveBar(() => [...all, ...shares, ...traits].map(x => x.f), () => {
      const pickup = l => Object.fromEntries(l.map(x => [x.id, x.f.get()]).filter(x => x[1] !== undefined));
      const s = pickup(shares);
      const t = Object.fromEntries(d.personalities.map(p => [p.name, pickup(traits.filter(x => x.name === p.name))]).filter(x => Object.keys(x[1]).length));
      return api("bots", { values: pickup(all), ...(Object.keys(s).length ? { shares: s } : {}), ...(Object.keys(t).length ? { traits: t } : {}) });
    }, load, view.reveal);
    const slots = game.classes.find(c => c.key === game.current.class)?.bots;
    const groups = schema.bots.map(g => ({ ...g, items: g.fields.filter(f => f.key in d.values).map(f => {
      const note = f.key === "MaxBots" && slots != null ? h("small", {}, T("The current class has {0} for bots.", plural(slots, T("slot"), T("slots")))) : null;
      const x = { id: f.key, f: field(f, d.values[f.key], { note, empty: T("Default"), tag: f.live && T("instant") }, changed) };
      all.push(x);
      return { x, adv: f.adv };
    }) }));
    const total = d.personalities.reduce((a, p) => a + p.share, 0) || 1;
    const about = { Balanced: T("The normal driver"), DiveBomber: T("Brakes late and dives down the inside"), Chill: T("Smooth and patient"), FuelSaver: T("Saves fuel") };
    const styles = groups.find(g => g.id === "styles");
    styles.extra = h("div", {}, h("p", { class: "hint gap" }, T("The higher the number, the more bots get this personality.")), d.personalities.map(p => {
      const x = { id: p.name, f: field({ key: "P" + p.name, label: p.name, type: "float", min: 0, max: 100, help: T("{0}. Now: {1}% of the bots", about[p.name] || T("A personality of yours"), Math.round(p.share / total * 100)) }, p.share, {}, changed) };
      shares.push(x);
      return x.f.row;
    }));
    styles.extraMore = d.personalities.map(p => h("details", { class: "style" }, h("summary", {}, T("Tune {0}", p.name)), schema.traits.map(f => {
      const x = { id: f.key, name: p.name, f: field({ ...f, section: p.name }, p.traits[f.key], { empty: T("Default") }, changed) };
      traits.push(x);
      return x.f.row;
    })));
    view.fill(groups);
    body.replaceChildren(...[d.overrides.length > 0 && h("p", { class: "notice" }, T("Careful: these files have bot settings of their own, which win over the ones here: {0}", d.overrides.join(", "))), view.root, bar.bar].filter(Boolean));
    bar.draw();
  }
  page.replaceChildren(h("h1", {}, "Bots"), h("p", { class: "lead" }, T("Anything marked “instant” changes while the server runs. The rest waits for the next start.")), body);
  await load();
}

// ---------------------------------------------------------------- classes

async function classesPage(page) {
  await loadGame();
  const cars = await api("cars"), byKey = new Map(cars.map(c => [c.key, c]));
  const list = h("div", { class: "cards" });
  const draw = () => list.replaceChildren(...game.classes.map(c => h("article", { class: "panel" }, h("h2", {}, c.title, h("span", { class: "tag" }, T(c.group))), c.description && h("p", { class: "muted" }, c.description),
    h("p", {}, `${plural(c.models.length, T("car"), T("cars"))} · ${[plain() ? plural(c.people, T("slot"), T("slots")) : T("{0} for people", plural(c.people, T("slot"), T("slots"))), botsText(c.bots)].filter(Boolean).join(" · ")}`),
    c.missing.length > 0 && h("p", { class: "error" }, T("Missing on the server: {0}", c.missing.join(", "))),
    h("div", { class: "row" }, button(T("Edit"), () => edit(c)), button(T("Liveries"), b => act(b, () => liveries(c))), button(T("Duplicate"), () => edit({ ...c, key: "", source: c.key, title: T("{0} (copy)", c.title) }, true)),
      c.key !== game.current.class && button(T("Delete"), async b => { if (await ask(T("Delete {0}?", c.title), T("You can undo it in the history, under Advanced."), T("Delete"), true) && await act(b, () => api("class-delete", { key: c.key }))) { await loadGame(); draw(); } }, "danger quiet")))));
  function edit(c, create) {
    const chosen = new Set(c.models.filter(m => byKey.has(m)));
    let q = "", touched = false;
    const rules = rulesBox(() => { if (rules.count()) touched = true; });
    rules.load("", c.key || c.source || "").catch(e => toast(e.message, true));
    const title = h("input", { type: "text", id: "c-t", value: c.title, maxLength: 60 }), desc = h("input", { type: "text", id: "c-d", value: c.description, maxLength: 120 });
    const people = h("input", { type: "number", id: "c-p", min: 1, max: 60, value: c.people }), bots = h("input", { type: "number", id: "c-b", min: 0, max: 60, value: c.bots });
    const names = [...new Set([...game.groups, ...game.classes.map(x => x.group)])];
    const kind = h("input", { type: "text", id: "c-g", value: c.ownGroup ? T(c.ownGroup) : "", maxLength: 30, placeholder: c.group && !c.ownGroup ? T("Automatic: {0}", T(c.group)) : T("Automatic, from the name"), list: "c-gl" });
    const count = h("h2"), box = h("div", { class: "options cars" });
    const head = () => (count.textContent = plural(chosen.size, T("car chosen"), T("cars chosen")));
    const drawCars = () => box.replaceChildren(...cars.filter(x => fold(`${x.brand} ${x.name} ${x.key}`).includes(fold(q))).sort((a, b) => chosen.has(b.key) - chosen.has(a.key)).map(x => h("label", { class: "option" },
      h("input", { type: "checkbox", checked: chosen.has(x.key), onchange: e => { e.target.checked ? chosen.add(x.key) : chosen.delete(x.key); touched = true; head(); } }), h("span", {}, h("strong", {}, x.name), h("small", {}, [x.brand, x.power].filter(Boolean).join(" · ") || x.key)))));
    head(); drawCars();
    for (const i of [title, desc, kind, people, bots]) i.addEventListener("input", () => (touched = true));
    dirty = () => touched;
    const back = async force => { if (!force && touched && !await ask(T("Leave without saving?"), "", T("Leave without saving"), true)) return; dirty = () => false; page.replaceChildren(...home); draw(); };
    const slug = () => fold(title.value).replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
    page.replaceChildren(h("h1", {}, create ? T("New class") : T("Edit {0}", c.title)),
      h("section", { class: "panel" }, h("div", { class: "quick two" }, h("label", { htmlFor: "c-t" }, T("Name")), title, h("label", { htmlFor: "c-d" }, T("Description")), desc, h("label", { htmlFor: "c-g" }, T("Group")), h("div", {}, kind, h("datalist", { id: "c-gl" }, names.map(g => h("option", { value: T(g) })))), h("label", { htmlFor: "c-p" }, T("Slots for people")), people, !plain() && [h("label", { htmlFor: "c-b" }, T("Slots for bots")), bots]),
        h("p", { class: "hint" }, plain() ? T("From 1 to 60 slots. Right now the server stops at {0}: you change that in Settings, under Server.", game.slots) : T("From 1 slot for people and 0 for bots, up to 60 in total. Right now the server stops at {0} in total: you change that in Settings, under Server.", game.slots)),
        h("p", { class: "hint" }, T("The group is where the saved races of this class show up. Empty: Pitwall picks it from the name.")),
        h("p", { class: "hint" }, T("Slots are shared out among the cars in order."))),
      h("details", { class: "panel rulesof", open: true }, h("summary", {}, T("Rules of this class")), h("p", { class: "hint" }, T("What you do not change here follows the general rules.")), rules.root),
      h("section", {}, count, filterBox(T("Search cars"), "cq", v => { q = v; drawCars(); }), box),
      h("div", { class: "savebar always" }, h("span", {}, T("Your friends need to have these cars installed.")), h("div", { class: "row" }, button(T("Cancel"), () => back()), button(T("Save"), async b => {
        if (!rules.ok()) return;
        const key = create ? slug() : c.key;
        if (await act(b, () => api("class", { key, title: title.value, description: desc.value, group: names.find(g => fold(T(g)) === fold(kind.value.trim())) || kind.value.trim(), models: [...chosen], people: people.value, bots: bots.value, create: !!create, source: c.source || "", values: rules.changes() }))) { await loadGame(); poll(); back(true); }
      }, "main"))));
    scrollTo(0, 0);
  }
  /** What applies to every class that has no rule of its own. */
  async function general() {
    const count = h("strong"), rules = rulesBox(() => (count.textContent = plural(rules.count(), T("unsaved change"), T("unsaved changes"))));
    dirty = () => rules.count() > 0;
    const back = async force => { if (!force && dirty() && !await ask(T("Leave without saving?"), "", T("Leave without saving"), true)) return; dirty = () => false; page.replaceChildren(...home); draw(); scrollTo(0, 0); };
    await rules.load("", "");
    page.replaceChildren(h("h1", {}, T("General rules")), h("p", { class: "lead" }, T("They apply to every class and track that has no rule of its own. The rest is in Settings.")), h("section", { class: "panel rulesof" }, rules.root),
      h("div", { class: "savebar always" }, count, h("div", { class: "row" }, button(T("Cancel"), () => back()), button(T("Save"), async b => { if (rules.ok() && await act(b, () => api("settings", { scope: "base", key: "", values: rules.changes() }))) { poll(); back(true); } }, "main"))));
    scrollTo(0, 0);
    return true;
  }
  async function liveries(c) {
    const d = await api("liveries?class=" + encodeURIComponent(c.key)), first = d.slots.map(s => s.skin), now = [...first];
    const info = (car, skin) => d.cars[car]?.find(x => x.key === skin) || { key: skin, name: skin || T("No livery set"), detail: "", preview: false };
    const picture = (car, x) => x.preview ? h("img", { loading: "lazy", alt: "", src: `/api/preview?car=${encodeURIComponent(car)}&skin=${encodeURIComponent(x.key)}` }) : h("span", { class: "nopic" }, T("No picture"));
    const tile = (car, x, over, props) => h("button", { type: "button", class: "livery", ...props }, picture(car, x), h("span", {}, over && h("small", {}, over), h("strong", {}, x.name), x.detail && h("small", {}, x.detail)));
    const grid = h("div", { class: "liveries" });
    dirty = () => now.some((s, i) => s !== first[i]);
    const drawSlots = () => grid.replaceChildren(...d.slots.map((s, i) => tile(s.car, info(s.car, now[i]), `${T("Slot {0}", i + 1)} · ${s.bot ? "bot" : T("person")} · ${carName(s.car)}`, { onclick: () => pick(i) })));
    function pick(i) {
      const car = d.slots[i].car, box = h("div", { class: "liveries" });
      const fill = q => box.replaceChildren(...d.cars[car].filter(x => fold(`${x.name} ${x.detail} ${x.key}`).includes(fold(q))).map(x => {
        const others = now.flatMap((s, n) => s === x.key && d.slots[n].car === car && n !== i ? [n + 1] : []);
        return tile(car, x, others.length ? T("Also in slot {0}", others.join(", ")) : "", { "aria-pressed": String(now[i] === x.key), onclick: () => { now[i] = x.key; dlg.close(); drawSlots(); grid.children[i].focus(); } });
      }));
      const dlg = h("dialog", { class: "wide", onclose: () => dlg.remove() }, h("h2", {}, `${T("Slot {0}", i + 1)} · ${carName(car)}`), d.cars[car].length > 8 && filterBox(T("Search liveries"), "lq", fill), box, h("div", { class: "row end" }, button(T("Cancel"), () => dlg.close())));
      fill(""); document.body.append(dlg); dlg.showModal();
      box.querySelector("[aria-pressed=true]")?.scrollIntoView({ block: "center" });
    }
    const spread = () => { const n = {}; d.slots.forEach((s, i) => { const all = d.cars[s.car]; if (all.length) now[i] = all[(n[s.car] = (n[s.car] ?? -1) + 1) % all.length].key; }); drawSlots(); };
    const back = async force => { if (!force && dirty() && !await ask(T("Leave without saving?"), "", T("Leave without saving"), true)) return; dirty = () => false; page.replaceChildren(...home); draw(); scrollTo(0, 0); };
    const bare = Object.entries(d.cars).filter(([, all]) => !all.some(x => x.preview)).map(([car]) => carName(car));
    drawSlots();
    page.replaceChildren(h("h1", {}, T("Liveries of {0}", c.title)), h("p", { class: "lead" }, T("One for each slot. Everybody needs to have the livery installed to see it.")), grid,
      bare.length > 0 && h("details", { class: "panel gap" }, h("summary", {}, T("No pictures for: {0}", bare.join(", "))),
        h("p", {}, T("The liveries and their pictures are in the game, not on the server. On a PC with the game, run this in the command line. It puts only the small pictures in a folder on the desktop:")),
        h("p", {}, h("code", {}, 'robocopy "C:\\Program Files (x86)\\Steam\\steamapps\\common\\assettocorsa\\content\\cars" "%USERPROFILE%\\Desktop\\cars" preview.jpg ui_skin.json /S')),
        h("p", {}, T("Then copy that cars folder to data/content on the server, on top of the one there, and come back here."))) || "",
      h("div", { class: "savebar always" }, button(T("Share out all of them"), spread), h("div", { class: "row" }, button(T("Cancel"), () => back()), button(T("Save"), async b => { if (await act(b, () => api("liveries", { key: c.key, skins: now }))) { poll(); back(true); } }, "main"))));
    scrollTo(0, 0);
    return true;
  }
  const home = [h("div", { class: "row spread" }, h("h1", {}, T("Classes")), h("div", { class: "row" }, button(T("General rules"), b => act(b, general)), button(T("New class"), () => edit({ key: "", title: "", description: "", models: [], people: plain() ? 16 : 4, bots: plain() ? 0 : 16 }, true), "main"))), h("p", { class: "lead" }, T("Each class is a group of cars with its own rules.")), list];
  draw(); page.replaceChildren(...home);
}

// ---------------------------------------------------------------- tracks

async function tracksPage(page) {
  await loadGame();
  const fresh = game.newTracks.filter(t => !t.taken);
  const state = plain() ? { ok: "", old: T("The AI line is in an old format, so there is no map."), missing: T("This track has no AI line, so there is no map.") } : { ok: T("Ready for bots"), old: T("The AI line is in an old format: only without bots"), missing: T("No AI line: only without bots") };
  page.replaceChildren(h("h1", {}, T("Tracks")),
    h("section", {}, h("h2", {}, fresh.length ? T("Found on the server, not added yet") : T("Add tracks")),
      fresh.length ? h("div", { class: "cards" }, fresh.map(t => {
        const name = h("input", { type: "text", value: t.title, maxLength: 80, "aria-label": T("Track name") });
        return h("article", { class: "panel" }, name, h("p", { class: "muted" }, `${t.folder}${t.config ? " / " + t.config : ""}${t.boxes ? " · " + T("{0} pit boxes", t.boxes) : ""}`), h("p", { class: t.ai === "ok" ? "" : "warn" }, state[t.ai]),
          button(T("Add"), async b => { if (await act(b, () => api("track", { folder: t.folder, config: t.config, title: name.value }))) tracksPage(page); }, "main"));
      })) : h("p", {}, T("Copy the folder of the track to") + " ", h("code", {}, "data/content/tracks"), " " + T("on the server and come back here. It shows up by itself."), " ", h("a", { href: "#mods" }, T("Or drop the zip on the Mods page."))),
    h("section", {}, h("h2", {}, T("On the server ({0})", game.tracks.length)), h("div", { class: "table" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Track"), T("Country"), T("Pit boxes"), plain() ? T("Map") : "Bots"].map(x => h("th", { scope: "col" }, x)))),
      h("tbody", {}, game.tracks.map(t => h("tr", {}, h("td", {}, h("strong", {}, t.title), h("small", {}, t.key)), h("td", {}, t.country || "–"), h("td", { class: "num" }, t.boxes ?? "–"), h("td", {}, !t.installed ? h("span", { class: "error" }, T("Files missing")) : t.ai ? T("Yes") : T("No"))))))))));
}

// ---------------------------------------------------------------- mods

const PART = 4 * 1024 * 1024;
let sending = null;       // the upload goes on while other pages are open: { name, size, got, stop }
const mb = n => n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.max(1, Math.round(n / 1e6)) + " MB";
const pause = ms => new Promise(r => setTimeout(r, ms));

/** Send a file in pieces. A piece that fails is sent again, so a phone can lose the network for a moment. */
async function sendMod(file, tell) {
  if (sending) return;
  sending = { name: file.name, size: file.size, got: 0, stop: null };
  tell();
  let id = "";
  try {
    ({ id } = await api("mod-start", { name: file.name, size: file.size }));
    for (let fails = 0; sending.got < file.size;) {
      if (sending.stop) throw new ApiError("");
      let r, d;
      try {
        r = await fetch(`/api/mod-part?id=${id}&at=${sending.got}`, { method: "POST", headers: { "X-Pitwall": "1", "Content-Type": "application/octet-stream" }, body: file.slice(sending.got, sending.got + PART) });
        d = await r.json();
      } catch {
        if (++fails > 8) throw new ApiError(T("The upload stopped. Check the connection and try again."));
        await pause(1000 * fails);
        continue;
      }
      if (r.status === 401) { start(); throw new ApiError(T("Your session ended. Sign in again.")); }
      if (!r.ok) throw new ApiError(said(d.error) || T("That did not work."));
      fails = 0; sending.got = d.got; tell();
    }
    await api("mod-check", { id });
  } catch (e) {
    if (id) api("mod-discard", { id }).catch(() => {});
    if (e.message) toast(e instanceof ApiError ? e.message : T("Something went wrong on the page."), true);
  } finally {
    sending = null;
    tell();
  }
}

/** Ask in which classes the new cars should race. More than one can be ticked, and a new one can be made. */
function toClasses(cars) {
  const picked = new Set(), names = cars.map(c => c.name).join(", ");
  const make = h("input", { type: "checkbox", id: "k-new", onchange: () => { title.hidden = !make.checked; if (make.checked) title.select(); update(); } });
  const title = h("input", { type: "text", id: "k-t", value: cars.length === 1 ? cars[0].name : "", maxLength: 60, hidden: true, "aria-label": T("Name of the new class"), oninput: () => update() });
  const box = h("div", { class: "options" });
  const has = c => cars.every(x => c.models.includes(x.key));
  const fill = q => box.replaceChildren(...game.classes.filter(c => fold(`${c.title} ${T(c.group)}`).includes(fold(q))).map(c => h("label", { class: "option" },
    h("input", { type: "checkbox", checked: has(c) || picked.has(c.key), disabled: has(c), onchange: e => { e.target.checked ? picked.add(c.key) : picked.delete(c.key); update(); } }),
    h("span", {}, h("strong", {}, c.title), h("small", {}, has(c) ? T("Already there") : `${T(c.group)} · ${plural(c.models.length, T("car"), T("cars"))}`)))));
  const save = button(T("Add"), async b => {
    if (await act(b, () => api("class-cars", { cars: cars.map(c => c.key), classes: [...picked], title: make.checked ? title.value : "" }))) { dlg.close(); await loadGame(); poll(); }
  }, "main");
  const update = () => { save.disabled = !picked.size && !(make.checked && title.value.trim()); };
  const dlg = h("dialog", { class: "classes", onclose: () => dlg.remove(), "aria-labelledby": "k-h" }, h("h2", { id: "k-h" }, cars.length === 1 ? T("In which classes does it race?") : T("In which classes do they race?")), h("p", { class: "muted" }, names),
    game.classes.length > 8 && filterBox(T("Search classes"), "k-q", fill), box,
    h("div", { class: "newclass" }, h("label", { class: "row keep", htmlFor: "k-new" }, make, T("Make a new class")), title),
    !plain() && h("p", { class: "hint" }, T("Each car gets a slot for people and its share of the bots.")),
    h("div", { class: "row end" }, button(T("Not now"), () => dlg.close()), save));
  fill(""); update(); document.body.append(dlg); dlg.showModal();
}

async function modsPage(page) {
  const top = h("div"), past = h("section");
  let wait = 0, here = true;
  const when = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { dateStyle: "short", timeStyle: "short" });
  page.replaceChildren(h("h1", {}, "Mods"), h("p", { class: "lead" }, T("Drop here the file of a car or a track. Pitwall looks inside, tells you if it is good, and only installs it when you say so.")), top, past);

  const tell = () => { if (here) sending ? progress() : refresh(); };
  const take = list => {
    if (!list?.length) return;
    if (list.length > 1) toast(T("One file at a time. Starting with {0}.", list[0].name));
    sendMod(list[0], tell);
  };

  let bar, count, can = {};
  function progress() {
    if (!bar?.isConnected) {
      bar = h("progress", { max: 1, "aria-label": T("Sending") }); count = h("span", { class: "num muted" });
      top.replaceChildren(h("section", { class: "panel" }, h("h2", {}, sending.name), bar, h("div", { class: "row spread" }, count, button(T("Cancel"), () => (sending.stop = true)))));
    }
    bar.value = sending.got / sending.size;
    count.textContent = T("{0} of {1} sent", mb(sending.got), mb(sending.size));
  }

  function picker() {
    const input = h("input", { type: "file", accept: ".zip,.rar,.7z", id: "mod", class: "hide", onchange: () => take(input.files) });
    const box = h("label", { class: "drop", htmlFor: "mod" }, h("strong", {}, T("Pick a file, or drop it here")), h("small", {}, T("zip, rar or 7z, as it came from the site")));
    const over = on => e => { e.preventDefault(); box.classList.toggle("over", on); };
    box.addEventListener("dragover", over(true)); box.addEventListener("dragleave", over(false));
    box.addEventListener("drop", e => { over(false)(e); take(e.dataTransfer.files); });
    return h("section", {}, input, box);
  }

  function report(job) {
    const picks = new Map(job.items.filter(x => x.pick).map(x => [x.key, true])), names = {};
    const packed = job.items.some(x => x.packed);
    const offers = [can.share && ["file", T("The file, to download from there")], !packed && ["link", T("Only a link to the site of the author")], !packed && ["", T("Nothing")]].filter(Boolean);
    const url = h("input", { type: "url", id: "m-url", placeholder: "https://", maxLength: 500, "aria-label": T("Link of the author") });
    let offer = offers[0][0] === "file" ? "file" : "";
    const radios = offers.map(([v, label]) => h("label", { class: "row keep" }, h("input", { type: "radio", name: "offer", value: v, checked: v === offer, onchange: () => { offer = v; url.hidden = v !== "link"; } }), label));
    url.hidden = true;
    const install = button(T("Install on the server"), async b => {
      const chosen = job.items.filter(x => picks.get(x.key)).map(x => ({ key: x.key, layouts: Object.fromEntries((names[x.key] || []).filter(n => n.on.checked).map(n => [n.config, n.title.value])) }));
      if (await act(b, () => api("mod-install", { id: job.id, picks: chosen, offer: can.friends ? offer : "", url: url.value }))) {
        await loadGame(); poll(); refresh();
        const cars = job.items.filter(x => x.kind === "car" && picks.get(x.key)).map(x => ({ key: x.folder, name: x.name }));
        if (cars.length) toClasses(cars);
      }
    }, "main");
    const update = () => { install.disabled = ![...picks.values()].some(Boolean); };
    const cards = job.items.map(x => {
      const on = h("input", { type: "checkbox", checked: !!x.pick, disabled: !x.ok, id: "m" + x.key, onchange: () => { picks.set(x.key, on.checked); update(); } });
      names[x.key] = (x.layouts || []).filter(l => !l.listed).map(l => ({ config: l.config, info: l, on: h("input", { type: "checkbox", checked: true, "aria-label": T("Put on the list of tracks") }), title: h("input", { type: "text", value: l.title, maxLength: 80, "aria-label": T("Track name") }) }));
      return h("article", { class: "panel mod" + (x.ok ? "" : " no") },
        h("div", { class: "modhead" }, on, h("label", { htmlFor: "m" + x.key }, h("strong", {}, x.name), h("small", {}, [x.kind === "car" ? T("Car") : T("Track"), x.brand, x.folder, mb(x.size) + " " + T("on the server")].filter(Boolean).join(" · ")))),
        h("ul", { class: "checks" }, x.checks.map(c => h("li", { class: c.level }, said(c.text)))),
        x.ok && x.layouts && h("div", { class: "layouts" },
          names[x.key].length > 0 && h("p", { class: "hint" }, T("Put on the list of tracks, with this name:")),
          names[x.key].map(n => h("div", { class: "layout" }, n.on, n.title, h("small", {}, [n.info.pits || n.info.says ? T("{0} pit boxes", n.info.pits || n.info.says) : "", plain() ? "" : n.info.ai === "ok" ? T("with bots") : T("no bots")].filter(Boolean).join(" · ")))),
          x.layouts.some(l => l.listed) && h("p", { class: "hint" }, T("Already on the list: {0}", x.layouts.filter(l => l.listed).map(l => l.title).join(", ")))));
    });
    const good = job.items.some(x => x.ok);
    top.replaceChildren(h("section", { class: job.items.length > 1 ? "" : "one" }, h("h2", {}, job.name), h("div", { class: "cards mods" }, cards),
      job.programs.length > 0 && h("p", { class: "warn" }, T("It brings programs: {0}. Pitwall does not copy them. Do not open them on your PC unless you trust who made them.", job.programs.join(", "))),
      h("p", { class: "hint" }, packed ? T("The file with everything goes to Mods to download on your Public Pitwall. Install it on your PC too.") : T("Everybody who plays needs the same mod on their own PC."), " ", h("a", { href: "https://www.virustotal.com/gui/file/" + job.sha256, target: "_blank", rel: "noopener noreferrer" }, T("See if VirusTotal knows this file"))),
      good && can.friends && h("fieldset", { class: "offer" }, h("legend", {}, T("What the Public Pitwall shows")), radios, url,
        can.share && h("p", { class: "hint" }, T("Some authors do not allow their files to be shared again. For those, use the link."))),
      h("div", { class: "row end" }, button(good ? T("Cancel") : T("Try another file"), async b => { await act(b, () => api("mod-discard", { id: job.id })); refresh(); }), good && install)));
    update();
  }

  function draw({ job, done, share, friends }) {
    can = { share, friends };
    if (sending) progress();
    else if (!job || job.state === "sending") top.replaceChildren(picker());
    else if (job.state === "reading") top.replaceChildren(h("section", { class: "panel" }, h("h2", {}, job.name), h("progress", { "aria-label": T("Looking inside") }), h("p", { class: "muted" }, T("Looking inside and counting the pit boxes. A large track can take a few minutes."))));
    else if (job.state === "failed") top.replaceChildren(h("section", { class: "panel" }, h("h2", {}, job.name), h("p", { class: "error" }, said(job.error)), button(T("Try another file"), async b => { await act(b, () => api("mod-discard", { id: job.id })); refresh(); }, "main")));
    else report(job);
    past.replaceChildren(done.length > 0 && h("div", { class: "panel" }, h("h2", {}, T("Installed here")), h("p", { class: "hint" }, T("The last 5 can be undone.")),
      h("ul", { class: "history" }, done.map(x => h("li", {}, h("span", {}, h("strong", {}, x.items.map(i => i.name).join(", ")), h("small", {}, `${when.format(x.at * 1000)} · ${x.file}`)),
        x.items.some(i => i.kind === "car") && button(T("Classes"), () => toClasses(x.items.filter(i => i.kind === "car").map(i => ({ key: i.folder, name: i.name }))), "quiet"),
        button(T("Undo"), async b => { if (await ask(T("Undo this mod?"), T("What was on the server before comes back. A mod that was new is removed."), T("Undo"), true) && await act(b, () => api("mod-undo", { id: x.id }))) { await loadGame(); poll(); refresh(); } }))))) || "");
    clearTimeout(wait);
    if (job?.state === "reading") wait = setTimeout(refresh, 1200);
  }

  async function refresh() {
    try { const d = await api("mods"); if (here) draw(d); } catch (e) { if (here) toast(e.message, true); }
  }
  tell();
  if (sending) refresh();
  return { leave: () => { here = false; clearTimeout(wait); } };
}

// ---------------------------------------------------------------- advanced

// ---------------------------------------------------------------- the races so far

async function pastPage(page) {
  const d = await api("archive");
  let view = null;
  const close = () => { view?.destroy(); view = null; };
  const drop = (r, then) => button(T("Delete"), async b => { if (await ask(T("Delete this race?"), T("The replay and the laps are gone for good. The points of the leaderboard stay."), T("Delete"), true) && await act(b, () => api("archive-remove", { id: r.id }))) then(); }, "quiet");

  const on = h("input", { type: "checkbox", class: "switch", role: "switch", id: "a-on", checked: d.on }), show = h("input", { type: "checkbox", class: "switch", role: "switch", id: "a-friends", checked: d.friends });
  const days = h("select", { id: "a-days" }, [7, 14, 30, 90, 180, 365, 0].map(n => h("option", { value: n, selected: n === d.days }, n ? T("{0} days", n) : T("For ever"))));
  const space = h("select", { id: "a-space" }, [1, 2, 5, 10, 20, 50, 0].map(n => h("option", { value: n, selected: n === d.space }, n ? T("{0} GB", n) : T("No limit"))));
  const values = () => ({ on: on.checked, days: Number(days.value), space: Number(space.value), friends: show.checked }), base = JSON.stringify(values());
  const field = (input, label, help) => h("div", { class: "field" + (input.type === "checkbox" ? " bool" : "") }, h("div", {}, h("label", { htmlFor: input.id }, label), h("small", {}, help)), h("div", { class: "input" }, input));
  const again = () => { dirty = () => false; close(); pastPage(page); };
  const used = n => `${(n >= 1e9 ? n / 1e9 : n / 1e6).toFixed(1).replace(".", lang === "pt" ? "," : ".")} ${n >= 1e9 ? "GB" : "MB"}`;
  const total = d.races.reduce((n, r) => n + r.size, 0) + (d.sessionsSize || 0);

  const home = () => {
    close();
    dirty = () => JSON.stringify(values()) !== base;
    page.replaceChildren(h("h1", {}, T("Past races")), h("p", { class: "lead" }, T("Every race with people in it: the result, lap by lap, and a replay on the map.")),
      raceList({ T, lang, races: d.races, empty: d.on ? T("No races yet. The next one with people in it shows up here when it ends.") : T("No races yet, and new ones are not being kept."), extra: r => drop(r, again),
        open: r => button(T("Open"), async b => {
          const race = await act(b, () => api("archive/" + r.id));
          if (!race || shown !== "past") return;
          close();
          view = new RaceView(unpack(race), { T, lang, actions: [drop(r, again), button(T("Back"), home)] });
          page.replaceChildren(view.el); scrollTo(0, 0);
        }, "main") }),
      d.writable ? "" : h("p", { class: "error" }, T("Pitwall cannot write in the folder of the races, so new ones are lost. Check who owns it.")),
      h("section", { class: "panel gap" }, h("h2", {}, T("What is kept")),
        field(on, T("Keep the races"), T("Written down while the race goes on, so Pitwall has to be on from the start to the end.")),
        field(days, T("Keep them for"), T("Older ones are deleted, as soon as you save too.")),
        field(space, T("Maximum space"), total ? T("Oldest ones go first when this is reached. Now: {0}.", used(total)) : T("Oldest ones go first when this is reached.")),
        h("p", { class: "hint gap" }, d.apart ? T("They are in a folder of their own, the one you gave as /archive.") : T("They are on the same disk as Pitwall. To use another one, give Pitwall a folder there as /archive in docker-compose.yml.")),
        d.page && field(show, T("Show them on the Public Pitwall"), T("It gets a tab with these races.")),
        h("div", { class: "row end gap" }, button(T("Save"), async b => { if (await act(b, () => api("archive", values()))) again(); }, "main"))));
  };
  home();
  return { leave: close };
}

// ---------------------------------------------------------------- friends

async function friendsPage(page) {
  const d = await api("friends"), GUIDE = "https://github.com/OleksandrS23/ac-pitwall/blob/main/docs/" + (lang === "pt" ? "pagina-dos-amigos.md" : "friends.md");
  const guide = text => h("a", { href: GUIDE, target: "_blank", rel: "noopener noreferrer" }, text);
  const intro = [h("h1", {}, T("Public Pitwall")), h("p", { class: "lead" }, T("A separate page where people see the race live and download the mods. They cannot change your settings."))];
  if (!d.active) return void page.replaceChildren(...intro, h("section", { class: "panel" }, h("p", {}, T("It is an extra that has to be added to docker-compose.yml first.")), guide(T("How to set it up"))));

  const box = (id, on) => h("input", { type: "checkbox", class: "switch", role: "switch", id, checked: on });
  const on = box("f-on", d.on), stats = box("f-stats", d.stats), all = box("f-all", d.all), tele = box("f-tele", d.telemetry), files = box("f-files", d.downloads);
  const address = h("input", { type: "url", id: "f-address", value: d.address, maxLength: 200, placeholder: "https://races.example.com" });
  const game = h("input", { type: "text", id: "f-game", value: d.game, maxLength: 200, placeholder: "races.example.com", autocapitalize: "none", spellcheck: false });
  const start = box("f-start", d.start), idle = h("select", { id: "f-idle" }, [0, 5, 10, 15, 30, 60].map(n => h("option", { value: n, selected: n === d.idle }, n ? T("After {0} minutes", n) : T("Never"))));
  const vote = box("f-vote", d.vote), every = h("select", { id: "f-every" }, [1, 2, 3, 5, 10].map(n => h("option", { value: n, selected: n === d.every }, n === 1 ? T("Every race") : T("Every {0} races", n))));
  const ticks = (list, off) => list.map(([key, label]) => { const x = h("input", { type: "checkbox", checked: !off.includes(key) }); x.dataset.key = key; return h("label", { class: "row" }, x, label); });
  const kinds = h("div", { class: "ticks" }, ticks(d.kinds.map(k => [k, T(k)]), d.skipKinds)), tracks = h("div", { class: "ticks" }, ticks(d.tracks.map(t => [t.key, t.title]), d.skipTracks));
  const off = el => [...el.querySelectorAll("input:not(:checked)")].map(x => x.dataset.key);
  const league = box("f-league", d.league), fastest = box("f-fastest", d.fastest), points = h("input", { type: "text", id: "f-points", value: d.points.join(", "), maxLength: 300, autocomplete: "off" });
  const split = h("select", { id: "f-split" }, [["kind", T("Kind of race: F1, GT3, karts…")], ["class", T("Class: GT3 Sprint, GT3 Night…")]].map(([k, label]) => h("option", { value: k, selected: k === d.split }, label)));
  const against = h("select", { id: "f-against" }, [["all", T("Everybody, bots too")], ["people", T("Only people")]].map(([k, label]) => h("option", { value: k, selected: k === d.against }, label)));
  const day = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const results = d.results.map(r => h("li", {}, h("div", {}, h("strong", {}, r.title), h("small", {}, `${day.format(r.at * 1000)} · ${r.people.map(p => `${p.place}. ${p.name} +${p.points}`).join(", ")}`)),
    button(T("Take out"), async b => { if (await ask(T("Take this race out?"), T("Its points are gone for everybody."), T("Take out"), true) && await act(b, () => api("league-remove", { id: r.id }))) again(); }, "quiet")));
  const title = h("input", { type: "text", id: "f-title", value: d.title, maxLength: 80, placeholder: T("Public Pitwall") }), code = h("input", { type: "text", id: "f-code", value: d.code, maxLength: 60, autocomplete: "off", autocapitalize: "none", spellcheck: false });
  const note = h("textarea", { id: "f-note", rows: 4, maxLength: 2000, value: d.note, placeholder: T("For example: how to join, and when you race") });
  const values = () => ({ on: on.checked, all: all.checked, stats: stats.checked, telemetry: tele.checked, address: address.value, game: game.value, start: start.checked, idle: Number(idle.value), vote: vote.checked, every: Number(every.value), skipKinds: off(kinds), skipTracks: off(tracks), league: league.checked, points: points.value, against: against.value, split: split.value, fastest: fastest.checked, lang, downloads: files.checked, title: title.value, code: code.value, note: note.value });
  const base = JSON.stringify(values()); dirty = () => JSON.stringify(values()) !== base;
  const again = () => { dirty = () => false; friendsPage(page); };
  const field = (input, label, help, wide) => h("div", { class: "field" + (input.type === "checkbox" ? " bool" : wide ? " long" : "") }, h("div", {}, h("label", { htmlFor: input.id }, label), help && h("small", {}, help)), h("div", { class: "input" }, input));

  const rows = d.items.map(x => {
    const show = box("s" + x.id, x.show);
    show.setAttribute("aria-label", T("Show {0} on the Public Pitwall", x.name));
    show.addEventListener("change", async () => { if (!await act(show, () => api("friends-item", { id: x.id, show: show.checked }))) show.checked = !show.checked; });
    const name = h("input", { type: "text", value: x.name, maxLength: 120, "aria-label": T("Name"), onchange: () => act(null, () => api("friends-item", { id: x.id, name: name.value })) });
    return h("li", {}, show, h("div", {}, name, h("small", {}, x.url || `${x.file} · ${mb(x.size)}`)),
      x.url && button(T("Remove"), async b => { if (await act(b, () => api("friends-item", { id: x.id, remove: true }))) again(); }, "quiet"));
  });
  const ln = h("input", { type: "text", id: "l-n", required: true, maxLength: 120 }), lu = h("input", { type: "url", id: "l-u", required: true, maxLength: 500, placeholder: "https://" });
  page.replaceChildren(...intro,
    h("section", { class: "panel" }, h("h2", {}, T("The page")),
      field(on, T("Turned on"), T("While it is off, whoever opens it only sees that it is closed.")),
      field(title, T("Name of the page")),
      field(note, T("Message on the page"), T("It opens in a corner, and everybody can choose not to see it again. Another text opens again. Everybody who opens the page can read it, so do not write the password of the server here."), true),
      field(stats, T("Statistics of the drivers"), [T("Races, wins, best laps and distance of everybody who drove here. The accounts are never shown."), plain() && T("While it is off, Pitwall does not count either.")].filter(Boolean).join(" ")),
      field(game, T("Address of the game"), T("Gives the page a button that opens Content Manager on your server. Leave it empty for no button. Write a port, as in races.example.com:9600, only when people reach the HTTP port of the server on another number.")),
      field(start, T("Visitors can start the server"), T("While it is off, the page has a button to start it. It asks for the password of the game, the same one they need to join.")),
      field(idle, T("Stop the server when it is empty"), plain() ? T("It also applies when you started it yourself.") : T("With only bots on it, or nobody. It also applies when you started it yourself.")),
      field(tele, T("Data of the cars"), T("Tyres, brakes, fuel and damage of each driver. The game of everybody with Custom Shaders Patch sends them by itself. It applies from the next start of the server.")),
      field(address, T("Address of the page"), T("The one people open. The data of the cars is sent there.")),
      field(files, T("Downloads"), T("They always need the code below.")),
      field(code, T("Code of the page"), T("If you leave it empty, Pitwall makes one up. A new code locks out whoever only has the old one.")),
      field(all, T("Ask for the code to see the race too"), T("Without this, anybody with the address sees the race and the names of the drivers.")),
      h("div", { class: "row end gap" }, button(T("Save"), async b => { if (await act(b, () => api("friends", values()))) again(); }, "main"))),
    h("section", { class: "panel" }, h("h2", {}, T("Vote for the next race")),
      field(vote, T("Visitors choose what comes next"), T("The page gets a tab where they pick a kind of race and a track. It changes when the race is over, never before, and only if somebody voted. What you change yourself goes first.")),
      field(every, T("How often"), T("They can always vote. This is how many races are driven on a track before the votes count.")),
      h("details", { class: "more" }, h("summary", {}, T("Kinds of race")), h("p", { class: "hint" }, T("Only the ones with a tick can come up.")), kinds),
      h("details", { class: "more" }, h("summary", {}, T("Tracks")), h("p", { class: "hint" }, T("Karts only go to kart tracks. A class with two or more saved races only gets the tracks of those.")), tracks),
      h("div", { class: "row end gap" }, button(T("Save"), async b => { if (await act(b, () => api("friends", values()))) again(); }, "main"))),
    h("section", { class: "panel" }, h("h2", {}, T("Leaderboard")),
      field(league, T("Points for every race"), T("The page gets a tab with the points of the month, of the year and altogether. Races count from when you turn this on.")),
      field(split, T("One table for each"), T("Points of one never count in another. A change also counts for the races so far.")),
      field(points, T("Points"), T("The winner first. A change also counts for the races so far."), true),
      field(against, T("Places count against"), T("With only people, a race needs at least two of them to give points.")),
      field(fastest, T("One more point for the fastest lap")),
      h("p", { class: "hint" }, T("Whoever did less than half the laps of the winner gets nothing.")),
      results.length > 0 && h("details", { class: "more" }, h("summary", {}, T("Last races")), h("ul", { class: "results" }, results)),
      h("div", { class: "row end gap" }, button(T("Save"), async b => { if (await act(b, () => api("friends", values()))) again(); }, "main"))),
    h("section", { class: "panel" }, h("h2", {}, T("Downloads")),
      h("p", { class: "hint" }, d.folder ? T("Every mod you install on the Mods page can show up here by itself. Files you put in the folder yourself start hidden.") : T("There is no folder for the files, so only links work."), " ", guide(T("How it works"))),
      d.folder && !d.writable && h("p", { class: "warn" }, T("Pitwall cannot write in the folder of the downloads, so new mods are not kept there. Check who owns it.")),
      rows.length > 0 && h("ul", { class: "offers" }, rows),
      h("form", { class: "addlink", onsubmit: async e => { e.preventDefault(); if (await act(e.submitter, () => api("friends-link", { name: ln.value, url: lu.value }))) again(); } },
        h("label", { htmlFor: "l-n" }, T("Name")), ln, h("label", { htmlFor: "l-u" }, T("Link of the author")), lu, h("button", { class: "btn", type: "submit" }, T("Add link")))));
}

/** Who may not come in, with a way back and a way to add somebody who is not on the server now. */
function blockedPanel(first) {
  const box = h("section", { class: "panel" });
  const fill = d => {
    const again = async () => fill(await api("blocked"));
    const block = async (b, id, name) => { if (await ask(T("Block {0}?", name), T("They cannot join, until you unblock them here. If they are on the server, they leave now."), T("Block"), true) && await act(b, () => api("block", { id }))) act(null, again); };
    const who = h("select", { id: "bl-who" }, h("option", { value: "" }, T("Pick a driver")), d.drivers.map(p => h("option", { value: p.id }, p.name)));
    const id = h("input", { type: "text", id: "bl-id", placeholder: "76561198000000000", autocomplete: "off", spellcheck: false, maxLength: 120 });
    box.replaceChildren(h("h2", {}, T("Blocked players")),
      h("ul", { class: "history" }, d.blocked.length ? d.blocked.map(p => h("li", {},
        h("span", {}, h("strong", {}, p.name || T("Unknown name")), h("small", {}, h("a", { href: "https://steamcommunity.com/profiles/" + p.id, target: "_blank", rel: "noopener noreferrer" }, p.id))),
        button(T("Unblock"), async b => { if (await act(b, () => api("unblock", { id: p.id }))) act(null, again); }))) : h("li", {}, T("Nobody is blocked."))),
      h("div", { class: "quick gap" },
        d.drivers.length ? [h("label", { htmlFor: "bl-who" }, T("Who drove here")), who, button(T("Block"), b => who.value ? block(b, who.value, who.selectedOptions[0].textContent) : who.focus())] : "",
        h("label", { htmlFor: "bl-id" }, T("Steam ID or profile")), id, button(T("Block"), b => id.value.trim() ? block(b, id.value.trim(), id.value.trim()) : id.focus())));
  };
  fill(first);
  return box;
}

async function advancedPage(page) {
  const [history, files, blocked] = await Promise.all([api("history"), api("files"), api("blocked")]);
  const when = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { dateStyle: "short", timeStyle: "short" });
  const past = h("ul", { class: "history" }, history.length ? history.map(x => h("li", {}, h("span", {}, h("strong", {}, said(x.label)), h("small", {}, `${when.format(x.at * 1000)} · ${x.files.join(", ")}`)),
    button(T("Undo"), async b => { if (await ask(T("Undo this change?"), T("The files go back to how they were before “{0}”. Anything you changed in them since is lost too.", said(x.label)), T("Undo")) && await act(b, () => api("undo", { id: x.id }))) { await loadGame(); poll(); advancedPage(page); } }))) : h("li", {}, T("Nothing changed yet.")));

  const out = h("pre", { class: "console", tabIndex: 0, "aria-label": T("Server reply") }), cmd = h("input", { type: "text", id: "cmd", placeholder: original() ? T("For example: ballast 0 30") : plain() ? T("For example: settime 20:00") : T("For example: bots"), autocapitalize: "off", autocomplete: "off", spellcheck: false });
  const run = async e => { e.preventDefault(); const r = await act(e.submitter, () => api("action", { action: "command", text: cmd.value })); if (r) { out.textContent += `> ${cmd.value}\n${said(r.output)}\n\n`; out.scrollTop = out.scrollHeight; cmd.select(); } };

  const log = h("pre", { class: "console", tabIndex: 0, "aria-label": T("Log") });
  const readLog = (b, source) => act(b, async () => { const r = await api("log?source=" + source); log.textContent = r.text || T("Empty."); log.scrollTop = log.scrollHeight; });

  const editor = h("textarea", { class: "editor", spellcheck: false, "aria-label": T("File content"), hidden: true }), save = h("div", { class: "row end", hidden: true });
  let open = null;
  const pick = h("select", { id: "file", onchange: () => openFile(pick.value) }, h("option", { value: "" }, T("Pick a file")), files.map(f => h("option", { value: f }, f)));
  async function openFile(path) {
    if (dirty() && !await ask(T("Open another one without saving?"), "", T("Open without saving"), true)) { pick.value = open.path; return; }
    open = path ? await act(null, () => api("file?path=" + encodeURIComponent(path))) : null;
    editor.hidden = save.hidden = !open; editor.value = open?.text || "";
    const base = editor.value; dirty = () => !!open && editor.value !== base;
  }
  save.append(button(T("Save file"), async b => { if (await act(b, () => api("file", { path: open.path, text: editor.value, stamp: open.stamp }))) { dirty = () => false; await openFile(open.path); poll(); } }, "main"));

  const old = h("input", { type: "password", id: "p-o", autocomplete: "current-password" }), neu = h("input", { type: "password", id: "p-n", autocomplete: "new-password" });
  page.replaceChildren(h("h1", {}, T("Advanced")),
    h("section", { class: "panel" }, h("h2", {}, T("History")), h("p", { class: "hint" }, T("A copy is kept before every change.")), past),
    blockedPanel(blocked),
    h("section", { class: "panel" }, h("h2", {}, T("Commands")), h("form", { class: "row", onsubmit: run }, h("label", { htmlFor: "cmd", class: "hide" }, T("Command")), cmd, h("button", { class: "btn main", type: "submit" }, T("Run"))), out),
    h("section", { class: "panel" }, h("h2", {}, T("Logs")), h("div", { class: "row" }, button(T("Show game log"), b => readLog(b, "game")), button(T("Show Docker log"), b => readLog(b, "docker"))), log),
    h("section", { class: "panel" }, h("h2", {}, T("Files")), h("p", { class: "hint" }, T("Values are not checked here. A mistake can keep the server from starting, but you can undo it in the history.")), h("label", { htmlFor: "file", class: "hide" }, T("File")), pick, editor, save),
    h("section", { class: "panel" }, h("h2", {}, T("Password for this page")), h("div", { class: "quick two" }, h("label", { htmlFor: "p-o" }, T("Current")), old, h("label", { htmlFor: "p-n" }, T("New")), neu),
      h("div", { class: "row" }, button(T("Change password"), async b => { if (await act(b, () => api("account", { old: old.value, new: neu.value }))) old.value = neu.value = ""; }), button(T("Sign out"), async b => { if (await act(b, () => api("logout", {}))) { shown = ""; start(); } }))));
}

addEventListener("beforeunload", e => { if (dirty() || sending) e.preventDefault(); });
start();
