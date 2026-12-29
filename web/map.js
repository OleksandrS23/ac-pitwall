// The live track map: the road from the server's own racing line data, the cars moved smoothly between two updates.
export class TrackMap {
  constructor(canvas, onPick) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.road = document.createElement("canvas");
    this.track = null;
    this.cars = new Map();
    this.selected = this.me = null;  // the car with a ring, and the one of whoever is looking
    this.fps = 60;
    this.trail = null;  // the lap under way in colours: for each even part of the track [ms lost, is it of the lap before], or null
    this.late = null; this.behind = this.wanted = 350;
    this.still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    canvas.addEventListener("click", e => {
      const box = canvas.getBoundingClientRect();
      const x = e.clientX - box.left, y = e.clientY - box.top;
      let best = null, dist = 26;
      for (const c of this.cars.values()) {
        const [cx, cy] = this.point(c.x, c.z);
        const d = Math.hypot(cx - x, cy - y);
        if (d < dist) { dist = d; best = c.id; }
      }
      onPick(best);
    });
    this.watch = new ResizeObserver(() => this.redraw());
    this.watch.observe(canvas);
    this.paint = () => this.colours();
    addEventListener("accent", this.paint);
    this.colours();
    this.frame = requestAnimationFrame(t => this.draw(t));
  }

  /** The accent and the colour of whoever is looking are the ones of the page (accent.js). */
  colours() {
    const css = getComputedStyle(document.documentElement);
    this.accent = css.getPropertyValue("--accent").trim(); this.mine = css.getPropertyValue("--me").trim();
  }

  destroy() {
    removeEventListener("accent", this.paint);
    cancelAnimationFrame(this.frame);
    this.watch.disconnect();
  }

  setTrack(track) {
    this.track = track?.available && track.line.length > 2 ? track : null;
    this.cars.clear();
    this.layout();
  }

  /** At once, after the map moved to another place or got another size: an empty frame would blink. */
  redraw() {
    cancelAnimationFrame(this.frame);
    this.layout();
    this.drawn = 0;
    this.draw(performance.now());
  }

  /**
   * Every position comes with the server's time (ts, ms). The map is drawn a moment behind the newest one, so there is nearly
   * always a position before and one after, and the road between them can be worked out. every = ms between two updates.
   */
  setCars(list, every = 1000) {
    list = list.filter(c => c.x != null);  // somebody who is still loading is nowhere yet
    const now = performance.now(), seen = new Set();
    const newest = Math.max(...list.map(c => c.ts || 0));
    if (newest > 0) {
      const late = now - newest;  // the clocks differ by this, plus the way here: the quickest answer tells best
      this.late = this.late == null || Math.abs(late - this.late) > 3000 ? late : Math.min(this.late + 0.2, late);
    }
    this.wanted = Math.min(1500, every * 1.6 + 100);  // reached slowly: a jump here would be a jump of every car
    for (const c of list) {
      seen.add(c.id);
      const old = this.cars.get(c.id), path = old?.path || [], t = c.ts || now - (this.late || 0), last = path[path.length - 1];
      if (!last || t > last.t) path.push({ t, x: c.x, z: c.z, vx: c.vx || 0, vz: c.vz || 0 });
      else if (t < last.t - 3000) path.splice(0, path.length, { t, x: c.x, z: c.z, vx: c.vx || 0, vz: c.vz || 0 });
      if (path.length > 40) path.shift();
      this.cars.set(c.id, { ...c, path, x: old ? old.x : c.x, z: old ? old.z : c.z });
    }
    for (const id of this.cars.keys()) if (!seen.has(id)) this.cars.delete(id);
  }

  /** Where to draw a car now. null: not on track. A replay has its own way (races.js). */
  place(c) {
    const end = c.path[c.path.length - 1];
    return this.still ? [end.x, end.z] : TrackMap.at(c.path, performance.now() - (this.late || 0) - this.behind);
  }

  /** Where a car is at the server time t. */
  static at(path, t) {
    let i = path.length - 1;
    while (i > 0 && path[i - 1].t > t) i--;
    const q = path[i], p = path[i - 1];
    if (!p || t >= q.t) {  // nothing newer yet: carry on at the same speed for a moment
      const s = Math.max(0, Math.min((t - q.t) / 1000, 1));
      return [q.x + q.vx * s, q.z + q.vz * s];
    }
    const h = (q.t - p.t) / 1000, u = Math.max(0, Math.min((t - p.t) / (q.t - p.t), 1));
    if (Math.hypot(q.x - p.x, q.z - p.z) > 30 + 2 * h * Math.max(Math.hypot(p.vx, p.vz), Math.hypot(q.vx, q.vz))) return [q.x, q.z]; // put back to the pits
    const u2 = u * u, u3 = u2 * u, a = 2 * u3 - 3 * u2 + 1, b = (u3 - 2 * u2 + u) * h, c = 3 * u2 - 2 * u3, d = (u3 - u2) * h;
    return [a * p.x + b * p.vx + c * q.x + d * q.vx, a * p.z + b * p.vz + c * q.z + d * q.vz];
  }

  layout() {
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight, dpr = Math.min(devicePixelRatio || 1, 2);
    if (!w || !h) return;
    this.w = w; this.h = h; this.dpr = dpr;
    for (const c of [this.canvas, this.road]) { c.width = w * dpr; c.height = h * dpr; }
    if (!this.track) return;
    // turn the track by 90 degrees when it fills the space better that way
    const pts = this.track.line, pad = Math.min(38, w * 0.07);
    const span = turn => {
      let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
      for (const p of pts) {
        const [x, y] = turn ? [p[1], -p[0]] : [p[0], p[1]];
        x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
      }
      return { turn, scale: Math.min((w - pad * 2) / (x1 - x0 || 1), (h - pad * 2) / (y1 - y0 || 1)), cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 };
    };
    const a = span(false), b = span(true);
    this.view = b.scale > a.scale * 1.15 ? b : a;
    this.drawRoad();
  }

  point(x, z) {
    const v = this.view;
    if (!v) return [-99, -99];
    const [a, b] = v.turn ? [z, -x] : [x, z];
    return [(a - v.cx) * v.scale + this.w / 2, (b - v.cy) * v.scale + this.h / 2];
  }

  drawRoad() {
    const g = this.road.getContext("2d"), t = this.track;
    g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    g.clearRect(0, 0, this.w, this.h);
    g.lineJoin = g.lineCap = "round";
    const path = (pts, close) => {
      g.beginPath();
      pts.forEach((p, i) => { const q = this.point(p[0], p[1]); i ? g.lineTo(...q) : g.moveTo(...q); });
      if (close) g.closePath();
    };
    const first = t.line[0], last = t.line[t.line.length - 1];
    const loop = Math.hypot(first[0] - last[0], first[1] - last[1]) < 60;
    if (t.pit?.length > 1) { path(t.pit); g.strokeStyle = "#47535c"; g.lineWidth = 2; g.stroke(); }
    path(t.line, loop); g.strokeStyle = "#6d7b85"; g.lineWidth = 9; g.stroke();
    path(t.line, loop); g.strokeStyle = "#2a3239"; g.lineWidth = 6; g.stroke();
    const start = (t.marks || []).find(m => m.kind === "start");
    if (start) {
      let k = 0, d = Infinity;
      t.line.forEach((p, i) => { const e = Math.hypot(p[0] - start.x, p[1] - start.z); if (e < d) { d = e; k = i; } });
      const [ax, ay] = this.point(t.line[k][0], t.line[k][1]), n = t.line[(k + 1) % t.line.length], [bx, by] = this.point(n[0], n[1]);
      const l = Math.hypot(bx - ax, by - ay) || 1, nx = -(by - ay) / l * 9, ny = (bx - ax) / l * 9;
      g.beginPath(); g.moveTo(ax - nx, ay - ny); g.lineTo(ax + nx, ay + ny);
      g.strokeStyle = "#f4f6f2"; g.lineWidth = 3; g.stroke();
    }
    // corner names only where there is room for them
    g.font = '500 12px "Barlow", sans-serif'; g.fillStyle = "#93a1ab"; g.textAlign = "center"; g.textBaseline = "middle";
    const boxes = [];
    for (const m of (t.marks || []).filter(m => m.kind === "section" && m.name)) {
      const [x, y] = this.point(m.x, m.z), w = g.measureText(m.name).width / 2;
      const dx = x - this.w / 2, dy = y - this.h / 2, l = Math.hypot(dx, dy) || 1;
      const px = Math.max(w + 4, Math.min(this.w - w - 4, x + dx / l * (w + 14))), py = Math.max(9, Math.min(this.h - 9, y + dy / l * 18));
      if (boxes.some(b => Math.abs(b[0] - px) < b[2] + w + 8 && Math.abs(b[1] - py) < 16)) continue;
      boxes.push([px, py, w]);
      g.fillText(m.name, px, py);
    }
  }

  /** Red and thick where time is lost, green and thin where it is won. What is left of the lap before is paler. */
  drawTrail(g) {
    const line = this.track.line, n = this.trail.length, spot = p => { const i = p / n * line.length, a = line[Math.floor(i) % line.length], b = line[Math.ceil(i) % line.length], u = i % 1; return this.point(a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u); };
    g.lineCap = "round"; g.lineJoin = "round";
    this.trail.forEach((x, k) => {
      if (!x) return;
      const [ms, old] = x, much = Math.abs(ms);
      g.beginPath(); g.moveTo(...spot(k));
      for (let i = Math.floor(k / n * line.length) + 1; i < (k + 1) / n * line.length; i++) g.lineTo(...this.point(line[i][0], line[i][1]));
      g.lineTo(...spot(k + 1));  // no see-through colours: the ends lie over each other
      g.strokeStyle = much < 8 ? (old ? "#4a565f" : "#93a1ab") : ms > 0 ? (old ? "#7a4844" : much < 30 ? "#c4685d" : "#ff7a68") : old ? "#35694c" : much < 30 ? "#45a069" : "#4cd07d"; g.lineWidth = much < 8 ? 2 : ms > 0 ? 7 : 4; g.stroke();
    });
  }

  draw(now) {
    this.frame = requestAnimationFrame(t => this.draw(t));
    if (now - (this.drawn || 0) < 1000 / this.fps - 3) return;
    this.behind += (this.wanted - this.behind) * Math.min(1, (now - (this.drawn || now)) / 2000);
    this.drawn = now;
    const g = this.ctx;
    if (!this.w) return;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.canvas.width, this.canvas.height);
    if (!this.track || !this.view) return;
    g.drawImage(this.road, 0, 0);
    g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    g.textAlign = "center"; g.textBaseline = "middle"; g.font = '600 12px "Barlow Condensed", sans-serif';
    if (this.trail) this.drawTrail(g);
    // the leader and the people are drawn last, on top of the others
    const order = [...this.cars.values()].sort((a, b) => (a.bot ? 0 : 1) - (b.bot ? 0 : 1) || b.pos - a.pos);
    for (const c of order) {
      const spot = this.place(c);
      if (!spot) { c.x = c.z = NaN; continue; }
      [c.x, c.z] = spot;
      const [x, y] = this.point(c.x, c.z), on = c.id === this.selected, r = c.bot ? 9 : 11;
      g.globalAlpha = c.inPit && !on ? 0.5 : 1;
      if (on) { g.beginPath(); g.arc(x, y, r + 5, 0, 7); g.strokeStyle = c.id === this.me ? this.mine : this.accent; g.lineWidth = 2; g.stroke(); }
      g.beginPath(); g.arc(x, y, r, 0, 7);
      g.fillStyle = c.id === this.me ? this.mine : c.bot ? "#dfe5e8" : this.accent; g.fill();
      g.strokeStyle = "#14191d"; g.lineWidth = 2; g.stroke();
      g.fillStyle = "#14191d"; g.fillText(c.pos, x, y + 0.5);
    }
    g.globalAlpha = 1;
  }
}
