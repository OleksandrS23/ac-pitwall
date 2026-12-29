// The dashboard of one driver on the friends' page: the race right now, the car, lap by lap, and everything they did on this server.
// On a wide screen it fills the window and nothing scrolls, so that it can stay open on a second monitor.
import { h, lap } from "/ui.js";

const NS = "http://www.w3.org/2000/svg";
const s = (tag, props, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};
const sec = ms => ms == null ? null : ms / 1000;
const part = ms => ms == null ? "–" : ms >= 60000 ? lap(ms / 1000) : (ms / 1000).toFixed(2);
const signed = (n, digits = 2) => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n).toFixed(digits);
const between = (v, a, b) => Math.max(a, Math.min(b, v));
const wide = matchMedia("(min-width: 1100px) and (orientation: landscape)");

/** Colours from cold to hot. x is -1 (cold), 0 (right) or 1 (too hot), and anything between. */
const HEAT = [[-1, [74, 144, 226]], [-0.45, [76, 190, 200]], [0, [76, 208, 125]], [0.5, [255, 200, 60]], [1, [255, 90, 75]]];
function heat(x) {
  const v = between(x, -1, 1), i = Math.max(1, HEAT.findIndex(([at]) => at >= v)), [a, p] = HEAT[i - 1], [b, q] = HEAT[i], u = (v - a) / (b - a);
  return `rgb(${p.map((c, n) => Math.round(c + (q[n] - c) * u)).join(" ")})`;
}
const tyreHeat = (t, best) => { const d = t - (best > 20 ? best : 85); return Math.abs(d) < 8 ? 0 : d < 0 ? (d + 8) / 32 : (d - 8) / 22; };
const discHeat = t => t < 150 ? (t - 150) / 100 : t > 650 ? (t - 650) / 200 : 0;

/** How many lines of this height (in em) fit in a box, counting what is already in it (in px). */
function room(box, line, taken = 0) {
  const st = getComputedStyle(box);
  return Math.max(3, Math.floor((box.clientHeight - parseFloat(st.paddingTop) - parseFloat(st.paddingBottom) - taken) / (line * parseFloat(st.fontSize))));
}

/** The best lap of a player on a track, with any car, in ms. Infinity without one. */
export const bestOf = (p, key) => Math.min(...p.times.filter(t => t.key === key && t.ms).map(t => t.ms));
/** Their place among everybody on that track, by the best lap. */
export const rankOf = (all, p, key) => all.drivers.filter(x => bestOf(x, key) < bestOf(p, key)).length + 1;

/**
 * The lap under way in colours on the map: where it loses and wins time against another lap. The rest of the track keeps the colours of
 * the lap before, paler, until the car comes by again. map() is the live map, choice what it is measured against: own, best or off.
 */
class Trail {
  constructor(T, map, choice, choose) {
    Object.assign(this, { T, map, choice, choose });
    this.pick = h("select", { "aria-label": T("Against"), onchange: e => { this.choice = e.target.value; choose(this.choice); this.clear(); e.target.blur(); if (this.last) this.draw(this.last); } });
    this.text = h("p", { class: "num", role: "status" });
    this.el = h("div", { class: "trail", hidden: true }, h("label", {}, T("Against"), this.pick), h("span", { class: "key lost" }, h("i"), T("loses")), h("span", { class: "key won" }, h("i"), T("wins")), this.text);
    this.clear();
  }

  clear() { this.parts = []; this.lap = this.last = this.ms = null; this.text.textContent = ""; const m = this.map(); if (m) m.trail = null; }

  /** What the lap is measured against now. Without the picked one there may still be the other. */
  used(a) { return this.choice === "off" ? null : a?.[this.choice] ? this.choice : ["own", "best"].find(k => a?.[k]) || null; }

  draw(d) {
    const { T } = this, a = d.against || {}, k = this.used(a), x = a[k], map = this.map();
    this.el.hidden = !a.own && !a.best;
    const names = [a.own && ["own", T("their best lap, {0}", lap(a.own.ms / 1000))], a.best && ["best", T("the fastest of the others, {0} ({1})", lap(a.best.ms / 1000), a.best.name)], ["off", T("nothing")]].filter(Boolean), key = JSON.stringify([names, k]);
    if (key !== this.pick.dataset.key && document.activeElement !== this.pick) { this.pick.dataset.key = key; this.pick.replaceChildren(...names.map(([v, text]) => h("option", { value: v, selected: v === (k || "off") }, text))); }
    if (!x) { if (map) map.trail = null; this.last = d; return; }
    const was = this.ms, from = k + (k === "best" ? x.name : "");
    if (from !== this.from || map?.track !== this.road) { this.clear(); this.from = from; this.road = map?.track; }
    if (a.lap !== this.lap) {
      if (this.lap && a.lap && a.before && was) this.sum(map, a.before - was);
      this.lap = a.lap;
      this.parts.forEach(p => p && (p[1] = true));
    }
    const near = i => { const v = [i - 1, i, i + 1].map(j => x.lost[j]).filter(v => v != null); return v.reduce((p, q) => p + q, 0) / v.length; };  // a bit smoothed: one uneven position must not paint a place
    for (let i = 0; i < x.lost.length; i++) if (x.lost[i] != null) this.parts[i] = [near(i), false, x.lost[i]]; else this.parts[i] ||= null;
    this.last = d; this.ms = x.ms;
    if (map) map.trail = this.parts;
  }

  /** One line about the lap that just ended, with the corners where most of the time went. */
  sum(map, total) {
    const { T } = this, n = this.parts.length, line = map?.track?.line, names = {}, whole = this.parts.filter(p => p && !p[1]);
    if (whole.length < n * .97 || !line) return void (this.text.textContent = "");
    const marks = (map.track.marks || []).filter(m => m.kind === "section" && m.name).map(m => { let best = 0, far = Infinity; line.forEach((p, i) => { const q = Math.hypot(p[0] - m.x, p[1] - m.z); if (q < far) { far = q; best = i; } }); return [best / line.length * n, m.name]; });
    this.parts.forEach((p, i) => { if (!p || p[1] || !marks.length) return; const away = m => { const q = Math.abs(m[0] - i - .5); return Math.min(q, n - q); }, m = marks.reduce((x, y) => away(y) < away(x) ? y : x); names[m[1]] = (names[m[1]] || 0) + p[2]; });
    const worst = Object.entries(names).filter(x => x[1] >= 50).sort((x, y) => y[1] - x[1]).slice(0, 2);
    this.text.replaceChildren(h("strong", {}, T("Lap before: {0} s", signed(total / 1000))), worst.length ? ` · ${T("most lost at {0}", worst.map(([k, v]) => `${k} (${signed(v / 1000)})`).join(", "))}` : "");
  }
}

/** onclose, onpick(id) and onme(name) tell the page what was pressed. players() is the list of everybody who raced here. */
export class DriverCard {
  constructor({ T, get, players, onclose, onpick, onme, map, against, onagainst }) {
    Object.assign(this, { T, get, players, onclose, onpick, onme });
    this.id = this.who = null; this.data = null; this.turn = 0; this.discs = 0; this.cars = [];
    this.pic = h("img", { alt: "", class: "carpic", hidden: true });
    this.pic.addEventListener("load", () => (this.pic.hidden = false));
    this.pic.addEventListener("error", () => (this.pic.hidden = true));
    this.title = h("h2", { tabIndex: -1 }); this.sub = h("p"); this.place = h("div", { class: "place" }); this.session = h("div", { class: "dsession" });
    this.me = h("button", { type: "button", class: "btn", onclick: () => this.onme(this.name) });
    this.about = h("a", { class: "btn", hidden: true }, T("Page of the driver"));
    const full = document.fullscreenEnabled && h("button", { type: "button", class: "btn dfull", onclick: () => document.fullscreenElement ? document.exitFullscreen() : this.el.requestFullscreen() }, T("Full screen"));
    this.trail = new Trail(T, map, against, onagainst);
    this.map = h("div", { class: "box dmap" }, this.trail.el); this.list = h("ol", { class: "box dlist" }); this.now = h("div", { class: "box dnow" }); this.own = h("div", { class: "box down" });
    this.rivals = h("div", { class: "rivals" }); this.sectors = h("div", { class: "box dsectors" }); this.laps = h("div", { class: "box dlaps" }); this.past = h("div", { class: "box dpast" });
    this.live = h("div", { class: "dgrid" }, h("div", { class: "dcol" }, this.map, this.list), h("div", { class: "dcol" }, this.now, this.own), h("div", { class: "dcol" }, this.rivals, this.sectors, this.laps));
    this.el = h("section", { class: "driver dash", hidden: true, "aria-label": T("Driver") },
      h("header", { class: "dhead" }, this.place, h("div", { class: "dname" }, this.title, this.sub), this.pic, this.session, h("div", { class: "dbtns" }, this.me, this.about, full, h("button", { type: "button", class: "btn", onclick: () => this.onclose() }, T("Close")))),
      this.live, this.past);
    addEventListener("keydown", e => { if (e.key === "Escape" && !this.el.hidden && !document.fullscreenElement) this.onclose(); });
    addEventListener("resize", () => { if (!this.el.hidden && this.id != null) { this.lapKey = ""; this.board(this.cars); if (this.data) this.draw(this.data); } });
  }

  /** id: the car on track. who: the player in the statistics, or null. The page puts the map in this.map. */
  open(id, who, name, me) {
    const same = this.id === id && this.who === who && !this.el.hidden, was = this.name;
    this.id = id; this.who = who; this.name = name; this.el.hidden = false; this.mine(me);
    document.body.classList.add("dashing");
    this.awake();
    if (same) return;
    this.trail.clear(); this.trail.el.hidden = true;
    this.data = null; this.discs = 0; this.lapKey = this.pastKey = this.picKey = "";
    this.title.textContent = name; this.sub.textContent = "";
    if (was !== name) { this.pic.hidden = true; for (const x of [this.now, this.own, this.rivals, this.sectors, this.laps, this.past, this.place]) x.replaceChildren(); }
    this.board(this.cars); this.history();
    this.follow(++this.turn);
  }

  close() {
    this.turn++; this.trail.clear(); this.el.hidden = true; this.id = this.who = null; this.pic.removeAttribute("src"); document.body.classList.remove("dashing"); this.sleep();
    if (document.fullscreenElement) document.exitFullscreen();
  }

  /** A dashboard on a second monitor must not go dark. */
  async awake() { if (!this.lock) try { this.lock = await navigator.wakeLock.request("screen"); this.lock.addEventListener("release", () => (this.lock = null)); } catch { /* not allowed, or an old browser */ } }
  sleep() { this.lock?.release(); this.lock = null; }

  mine(me) {
    this.me.hidden = !this.name;
    this.el.classList.toggle("mine", !!me);
    this.me.setAttribute("aria-pressed", String(!!me));
    this.me.textContent = me ? this.T("This is me ✓") : this.T("This is me");
  }

  async follow(turn) {
    let lost = 0;
    while (turn === this.turn && this.id != null) {
      const began = performance.now();
      if (!document.hidden) {
        try {
          const d = await this.get("driver/" + this.id);
          if (turn !== this.turn) return;
          lost = 0; this.data = d;
          if (d.who && d.who !== this.who) { this.who = d.who; this.pastKey = ""; }
          this.draw(d);
        } catch {
          if (turn !== this.turn) return;
          if (++lost === 6) { this.now.replaceChildren(h("p", { class: "gone" }, this.T("Not on track right now. This page carries on by itself when they are back."))); this.own.replaceChildren(); this.rivals.replaceChildren(); this.place.replaceChildren(); }
        }
      }
      await new Promise(done => setTimeout(done, lost ? 1000 : Math.max(60, 220 - (performance.now() - began))));
    }
  }

  gap(g, sign = "+") {
    if (!g) return "–";
    return g.laps ? sign + (g.laps === 1 ? this.T("1 lap") : this.T("{0} laps", g.laps)) : `${sign}${g.s.toFixed(1)}`;
  }

  /** The order of the race, around the driver when not everybody fits. text: session and weather, for the top. */
  board(cars, text) {
    this.cars = cars;
    if (this.id == null || this.el.hidden) return;
    if (text) this.session.replaceChildren(...text);
    if (this.list.querySelector("button:active")) return;  // a button that is about to be pressed must not be taken away
    const n = wide.matches ? room(this.list, 2) : cars.length, at = cars.findIndex(c => c.id === this.id);
    const from = between(at - Math.floor(n / 2), 0, Math.max(0, cars.length - n)), best = Math.min(...cars.map(c => c.best ?? Infinity));
    this.list.replaceChildren(...cars.slice(from, from + n).map(c => h("li", { class: (c.id === this.id ? "on " : "") + (c.bot ? "" : "person") + (c.id === this.id && this.el.classList.contains("mine") ? " mine" : "") }, h("button", { type: "button", onclick: () => this.onpick(c.id) },
      h("b", {}, c.pos), h("span", {}, c.name), h("small", { class: "num" }, c.inPit ? this.T("pits") : c.pos === 1 ? "" : c.int ? this.gap(c.int) : ""), h("em", { class: "num" + (c.best && c.best === best ? " best" : "") }, lap(c.best))))));
  }

  draw(d) {
    const { T } = this, own = d.own;
    if (this.name !== d.name) this.name = this.title.textContent = d.name;
    this.me.hidden = d.bot;
    this.place.replaceChildren(h("strong", {}, d.pos), h("small", {}, T("of {0}", d.of)));
    this.sub.textContent = [d.car, d.power, d.licence && T("licence {0}", d.licence), d.bot && "bot"].filter(Boolean).join(" · ");
    if (this.picKey !== d.id + d.model) { this.picKey = d.id + d.model; this.pic.src = `/api/picture/${d.id}?${encodeURIComponent(d.model)}`; }

    // ------------------------------------------------ at this moment
    const gear = d.gear == null ? "–" : d.gear < 0 ? "R" : d.gear === 0 ? "N" : d.gear, ref = this.trail.used(d.against), delta = ref ? d.against[ref].delta : d.lap.delta;
    this.trail.draw(d);
    const rpm = own?.rpm ?? d.rpm ?? 0, top = own?.rpmLimiter > 1000 ? own.rpmLimiter : Math.max(d.revs || 1, 1), revs = between(rpm / top, 0, 1);
    const pedal = (label, value, kind) => h("div", { class: "pedal " + kind }, h("i", {}, h("b", { style: `height:${Math.round(between(Number(value) || 0, 0, 1) * 100)}%` })), h("small", {}, label));
    this.now.replaceChildren(
      h("div", { class: "leds", role: "img", "aria-label": T("{0} revs", Math.round(rpm)) }, Array.from({ length: 24 }, (x, i) => h("i", { class: revs * 24 > i ? (i > 20 ? "red" : i > 15 ? "yellow" : "green") : "" }))),
      h("div", { class: "nowrow" },
        h("div", { class: "big speed" }, h("strong", { class: "num" }, d.speed ?? "–"), h("small", {}, "km/h")),
        h("div", { class: "big gear" }, h("strong", {}, gear), h("small", {}, T("gear"))),
        h("div", { class: "pedals" }, own && pedal(T("Clutch"), own.clutch, "clutch"), pedal(T("Brake"), own ? own.brake : d.brake ? 1 : 0, "stop"), pedal(T("Throttle"), own?.gas ?? d.throttle, "gas")),
        h("div", { class: "running" }, h("small", {}, d.inPit ? T("In the pits") : T("Lap {0}", d.laps + 1), own?.isLapValid === false && !d.inPit ? h("span", { class: "flag" }, T("does not count")) : ""), h("strong", { class: "num" }, d.lap.ms == null || d.inPit ? "–" : lap(d.lap.ms / 1000).slice(0, -2)),
          h("span", { class: "delta num " + (delta == null ? "" : delta <= 0 ? "good" : "bad") }, delta == null ? "–" : signed(delta)), h("small", {}, ref == null && delta == null ? T("no best lap to compare yet") : ref === "best" ? T("against {0}", d.against.best.name) : T("against their best lap")))));
    this.car(d, own);

    // ------------------------------------------------ against the others
    const other = (o, label, sign, none) => o ? h("button", { type: "button", class: "rival", onclick: () => this.onpick(o.id) }, h("small", {}, label), h("strong", {}, o.name), h("small", {}, d.last && o.last ? this.pace(o.last, d.last) : T("best {0}", lap(sec(o.best)))),
      h("span", { class: "num" }, this.gap(o.gap, sign), h("small", {}, o.gap?.laps ? "" : o.metres != null && o.gap ? `s · ${o.metres} m` : o.gap ? "s" : ""))) : h("div", { class: "rival none" }, none);
    if (!this.rivals.querySelector(":active")) this.rivals.replaceChildren(other(d.ahead, T("Ahead"), "−", T("Nobody ahead")), other(d.behind, T("Behind"), "+", T("Nobody behind")));

    const n = d.sectors.length > 1, whole = [[T("Last lap"), d.last], [T("Best lap"), d.best], d.ideal && d.ideal <= d.best && [T("Best sectors added up"), d.ideal]].filter(Boolean);
    this.sectors.replaceChildren(h("div", { class: "times" }, whole.map(([k, v]) => h("div", {}, h("small", {}, k), h("strong", { class: "num" }, lap(sec(v))))), h("div", {}, h("small", {}, T("To the leader")), h("strong", { class: "num" }, d.pos === 1 ? T("leads") : this.gap(d.gap)))),
      n ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, T("Sector")), d.sectors.map((x, i) => h("th", {}, i + 1)))), h("tbody", {},
        h("tr", {}, h("th", {}, T("This lap")), d.sectors.map((x, i) => { const v = d.lap.sectors[i]; return h("td", { class: "num" + (v == null || x == null ? "" : v <= x ? " good" : " slow") }, part(v)); })),
        h("tr", {}, h("th", {}, T("Own best")), d.sectors.map((x, i) => h("td", { class: "num" + (x != null && x === d.fastest[i] ? " best" : "") }, part(x)))),
        h("tr", {}, h("th", {}, T("Fastest of all")), d.fastest.map(x => h("td", { class: "num" }, part(x)))))) : "");

    const key = JSON.stringify(d.history);
    if (key !== this.lapKey) { this.lapKey = key; this.lapList(d.history); }
    if (this.pastKey !== this.who + "|" + this.players()?.drivers.length) this.history();
  }

  // ------------------------------------------------ the car: tyres, brakes, fuel, damage

  wheel(w, name, right, d) {
    const { T } = this, core = w?.tyreCoreTemperature, best = w?.tyreOptimumTemperature, num = (v, digits = 0) => v == null ? "–" : v.toFixed(digits);
    const across = w && [w.tyreOutsideTemperature, w.tyreMiddleTemperature, w.tyreInsideTemperature].map(v => v ?? core), strips = across && (right ? across.reverse() : across);
    const state = core == null ? "" : (x => x < -0.15 ? T("cold") : x > 0.15 ? T("hot") : T("good"))(tyreHeat(core, best));
    // cars without a heat model for the brakes keep them at the temperature of the air for ever
    const disc = this.discs > 70 ? w?.discTemperature : null, wear = w?.tyreWear == null ? (d.tyres != null ? 100 - d.tyres : null) : between(w.tyreWear, 0, 1) * 100;
    const facts = [[T("Pressure"), w?.tyrePressure == null ? null : `${num(w.tyrePressure, 1)} psi`], [T("Wear"), wear == null ? null : `${num(wear, wear < 10 ? 1 : 0)}%`], [T("Brake"), disc == null ? null : `${num(disc)}°`], w?.suspensionDamage > 0.01 && [T("Suspension"), T("damaged")]].filter(x => x && (w || x[1] != null));
    return h("div", { class: "wheel" + (right ? " right" : "") },
      h("div", { class: "tyre", role: "img", "aria-label": `${name}: ${num(core)}° ${state}` }, (strips || [null, null, null]).map(v => h("i", { style: v == null ? "" : `background:${heat(tyreHeat(v, best))}` })), h("b", {}, w?.isBlown ? T("flat") : core == null ? "" : `${num(core)}°`)),
      h("i", { class: "disc", style: disc == null ? "" : `background:${heat(discHeat(disc))}` }),
      h("div", { class: "wfacts" }, h("strong", {}, name, state && h("small", {}, state)), facts.map(([k, v]) => h("span", {}, h("small", {}, k), h("em", { class: "num" }, v ?? "–")))));
  }

  car(d, own) {
    const { T } = this, w = own?.wheels || [];
    this.discs = Math.max(this.discs, ...w.map(x => x.discTemperature || 0));
    const zone = v => v > 0.5 ? heat(between(0.3 + v / 60, 0, 1)) : "", hurt = own && ["front", "rear", "left", "right"].some(k => own[k] > 0.5);
    const body = s("svg", { viewBox: "0 0 100 190", class: "carbody", role: "img", "aria-label": hurt ? T("Damage on the body") : T("No damage on the body") },
      s("path", { d: "M30 12 Q50 2 70 12 L74 60 L74 140 L70 178 Q50 186 30 178 L26 140 L26 60 Z", class: "shell" }), s("path", { d: "M34 70 Q50 62 66 70 L63 92 L37 92 Z M37 128 L63 128 L66 146 Q50 152 34 146 Z", class: "glass" }),
      ...[["front", "M30 12 Q50 2 70 12"], ["rear", "M30 178 Q50 186 70 178"], ["left", "M26 60 L26 140"], ["right", "M74 60 L74 140"]].map(([k, path]) => s("path", { d: path, class: "zone", style: zone(own?.[k] || 0) ? `stroke:${zone(own[k])}` : "" })));
    const g = own?.gx != null && h("div", { class: "gforce" }, s("svg", { viewBox: "-50 -50 100 100", role: "img", "aria-label": T("Forces on the driver") }, s("circle", { r: 46 }), s("circle", { r: 23 }), s("path", { d: "M-46 0H46M0 -46V46" }), s("circle", { class: "dot", r: 7, cx: between(own.gx * 15, -46, 46), cy: between(own.gz * 15, -46, 46) })), h("strong", { class: "num" }, `${Math.hypot(own.gx, own.gz).toFixed(1)} G`));
    const left = own?.fuelPerLap > 0.05 ? own.fuel / own.fuelPerLap : null, engine = own?.engineLifeLeft == null ? null : between(own.engineLifeLeft / 10, 0, 100), box = own?.gearboxDamage == null ? null : between(100 - own.gearboxDamage * 100, 0, 100);
    const gauge = (label, value, share, note, bad) => value != null && h("div", { class: "gauge" + (bad ? " bad" : "") }, h("small", {}, label), h("strong", { class: "num" }, value), h("i", {}, share != null && h("b", { style: `width:${between(share, 0, 1) * 100}%` })), h("small", {}, note || ""));
    const chip = (label, on, lit) => on && h("span", { class: "chip" + (lit ? " lit" : "") }, label);
    const chips = own && [chip(own.absMode > 0 ? `ABS ${own.absMode}` : "ABS", own.absModes > 0 || own.absMode > 0, own.absInAction), chip(own.tractionControlMode > 0 ? `TC ${own.tractionControlMode}` : "TC", own.tractionControlModes > 0 || own.tractionControlMode > 0, own.tractionControlInAction),
      chip("DRS", own.drsPresent, own.drsActive), chip(`ERS ${Math.round((own.kersCharge || 0) * 100)}%`, own.kersPresent, false), chip(T("Pit limiter"), own.manualPitsSpeedLimiterEnabled, true), chip(T("Brake balance {0}%", Math.round((own.brakeBias || 0) * 100)), own.brakeBias > 0, false),
      chip(T("Off the track"), own.wheelsOutside > 2, true)].filter(Boolean);
    this.own.replaceChildren(
      h("div", { class: "wheels" }, h("div", {}, this.wheel(w[0], T("Front left"), false, d), this.wheel(w[2], T("Rear left"), false, d)), h("div", { class: "middle" }, body, d.compound && h("span", { class: "chip" }, T("Tyres {0}", d.compound))),
        h("div", {}, this.wheel(w[1], T("Front right"), true, d), this.wheel(w[3], T("Rear right"), true, d))),
      own ? h("div", { class: "gauges" }, gauge(T("Fuel"), own.fuel == null ? null : `${own.fuel.toFixed(1)} l`, own.maxFuel ? own.fuel / own.maxFuel : null, left == null ? T("laps left: not known yet") : T("enough for {0} laps", left.toFixed(1)), left != null && left < 2),
        gauge(T("Engine"), engine == null ? null : `${Math.round(engine)}%`, engine / 100, own.waterTemperature > 0 ? T("water {0}°", Math.round(own.waterTemperature)) : "", engine < 50), gauge(T("Gearbox"), box == null ? null : `${Math.round(box)}%`, box / 100, "", box < 50), g)
        : h("p", { class: "why" }, d.bot ? T("The car of a bot is worked out by the server: it only knows how worn the tyres are.") : T("Waiting for the data of the car. It comes from the game of the driver, with Custom Shaders Patch, and only when this is turned on for the server.")),
      chips?.length ? h("div", { class: "chips" }, chips) : "");
  }

  /** The rival's last lap against the one of this driver. */
  pace(theirs, own) {
    const n = (theirs - own) / 1000;
    return Math.abs(n) < 0.05 ? this.T("same pace on the last lap") : n < 0 ? this.T("was {0} s faster on the last lap", Math.abs(n).toFixed(1)) : this.T("was {0} s slower on the last lap", n.toFixed(1));
  }

  lapList(all) {
    const { T } = this;
    if (!all.length) return this.laps.replaceChildren(h("h3", {}, T("Lap by lap")), h("p", { class: "why" }, T("The first lap shows up here as soon as it is done.")));
    const best = Math.min(...all.map(x => x.ms)), last = all.slice(-24), chart = h("div", { class: "lapchart" });
    if (last.length > 1) {
      // laps far off (out laps, crashes) would flatten the rest, so the scale ends at a bit over the middle one
      const mid = last.map(x => x.ms).sort((a, b) => a - b)[Math.floor(last.length / 2)], top = Math.max(mid + (mid - best) * 2, best * 1.01), low = best - (top - best) * 0.25;
      chart.setAttribute("role", "img"); chart.setAttribute("aria-label", T("Lap times: the shorter the bar, the faster the lap"));
      chart.append(...last.map(x => h("i", { class: x.ms === best ? "best" : x.pit ? "pit" : "", title: `${T("Lap {0}", x.n)}: ${lap(x.ms / 1000)}`, style: `height:${Math.round(between((x.ms - low) / (top - low), 0.05, 1) * 100)}%` })));
    }
    const sectors = Math.max(0, ...all.map(x => x.sectors?.length || 0)), body = h("tbody");
    this.laps.replaceChildren(h("h3", {}, T("Lap by lap")), last.length > 1 ? chart : "", h("table", {}, h("thead", {}, h("tr", {}, [T("Lap"), T("Time"), ...Array.from({ length: sectors }, (x, i) => "S" + (i + 1)), T("Pos."), "km/h"].map(x => h("th", {}, x)))), body));
    const taken = this.laps.lastChild.offsetTop - this.laps.firstChild.offsetTop + this.laps.lastChild.offsetHeight;
    body.replaceChildren(...all.slice(-(wide.matches ? room(this.laps, 1.9, taken) : 60)).reverse().map(x => h("tr", {}, h("td", { class: "num" }, x.n), h("td", { class: "num" + (x.ms === best ? " best" : "") }, lap(x.ms / 1000)), Array.from({ length: sectors }, (y, i) => h("td", { class: "num" }, part(x.sectors?.[i]))),
      h("td", { class: "num" }, x.pos + "."), h("td", { class: "num" }, Math.round(x.top)))));
  }

  /** What the player did on this server so far, in one line. The rest is on their own page. */
  history() {
    const { T } = this, all = this.players(), p = all?.drivers.find(x => x.id === this.who);
    this.pastKey = this.who + "|" + all?.drivers.length;
    this.past.hidden = this.about.hidden = !p;
    if (!p) return this.past.replaceChildren();
    this.about.href = "#drivers/" + p.id;
    const facts = [isFinite(bestOf(p, all.track)) && [T("Best lap on this track"), `${lap(bestOf(p, all.track) / 1000)} · ${rankOf(all, p, all.track)}.`], [T("Races"), p.races], [T("Wins"), p.wins], [T("Podiums"), p.podiums], [T("Laps"), p.laps],
      [T("Without cuts"), (p.known ? Math.round(p.clean / p.known * 100) : 0) + "%"], [T("Distance"), `${p.km} km`], [T("Safety"), p.safety ? `${p.safety.class} ${p.safety.points}` : T("after 20 km")], [T("Hits with cars"), p.contacts], [T("Hits with walls"), p.walls]].filter(Boolean);
    this.past.replaceChildren(h("h3", {}, T("On this server so far")), h("dl", { class: "facts" }, facts.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", { class: "num" }, v)))));
  }
}
