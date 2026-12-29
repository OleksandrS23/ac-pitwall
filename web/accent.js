// The colour in place of the yellow, on both pages. pitwall/app.py knows the same names, and a test compares them.
import { h, popover } from "/ui.js";

const BLUE = "#5cc8ff", YELLOW = "#ffd60a";
export const ACCENTS = { yellow: YELLOW, orange: "#ff9f40", red: "#ff7566", pink: "#ff8ac4", purple: "#b69cff", blue: BLUE, green: "#5fe08a" };
let now = "yellow";

/** Paint the page. Whoever is looking has a colour of their own, which is never close to this one. */
export function paint(name) {
  now = ACCENTS[name] ? name : "yellow";
  const css = document.documentElement.style;
  css.setProperty("--accent", ACCENTS[now]);
  css.setProperty("--me", now === "blue" || now === "purple" ? YELLOW : BLUE);
  dispatchEvent(new Event("accent"));  // the maps are drawn, not styled
}

/** A button with the colour of now, and the others below it. onpick(name) keeps the choice. */
export function accentPicker(T, onpick) {
  const names = { yellow: T("Yellow"), orange: T("Orange"), red: T("Red"), pink: T("Pink"), purple: T("Purple"), blue: T("Blue"), green: T("Green") };
  const box = h("div", { class: "swatches", role: "group", "aria-label": T("Colour of the page") }), open = h("button", { type: "button", class: "btn swatch", "aria-label": T("Colour of the page"), title: T("Colour of the page") }, h("i"));
  const fill = () => box.replaceChildren(...Object.entries(ACCENTS).map(([k, hex]) => h("button", { type: "button", title: names[k], "aria-label": names[k], "aria-pressed": String(k === now), onclick: () => { paint(k); onpick(k); fill(); box.querySelector("[aria-pressed=true]").focus(); } }, h("i", { style: `background:${hex}` }))));
  fill();
  return popover(open, box, fill);
}
