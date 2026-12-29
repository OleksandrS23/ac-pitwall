// A race that is over: the result, lap by lap, and the replay on the map. Used by both pages.
import { TrackMap } from "/map.js";
import { h, lap, clock, plural } from "/ui.js";

const NS = "http://www.w3.org/2000/svg";
const s = (tag, props, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};
const between = (v, a, b) => Math.max(a, Math.min(b, v));

/** A race as the server keeps it, ready to be shown: the positions come as the change since the one before, in tenths of a metre. */
export const unpack = d => ({ ...d, cars: d.cars.map((c, id) => ({ ...c, id, stops: c.stops || 0, history: c.history || [], places: c.places || [], path: (c.path || []).map(p => {
  const n = (p.length - 1) / 2, xy = new Float32Array(n * 2);
  for (let i = 0, x = 0, z = 0; i < n; i++) { x += p[1 + i * 2]; z += p[2 + i * 2]; xy[i * 2] = x / 10; xy[i * 2 + 1] = z / 10; }
  return { from: p[0], n, xy };
}) })) });

/** Where a car was, ms after the start. null while it was not on track. */
export function spot(car, t, step) {
  const k = t / step, part = car.path.find(p => k >= p.from && k <= p.from + p.n - 1);
  if (!part) return null;
  const i = Math.min(Math.floor(k - part.from), Math.max(0, part.n - 2)), u = k - part.from - i, at = (n, c) => part.xy[between(n, 0, part.n - 1) * 2 + c];
  return [0, 1].map(c => {  // a smooth line through the points around it
    const a = at(i - 1, c), b = at(i, c), d = at(i + 1, c), e = at(i + 2, c);
    return b + u * (d - a + u * (2 * a - 5 * b + 4 * d - e + u * (3 * (b - d) + e - a))) / 2;
  });
}
/** The last thing that was true at a moment, from a list of [moment, value]. */
const then = (list, k) => { let v = null; for (const [at, x] of list) { if (at > k) break; v = x; } return v; };

/** Small status pill for a traced lap: clean, cut, pit, or unconfirmed. */
export function markBadge(T, mark) {
  const m = mark === "clean" || mark === "cut" || mark === "pit" ? mark : "unknown";
  const label = { clean: T("Clean"), cut: T("Cut"), pit: T("Pits"), unknown: T("Unconfirmed") }[m];
  return h("span", { class: "mark " + m }, label);
}

const fastestOf = laps => {
  const all = (laps || []).slice().sort((a, b) => (a.mark !== "clean") - (b.mark !== "clean") || a.ms - b.ms);
  return all[0] || null;
};

/** Everything about one race. actions: the buttons at the top. page(name): the link to all about a driver, or null. compare(trackKey, lapId, againstId): link to compare two laps. The caller calls destroy() when it goes away. */
export class RaceView {
  constructor(race, { T, lang, me = "", actions = [], page = () => null, compare = null }) {
    Object.assign(this, { T, race, page, compare });
    this.own = race.cars.find(c => !c.bot && c.name === me);
    this.list = race.cars.filter(c => c.place).sort((a, b) => a.place - b.place);
    this.rest = race.cars.filter(c => !c.place);
    this.picked = (this.list.find(c => c.name === me) || this.list.find(c => !c.bot) || this.list[0] || race.cars[0]).id;
    this.kind = "places";
    this.sessionTab = "Race";
    this.sessionDriver = null;
    const when = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { dateStyle: "long", timeStyle: "short" }).format(race.at * 1000), first = this.list[0];
    const fast = this.list.filter(c => c.best).sort((a, b) => a.best - b.best)[0];
    this.table = h("div", { class: "table laps outcome" }); this.chart = h("div", { class: "racechart" }); this.lapbox = h("div"); this.title = h("h2"); this.link = h("span");
    this.el = h("div", { class: "past" }, h("div", { class: "row spread" }, h("h1", { tabIndex: -1, "data-share": "race:" + race.id }, `${race.track} · ${race.class}`), h("div", { class: "row" }, actions)),
      h("p", { class: "lead" }, [when, first && plural(first.laps, T("lap"), T("laps")), first && T("won by {0}", first.name), fast && `${T("fastest lap")}: ${fast.name}, ${lap(fast.best / 1000)}`].filter(Boolean).join(" · ")),
      this.replay(), h("section", { class: "panel" }, h("h2", {}, T("Result")), h("p", { class: "hint" }, T("Press a name to follow that driver on the map and in the charts.")), this.table),
      h("section", { class: "panel" }, h("div", { class: "row spread" }, h("div", { class: "row" }, this.title, this.link), this.kinds = h("div", { class: "row periods" })), this.chart, this.lapbox), this.touches());
    this.pick(this.picked);
  }

  destroy() { cancelAnimationFrame(this.frame); this.map?.destroy(); this.gone = true; }

  pick(id) {
    this.picked = id;
    if (this.map) this.map.selected = id;
    this.drawTable(); this.drawChart(); this.order();
  }

  // ------------------------------------------------ the replay

  replay() {
    const { T, race } = this;
    if (!race.map || !race.cars.some(c => c.path.length) || !race.length) return h("p", { class: "muted" }, T("There is no replay of this race."));
    const canvas = h("canvas", { role: "img", "aria-label": T("Replay of the race on the map") });
    this.map = new TrackMap(canvas, id => id != null && this.pick(id));
    this.map.place = c => spot(c, this.t, race.step);
    this.t = 0; this.speed = 4; this.playing = false;
    this.map.me = this.own?.id ?? null;
    this.map.setTrack(race.map);
    this.map.cars = new Map(race.cars.map(c => [c.id, { ...c, pos: c.grid || c.place || "" }]));
    this.go = h("button", { type: "button", class: "btn main", onclick: () => this.play(!this.playing) }, T("Play"));
    this.bar = h("input", { type: "range", min: 0, max: Math.ceil(race.length / 1000), step: 1, "aria-label": T("Moment of the race"), oninput: () => this.seek(Number(this.bar.value) * 1000) });
    this.bar.value = 0;
    this.time = h("span", { class: "num" }); this.timing = h("ol", { class: "timing" });
    const speed = h("select", { "aria-label": T("Speed"), onchange: () => (this.speed = Number(speed.value)) }, [1, 2, 4, 8, 16].map(n => h("option", { value: n, selected: n === this.speed }, `${n}×`)));
    return h("div", { class: "live" }, h("section", { class: "mapbox" }, h("div", { class: "canvas" }, h("div", { class: "stage" }, canvas)), h("div", { class: "player" }, this.go, this.bar, this.time, speed)), h("section", { class: "board" }, this.timing));
  }

  play(on) {
    if (on && this.t >= this.race.length) this.t = 0;
    this.playing = on; this.go.textContent = on ? this.T("Pause") : this.T("Play");
    let last = performance.now();
    const run = now => {
      if (!this.playing || this.gone) return;
      this.seek(this.t + Math.min(now - last, 250) * this.speed); last = now;
      if (this.t >= this.race.length) return this.play(false);
      this.frame = requestAnimationFrame(run);
    };
    cancelAnimationFrame(this.frame);
    if (on) this.frame = requestAnimationFrame(run);
  }

  seek(t) {
    this.t = between(t, 0, this.race.length);
    const second = Math.floor(this.t / 1000);
    if (document.activeElement !== this.bar || this.playing) this.bar.value = second;
    if (second !== this.second) { this.second = second; this.order(); }
  }

  /** Who was where at this moment of the replay. */
  order() {
    if (!this.map) return;
    const { T, race } = this, k = this.t / race.step;
    const now = race.cars.map(c => ({ c, pos: then(c.places, k) ?? c.grid ?? c.place ?? 999, laps: c.history.filter(x => x.t <= this.t).pop()?.n || 0, here: !!spot(c, this.t, race.step) })).filter(x => x.here).sort((a, b) => a.pos - b.pos);
    for (const x of now) this.map.cars.get(x.c.id).pos = x.pos;
    const most = Math.max(0, ...now.map(x => x.laps)), total = this.list[0]?.laps || 0;
    this.time.textContent = `${clock(this.t / 1000)} / ${clock(race.length / 1000)}` + (total ? ` · ${T("Lap {0} of {1}", Math.min(most + 1, total), total)}` : "");
    if (this.timing.querySelector("button:active")) return;
    const focus = [...this.timing.children].findIndex(x => x.contains(document.activeElement));
    this.timing.replaceChildren(...now.map(({ c, pos, laps }) => h("li", { class: (c.bot ? "" : "person ") + (c === this.own ? "mine " : "") + (c.id === this.picked ? "on" : "") }, h("button", { type: "button", "aria-pressed": String(c.id === this.picked), onclick: () => this.pick(c.id) },
      h("b", {}, pos), h("span", { class: "who" }, c.name, h("small", {}, c.car)), h("span", { class: "num laps" }, plural(laps, T("lap"), T("laps")))))));
    if (focus >= 0) this.timing.children[focus]?.firstChild.focus({ preventScroll: true });
  }

  // ------------------------------------------------ the result

  drawTable() {
    const { T } = this, best = Math.min(...this.list.map(c => c.best || Infinity)), grid = this.list.some(c => c.grid), stops = this.list.some(c => c.stops), hits = this.race.touches;
    const raceSess = (this.race.sessions || []).find(s => s.kind === "Race"), fastLap = raceSess && fastestOf(raceSess.laps);
    const compareFor = c => {
      if (!this.compare || !this.race.trackKey || !raceSess || c.bot) return null;
      const mine = fastestOf(raceSess.laps.filter(l => l.name === c.name));
      return mine && this.compare(this.race.trackKey, mine.id, fastLap && mine.id !== fastLap.id ? fastLap.id : "");
    };
    const allRows = [...this.list, ...this.rest], links = new Map(allRows.map(c => [c.id, compareFor(c)])), hasCompare = [...links.values()].some(Boolean);
    // the middle lap says more about the pace than the average, which one accident spoils
    const pace = c => { const all = c.history.slice(1).map(x => x.ms).sort((a, b) => a - b); return all.length > 1 ? all[Math.floor(all.length / 2)] : null; };
    const gained = c => { if (!c.grid || !c.place) return "–"; const n = c.grid - c.place; return h("span", { class: n > 0 ? "good" : n < 0 ? "bad" : "" }, n > 0 ? `▲ ${n}` : n < 0 ? `▼ ${-n}` : "="); };
    const heads = ["", T("Name"), T("Laps"), T("Gap"), T("Best lap"), T("Usual pace"), grid && T("Grid"), grid && T("Places won"), stops && T("Pit stops"), hits && T("Touches"), hasCompare && ""].filter(x => x !== false && x != null);
    this.table.replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, heads.map(x => h("th", {}, x)))), h("tbody", {}, allRows.map(c => h("tr", { class: (c.id === this.picked ? "here" : "") + (c === this.own ? " mine" : "") },
      h("td", {}, h("b", {}, c.place ?? "–")), h("td", {}, h("button", { type: "button", class: "link", "aria-pressed": String(c.id === this.picked), onclick: () => this.pick(c.id) }, c.name), h("small", {}, [c.car, c.bot && "bot", !c.place && T("not in the result")].filter(Boolean).join(" · "))),
      h("td", { class: "num" }, c.laps), h("td", { class: "num" }, c.place === 1 ? "" : c.gap || "–"), h("td", { class: "num" + (c.best && c.best === best ? " best" : "") }, lap(c.best && c.best / 1000)), h("td", { class: "num" }, lap(pace(c) && pace(c) / 1000)),
      grid && h("td", { class: "num" }, c.grid ?? "–"), grid && h("td", { class: "num" }, gained(c)), stops && h("td", { class: "num" }, c.stops), hits && h("td", { class: "num" }, hits.filter(x => x.who === c.name || x.other === c.name).length),
      hasCompare && h("td", { class: "num" }, links.get(c.id) && h("a", { class: "btn small", href: links.get(c.id) }, T("Compare"))))))));
  }

  // ------------------------------------------------ lap by lap

  drawChart() {
    const { T } = this, me = this.race.cars[this.picked], places = this.kind === "places";
    this.title.textContent = places ? T("Places, lap by lap") : T("Lap times of {0}", me.name);
    this.kinds.replaceChildren(...[["places", T("Places")], ["times", T("Lap times")]].map(([k, label]) => h("button", { type: "button", class: "btn", "aria-pressed": String(k === this.kind), onclick: () => { this.kind = k; this.drawChart(); this.kinds.querySelector("[aria-pressed=true]").focus(); } }, label)));
    const cars = this.list.filter(c => c.history.some(x => x.pos)), last = Math.max(0, ...this.list.map(c => c.history[c.history.length - 1]?.n || 0));
    this.lapbox.replaceChildren();
    const about = !me.bot && this.page(me.name);
    this.link.replaceChildren(about ? h("a", { class: "btn", href: about }, T("All about {0}", me.name)) : "");
    if (last < 2 || !places && me.history.length < 2) return void this.chart.replaceChildren(h("p", { class: "muted" }, T("Not enough laps for a chart.")));
    const others = places ? cars.filter(c => c !== me) : [], from = places && cars.some(c => c.grid) ? 0 : Math.min(...cars.map(c => c.history[0].n));
    const rows = places ? cars.map(c => [c, [...(c.grid ? [[0, c.grid]] : []), ...c.history.filter(x => x.pos).map(x => [x.n, x.pos])]]) : [[me, me.history.map(x => [x.n, x.ms])]];
    const W = 900, H = places ? Math.max(180, cars.length * 24 + 50) : 280, L = places ? 30 : 70, R = places ? 170 : 24, top = 14, low = H - 34;
    let lo, hi;
    if (places) { lo = 1; hi = Math.max(2, ...rows.flatMap(([, p]) => p.map(x => x[1]))); } else {
      const all = me.history.map(x => x.ms).sort((a, b) => a - b), mid = all[Math.floor(all.length / 2)];
      lo = all[0]; hi = Math.min(all[all.length - 1], Math.max(mid + (mid - lo) * 3, lo * 1.02));  // one very slow lap would flatten the rest
      if (hi <= lo) hi = lo + 1000;
    }
    const x = n => L + (n - from) / Math.max(1, last - from) * (W - L - R), y = v => top + (between(v, lo, hi) - lo) / (hi - lo) * (low - top);
    const path = p => "M" + p.map(([n, v]) => `${x(n).toFixed(1)} ${y(v).toFixed(1)}`).join("L"), every = Math.max(1, Math.ceil((last - from) / 12));
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": places ? T("Places, lap by lap") : T("Lap times of {0}", me.name) });
    for (let n = from; n <= last; n += every) svg.append(s("line", { x1: x(n), x2: x(n), y1: top, y2: low, class: "grid" }), s("text", { x: x(n), y: H - 12, "text-anchor": "middle" }, n || T("Grid")));
    if (places) for (let v = 1; v <= hi; v++) svg.append(s("text", { x: L - 12, y: y(v) + 4, "text-anchor": "end" }, v));
    else for (let i = 0; i < 4; i++) { const v = lo + (hi - lo) * i / 3; svg.append(s("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "grid" }), s("text", { x: L - 10, y: y(v) + 4, "text-anchor": "end" }, lap(v / 1000).slice(0, -2))); }
    const mine = c => (c === me ? "me" : c.bot ? "" : "person") + (c === this.own ? " own" : ""), used = new Set();
    for (const [c, p] of [...rows].sort((a, b) => (a[0] === me) - (b[0] === me) || b[0].bot - a[0].bot)) {
      if (p.length) svg.append(s("path", { d: path(p), class: "line " + mine(c) }));
      if (c === me) svg.append(...p.map(([n, v]) => s("circle", { cx: x(n), cy: y(v), r: 4, class: "dot" + (c === this.own ? " own" : "") })));
    }
    if (places) for (const [c, p] of rows) {  // a name stands where the line ends, or a bit lower when there is one already
      let v = p[p.length - 1]?.[1];
      if (v == null) continue;
      while (used.has(v)) v++;
      used.add(v);
      svg.append(s("text", { x: W - R + 12, y: Math.min(H - 4, top + (v - lo) / (hi - lo) * (low - top) + 4), class: "name " + mine(c) }, c.name.slice(0, 22)));
    }
    const tip = h("div", { class: "charttip", hidden: true }), cross = s("line", { y1: top, y2: low, class: "cross", visibility: "hidden" });
    svg.append(cross);
    svg.addEventListener("pointermove", e => {
      const box = svg.getBoundingClientRect(), n = between(Math.round(from + ((e.clientX - box.left) / box.width * W - L) / (W - L - R) * (last - from)), from, last), at = c => c.history.find(q => q.n === n);
      cross.setAttribute("x1", x(n)); cross.setAttribute("x2", x(n)); cross.setAttribute("visibility", "visible");
      const m = at(me), order = places ? rows.map(([c, p]) => [c, p.find(q => q[0] === n)?.[1]]).filter(q => q[1]).sort((a, b) => a[1] - b[1]) : [];
      tip.replaceChildren(h("strong", {}, n ? T("Lap {0}", n) : T("Grid")), ...(places ? order.map(([c, v]) => h("span", { class: mine(c) }, `${v}. ${c.name}`)) : [h("span", {}, m ? lap(m.ms / 1000) + (m.pit ? ` · ${T("pits")}` : "") : "–")]));
      tip.hidden = false;
      const px = x(n) / W * box.width;
      tip.style.left = `${px > box.width / 2 ? Math.max(0, px - tip.offsetWidth - 12) : px + 12}px`;
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
    this.chart.replaceChildren(h("div", { class: "chartbox" }, svg, tip));
    this.drawLaps(me);
  }

  drawLaps(me = this.race.cars[this.picked]) {
    const { T, race } = this, sessions = race.sessions || [];
    const tabs = [...new Set([...sessions.map(s => s.kind), ...(race.cars.some(c => c.history.length) ? ["Race"] : [])])];
    if (!tabs.includes(this.sessionTab)) this.sessionTab = tabs.includes("Race") ? "Race" : tabs[0];
    const bar = tabs.length > 1 ? h("div", { class: "segments sessiontabs", role: "group", "aria-label": T("Sessions") }, tabs.map(k => h("button", { type: "button", class: "btn", "aria-pressed": String(k === this.sessionTab), onclick: () => { this.sessionTab = k; this.drawLaps(me); } }, T(k)))) : "";
    const sess = sessions.find(s => s.kind === this.sessionTab), fast = sess && fastestOf(sess.laps);
    const link = sl => this.compare && race.trackKey && sl ? this.compare(race.trackKey, sl.id, fast && sl.id !== fast.id ? fast.id : "") : null;

    if (this.sessionTab === "Race") {
      const mine = sess ? sess.laps.filter(l => l.name === me.name) : [];
      const match = q => mine.find(l => l.n === q.n && Math.abs(l.ms - q.ms) <= 1) || mine.find(l => Math.abs(l.ms - q.ms) <= 1) || null;
      const rows = me.history.map(q => ({ q, sl: match(q) }));
      const hasMark = rows.some(r => r.sl || r.q.pit), hasCmp = rows.some(r => link(r.sl));
      const heads = [T("Lap"), T("Time"), hasMark && T("Status"), T("Place"), hasCmp && ""].filter(x => x !== false);
      return void this.lapbox.replaceChildren(bar, h("div", { class: "sessionlaps" }, h("h3", {}, T("Every lap of {0}", me.name)),
        !rows.length ? h("p", { class: "muted" }, T("No laps in this session.")) :
        h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, heads.map(t => h("th", {}, t)))),
          h("tbody", {}, rows.map(({ q, sl }) => {
            const href = link(sl);
            return h("tr", {}, h("td", { class: "num" }, q.n), h("td", { class: "num" + (q.ms === me.best ? " best" : "") }, lap(q.ms / 1000)),
              hasMark && h("td", {}, sl ? markBadge(T, sl.mark) : q.pit ? markBadge(T, "pit") : ""),
              h("td", { class: "num" }, q.pos ?? "–"),
              hasCmp && h("td", { class: "num" }, href && h("a", { class: "btn small", href }, T("Compare"))));
          }))))));
    }

    if (!sess?.laps?.length) return void this.lapbox.replaceChildren(bar, h("div", { class: "sessionlaps" }, h("p", { class: "muted" }, T("No laps in this session."))));
    const byDriver = new Map();
    for (const l of sess.laps) byDriver.set(l.name, [...(byDriver.get(l.name) || []), l]);
    const people = [...byDriver.entries()].map(([name, laps]) => ({ name, laps, best: fastestOf(laps), car: laps[0].car })).sort((a, b) => (a.best.mark !== "clean") - (b.best.mark !== "clean") || a.best.ms - b.best.ms);
    if (!people.some(p => p.name === this.sessionDriver)) this.sessionDriver = people.find(p => p.name === me.name)?.name || people[0].name;
    const picked = people.find(p => p.name === this.sessionDriver) || people[0], hasCmp = Boolean(this.compare && race.trackKey);
    const dHeads = [T("Name"), T("Car"), T("Laps"), T("Best lap"), hasCmp && ""].filter(x => x !== false);
    const lHeads = [T("Lap"), T("Time"), T("Car"), T("Status"), hasCmp && ""].filter(x => x !== false);
    this.lapbox.replaceChildren(bar, h("div", { class: "sessionlaps" },
      h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, dHeads.map(t => h("th", {}, t)))),
        h("tbody", {}, people.map(p => {
          const href = link(p.best);
          return h("tr", { class: p.name === picked.name ? "here" : "" },
            h("td", {}, h("button", { type: "button", class: "link", "aria-pressed": String(p.name === picked.name), onclick: () => { this.sessionDriver = p.name; this.drawLaps(me); } }, p.name)),
            h("td", {}, p.car), h("td", { class: "num" }, p.laps.length),
            h("td", { class: "num" + (fast && p.best.id === fast.id ? " best" : "") }, lap(p.best.ms / 1000)),
            hasCmp && h("td", { class: "num" }, href && h("a", { class: "btn small", href }, T("Compare"))));
        })))),
      h("h3", {}, T("Every lap of {0}", picked.name)),
      h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, lHeads.map(t => h("th", {}, t)))),
        h("tbody", {}, picked.laps.map(l => {
          const href = link(l);
          return h("tr", {}, h("td", { class: "num" }, l.n), h("td", { class: "num" + (l.id === picked.best.id ? " best" : "") }, lap(l.ms / 1000)),
            h("td", {}, l.car), h("td", {}, markBadge(T, l.mark)),
            hasCmp && h("td", { class: "num" }, href && h("a", { class: "btn small", href }, T("Compare"))));
        }))))));
  }

  // ------------------------------------------------ who touched whom

  touches() {
    const { T, race } = this;
    if (!race.touches) return "";
    const lapAt = (name, t) => (race.cars.find(c => c.name === name)?.history.filter(x => x.t <= t).pop()?.n || 0) + 1;
    const look = x => { this.play(false); const c = race.cars.find(c => c.name === x.who); if (c) this.pick(c.id); this.seek(Math.max(0, x.t - 5000)); this.speed = 1; this.map.canvas.closest(".live").querySelector("select").value = 1; this.play(true); this.map.canvas.scrollIntoView({ block: "center" }); };
    return h("section", { class: "panel" }, h("h2", {}, T("Touches")), !race.touches.length ? h("p", { class: "muted" }, T("Nobody touched anything.")) : [h("p", { class: "hint" }, T("What the server noticed. It does not say whose fault it was.")),
      h("ul", { class: "history" }, race.touches.map(x => h("li", {}, h("span", {}, h("strong", {}, x.other ? T("{0} and {1}", x.who, x.other) : T("{0} and a wall", x.who)), h("small", {}, `${clock(x.t / 1000)} · ${T("Lap {0}", lapAt(x.who, x.t))}`)), this.map && h("button", { type: "button", class: "btn", onclick: () => look(x) }, T("Watch")))))]);
  }
}

/** The list of races. open(r) is what its button does: a link to go to, or work to do. extra(r): more buttons. */
export function raceList({ T, lang, races, open, empty, extra = () => "" }) {
  const when = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  if (!races.length) return h("p", { class: "lead" }, empty);
  return h("ul", { class: "results wide" }, races.map(r => h("li", {}, h("div", {}, h("strong", {}, `${r.track} · ${r.class}`),
    h("small", {}, [when.format(r.at * 1000), plural(r.laps, T("lap"), T("laps")), T("won by {0}", r.winner), r.fastest && `${T("fastest lap")} ${lap(r.fastest.ms / 1000)}, ${r.fastest.name}`].filter(Boolean).join(" · ")),
    h("small", {}, r.people.map(p => `${p.place}. ${p.name}`).join(", "))), h("div", { class: "row" }, open(r), extra(r)))));
}
