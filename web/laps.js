// Two laps of the same track next to each other: on the map, corner by corner and along the lap, to see where the time goes.
// pitwall/laps.py keeps the laps and works out the difference. c is the same as in people.js, with laps: every lap that can be compared.
import { h, lap } from "/ui.js";
import { shareButton } from "/people.js";

const NS = "http://www.w3.org/2000/svg";
const s = (tag, props = {}, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) if (v != null) el.setAttribute(k, v);
  el.append(...kids.filter(x => x != null));
  return el;
};
const between = (v, a, b) => Math.max(a, Math.min(b, v));
/** ms as seconds with a sign. A real minus, like everywhere on the page. */
const signed = (ms, digits = 2) => { const t = Math.abs(ms / 1000).toFixed(digits); return Number(t) ? (ms > 0 ? "+" : "−") + t : t; };
const line = (xs, ys, from = 0, to = xs.length - 1) => { let d = ""; for (let i = from; i <= to; i++) d += `${i === from ? "M" : "L"}${xs[i].toFixed(1)} ${ys[i].toFixed(1)}`; return d; };

/** The tracks with at least two laps: with one there is nothing to compare. */
export const comparable = laps => (laps || []).filter(t => t.laps.length > 1);
export const hashOf = (key, a = "", b = "") => "#laps/" + [encodeURIComponent(key), a, b].join("/").replace(/\/+$/, "");
/** The link from a best lap to this page. who, other: drivers. null when there is nothing to compare it with. */
export const lapsLink = (c, key, who, other = "") => { const t = comparable(c.laps).find(t => t.key === key); return t && [who, other].every(w => !w || t.laps.some(x => x.who === w)) ? hashOf(key, who, other) : null; };

const isSession = x => /^[0-9a-f]{8}-\d+$/.test(x || "");
const sidOf = x => x.split("-", 1)[0];

/** Which two laps to begin with. one and other: a lap, a driver or nothing. */
export function pickTwo(track, me, one, other, sessionLaps = []) {
  const best = track?.laps || [], all = [...sessionLaps, ...best];
  const find = x => x && (all.find(l => l.id === x) || best.find(l => l.who === x) || all.find(l => l.who === x));
  const a = find(one) || best.find(l => l.name === me && l !== find(other)) || all.find(l => l !== find(other) && l !== all[0]) || all[0];
  let b = find(other);
  if (!b || b === a) {
    if (a?.fromSession) {
      const others = sessionLaps.filter(l => l.id !== a.id).sort((x, y) => (x.mark !== "clean") - (y.mark !== "clean") || x.ms - y.ms);
      b = others[0] || best.find(l => l.id !== a.id) || all.find(l => l.id !== a.id);
    } else {  // the next one that is faster, in the same car if there is one. For the fastest of all their own last lap, or the second
      const faster = best.filter(l => l.kind === "best" && l !== a && l.who !== a.who && l.ms <= a.ms).reverse();
      b = faster.find(l => l.car === a.car) || faster[0] || best.find(l => l !== a && l.who === a.who) || all.find(l => l !== a);
    }
  }
  return [a, b];
}

/** The page. get asks the server, moved(hash) puts the choice in the address. */
export function lapsView(c, id, { get, moved }) {
  const { T } = c;
  let [key, one, other] = id.split("/"), shown = "", asked = "", now = null, destroyed = false;
  const sessions = new Map(), loading = new Set();
  try { key = decodeURIComponent(key || ""); } catch { key = ""; }
  const body = h("div"), picks = h("div", { class: "lappicks" }), quick = h("div", { class: "row quickcompare" });
  const el = h("article", { class: "compared" }, h("a", { class: "up", href: "#drivers" }, T("All drivers")), h("div", { class: "row spread" }, h("h1", { tabIndex: -1 }, T("Where the time goes")), shareButton(c)), picks, quick, body);
  const when = new Intl.DateTimeFormat(c.lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "short" });

  const needSessions = () => {
    const want = [one, other].filter(isSession).map(sidOf).filter(s => !sessions.has(s) && !loading.has(s));
    if (!want.length) return false;
    for (const s of want) {
      loading.add(s);
      get("session/" + s).then(d => { sessions.set(s, d); loading.delete(s); if (!destroyed) update(); }, () => { sessions.set(s, null); loading.delete(s); if (!destroyed) update(); });
    }
    return true;
  };

  const sessionLapsFor = trackKey => {
    const out = [], seen = new Set();
    for (const d of sessions.values()) {
      if (!d || (trackKey && d.track !== trackKey)) continue;
      for (const l of d.laps) if (!seen.has(l.id)) { seen.add(l.id); out.push({ ...l, fromSession: true, sessionKind: d.kind, kind: "session", sid: d.id }); }
    }
    return out;
  };

  const update = () => {
    if (!c.laps) return void body.replaceChildren(h("p", { class: "muted" }, T("Loading…")));
    if (needSessions() || [one, other].filter(isSession).some(x => loading.has(sidOf(x)))) return void body.replaceChildren(h("p", { class: "muted" }, T("Loading…")));
    const loadedTrack = [...sessions.values()].find(Boolean)?.track;
    const baseTracks = comparable(c.laps), allTracks = [...(c.laps || [])];
    if (loadedTrack && !allTracks.some(t => t.key === loadedTrack)) {
      const d = [...sessions.values()].find(x => x?.track === loadedTrack);
      allTracks.push({ key: loadedTrack, track: d.trackTitle || loadedTrack, laps: [] });
    }
    const tracks = allTracks.filter(t => t.laps.length + sessionLapsFor(t.key).length > 1);
    if (!tracks.length) { picks.replaceChildren(); quick.replaceChildren(); return void body.replaceChildren(h("p", { class: "lead" }, T("There are no two laps on the same track yet. Laps without cuts are kept from now on, and show up here by themselves."))); }
    const track = tracks.find(t => t.key === key) || (loadedTrack && tracks.find(t => t.key === loadedTrack)) || baseTracks.find(t => t.key === c.players?.track) || tracks[0];
    const sLaps = sessionLapsFor(track.key);
    const [a, b] = pickTwo(track, c.me, one, other, sLaps);
    if (!a || !b) { picks.replaceChildren(); quick.replaceChildren(); return void body.replaceChildren(h("p", { class: "lead" }, T("There are no two laps on the same track yet. Laps without cuts are kept from now on, and show up here by themselves."))); }
    [key, one, other] = [track.key, a.id, b.id];
    moved(hashOf(key, one, other).slice(1));
    const k = JSON.stringify([tracks.map(t => t.key), sLaps.map(l => l.id), one, other, c.me]);
    if (k !== shown && !picks.contains(document.activeElement)) { shown = k; choose(tracks, track, sLaps, a, b); }
    load(track, a, b);
  };

  function choose(tracks, track, sLaps, a, b) {
    const markNote = l => l.mark === "cut" ? ` (${T("cut")})` : l.mark === "pit" ? ` (${T("pits")})` : l.mark === "unknown" ? ` (${T("unconfirmed")})` : "";
    const optText = l => l.fromSession
      ? `${T("Lap {0}", l.n)} · ${lap(l.ms / 1000)} · ${l.name} · ${l.car}${markNote(l)}`
      : `${lap(l.ms / 1000)} · ${l.name} · ${l.car}${l.kind === "last" ? ` · ${T("last lap, {0}", when.format(l.at * 1000))}` : ""}`;
    const opts = list => list.map(l => h("option", { value: l.id, selected: l.id === value }, optText(l)));
    let value = "";
    const pickLap = (label, cur, go, cls) => {
      value = cur;
      const sel = h("select", { onchange: e => { go(e.target.value); shown = ""; e.target.blur(); update(); } });
      if (sLaps.length && track.laps.length) sel.append(h("optgroup", { label: T("This session") }, opts(sLaps)), h("optgroup", { label: T("Best laps") }, opts(track.laps)));
      else sel.append(...opts(sLaps.length ? sLaps : track.laps));
      return h("label", { class: cls }, h("span", {}, label), sel);
    };
    const pickTrack = h("label", {}, h("span", {}, T("Track")), h("select", { onchange: e => { key = e.target.value; one = other = ""; shown = ""; e.target.blur(); update(); } }, tracks.map(t => h("option", { value: t.key, selected: t.key === track.key }, t.track))));
    picks.replaceChildren(pickTrack,
      pickLap(T("This lap"), one, v => { if (v === other) other = one; one = v; }, "one"),
      pickLap(T("Against"), other, v => { if (v === one) one = other; other = v; }, "other"),
      h("button", { type: "button", class: "btn", onclick: () => { [one, other] = [other, one]; shown = ""; update(); } }, T("Swap")));
    if (a.fromSession) {
      const fastSess = sLaps.slice().sort((x, y) => (x.mark !== "clean") - (y.mark !== "clean") || x.ms - y.ms)[0];
      const myBest = track.laps.find(l => l.kind === "best" && (a.who ? l.who === a.who : l.name === a.name));
      const record = track.laps.find(l => l.kind === "best") || track.laps[0];
      const presets = [[T("Fastest in session"), fastSess], [T("My best"), myBest], [T("Track record"), record]].filter(([, l]) => l && l.id !== a.id);
      quick.replaceChildren(...presets.map(([label, l]) => h("button", { type: "button", class: "btn small", "aria-pressed": String(b.id === l.id), onclick: () => { other = l.id; shown = ""; update(); } }, label)));
      quick.hidden = !presets.length;
    } else {
      quick.replaceChildren(); quick.hidden = true;
    }
  }

  async function load(track, a, b) {
    const want = JSON.stringify([a, b]);
    if (want === asked) return;
    asked = want;
    if (!now) body.replaceChildren(h("p", { class: "muted" }, T("Loading…")));
    try {
      const d = await get(`laps/${a.id}/${b.id}`);
      if (want !== asked || destroyed) return;
      now?.destroy();
      now = new Two(c, d, a, b);
      body.replaceChildren(now.el);
      now.layout();
    } catch {
      if (want !== asked || destroyed) return;
      now?.destroy(); now = null; asked = "";
      body.replaceChildren(h("p", { class: "lead" }, T("No connection. Try again.")), h("button", { type: "button", class: "btn", onclick: update }, T("Try again")));
    }
  }
  return { el, update, ready: c.laps ? null : c.loadLaps(), destroy: () => { destroyed = true; now?.destroy(); } };
}

/** The two laps. a is the one that is looked at, b the one it is measured against. */
class Two {
  constructor(c, d, a, b) {
    Object.assign(this, { c, d, a, b, T: c.T, n: d.gap.length - 1, part: null });
    const { T } = c, total = a.ms - b.ms, worst = d.parts.filter(p => p.ms >= 30).sort((x, y) => y.ms - x.ms).slice(0, 3);
    // two laps of one driver need another word than the name
    this.names = a.name === b.name ? [a, b].map(l => l.fromSession ? T("Lap {0}", l.n) : l.kind === "last" ? T("last lap") : T("best lap")) : [a.name, b.name];
    const flagged = [a, b].some(l => l.mark === "cut" || l.mark === "pit");
    const says = !total ? T("Both laps took the same time.") : total > 0 ? T("{0} is {1} s behind {2}.", this.names[0], Math.abs(total / 1000).toFixed(3), this.names[1]) : T("{0} is {1} s ahead of {2}.", this.names[0], Math.abs(total / 1000).toFixed(3), this.names[1]);
    this.map = h("div", { class: "lapmap" }); this.whole = h("button", { type: "button", class: "btn", hidden: true, onclick: () => this.pick(null) }, T("Whole track")); this.list = h("ol", { class: "parts" });
    this.tip = h("p", { class: "lapnow num" }); this.legend = h("div", { class: "maplegend" }); this.chart = h("div", { class: "racechart" });
    this.el = h("div", {}, h("p", { class: "lapsum" }, h("strong", {}, says), worst.length > 0 && [" ", T("Most time is lost here: {0}.", worst.map(p => `${this.called(p)} (${signed(p.ms)})`).join(", "))]),
      a.car !== b.car && h("p", { class: "hint" }, T("The cars are not the same, so part of the difference is the car.")),
      flagged && h("p", { class: "hint" }, T("One of these laps had a cut or went through the pits.")),
      h("div", { class: "lapgrid" }, h("section", { class: "mapbox" }, h("div", { class: "row spread maptop" }, this.legend, this.whole), this.map), h("section", {}, h("h2", {}, T("Corner by corner")), h("p", { class: "hint" }, T("Press one to see it from close by.")), this.list)),
      h("section", { class: "panel" }, h("div", { class: "row spread" }, h("h2", {}, T("Along the lap")), h("div", { class: "keys" }, this.key("one", this.names[0]), this.key("other", this.names[1]))), this.tip, this.chart,
        h("p", { class: "hint" }, [d.laps.every(l => l.brk) ? T("The server tells whether the brake is pressed, not how hard.") : T("This server does not tell the pedals. Braking is worked out from the speed."), " ", T("Positions come a few times a second, so a few metres or hundredths can be off.")])));
    this.watch = new ResizeObserver(() => this.layout());
    this.watch.observe(this.map);
    this.drawList(); this.drawChart(); this.at(null);
  }

  destroy() { this.watch.disconnect(); }
  key(cls, name) { return h("span", { class: "key " + cls }, h("i"), name); }
  called(p) { return p.kind === "straight" ? this.T("Start") : p.name || this.T("Corner {0}", p.no); }

  pick(p) {
    this.part = this.part === p ? null : p;
    this.whole.hidden = !this.part;
    this.drawList(); this.layout(); this.drawChart(); this.at(null);
  }

  /** What one does differently from the other in a corner. */
  why(p) {
    const { T } = this, out = [];
    if (p.kind === "straight") return "";
    const v = p.slowest[0] - p.slowest[1];
    if (Math.abs(p.brake || 0) >= 15) out.push(p.brake < 0 ? T("brakes {0} m earlier", -p.brake) : T("brakes {0} m later", p.brake));
    if (Math.abs(v) >= 3) out.push(v < 0 ? T("{0} km/h slower in the middle", -v) : T("{0} km/h faster in the middle", v));
    if (Math.abs(p.throttle || 0) >= 15) out.push(p.throttle > 0 ? T("full throttle {0} m later", p.throttle) : T("full throttle {0} m earlier", -p.throttle));
    if (Math.abs(p.ms) >= 50) { const share = p.out / p.ms; if (share > .7) out.push(T("mostly on the way out")); else if (share < .3) out.push(T("mostly on the way in")); }
    return out.join(" · ");
  }

  drawList() {
    const { d } = this, most = Math.max(50, ...d.parts.map(p => Math.abs(p.ms))), focus = [...this.list.children].findIndex(x => x.contains(document.activeElement));
    this.list.replaceChildren(...d.parts.map(p => {
      const size = Math.abs(p.ms) / most * 50, why = this.why(p);
      return h("li", {}, h("button", { type: "button", "aria-pressed": String(p === this.part), onclick: () => this.pick(p) }, h("b", {}, p.no || ""), h("span", {}, h("strong", {}, this.called(p)), why && h("small", {}, why)),
        h("i", { class: "way2 " + (p.ms > 0 ? "lost" : "won"), "aria-hidden": "true" }, h("u", { style: `width:${size}%;${p.ms > 0 ? "left" : "right"}:50%` })), h("span", { class: "num" }, signed(p.ms))));
    }));
    if (focus >= 0) this.list.children[focus]?.firstChild.focus({ preventScroll: true });
  }

  // ------------------------------------------------ the map

  layout() {
    const W = this.map.clientWidth, H = this.map.clientHeight, { d, n, part, T } = this, [a, b] = d.laps;
    if (!W || !H) return;
    // turned when it fills the space better that way, like the live map
    const from = part ? part.from : 0, to = part ? part.to : n, xs = [], zs = [];
    const m = Math.round(150 / d.length * n), close = part?.low != null ? [Math.max(from, part.low - m), Math.min(to, part.low + m)] : [from, to];  // of a corner only what is around it
    for (const l of [a, b]) for (let i = close[0]; i <= close[1]; i++) { xs.push(l.x[i]); zs.push(l.z[i]); }
    const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)], pad = 40, scale = (w, t) => Math.min((W - pad * 2) / Math.max(w, 40), (H - pad * 2) / Math.max(t, 40));
    const turn = part ? this.turned : (this.turned = scale(z1 - z0, x1 - x0) > scale(x1 - x0, z1 - z0) * 1.15), k = turn ? scale(z1 - z0, x1 - x0) : scale(x1 - x0, z1 - z0);
    const mx = (x0 + x1) / 2, mz = (z0 + z1) / 2, place = (x, z) => turn ? [(z - mz) * k + W / 2, (mx - x) * k + H / 2] : [(x - mx) * k + W / 2, (z - mz) * k + H / 2];
    this.lines = [a, b].map(l => { const p = l.x.map((x, i) => place(x, l.z[i])); return [p.map(q => q[0]), p.map(q => q[1])]; });
    const svg = s("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": T("The track, with the places where time is lost and won") }), [one, two] = this.lines;
    if (part) {
      svg.append(s("path", { d: line(...two), class: "drove other" }), s("path", { d: line(...one), class: "drove one" }));
    } else {
      svg.append(s("path", { d: line(...two) + "Z", class: "edge" }));
      // how fast the gap grows, a bit smoothed: one uneven position must not paint a place
      const r = Math.max(2, Math.round(n / 120)), rate = Array.from({ length: n }, (x, i) => { const p = Math.max(0, i - r), q = Math.min(n, i + r + 1); return (d.gap[q] - d.gap[p]) / (q - p); });
      const top = Math.max(1, [...rate].map(Math.abs).sort((x, y) => x - y)[Math.floor(n * .92)]), level = x => Math.abs(x) < Math.max(.4, top * .15) ? 0 : (x > 0 ? 1 : -1) * (Math.abs(x) > top * .55 ? 2 : 1);
      const pieces = [];
      for (let i = 0; i < n; i++) { const l = level(rate[i]), z = pieces[pieces.length - 1]; if (z && z[0] === l) z[2] = i + 1; else pieces.push([l, i, i + 1]); }
      for (const [l, i, j] of pieces.sort((x, y) => Math.abs(x[0]) - Math.abs(y[0]))) svg.append(s("path", { d: line(...two, i, j), class: "piece " + ["won2", "won1", "same", "lost1", "lost2"][l + 2] }));
      const [ax, ay, bx, by] = [two[0][0], two[1][0], two[0][2], two[1][2]], long = Math.hypot(bx - ax, by - ay) || 1, nx = -(by - ay) / long * 9, ny = (bx - ax) / long * 9;
      svg.append(s("path", { d: `M${ax - nx} ${ay - ny}L${ax + nx} ${ay + ny}`, class: "start" }));
      const used = [];
      for (const p of [...d.parts].filter(p => p.no).sort((x, y) => Math.abs(y.ms) - Math.abs(x.ms))) {  // outside of the corner, where there is room
        const i = p.low, w = Math.max(3, Math.round(n / 60)), q = between(i - w, 0, n), t = between(i + w, 0, n), ox = two[0][i] - (two[0][q] + two[0][t]) / 2, oy = two[1][i] - (two[1][q] + two[1][t]) / 2, o = Math.hypot(ox, oy) || 1;
        const x = between(two[0][i] + ox / o * 20, 10, W - 10), y = between(two[1][i] + oy / o * 20, 10, H - 10);
        if (used.some(u => Math.hypot(u[0] - x, u[1] - y) < 18)) continue;
        used.push([x, y]);
        const name = s("text", { x, y: y + 4, "text-anchor": "middle" }, String(p.no));
        name.addEventListener("click", () => this.pick(p));
        svg.append(name);
      }
    }
    this.dots = ["other", "one"].map(k => s("circle", { r: 7, class: "dot " + k, visibility: "hidden" }));
    svg.append(...this.dots);
    const near = e => {
      const box = svg.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
      let best = null, far = 40;
      for (let i = from; i <= to; i++) { const q = Math.hypot(two[0][i] - x, two[1][i] - y); if (q < far) { far = q; best = i; } }
      return best;
    };
    svg.addEventListener("pointermove", e => this.at(near(e)));
    svg.addEventListener("pointerleave", () => this.at(null));
    svg.addEventListener("click", e => { const i = near(e); if (!part && i != null && e.target.tagName !== "text") this.pick(d.parts.find(p => i >= p.from && i <= p.to)); });
    this.map.replaceChildren(svg);
    this.legend.replaceChildren(...(part ? [h("strong", {}, this.called(part)), this.key("one", this.names[0]), this.key("other", this.names[1])]
      : [this.key("lost", T("{0} loses time", this.names[0])), this.key("won", T("{0} wins time", this.names[0]))]));
  }

  // ------------------------------------------------ along the lap

  drawChart() {
    const { d, T, part, n } = this, [a, b] = d.laps, W = 1000, L = 52, R = 14, from = part ? part.from : 0, to = part ? part.to : n;
    const x = i => L + (i - from) / Math.max(1, to - from) * (W - L - R), all = Array.from({ length: to - from + 1 }, (z, i) => from + i), svg = s("svg", { role: "img", "aria-label": T("Gap, speed and pedals along the lap") });
    let top = 0;
    const panel = (title, height, lo, hi, ticks, series, unit = v => v) => {
      const y = v => top + 26 + (hi - v) / (hi - lo || 1) * height;
      svg.append(s("text", { x: L, y: top + 15, class: "ptitle" }, title));
      for (const v of ticks) svg.append(s("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: v === 0 && lo < 0 ? "grid zero" : "grid" }), s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, unit(v)));
      for (const [cls, values] of series) svg.append(s("path", { d: "M" + all.map(i => `${x(i).toFixed(1)} ${y(values[i]).toFixed(1)}`).join("L"), class: "lapline " + cls }));
      top += height + 40;
    };
    const steps = (lo, hi, most) => { const raw = (hi - lo) / most, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map(m => m * p).find(m => m >= raw), out = []; for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(Math.round(v * 1e6) / 1e6); return out; };
    const cut = l => all.map(i => l[i]), gap = d.gap.map(v => (v - (part ? d.gap[from] : 0)) / 1000), g = cut(gap), lo = Math.min(-.05, ...g), hi = Math.max(.05, ...g);
    for (const p of d.parts) if (p.from > from && p.from < to) svg.append(s("line", { x1: x(p.from), x2: x(p.from), y1: 26, y2: 0, class: "mark" }));
    panel(part ? T("Gap in this part, in seconds (up: {0} loses)", this.names[0]) : T("Gap in seconds (up: {0} loses)", this.names[0]), 110, lo, hi, steps(lo, hi, 4), [["one", gap]], v => signed(v * 1000, hi - lo < .4 ? 2 : 1));
    const speeds = [...cut(a.v), ...cut(b.v)], v0 = Math.floor(Math.min(...speeds) / 20) * 20, v1 = Math.ceil(Math.max(...speeds) / 20) * 20;
    panel(T("Speed in km/h"), 170, v0, v1, steps(v0, v1, 5), [["other", b.v], ["one", a.v]]);
    if (a.thr && b.thr) panel(T("Throttle in %"), 60, 0, 100, [0, 100], [["other", b.thr], ["one", a.thr]]);
    if (a.brk && b.brk) {
      svg.append(s("text", { x: L, y: top + 15, class: "ptitle" }, T("Brake")));
      [["one", a.brk], ["other", b.brk]].forEach(([cls, v], r) => {
        for (let i = from; i < to; i++) if (v[i]) { let j = i; while (j < to && v[j]) j++; svg.append(s("rect", { x: x(i), y: top + 26 + r * 14, width: Math.max(2, x(j) - x(i)), height: 10, rx: 2, class: "pressed " + cls })); i = j; }
      });
      top += 58;
    }
    svg.setAttribute("viewBox", `0 0 ${W} ${top}`);
    for (const m of svg.querySelectorAll(".mark")) m.setAttribute("y2", top - 6);
    if (!part) for (const p of d.parts) if (p.no) svg.append(s("text", { x: x(p.low), y: top + 10, "text-anchor": "middle" }, String(p.no)));
    if (!part) svg.setAttribute("viewBox", `0 0 ${W} ${top + 16}`);
    this.cross = s("line", { y1: 22, y2: top - 6, class: "cross", visibility: "hidden" }); svg.append(this.cross);
    this.where = x;
    svg.addEventListener("pointermove", e => { const box = svg.getBoundingClientRect(), v = ((e.clientX - box.left) / box.width * W - L) / (W - L - R); this.at(between(Math.round(from + v * (to - from)), from, to)); });
    svg.addEventListener("pointerleave", () => this.at(null));
    this.chart.replaceChildren(h("div", { class: "chartbox" }, svg));
  }

  /** The same place on the map and in the charts, and what both did there. null: nowhere. */
  at(i) {
    const { T, d, part } = this, [a, b] = d.laps, off = i == null;
    this.cross.setAttribute("visibility", off ? "hidden" : "visible");
    this.dots?.forEach((dot, k) => { dot.setAttribute("visibility", off ? "hidden" : "visible"); if (!off) { dot.setAttribute("cx", this.lines[1 - k][0][i]); dot.setAttribute("cy", this.lines[1 - k][1][i]); } });
    if (off) return void this.tip.replaceChildren(h("span", { class: "muted" }, T("Move over the map or the lines to see both at the same place.")));
    this.cross.setAttribute("x1", this.where(i)); this.cross.setAttribute("x2", this.where(i));
    const pedals = l => [l.thr && T("throttle {0}%", Math.round(l.thr[i])), l.brk?.[i] && T("braking")].filter(Boolean).join(", ");
    const says = (cls, name, l) => h("span", { class: "key " + cls }, h("i"), h("span", {}, name, ": ", h("strong", {}, `${Math.round(l.v[i])} km/h`), pedals(l) && `, ${pedals(l)}`));
    this.tip.replaceChildren(h("span", {}, `${Math.round(i / this.n * d.length)} m · `, h("strong", {}, `${signed(d.gap[i] - (part ? d.gap[part.from] : 0))} s`)), says("one", this.names[0], a), says("other", this.names[1], b));
  }
}
