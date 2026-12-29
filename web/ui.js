// Small helpers of both pages, yours and the friends'.

/** Build an element. Text is always set as text, never as HTML. */
export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && !["list", "form", "min", "max", "step", "type"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter(x => x != null && x !== false).map(x => x instanceof Node ? x : String(x)));
  return el;
}

export const lap = s => s == null ? "–" : `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, "0")}`;
export const clock = s => s == null ? "" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
export const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** Text to search in: no accents, no capitals. */
export const fold = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

/** A button with a box below it, over the page instead of pushing it down. Esc or a press anywhere else closes it. */
export function popover(button, box, onopen = () => {}) {
  const wrap = h("div", { class: "popwrap" }, button, box), away = e => { if (!wrap.contains(e.target)) show(false); };
  const show = on => { box.hidden = !on; button.setAttribute("aria-expanded", String(on)); document[on ? "addEventListener" : "removeEventListener"]("pointerdown", away); };
  box.classList.add("popover"); show(false);
  button.addEventListener("click", () => { show(box.hidden); if (!box.hidden) onopen(); });
  wrap.addEventListener("keydown", e => { if (e.key === "Escape" && !box.hidden) { e.stopPropagation(); show(false); button.focus(); } });
  wrap.show = show;
  return wrap;
}
