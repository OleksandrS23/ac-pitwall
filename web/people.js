// The parts of the friends' page about who raced and what they raced: the list of drivers, the page of one, the races and the podium.
// c is what they all need: { T, lang, me, players, live(who) }, with me the name of whoever is looking and live() their car on track.
import { fold, h, lap, plural, popover } from "/ui.js";
import { bestOf, rankOf } from "/driver.js";

const NS = "http://www.w3.org/2000/svg";
const local = (c, options) => new Intl.DateTimeFormat(c.lang === "pt" ? "pt-PT" : "en-GB", options);
const seen = (c, p) => c.T("last here on {0}", local(c, { day: "numeric", month: "long" }).format(new Date(p.seen + "T12:00")));
const you = (c, name) => name === c.me && h("em", { class: "you" }, c.T("you"));
/** Where they are now, or when they were here. It changes all the time, so the page writes it again on its own ([data-seen]). */
export const status = (c, p) => { const car = c.live(p.id); return car ? h("span", { class: "ontrack" }, car.inPit ? c.T("in the pits now") : c.T("on track now, {0}.", car.pos)) : seen(c, p); };

/** The drivers whose name has these letters. Whoever has a name that starts with them comes first. */
function named(drivers, text) {
  const look = fold(text.trim()), first = p => (" " + fold(p.name)).includes(" " + look);
  return look ? drivers.filter(p => fold(p.name).includes(look)).sort((a, b) => first(b) - first(a)) : drivers;
}

/** Everybody who ever drove here, or only those with a name like text. */
export function driverList(c, text = "") {
  const { T } = c, all = c.players;
  if (!all?.drivers.length) return h("p", { class: "lead" }, T("Nobody raced here yet. Whoever does shows up here."));
  const some = named(all.drivers, text);
  if (!some.length) return h("p", { class: "muted" }, T("Nobody with that name."));
  return h("div", { class: "table people" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Name"), T("Races"), T("Wins"), T("Podiums"), T("Laps"), T("Best lap on this track")].map(x => h("th", {}, x)))),
    h("tbody", {}, some.map(p => h("tr", { class: "go" + (p.name === c.me ? " mine" : "") },
      h("td", {}, h("a", { href: "#drivers/" + p.id }, h("strong", { "data-share": "who:" + p.id }, p.name)), you(c, p.name), h("small", { "data-seen": p.id }, status(c, p))),
      h("td", { class: "num" }, p.races), h("td", { class: "num" }, p.wins), h("td", { class: "num" }, p.podiums), h("td", { class: "num" }, p.laps), h("td", { class: "num" }, isFinite(bestOf(p, all.track)) ? lap(bestOf(p, all.track) / 1000) : "–"))))));
}

/** Send this very page to somebody: with the menu of the phone, or on the clipboard. */
export function shareButton(c) {
  const { T } = c, button = h("button", { type: "button", class: "btn", onclick: async () => {
    if (navigator.share && matchMedia("(pointer: coarse)").matches) return void navigator.share({ title: document.title, url: location.href }).catch(() => { /* changed their mind */ });
    try { await navigator.clipboard.writeText(location.href); } catch {  // without HTTPS
      const text = h("textarea", { class: "hide" }, location.href);
      document.body.append(text); text.select(); document.execCommand("copy"); text.remove(); button.focus();
    }
    button.textContent = T("Link copied ✓");
    setTimeout(() => (button.textContent = T("Share")), 2500);
  } }, T("Share"));
  return button;
}

/** The fastest lap of all on every track, with whoever holds it. The new ones come first. */
export function records(c) {
  const { T } = c, all = c.players, tracks = new Map();
  for (const p of all?.drivers || []) for (const t of p.times) if (t.ms) tracks.set(t.key, [...(tracks.get(t.key) || []), { ...t, p }]);
  const rows = [...tracks.values()].map(times => { times.sort((a, b) => a.ms - b.ms); const first = times[0]; return { ...first, fresh: first.at && Date.now() - new Date(first.at + "T12:00") < 7 * 864e5, second: times.find(t => t.p !== first.p) }; })
    .sort((a, b) => !!b.fresh - !!a.fresh || a.track.localeCompare(b.track));
  if (!rows.length) return h("p", { class: "lead" }, T("No lap without cuts yet. The fastest one on each track shows up here."));
  const when = local(c, { day: "numeric", month: "short", year: "numeric" });
  return h("ul", { class: "records" }, rows.map(r => h("li", { class: (r.fresh ? "fresh " : "") + (r.p.name === c.me ? "mine" : "") },
    h("span", {}, h("strong", {}, r.track), h("small", {}, r.car)), h("strong", { class: "num time" }, lap(r.ms / 1000)),
    h("span", {}, h("a", { href: "#drivers/" + r.p.id }, h("strong", { "data-share": "who:" + r.p.id }, r.p.name)), you(c, r.p.name), h("small", {}, [r.at && when.format(new Date(r.at + "T12:00")), r.second && T("{0} s ahead of {1}", ((r.second.ms - r.ms) / 1000).toFixed(3), r.second.p.name)].filter(Boolean).join(" · "))),
    r.fresh && h("em", { class: "new" }, T("New record")))));
}

// ---------------------------------------------------------------- one driver

/** Where they ended in the last races, the newest on the right. The height is the place among all who were in that race. */
function form(c, races) {
  const { T } = c, last = races.slice(0, 20).reverse(), when = local(c, { day: "numeric", month: "short" });
  if (last.length < 2) return "";
  const at = r => (r.place - 1) / Math.max(1, r.of - 1) * 100, x = i => (i + .5) / last.length * 100;
  const say = r => [h("strong", {}, T("{0}. of {1}", r.place, r.of)), ` · ${r.track} · ${r.class} · ${when.format(r.at * 1000)}`], note = h("p", { class: "formnote" }, say(last[last.length - 1]));
  const line = document.createElementNS(NS, "svg"), path = document.createElementNS(NS, "polyline");
  line.setAttribute("viewBox", "0 0 100 100"); line.setAttribute("preserveAspectRatio", "none"); line.setAttribute("aria-hidden", "true");
  path.setAttribute("points", last.map((r, i) => `${x(i)},${at(r)}`).join(" ")); line.append(path);
  const show = r => () => note.replaceChildren(...say(r));
  return h("section", {}, h("h2", {}, T("Recent form")), h("div", { class: "form" }, h("div", { class: "scale" }, h("span", {}, T("first")), h("span", {}, T("last"))),
    h("div", { class: "plot" }, line, last.map((r, i) => h(r.id ? "a" : "span", { ...(r.id ? { href: "#races/" + r.id } : { tabIndex: 0 }), class: "point" + (r.place <= 3 ? " high" : ""), style: `left:${x(i)}%;top:${at(r)}%`, "aria-label": `${T("{0}. of {1}", r.place, r.of)}, ${r.track}, ${when.format(r.at * 1000)}`, onpointerenter: show(r), onfocus: show(r) }, r.place)))), note);
}

/** Type a name, or pick one, and see the two side by side. The arrows go through the names. */
function compare(c, p, others) {
  const { T } = c, open = h("button", { type: "button", class: "btn opens" }, T("Compare with…")), list = h("ul");
  const find = h("input", { type: "search", "aria-label": T("Search drivers"), placeholder: T("Search drivers"), autocomplete: "off", spellcheck: false, oninput: () => fill() });
  const fill = () => {
    const some = named(others, find.value);
    list.replaceChildren(...(some.length ? some.map(x => h("li", {}, h("a", { href: `#drivers/${p.id}/${x.id}`, onclick: () => wrap.show(false) }, x.name, you(c, x.name)))) : [h("li", { class: "muted" }, T("Nobody with that name."))]));
    list.scrollTop = 0;
  };
  const box = h("div", { onkeydown: e => {
    const links = [...list.querySelectorAll("a")], at = links.indexOf(document.activeElement);
    if (e.key === "Enter" && e.target === find) { e.preventDefault(); if (find.value.trim()) links[0]?.click(); }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault(); (links[at + (e.key === "ArrowDown" ? 1 : -1)] || (e.key === "ArrowUp" ? find : links[at]))?.focus();
  } }, find, list);
  const wrap = popover(open, box, () => { find.value = ""; fill(); find.focus(); });
  wrap.classList.add("compare");
  return wrap;
}

/** All about one driver. races: null while they are on their way. more: whether every race is shown, and how to ask for them. */
export function driverPage(c, p, races, more) {
  const { T } = c, all = c.players, mine = p.name === c.me, car = c.live(p.id), share = n => p.races ? Math.round(n / p.races * 100) + "%" : "–", per = n => p.km >= 20 ? (n / p.km * 100).toFixed(1).replace(".", c.lang === "pt" ? "," : ".") : "–";
  const used = {}, others = all.drivers.filter(x => x !== p).sort((a, b) => (b.name === c.me) - (a.name === c.me) || a.name.localeCompare(b.name));
  for (const t of p.times) used[t.car] = (used[t.car] || 0) + t.laps;
  const fav = Object.keys(used).sort((a, b) => used[b] - used[a])[0];
  const big = [[T("Races"), p.races], [T("Wins"), p.wins], [T("Podiums"), p.podiums], [T("Laps"), p.laps]];
  const held = new Set(p.times.filter(t => t.ms && t.ms <= Math.min(...all.drivers.map(x => bestOf(x, t.key)))).map(t => t.key)).size;
  const facts = [[T("Races won"), share(p.wins)], [T("On the podium"), share(p.podiums)], [T("Without cuts"), p.laps ? Math.round(p.clean / p.laps * 100) + "%" : "–"], [T("Safety"), p.safety ? `${p.safety.class} ${p.safety.points}` : T("after 20 km")], [T("Distance"), `${p.km} km`],
    [T("Hits with cars, per 100 km"), per(p.contacts)], [T("Hits with walls, per 100 km"), per(p.walls)], held > 0 && [T("Track records"), held], fav && [T("Drives most"), fav]].filter(Boolean);
  const best = key => Math.min(...all.drivers.map(x => bestOf(x, key))), times = [...p.times].sort((a, b) => (b.key === all.track) - (a.key === all.track) || b.laps - a.laps);
  const behind = t => !t.ms ? "–" : t.ms <= best(t.key) ? h("span", { class: "best" }, T("the best")) : "+" + ((t.ms - best(t.key)) / 1000).toFixed(3);
  return h("article", { class: "person" + (mine ? " mine" : "") },
    h("a", { class: "up", href: "#drivers" }, T("All drivers")),
    h("header", {}, h("div", {}, h("h1", { tabIndex: -1 }, h("span", { "data-share": "who:" + p.id }, p.name), you(c, p.name)), h("p", { "data-seen": p.id }, status(c, p))),
      h("div", { class: "row" }, car && h("a", { class: "btn main", href: "#live/" + car.id }, T("Watch live")), h("button", { type: "button", class: "btn", "aria-pressed": String(mine), onclick: () => c.setMe(mine ? "" : p.name) }, mine ? T("This is me ✓") : T("This is me")), others.length > 0 && compare(c, p, others), shareButton(c))),
    h("dl", { class: "headline" }, big.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))),
    races && form(c, races),
    h("section", {}, h("h2", {}, T("Races")), !races ? h("p", { class: "muted" }, T("Loading…")) : !races.length ? h("p", { class: "muted" }, T("No race of theirs is kept. The next one shows up here.")) :
      [h("ul", { class: "raced" }, races.slice(0, more.all ? 200 : 8).map(r => raceRow(c, r))), races.slice(0, more.all ? 200 : 8).some(r => !r.id) && h("p", { class: "hint" }, T("Press one with an arrow to see all of it. Of the others only the result is left.")), !more.all && races.length > 8 && h("button", { type: "button", class: "btn", onclick: more.show }, T("Show all {0}", races.length))]),
    h("section", {}, h("h2", {}, T("Driving")), h("dl", { class: "facts" }, facts.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))))),
    times.length > 0 && h("section", {}, h("h2", {}, T("Track by track")), h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Track"), T("Best lap"), T("To the best here"), T("Among everybody"), T("Laps")].map(x => h("th", {}, x)))),
      h("tbody", {}, times.map(t => h("tr", {}, h("td", {}, t.track, h("small", {}, t.car)), h("td", { class: "num" }, lap(t.ms && t.ms / 1000)), h("td", { class: "num" }, behind(t)), h("td", { class: "num" }, t.ms && t.ms === bestOf(p, t.key) ? rankOf(all, p, t.key) + "." : "–"), h("td", { class: "num" }, t.laps))))))));
}

/** Two drivers side by side. races: those of each one, null while they are on their way. */
export function versus(c, a, b, races) {
  const { T } = c, all = c.players, share = p => p.races ? Math.round(p.wins / p.races * 100) : null, clean = p => p.laps ? Math.round(p.clean / p.laps * 100) : null, hits = p => p.km >= 20 ? Math.round((p.contacts + p.walls) / p.km * 1000) / 10 : null;
  const put = v => c.lang === "pt" ? String(v).replace(".", ",") : String(v);
  const lines = [[T("Races"), p => p.races], [T("Wins"), p => p.wins], [T("Podiums"), p => p.podiums], [T("Races won"), share, "%"], [T("Laps"), p => p.laps], [T("Without cuts"), clean, "%"], [T("Safety"), p => p.safety?.points ?? null], [T("Hits, per 100 km"), hits, "", true]];
  /** One line: what a has, what it is, what b has. The better one stands out. less: when less is better. */
  const line = (what, x, y, show, less) => { const d = x == null || y == null ? 0 : (x - y) * (less ? -1 : 1); return h("div", { class: "vs" }, h("span", { class: "num" + (d > 0 ? " ahead" : "") }, x == null ? "–" : show(x)), h("span", { class: "what" }, what), h("span", { class: "num" + (d < 0 ? " ahead" : "") }, y == null ? "–" : show(y))); };
  const same = [...new Set(a.times.map(t => t.key))].filter(k => isFinite(bestOf(a, k)) && isFinite(bestOf(b, k))).sort((x, y) => (y === all.track) - (x === all.track)), title = k => a.times.find(t => t.key === k).track;
  const car = (p, k) => p.times.find(t => t.key === k && t.ms === bestOf(p, k)).car, cars = k => car(a, k) === car(b, k) ? car(a, k) : `${car(a, k)} / ${car(b, k)}`;
  const met = races && races[0].map(r => [r, races[1].find(x => r.id ? x.id === r.id : x.at === r.at)]).filter(x => x[1]), won = met?.filter(([x, y]) => x.place < y.place).length, when = local(c, { day: "numeric", month: "short" });
  const who = p => h("div", { class: "who" + (p.name === c.me ? " mine" : "") }, h("a", { href: "#drivers/" + p.id }, h("h1", { tabIndex: -1, "data-share": "who:" + p.id }, p.name)), you(c, p.name));
  return h("article", { class: "versus" }, h("div", { class: "row spread" }, h("a", { class: "up", href: "#drivers/" + a.id }, a.name), shareButton(c)),
    h("header", {}, who(a), h("div", { class: "score" }, h("strong", { class: "num" }, met ? `${won} : ${met.length - won}` : "–"), h("small", {}, met && !met.length ? T("no race together yet") : T("times ahead of the other"))), who(b)),
    h("section", {}, lines.map(([what, of, unit = "", less]) => line(what, of(a), of(b), v => put(v) + unit, less))),
    same.length > 0 && h("section", {}, h("h2", {}, T("Best laps")), same.map(k => line([title(k), h("small", {}, cars(k))], bestOf(a, k), bestOf(b, k), v => lap(v / 1000), true))),
    met?.length > 0 && h("section", {}, h("h2", {}, T("Races together")), met.slice(0, 20).map(([x, y]) => line([x.id ? h("a", { href: "#races/" + x.id }, `${x.track} · ${x.class}`) : `${x.track} · ${x.class}`, h("small", {}, when.format(x.at * 1000))], x.place, y.place, v => v + ".", true))));
}

/** One race of one driver. It leads to the race, while that one is kept. */
function raceRow(c, r) {
  const { T } = c, when = local(c, { day: "numeric", month: "short", year: "numeric" }).format(r.at * 1000);
  return h("li", {}, h(r.id ? "a" : "div", { class: "racerow", ...(r.id ? { href: "#races/" + r.id } : { title: T("The replay and the laps of this race are no longer kept.") }) }, h("b", { class: r.place <= 3 ? "high" : "" }, r.place),
    h("span", {}, h("strong", { "data-share": r.id && "race:" + r.id }, `${r.track} · ${r.class}`), h("small", {}, `${when} · ${T("{0}. of {1}", r.place, r.of)}${r.best ? ` · ${T("best {0}", lap(r.best / 1000))}` : ""}`)),
    r.points != null && h("span", { class: "num points" }, "+" + r.points)));
}

// ---------------------------------------------------------------- the races

/** Every race that is kept, the newest first. */
export function raceRows(c, races) {
  const { T } = c, when = local(c, { weekday: "short", hour: "2-digit", minute: "2-digit" }), month = local(c, { month: "short" });
  if (!races.length) return h("p", { class: "lead" }, T("No races yet. The next one with people in it shows up here when it ends."));
  return h("ul", { class: "raced wide" }, races.map(r => {
    const at = r.at * 1000;
    return h("li", {}, h("a", { class: "racerow", href: "#races/" + r.id }, h("time", { dateTime: new Date(at).toISOString() }, h("strong", {}, new Date(at).getDate()), h("small", {}, month.format(at).replace(".", ""))),
      h("span", {}, h("strong", { "data-share": "race:" + r.id }, `${r.track} · ${r.class}`), h("small", {}, [when.format(at), plural(r.laps, T("lap"), T("laps")), T("won by {0}", r.winner), r.fastest && `${T("fastest lap")} ${lap(r.fastest.ms / 1000)}, ${r.fastest.name}`].filter(Boolean).join(" · "))),
      h("span", { class: "who" }, r.people.map(p => h("span", { class: p.name === c.me ? "mine" : "" }, h("b", { class: p.place <= 3 ? "high" : "" }, p.place), p.name)))));
  }));
}

// ---------------------------------------------------------------- the podium

/** The first three, the winner in the middle. rise: they come up, when the page opens. */
export function podium(c, table, rise, linked) {
  const { T } = c;
  return h("ol", { class: "podium" + (rise ? " rise" : "") }, table.slice(0, 3).map((p, i) => h("li", { class: `p${i + 1}` + (p.name === c.me ? " mine" : ""), style: `--vt:pod-${p.id}` },
    linked(p) ? h("a", { class: "name", href: "#drivers/" + p.id }, p.name) : h("span", { class: "name" }, p.name), h("span", { class: "sum num" }, h("strong", {}, p.points), " ", p.points === 1 ? T("point") : T("points")), h("div", { class: "step" }, h("b", {}, i + 1)))));
}
