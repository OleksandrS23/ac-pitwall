// The card of one driver on the friends' page: the race right now, lap by lap, and everything they did on this server.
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

/**
 * T translates, find gives what is known: the car on track by id, the player by "who" and the list of players.
 * onclose, onpick(id) and onme(name) tell the page what was pressed.
 */
export class DriverCard {
  constructor({ T, lang, get, players, onclose, onpick, onme }) {
    Object.assign(this, { T, get, players, onclose, onpick, onme });
    this.day = new Intl.DateTimeFormat(lang === "pt" ? "pt-PT" : "en-GB", { day: "numeric", month: "long" });
    this.id = this.who = null; this.data = null; this.turn = 0;
    this.pic = h("img", { alt: "", class: "carpic", hidden: true });
    this.pic.addEventListener("load", () => (this.pic.hidden = false));
    this.pic.addEventListener("error", () => (this.pic.hidden = true));
    this.title = h("h2", { tabIndex: -1 }); this.sub = h("p", { class: "muted" }); this.place = h("div", { class: "place" });
    this.me = h("button", { type: "button", class: "btn", onclick: () => this.onme(this.name) });
    this.now = h("div"); this.race = h("div"); this.laps = h("div"); this.past = h("div");
    this.el = h("section", { class: "panel driver", hidden: true, "aria-label": T("Driver") },
      h("div", { class: "dhead" }, this.place, h("div", { class: "dname" }, this.title, this.sub), this.pic,
        h("div", { class: "row dbtns" }, this.me, h("button", { type: "button", class: "btn quiet", onclick: () => this.onclose() }, T("Close")))),
      this.now, this.race, this.laps, this.past);
  }

  /** id: the car on track, or null. who: the player in the statistics, or null. */
  open(id, who, name, me) {
    const same = this.id === id && this.who === who && !this.el.hidden;
    this.id = id; this.who = who; this.name = name; this.el.hidden = false; this.mine(me);
    if (same) return;
    this.data = null; this.lapKey = this.pastKey = this.picKey = "";
    this.title.textContent = name; this.sub.textContent = ""; this.pic.hidden = true;
    for (const x of [this.now, this.race, this.laps, this.past, this.place]) x.replaceChildren();
    this.history();
    this.follow(++this.turn);
  }

  close() { this.turn++; this.el.hidden = true; this.id = this.who = null; this.pic.removeAttribute("src"); }

  mine(me) {
    this.me.hidden = !this.name;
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
          if (++lost === 8) { this.now.replaceChildren(h("p", { class: "muted" }, this.T("Not on track right now."))); this.race.replaceChildren(); this.place.replaceChildren(); }
        }
      }
      await new Promise(done => setTimeout(done, lost ? 1500 : Math.max(60, 250 - (performance.now() - began))));
    }
  }

  gap(g, sign = "+") {
    if (!g) return "–";
    return g.laps ? sign + (g.laps === 1 ? this.T("1 lap") : this.T("{0} laps", g.laps)) : `${sign}${g.s.toFixed(1)} s`;
  }

  draw(d) {
    const { T } = this;
    if (this.name !== d.name) { this.name = this.title.textContent = d.name; }
    this.me.hidden = d.bot;
    this.place.replaceChildren(h("strong", {}, d.pos), h("small", {}, T("of {0}", d.of)));
    this.sub.textContent = [d.car, d.power, d.licence && T("licence {0}", d.licence), d.bot && "bot"].filter(Boolean).join(" · ");
    if (this.picKey !== d.id + d.model) { this.picKey = d.id + d.model; this.pic.src = `/api/picture/${d.id}?${encodeURIComponent(d.model)}`; }

    // ------------------------------------------------ at this moment
    const gear = d.gear == null ? "–" : d.gear < 0 ? "R" : d.gear === 0 ? "N" : d.gear;
    const delta = d.lap.delta;
    const bar = (label, value, kind) => h("div", { class: "meter " + kind }, h("span", {}, label), h("i", {}, h("b", { style: `width:${Math.round(Math.max(0, Math.min(1, value || 0)) * 100)}%` })));
    this.now.className = "dnow";
    this.now.replaceChildren(
      h("div", { class: "speed" }, h("strong", { class: "num" }, d.speed ?? "–"), h("small", {}, "km/h")),
      h("div", { class: "gear" }, h("strong", {}, gear), h("small", {}, T("gear"))),
      h("div", { class: "meters" }, bar(T("Revs"), d.rpm / Math.max(d.revs || 1, 1), "revs"), bar(T("Throttle"), d.throttle, "gas"), bar(T("Brake"), d.brake ? 1 : 0, "stop")),
      h("div", { class: "running" }, h("small", {}, d.inPit ? T("In the pits") : T("Lap {0}", d.laps + 1)), h("strong", { class: "num" }, d.lap.ms == null || d.inPit ? "–" : lap(d.lap.ms / 1000).slice(0, -2)),
        h("small", { class: delta == null ? "" : delta <= 0 ? "good" : "bad" }, delta == null ? T("no best lap to compare yet") : T("{0} s to their best lap", signed(delta)))));

    // ------------------------------------------------ against the others
    const other = (o, label, sign) => o && h("button", { type: "button", class: "rival", onclick: () => this.onpick(o.id) }, h("small", {}, label), h("strong", {}, o.name),
      h("span", { class: "num" }, this.gap(o.gap, sign), o.metres != null && o.gap?.s != null ? h("small", {}, `${o.metres} m`) : ""),
      h("small", {}, d.last && o.last ? this.pace(o.last, d.last) : T("best {0}", lap(sec(o.best)))));
    const facts = [[T("Last lap"), lap(sec(d.last))], [T("Best lap"), lap(sec(d.best))], [T("Best sectors added up"), d.ideal && d.ideal <= d.best ? lap(sec(d.ideal)) : null], [T("To the leader"), d.pos === 1 ? T("leads") : this.gap(d.gap)],
      [T("Top speed"), `${Math.round(d.top)} km/h`], [T("Tyres"), [d.compound, d.tyres != null && `${Math.round(d.tyres)}%`].filter(Boolean).join(" ") || null], [T("Pit stops"), d.stops]].filter(x => x[1] != null);
    const sectors = d.sectors.length > 1 && h("table", { class: "sectors" }, h("thead", {}, h("tr", {}, h("th", {}, T("Sector")), d.sectors.map((x, i) => h("th", { class: "num" }, i + 1)))), h("tbody", {},
      h("tr", {}, h("th", {}, T("This lap")), d.sectors.map((x, i) => h("td", { class: "num" }, part(d.lap.sectors[i])))),
      h("tr", {}, h("th", {}, T("Own best")), d.sectors.map((x, i) => h("td", { class: "num" + (x != null && x === d.fastest[i] ? " best" : "") }, part(x)))),
      h("tr", {}, h("th", {}, T("Fastest of all")), d.fastest.map(x => h("td", { class: "num" }, part(x))))));
    this.race.className = "drace";
    // a button that is about to be pressed must not be taken away
    if (!this.race.querySelector(".rival:active")) this.race.replaceChildren(h("div", { class: "rivals" }, other(d.ahead, T("Ahead"), "−") || h("p", { class: "muted" }, T("Nobody ahead")), other(d.behind, T("Behind"), "+") || h("p", { class: "muted" }, T("Nobody behind"))),
      h("dl", { class: "facts" }, facts.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))), sectors || "");

    // ------------------------------------------------ lap by lap
    const key = JSON.stringify(d.history);
    if (key !== this.lapKey) { this.lapKey = key; this.laps.replaceChildren(...this.lapList(d.history)); }
    if (this.pastKey !== this.who + "|" + this.players()?.drivers.length) this.history();
  }

  /** The rival's last lap against the one of this driver. */
  pace(theirs, own) {
    const n = (theirs - own) / 1000;
    return Math.abs(n) < 0.05 ? this.T("same pace on the last lap") : n < 0 ? this.T("was {0} s faster on the last lap", Math.abs(n).toFixed(1)) : this.T("was {0} s slower on the last lap", n.toFixed(1));
  }

  lapList(all) {
    const { T } = this;
    if (!all.length) return [];
    const best = Math.min(...all.map(x => x.ms)), out = [h("h3", {}, T("Lap by lap"))];
    if (all.length > 1) {
      // laps far off (out laps, crashes) would flatten the rest, so the scale ends at a bit over the middle one
      const mid = [...all].map(x => x.ms).sort((a, b) => a - b)[Math.floor(all.length / 2)], top = Math.max(mid + (mid - best) * 2, best * 1.01), low = best - (top - best) * 0.25;
      const w = 600, H = 90, step = Math.min(60, w / all.length);
      out.push(s("svg", { viewBox: `0 0 ${w} ${H + 18}`, class: "lapchart", role: "img", "aria-label": T("Lap times: the shorter the bar, the faster the lap") }, ...all.map((x, i) => {
        const tall = Math.max(4, Math.min(1, (x.ms - low) / (top - low)) * H);
        const g = s("g", {}, s("rect", { x: i * step + 2, y: H - tall, width: Math.max(2, step - 4), height: tall, rx: 2, class: x.ms === best ? "best" : x.pit ? "pit" : "" }));
        const t = s("title", {}); t.textContent = `${T("Lap {0}", x.n)}: ${lap(x.ms / 1000)}`; g.append(t);
        if (step > 16 || x.n % 5 === 0) { const n = s("text", { x: i * step + step / 2, y: H + 14, "text-anchor": "middle" }); n.textContent = x.n; g.append(n); }
        return g;
      })));
    }
    const sectors = Math.max(0, ...all.map(x => x.sectors?.length || 0));
    out.push(h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Lap"), T("Time"), ...Array.from({ length: sectors }, (x, i) => "S" + (i + 1)), T("Position"), T("Top speed")].map(x => h("th", {}, x)))),
      h("tbody", {}, [...all].reverse().map(x => h("tr", {}, h("td", { class: "num" }, x.n), h("td", { class: "num" + (x.ms === best ? " best" : "") }, lap(x.ms / 1000), x.pit ? h("small", {}, T("through the pits")) : ""),
        Array.from({ length: sectors }, (y, i) => h("td", { class: "num" }, part(x.sectors?.[i]))), h("td", { class: "num" }, x.pos + "."), h("td", { class: "num" }, Math.round(x.top) + " km/h")))))));
    return out;
  }

  /** What the player did on this server so far. */
  history() {
    const { T } = this, all = this.players(), p = all?.drivers.find(x => x.id === this.who);
    this.pastKey = this.who + "|" + all?.drivers.length;
    if (!p) return this.past.replaceChildren();
    if (this.id == null) this.sub.textContent = T("last here on {0}", this.day.format(new Date(p.seen + "T12:00")));
    const clean = p.laps ? Math.round(p.clean / p.laps * 100) : 0;
    const rank = t => {
      const best = all.drivers.map(x => Math.min(...x.times.filter(y => y.key === t.key && y.ms).map(y => y.ms))).filter(isFinite).sort((a, b) => a - b);
      const own = Math.min(...p.times.filter(y => y.key === t.key && y.ms).map(y => y.ms));
      return t.ms && t.ms === own ? best.indexOf(own) + 1 : null;
    };
    const times = [...p.times].sort((a, b) => (b.key === all.track) - (a.key === all.track) || b.laps - a.laps);
    this.past.replaceChildren(h("h3", {}, T("On this server so far")),
      h("dl", { class: "facts" }, [[T("Races"), p.races], [T("Wins"), p.wins], [T("Podiums"), p.podiums], [T("Laps"), p.laps], [T("Without cuts"), clean + "%"], [T("Distance"), `${p.km} km`],
        [T("Safety"), p.safety ? `${p.safety.class} ${p.safety.points}` : T("after 20 km")], [T("Hits with cars"), p.contacts], [T("Hits with walls"), p.walls]].map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))),
      times.length ? h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Track"), T("Car"), T("Best lap"), T("Among everybody"), T("Laps")].map(x => h("th", {}, x)))),
        h("tbody", {}, times.map(t => { const n = rank(t); return h("tr", { class: t.key === all.track ? "here" : "" }, h("td", {}, t.track), h("td", {}, t.car), h("td", { class: "num" }, lap(sec(t.ms))), h("td", { class: "num" }, n ? n + "." : "–"), h("td", { class: "num" }, t.laps)); })))) : "");
  }
}
