// The parts of the friends' page about who raced and what they raced: the list of drivers, the page of one, the races and the podium.
// c is what they all need: { T, lang, me, players, live(who), span, now, setSpan(span) }, with me the name of whoever is looking and live()
// their car on track. players is everything so far, now the same for the period that was picked (span), with was: the period before it.
import { fold, h, lap, plural, popover } from "/ui.js";
import { bestOf, rankOf } from "/driver.js";
import { hashOf, lapsLink } from "/laps.js";
import { markBadge } from "/races.js";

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

// ---------------------------------------------------------------- the period

export const SPANS = ["day", "week", "month", "half", "year", "all"];
export const spanName = (T, span) => ({ day: T("Today"), week: T("Week"), month: T("Month"), half: T("6 months"), year: T("Year"), all: T("All time") })[span];
/** The period before the one that was picked, in the middle of a sentence. */
const before = c => ({ day: c.T("yesterday"), week: c.T("the 7 days before"), month: c.T("the 30 days before"), half: c.T("the 6 months before"), year: c.T("the year before") })[c.span];
const lasts = c => ({ day: c.T("Only today."), week: c.T("The last 7 days."), month: c.T("The last 30 days."), half: c.T("The last 6 months."), year: c.T("The last year.") })[c.span];
const comma = (c, n, digits) => n.toFixed(digits).replace(".", c.lang === "pt" ? "," : ".");
const drove = p => p.laps > 0 || p.races > 0 || p.times.length > 0;
const NONE = { km: 0, laps: 0, known: 0, clean: 0, races: 0, wins: 0, podiums: 0, contacts: 0, walls: 0, cuts: 0, safety: null, times: [], was: null };
/** One driver in the period that was picked. */
const during = (c, p) => c.span === "all" ? p : { ...NONE, ...c.now?.drivers.find(x => x.id === p.id), id: p.id, name: p.name };

/** The buttons that pick the period, for every page with numbers. extra: more of them, at the end. */
export function periods(c, extra) {
  const { T } = c;
  return h("div", { class: "row periods" }, h("div", { class: "segments spans", role: "group", "aria-label": T("Period") }, SPANS.map(k => h("button", { type: "button", class: "btn", "aria-pressed": String(c.span === k), onclick: () => c.setSpan(k) }, spanName(T, k)))), extra);
}

/** What the picked period is, and from when on there are numbers, when that is later than it begins. */
export function about(c, coloured) {
  if (c.span === "all" || !c.now) return "";
  const { T } = c, late = c.now.since && new Date(c.now.since + "T00:00") > new Date(c.now.from * 1000);
  return h("p", { class: "hint spanhint" }, lasts(c), coloured && " " + T("The coloured numbers are the difference to {0}.", before(c)), late && " " + T("Laps and distance are counted by day since {0}. From before that there are only best laps and races.", local(c, { day: "numeric", month: "long", year: "numeric" }).format(new Date(c.now.since + "T12:00"))));
}

/** The best laps of a period next to those of the one before, on the same track with the same car: [[now, before]]. */
const pairs = p => p.times.filter(t => t.ms).map(t => [t, p.was?.times.find(x => x.key === t.key && x.model === t.model && x.ms)]).filter(x => x[1]);

/** Better or worse than in the period before. Only what can be compared is in it: rates and times, not how much somebody drove. */
function progress(c, p, races, old) {
  const { T } = c, w = p.was, num = (n, digits = 0) => comma(c, n, digits), rows = [];
  /** a: now, b: before. less: when less is better. least: what counts as a difference. */
  const add = (what, a, b, show, least, less) => { const d = (a - b) * (less ? -1 : 1), kind = Math.abs(d) < least ? "same" : d > 0 ? "better" : "worse"; rows.push({ what, kind, now: show(a), then: show(b) }); };
  const same = pairs(p), place = list => list.reduce((n, r) => n + r.place, 0) / list.length;
  if (same.length) {
    const d = same.reduce((n, [a, b]) => n + a.ms - b.ms, 0) / same.length / 1000, kind = Math.abs(d) < .05 ? "same" : d < 0 ? "better" : "worse";
    rows.push({ what: T("Pace"), kind, now: (d < 0 ? "−" : "+") + num(Math.abs(d), 3) + " s", then: same.length === 1 ? T("best lap on {0}, same car", same[0][0].track) : T("best laps on {0} tracks, same cars", same.length) });
  }
  if (p.known >= 5 && w?.known >= 5) add(T("Without cuts"), p.clean / p.known * 100, w.clean / w.known * 100, n => num(n) + "%", 1);
  if (p.km >= 20 && w?.km >= 20) add(T("Hits, per 100 km"), (p.contacts + p.walls) / p.km * 100, (w.contacts + w.walls) / w.km * 100, n => num(n, 1), .1, true);
  if (p.safety && w?.safety) add(T("Safety"), p.safety.points, w.safety.points, n => num(n, 1), .1);
  if (races?.length && old?.length) add(T("Usual place"), place(races), place(old), n => num(n, 1), .1, true);
  const title = h("h2", {}, T("Compared with {0}", before(c)));
  if (!rows.length) return h("section", { class: "progress" }, title, h("p", { class: "muted" }, T("There is nothing to compare yet. It needs laps or races in both periods.")));
  const good = rows.filter(r => r.kind === "better").length, bad = rows.filter(r => r.kind === "worse").length;
  const lead = rows.length > 3 ? 1 : 0;  // one more of five says little
  const sum = good > bad + lead ? ["better", T("Getting better")] : bad > good + lead ? ["worse", T("Getting worse")] : ["same", T("About the same")];
  const word = { better: T("better"), worse: T("worse"), same: T("the same") };
  return h("section", { class: "progress" }, title, h("p", { class: "sum " + sum[0] }, sum[1], h("small", {}, T("{0} better, {1} worse", good, bad))),
    h("dl", {}, rows.map(r => h("div", { class: r.kind }, h("dt", {}, r.what), h("dd", {}, h("strong", { class: "num" }, r.now), h("span", { class: "way" }, word[r.kind]), h("small", {}, r.what === T("Pace") ? r.then : T("before: {0}", r.then)))))));
}

/** The best laps on the track that is on right now, next to the race. who: whoever is looking is always in it. */
export function trackBoard(c, data, key, most = 5) {
  const { T } = c, all = (data?.drivers || []).map(p => ({ p, t: p.times.filter(t => t.key === key && t.ms).sort((a, b) => a.ms - b.ms)[0] })).filter(x => x.t).sort((a, b) => a.t.ms - b.t.ms);
  if (!all.length) return h("p", { class: "muted" }, T("No lap without cuts here in this period yet."));
  const some = all.slice(0, most), mine = all.find(x => x.p.name === c.me);
  if (mine && !some.includes(mine)) some[most - 1] = mine;
  return h("ol", {}, some.map(x => {
    const href = lapsLink(c, key, x.p.id);
    return h("li", { class: x.p.name === c.me ? "mine" : "" }, h("b", {}, all.indexOf(x) + 1), h("span", {}, h("a", { href: "#drivers/" + x.p.id }, x.p.name), h("small", {}, x.t.car)),
      h("span", { class: "num" }, lap(x.t.ms / 1000), h("small", {}, x === all[0] ? "" : "+" + ((x.t.ms - all[0].t.ms) / 1000).toFixed(3))),
      href && h("a", { class: "btn small", href }, T("Compare")));
  }));
}

/** Everybody who drove here in the period, or only those with a name like text. */
export function driverList(c, text = "") {
  const { T } = c, all = c.span === "all" ? c.players : c.now && { track: c.now.track, drivers: c.now.drivers.filter(drove) };
  if (!all) return h("p", { class: "muted" }, T("Loading…"));
  if (c.span !== "all" && c.players?.drivers.length && !all.drivers.length) return h("p", { class: "lead" }, T("Nobody drove here in this period."));
  if (!all.drivers.length) return h("p", { class: "lead" }, T("Nobody raced here yet. Whoever does shows up here."));
  const some = named(all.drivers, text);
  if (!some.length) return h("p", { class: "muted" }, T("Nobody with that name."));
  return h("div", { class: "table people" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Name"), T("Races"), T("Wins"), T("Podiums"), T("Laps"), T("Best lap on this track")].map(x => h("th", {}, x)))),
    h("tbody", {}, some.map(p => h("tr", { class: "go" + (p.name === c.me ? " mine" : "") },
      h("td", {}, h("a", { href: "#drivers/" + p.id }, h("strong", { "data-share": "who:" + p.id }, p.name)), you(c, p.name), h("small", { "data-seen": p.id }, status(c, p))),
      h("td", { class: "num" }, p.races), h("td", { class: "num" }, p.wins), h("td", { class: "num" }, p.podiums), h("td", { class: "num" }, p.laps), h("td", { class: "num" }, isFinite(bestOf(p, all.track)) ? [lap(bestOf(p, all.track) / 1000), change(p, all.track)] : "–"))))));
}

/** How much faster or slower their best lap on a track is than in the period before, with any car. */
function change(p, key) {
  const d = p.was ? bestOf(p, key) - bestOf(p.was, key) : NaN;
  return Number.isFinite(d) && Math.abs(d) >= 1 && h("small", { class: "diff " + (d < 0 ? "better" : "worse") }, (d < 0 ? "−" : "+") + Math.abs(d / 1000).toFixed(3));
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

/** The fastest lap of all on every track in the period, with whoever did it. The new ones come first. */
export function records(c) {
  const { T } = c, all = c.span === "all" ? c.players : c.now, tracks = new Map();
  for (const p of all?.drivers || []) for (const t of p.times) if (t.ms) tracks.set(t.key, [...(tracks.get(t.key) || []), { ...t, p }]);
  const rows = [...tracks.values()].map(times => { times.sort((a, b) => a.ms - b.ms); const first = times[0]; return { ...first, fresh: c.span === "all" && first.at && Date.now() - new Date(first.at + "T12:00") < 7 * 864e5, second: times.find(t => t.p !== first.p) }; })
    .sort((a, b) => !!b.fresh - !!a.fresh || a.track.localeCompare(b.track));
  if (!all) return h("p", { class: "muted" }, T("Loading…"));
  if (!rows.length && c.span !== "all") return h("p", { class: "lead" }, T("No lap without cuts in this period."));
  if (!rows.length) return h("p", { class: "lead" }, T("No lap without cuts yet. The fastest one on each track shows up here."));
  const when = local(c, { day: "numeric", month: "short", year: "numeric" });
  /** Against the fastest one of the period before. */
  const than = r => { const old = Math.min(...all.drivers.map(p => p.was ? bestOf(p.was, r.key) : Infinity)), d = r.ms - old; return c.span !== "all" && isFinite(old) && h("small", { class: "diff " + (d < 0 ? "better" : d > 0 ? "worse" : ""), title: T("Compared with {0}", before(c)) }, (d < 0 ? "−" : "+") + Math.abs(d / 1000).toFixed(3)); };
  return h("ul", { class: "records" }, rows.map(r => h("li", { class: (r.fresh ? "fresh " : "") + (r.p.name === c.me ? "mine" : "") },
    h("span", {}, h("strong", {}, r.track), h("small", {}, r.car)), h("strong", { class: "num time" }, lap(r.ms / 1000)),
    h("span", {}, h("a", { href: "#drivers/" + r.p.id }, h("strong", { "data-share": "who:" + r.p.id }, r.p.name)), you(c, r.p.name), h("small", {}, [r.at && when.format(new Date(r.at + "T12:00")), r.second && T("{0} s ahead of {1}", ((r.second.ms - r.ms) / 1000).toFixed(3), r.second.p.name)].filter(Boolean).join(" · "))),
    r.fresh ? h("em", { class: "new" }, T("New record")) : than(r))));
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

/** The sessions of one driver, the newest first. Their laps only come when somebody opens one. lapsOf(id): all laps of a session. */
function sessionCards(c, name, sessions, lapsOf) {
  const { T } = c, when = local(c, { day: "numeric", month: "short", year: "numeric" });
  return sessions.map(s => {
    const against = id => hashOf(s.trackKey, id, id === s.fastestId ? "" : s.fastestId), box = h("div", { class: "table laps" });
    const table = all => h("table", {}, h("thead", {}, h("tr", {}, [T("Lap"), T("Time"), T("Car"), T("Status"), ""].map(x => h("th", {}, x)))),
      h("tbody", {}, all.filter(l => l.name === name).map(l => h("tr", {}, h("td", { class: "num" }, l.n), h("td", { class: "num" + (l.id === s.bestId ? " best" : "") }, lap(l.ms / 1000)), h("td", {}, l.car), h("td", {}, markBadge(T, l.mark)),
        h("td", { class: "num" }, h("a", { class: "btn small", href: against(l.id) }, T("Compare")))))));
    let asked = false;
    const open = async e => {
      if (!e.currentTarget.open || asked) return;
      asked = true;
      box.replaceChildren(h("p", { class: "muted" }, T("Loading…")));
      try { box.replaceChildren(table(await lapsOf(s.id))); } catch { asked = false; box.replaceChildren(h("p", { class: "muted" }, T("No connection. Try again."))); }
    };
    return h("details", { class: "sessioncard", ontoggle: open }, h("summary", {}, h("span", {}, h("strong", {}, `${T(s.kind)} · ${s.track}${s.class ? " · " + s.class : ""}`), h("small", {}, `${when.format(s.at * 1000)} · ${plural(s.laps, T("lap"), T("laps"))} · ${T("best {0}", lap(s.best / 1000))}`)),
      h("a", { class: "btn small", href: against(s.bestId), onclick: e => e.stopPropagation() }, T("Compare"))), box);
  });
}

const inPeriod = (c, sessions) => sessions && c.span !== "all" ? sessions.filter(s => s.at >= c.now?.from) : sessions;
const sessionsHint = T => h("p", { class: "hint" }, T("Sessions without a finished race, kept only for the drivers who completed a lap."));

/** Every session of one driver, on a page of its own. sessions: null while they are on their way. */
export function sessionsPage(c, p, sessions, lapsOf) {
  const { T } = c, some = inPeriod(c, sessions);
  return h("article", { class: "person" + (p.name === c.me ? " mine" : "") }, h("a", { class: "up", href: "#drivers/" + p.id }, p.name),
    h("header", {}, h("h1", { tabIndex: -1 }, T("Practice and sessions")), h("div", { class: "row" }, shareButton(c))),
    periods(c), about(c), sessionsHint(T),
    !some || c.span !== "all" && !c.now ? h("p", { class: "muted" }, T("Loading…")) : some.length ? h("section", {}, sessionCards(c, p.name, some, lapsOf)) : h("p", { class: "lead" }, c.span === "all" ? T("No sessions kept.") : T("No sessions in this period.")));
}

/** All about one driver. every: their races, null while they are on their way. more: whether every race is shown, and how to ask for them.
 * sessions: practice and other sessions without a finished race, of which only the newest are here (the others: sessionsPage). */
export function driverPage(c, person, every, more, sessions, lapsOf) {
  const p = during(c, person), ever = c.span === "all", races = every && !ever ? every.filter(r => r.at >= c.now?.from) : every, old = ever || !every ? null : every.filter(r => r.at >= c.now?.before && r.at < c.now?.from);
  const unlinked = inPeriod(c, sessions);
  const { T } = c, all = ever ? c.players : c.now, them = c.players.drivers, then = k => !ever && p.was && c.now.whole && h("small", {}, T("before: {0}", p.was[k])), mine = p.name === c.me, car = c.live(p.id), share = n => p.races ? Math.round(n / p.races * 100) + "%" : "–", per = n => p.km >= 20 ? (n / p.km * 100).toFixed(1).replace(".", c.lang === "pt" ? "," : ".") : "–";
  const used = {}, others = them.filter(x => x.id !== p.id).sort((a, b) => (b.name === c.me) - (a.name === c.me) || a.name.localeCompare(b.name));
  for (const t of p.times) used[t.car] = (used[t.car] || 0) + t.laps;
  const fav = Object.keys(used).sort((a, b) => used[b] - used[a])[0];
  const big = [[T("Races"), p.races, "races"], [T("Wins"), p.wins, "wins"], [T("Podiums"), p.podiums, "podiums"], [T("Laps"), p.laps, "laps"]];
  const held = new Set(p.times.filter(t => t.ms && t.ms <= Math.min(...all.drivers.map(x => bestOf(x, t.key)))).map(t => t.key)).size;
  const facts = [[T("Races won"), share(p.wins)], [T("On the podium"), share(p.podiums)], [T("Without cuts"), p.known ? Math.round(p.clean / p.known * 100) + "%" : "–"], [T("Safety"), p.safety ? `${p.safety.class} ${p.safety.points}` : ever ? T("after 20 km") : "–"], [T("Distance"), `${p.km} km`],
    [T("Hits with cars, per 100 km"), per(p.contacts)], [T("Hits with walls, per 100 km"), per(p.walls)], held > 0 && [ever ? T("Track records") : T("Fastest of all on"), ever ? held : plural(held, T("track"), T("tracks"))], fav && [T("Drives most"), fav]].filter(Boolean);
  const best = key => Math.min(...all.drivers.map(x => bestOf(x, key))), times = [...p.times].sort((a, b) => (b.key === all.track) - (a.key === all.track) || b.laps - a.laps);
  const behind = t => !t.ms ? "–" : t.ms <= best(t.key) ? h("span", { class: "best" }, T("the best")) : "+" + ((t.ms - best(t.key)) / 1000).toFixed(3);
  const earlier = t => { const x = pairs(p).find(x => x[0] === t), d = x && x[0].ms - x[1].ms; return x ? h("span", { class: "diff " + (d < 0 ? "better" : d > 0 ? "worse" : "") }, (d < 0 ? "−" : "+") + Math.abs(d / 1000).toFixed(3)) : "–"; };
  const link = t => t.ms && t.ms === bestOf(p, t.key) && lapsLink(c, t.key, p.id), traced = times.some(link);
  const firstSession = unlinked?.find(s => s.bestId), firstLink = times.map(link).find(Boolean) || (firstSession && hashOf(firstSession.trackKey, firstSession.bestId, firstSession.bestId === firstSession.fastestId ? "" : firstSession.fastestId));
  return h("article", { class: "person" + (mine ? " mine" : "") },
    h("a", { class: "up", href: "#drivers" }, T("All drivers")),
    h("header", {}, h("div", {}, h("h1", { tabIndex: -1 }, h("span", { "data-share": "who:" + p.id }, p.name), you(c, p.name)), h("p", { "data-seen": p.id }, status(c, person))),
      h("div", { class: "row" }, car && h("a", { class: "btn main", href: "#live/" + car.id }, T("Watch live")), firstLink && h("a", { class: "btn", href: firstLink }, T("Where the time goes")), h("button", { type: "button", class: "btn", "aria-pressed": String(mine), onclick: () => c.setMe(mine ? "" : p.name) }, mine ? T("This is me ✓") : T("This is me")), others.length > 0 && compare(c, p, others), shareButton(c))),
    periods(c), about(c),
    !ever && !c.now ? h("p", { class: "muted" }, T("Loading…")) : !ever && !drove(p) && !races?.length && !unlinked?.length ? h("p", { class: "lead" }, T("{0} did not drive here in this period.", p.name)) : [
    h("dl", { class: "headline" }, big.map(([k, v, key]) => h("div", {}, h("dt", {}, k, then(key)), h("dd", {}, v)))),
    !ever && progress(c, p, races, old),
    races && form(c, races),
    h("section", {}, h("h2", {}, T("Races")), !races ? h("p", { class: "muted" }, T("Loading…")) : !races.length ? h("p", { class: "muted" }, ever ? T("No race of theirs is kept. The next one shows up here.") : T("No races in this period.")) :
      [h("ul", { class: "raced" }, races.slice(0, more.all ? 200 : 8).map(r => raceRow(c, r))), races.slice(0, more.all ? 200 : 8).some(r => !r.id) && h("p", { class: "hint" }, T("Press one with an arrow to see all of it. Of the others only the result is left.")), !more.all && races.length > 8 && h("button", { type: "button", class: "btn", onclick: more.show }, T("Show all {0}", races.length))]),
    unlinked?.length > 0 && h("section", {}, h("h2", {}, T("Practice and sessions")), sessionsHint(T), sessionCards(c, p.name, unlinked.slice(0, 8), lapsOf),
      unlinked.length > 8 && h("a", { class: "btn", href: `#drivers/${p.id}/sessions` }, T("Show all {0}", unlinked.length))),
    h("section", {}, h("h2", {}, T("Driving")), h("dl", { class: "facts" }, facts.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))))),
    times.length > 0 && h("section", {}, h("h2", {}, T("Track by track")), h("div", { class: "table laps" }, h("table", {}, h("thead", {}, h("tr", {}, [T("Track"), T("Best lap"), !ever && T("Before"), T("To the best here"), T("Among everybody"), T("Laps"), traced && h("span", { class: "hide" }, T("Where the time goes"))].filter(Boolean).map(x => h("th", {}, x)))),
      h("tbody", {}, times.map(t => h("tr", {}, h("td", {}, t.track, h("small", {}, t.car)), h("td", { class: "num" }, lap(t.ms && t.ms / 1000)), !ever && h("td", { class: "num" }, earlier(t)), h("td", { class: "num" }, behind(t)), h("td", { class: "num" }, t.ms && t.ms === bestOf(p, t.key) ? rankOf(all, p, t.key) + "." : "–"), h("td", { class: "num" }, t.laps || "–"), traced && h("td", { class: "num" }, link(t) && h("a", { class: "btn small", href: link(t) }, T("Compare")))))))))]);
}

/** Two drivers side by side. races: those of each one, null while they are on their way. */
export function versus(c, one, other, every) {
  const a = during(c, one), b = during(c, other), ever = c.span === "all", races = every && !ever ? every.map(list => list.filter(r => r.at >= c.now?.from)) : every;
  const { T } = c, all = ever ? c.players : c.now || { track: null }, share = p => p.races ? Math.round(p.wins / p.races * 100) : null, clean = p => p.known ? Math.round(p.clean / p.known * 100) : null, hits = p => p.km >= 20 ? Math.round((p.contacts + p.walls) / p.km * 1000) / 10 : null;
  const put = v => c.lang === "pt" ? String(v).replace(".", ",") : String(v);
  const lines = [[T("Races"), p => p.races], [T("Wins"), p => p.wins], [T("Podiums"), p => p.podiums], [T("Races won"), share, "%"], [T("Laps"), p => p.laps], [T("Without cuts"), clean, "%"], [T("Safety"), p => p.safety?.points ?? null], [T("Hits, per 100 km"), hits, "", true]];
  /** One line: what a has, what it is, what b has. The better one stands out. less: when less is better. */
  const line = (what, x, y, show, less) => { const d = x == null || y == null ? 0 : (x - y) * (less ? -1 : 1); return h("div", { class: "vs" }, h("span", { class: "num" + (d > 0 ? " ahead" : "") }, x == null ? "–" : show(x)), h("span", { class: "what" }, what), h("span", { class: "num" + (d < 0 ? " ahead" : "") }, y == null ? "–" : show(y))); };
  const same = [...new Set(a.times.map(t => t.key))].filter(k => isFinite(bestOf(a, k)) && isFinite(bestOf(b, k))).sort((x, y) => (y === all.track) - (x === all.track)), title = k => a.times.find(t => t.key === k).track;
  const car = (p, k) => p.times.find(t => t.key === k && t.ms === bestOf(p, k)).car, cars = k => car(a, k) === car(b, k) ? car(a, k) : `${car(a, k)} / ${car(b, k)}`;
  const met = races && races[0].map(r => [r, races[1].find(x => r.id ? x.id === r.id : x.at === r.at)]).filter(x => x[1]), won = met?.filter(([x, y]) => x.place < y.place).length, when = local(c, { day: "numeric", month: "short" });
  const who = p => h("div", { class: "who" + (p.name === c.me ? " mine" : "") }, h("a", { href: "#drivers/" + p.id }, h("h1", { tabIndex: -1, "data-share": "who:" + p.id }, p.name)), you(c, p.name));
  return h("article", { class: "versus" }, h("div", { class: "row spread" }, h("a", { class: "up", href: "#drivers/" + a.id }, a.name), shareButton(c)),
    periods(c), about(c),
    h("header", {}, who(a), h("div", { class: "score" }, h("strong", { class: "num" }, met ? `${won} : ${met.length - won}` : "–"), h("small", {}, met && !met.length ? ever ? T("no race together yet") : T("no race together in this period") : T("times ahead of the other"))), who(b)),
    h("section", {}, lines.map(([what, of, unit = "", less]) => line(what, of(a), of(b), v => put(v) + unit, less))),
    same.length > 0 && h("section", {}, h("h2", {}, T("Best laps")), same.map(k => line([title(k), h("small", {}, cars(k)), lapsLink(c, k, a.id, b.id) && h("a", { class: "btn small", href: lapsLink(c, k, a.id, b.id) }, T("Compare"))], bestOf(a, k), bestOf(b, k), v => lap(v / 1000), true))),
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
