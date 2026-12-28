// The page for the friends: only to look at, and to download the mods. It talks to pitwall/friends.py and to nothing else.
import { TrackMap } from "/map.js";
import pt from "/friends-pt.js";
import { h, lap, clock, plural } from "/ui.js";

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

const status = h("div", { class: "status", role: "status" }), brand = h("a", { class: "brand", href: "/" }, "Pitwall"), main = h("main", { id: "page" });
$("#root").replaceChildren(h("header", { class: "top" }, brand, status,
  h("select", { class: "lang", "aria-label": "Language / Idioma", onchange: e => { remember("pitwall-friends-lang", e.target.value); location.reload(); } }, Object.entries(LANGS).map(([k, name]) => h("option", { value: k, selected: k === lang }, name)))), main);
const say = (kind, title, text) => status.replaceChildren(h("span", { class: "dot " + kind }), h("span", {}, h("strong", {}, title), text && h("small", {}, text)));

// ---------------------------------------------------------------- the code

function codeForm(text) {
  const code = h("input", { type: "text", id: "code", required: true, maxLength: 60, autocomplete: "off", autocapitalize: "none", spellcheck: false }), err = h("p", { class: "error", role: "alert" });
  const go = h("button", { class: "btn main", type: "submit" }, T("Open"));
  return h("form", { class: "panel codebox", onsubmit: async e => {
    e.preventDefault();
    go.disabled = true; err.textContent = "";
    try {
      const r = await fetch("/api/code", { method: "POST", headers: { "Content-Type": "application/json", "X-Pitwall": "1" }, body: JSON.stringify({ code: code.value }) });
      if (r.ok) return await loadSite();
      err.textContent = T((await r.json()).error); code.select();
    } catch { err.textContent = T("No connection. Try again."); } finally { go.disabled = false; }
  } }, h("label", { htmlFor: "code" }, text), h("div", { class: "row" }, code, go), err);
}

// ---------------------------------------------------------------- the downloads

/** What this browser already has. It is a note for the visitor only: nobody else sees it. */
const have = new Set(JSON.parse(recall("pitwall-friends-have", "[]")));
const stamp = x => `${x.id}|${x.size || x.url}`;

function downloads(site) {
  if (!site.downloads) return "";
  if (!site.in) return h("section", { id: "mods" }, h("h2", {}, T("Mods to download")), codeForm(site.count ? T("There are {0} downloads. Type the code to see them.", site.count) : T("Type the code to see the downloads.")));
  const fresh = site.items.filter(x => !have.has(stamp(x))).length;
  const mark = (x, on) => { on ? have.add(stamp(x)) : have.delete(stamp(x)); remember("pitwall-friends-have", JSON.stringify([...have])); draw(); };
  return h("section", { id: "mods" }, h("h2", {}, T("Mods to download")),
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

const SESSION = { Practice: T("Practice"), Qualifying: T("Qualifying"), Race: T("Race"), Booking: T("Booking") };
const sky = type => T((type || "").replace(/([a-z])([A-Z])/g, (all, a, b) => a + " " + b.toLowerCase()));
let site = null, watching = false;

function race() {
  const canvas = h("canvas", { role: "img", "aria-label": T("Track map with the position of the cars") }), empty = h("p", { class: "map-empty" }), head = h("div", { class: "session" }), list = h("ol", { class: "timing" });
  let picked = null, mapFor = null, on = false, last = null, trying = 0;
  const pick = id => { picked = picked === id ? null : id; map.selected = picked; if (last) show(last); };
  const map = new TrackMap(canvas, pick);

  function show(d) {
    last = d; on = d.running;
    const cars = d.cars || [], people = cars.filter(c => !c.bot).length, bots = cars.length - people;
    say(on ? "on" : "off", `${d.track} · ${d.class}`, on ? `${plural(people, T("person"), T("people"))}, ${plural(bots, "bot", "bots")}` : T("The server is off"));
    if (!on) {
      mapFor = null; map.setTrack(null); list.replaceChildren(); head.replaceChildren(h("strong", {}, T("Nobody is racing now")));
      empty.textContent = T("The map appears by itself when the server is on.");
      return;
    }
    const s = d.session, w = d.weather, run = s.type === "Race", best = Math.min(...cars.map(c => c.best ?? Infinity));
    head.replaceChildren(h("strong", {}, SESSION[s.type] || s.name || ""), d.safetyCar ? h("span", { class: "sc" }, `Safety car · ${d.safetyCar} km/h`) : "",
      h("span", { class: "num" }, run && s.laps ? T("Lap {0} of {1}", Math.min((s.leaderLap || 0) + 1, s.laps), s.laps) : clock(Math.max(0, s.timeLeft ?? 0))),
      h("span", {}, `${w.time} · ${sky(w.type)} · ` + T("air {0}° · track {1}° · grip {2}%", Math.round(w.ambient), Math.round(w.road), Math.round(w.grip * 100))));
    list.replaceChildren(...(cars.length ? cars.map(c => h("li", { class: (c.bot ? "" : "person ") + (c.id === picked ? "on" : "") },
      h("button", { type: "button", onclick: () => pick(c.id), "aria-pressed": String(c.id === picked) }, h("b", {}, c.pos), h("span", { class: "who" }, c.name, h("small", {}, c.inPit ? T("In the pits") : c.car)),
        h("span", { class: "num laps" }, h("span", { class: c.best && c.best === best ? "best" : "" }, lap(c.best)), h("small", {}, run ? plural(c.laps, T("lap"), T("laps")) : T("last {0}", lap(c.last))))))) : [h("li", { class: "none" }, T("No cars on track yet."))]));
  }

  async function slow() {
    for (;;) {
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
          if (e.message === "403") { watching = false; map.destroy(); return loadSite(); }
          on = false; say("off", T("No connection"), T("Trying again…"));
        }
      }
      await pause(1500);
    }
  }
  async function quick() {
    for (;;) {
      const began = performance.now();
      if (on && mapFor && !document.hidden) try { map.setCars(await get("cars"), Math.max(200, performance.now() - began)); } catch { await pause(1500); }
      await pause(Math.max(50, 200 - (performance.now() - began)));
      if (!watching) return;
    }
  }
  watching = true;
  slow(); quick();
  return h("div", { class: "live" }, h("section", { class: "mapbox" }, h("div", { class: "maphead" }, head), h("div", { class: "canvas" }, canvas, empty)), h("section", { class: "board" }, list));
}

// ---------------------------------------------------------------- the page

const live = h("div"), rest = h("div"), note = h("div");
function draw() {
  const name = site.title || "Pitwall";
  brand.textContent = document.title = name;
  if (!site.on || site.shut) {
    live.replaceChildren(); note.replaceChildren();
    say("off", site.lost ? T("No connection") : site.shut ? T("Closed") : T("Closed for now"));
    return rest.replaceChildren(site.shut ? codeForm(T("Type the code you were given to come in.")) : h("p", { class: "lead" }, site.lost ? T("The page cannot reach the server right now. It tries again by itself.") : T("This page is turned off. Come back later.")));
  }
  if (!watching) live.replaceChildren(race());
  note.replaceChildren(...(site.note ? [h("section", { class: "panel note" }, site.note.split(/(https?:\/\/[^\s]+)/).map((x, i) => i % 2 ? h("a", { href: x, target: "_blank", rel: "noopener noreferrer" }, x) : x))] : []));
  rest.replaceChildren(downloads(site));
}

let next = 0;
async function loadSite() {
  clearTimeout(next);
  let d = null;
  try { d = await get("site"); } catch { d = site || { on: false, lost: true }; }
  const typing = document.activeElement?.id === "code" && document.activeElement.value;
  if (JSON.stringify(d) !== JSON.stringify(site) && !(typing && !d.in)) { site = d; draw(); }
  next = setTimeout(loadSite, site.on ? 30000 : 10000);
}
main.replaceChildren(live, note, rest);
loadSite();
