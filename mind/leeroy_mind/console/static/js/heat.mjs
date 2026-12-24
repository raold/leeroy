import { arr, clear, el, obj, str } from "./core.mjs";
import { moveKey, movedStart, noteMoved } from "./state.mjs";
import { SESSIONS, changeText, memberHeat, overlayText, photoText, rowText, sessionArgs, sessionText, worldText } from "./heatmodel.mjs";

// The Tuning page's Heat panel and a member's heat card. Reads the server's view only; every
// change goes through the mind's tune op (ask), which checks it again.
function button(parent, label, live, why, fn) {
  const b = el("button", "", label);
  b.type = "button"; b.disabled = !live;
  if (!live) { b.title = why; }
  b.addEventListener("click", fn);
  parent.appendChild(b);
  return b;
}
// A heat slider's control: what its Preview, Set and Clear name, and the key its moved value is kept under, from one
// object so they cannot drift (the Set's anchor settles exactly that key).
export function heatControl(scope, target) {
  const t = String(target);
  return { scope, target: t, dial: "heat", key: moveKey(scope, t, "heat") };
}
export function heatAsk(c, action, value) {
  const args = { action, scope: c.scope, target: c.target, dial: c.dial, value };
  if (action === "set") { args.previewed = false; }
  return args;
}
// key: the control's key (heatControl). A value moved and not yet set stays through a redraw, as the dials' do.
function slider(lo, hi, stored, label, signed, key) {
  const start = movedStart(key, stored);
  const range = el("input");
  range.type = "range"; range.min = lo; range.max = hi; range.step = 1; range.value = start;
  range.setAttribute("aria-label", label);
  const shown = el("span", "v", (signed && start > 0 ? "+" : "") + String(start));
  range.addEventListener("input", () => {
    noteMoved(key, Number(range.value), stored);
    shown.textContent = (signed && range.value > 0 ? "+" : "") + range.value;
  });
  return [range, shown, start];
}
export function heatPanel(box, h, live, why, ask) {
  clear(box);
  h = obj(h);
  if (h.enabled === undefined) { box.appendChild(el("p", "muted", "Unavailable.")); return; }
  box.appendChild(el("p", "lead", h.enabled ? worldText(h) : str(h.note)));
  if (!h.enabled || h.available === false) { overlays(box, h); return; }
  const can = live;
  const row = el("div", "dial"), ctl = el("div", "ctl");
  row.appendChild(el("div", "nm", "heat"));
  const pick = h.set ? h.world : h.suggest;
  const start = pick === null || pick === undefined ? Number(h.today) : Number(pick);
  const c = heatControl("world", "");
  row.dataset.previewKey = c.key;  // its preview draws here, and a redraw gives its slider the focus back
  const [range, shown, at] = slider(h.lo, h.hi, start, "World heat", false, c.key);
  ctl.appendChild(range); ctl.appendChild(shown);
  const means = el("p", "why", rowText(h, at)), changes = el("p", "why", at === start ? "" : changeText(h, at));
  range.addEventListener("input", () => {
    means.textContent = rowText(h, Number(range.value));
    changes.textContent = changeText(h, Number(range.value));
  });
  button(ctl, "Preview", can, why, () => ask(heatAsk(c, "preview", Number(range.value)), "heat " + range.value));
  button(ctl, "Set", can, why, () => ask(heatAsk(c, "set", Number(range.value)), "heat " + range.value));
  button(ctl, "Back to the romance dial", can && h.set === true, why, () => ask(heatAsk(c, "set", null), "heat: cleared"));
  row.appendChild(ctl);
  row.appendChild(el("div", "moves", str(h.moves) + " (" + str(h.when) + ")"));
  box.appendChild(row);
  box.appendChild(means); box.appendChild(changes);
  box.appendChild(el("p", "why", "Public channels: " + (h.public_cap ? "capped at flirty ([heat] public_cap is on)." : "not capped ([heat] public_cap is off: as before the dial).")));
  const photos = photoText(h.photos);
  if (photos) { box.appendChild(el("p", "why", "Photos now. " + photos)); }
  arr(h.groups).forEach(g => box.appendChild(el("p", "muted", "group " + str(g.name) + ": heat " + (g.offset > 0 ? "+" : "") + g.offset)));
  box.appendChild(el("h4", "", "Tonight"));
  const all = sessionText(obj(h.sessions).all);
  box.appendChild(el("p", "why", all ? "Everyone: " + all + "." : "No override for everyone. In a whisper or DM, \"keep it clean tonight\" or \"no limits tonight\" sets one for that member."));
  const acts = el("div", "acts");
  Object.keys(SESSIONS).forEach(code => button(acts, SESSIONS[code], live && (code !== "clear" || !!all || Object.keys(obj(obj(h.sessions).members)).length > 0), why,
    () => ask(sessionArgs(code, null), "heat " + code)));
  box.appendChild(acts);
  overlays(box, h);
}
function overlays(box, h) {
  box.appendChild(el("h4", "", "Your words"));
  box.appendChild(el("p", "muted", "Files in mind-data/prompts. Only their names and sizes are read here, never their text."));
  arr(obj(h).overlays).forEach(o => box.appendChild(el("p", "why", overlayText(o))));
}
// A member's card in the Personas detail: her resolved tiers and why anything is capped.
export function heatCard(box, h, guid, name, live, why, ask) {
  h = obj(h);
  if (!h.enabled) { return; }
  const m = memberHeat(h, guid);
  if (!m) {
    if (h.set === false && h.follows !== null && h.follows !== undefined) {
      const wait = el("section", "heat");
      wait.appendChild(el("h4", "", "Heat"));
      wait.appendChild(el("p", "muted", "Heat is not set: her romance dial is in force exactly as before."));
      box.appendChild(wait);
    }
    return;
  }
  const section = el("section", "heat");
  section.appendChild(el("h4", "", "Heat"));
  section.appendChild(el("p", "lead", m.title));
  if (!m.applies) { box.appendChild(section); return; }
  m.lines.forEach(t => section.appendChild(el("p", "why", t)));
  m.caps.forEach(t => section.appendChild(el("p", "why", "Capped: " + t + ".")));
  if (m.session) { section.appendChild(el("p", "why", "Tonight: " + m.session + ".")); }
  const ctl = el("div", "ctl");
  const c = heatControl("member", guid);
  section.dataset.previewKey = c.key;  // as the world slider's row
  const [range, shown] = slider(h.offset_lo, h.offset_hi, m.pinned === null ? m.offset : m.pinned, name + " heat offset", true,
                                c.key);
  ctl.appendChild(range); ctl.appendChild(shown);
  button(ctl, "Preview", live, why, () => ask(heatAsk(c, "preview", Number(range.value)), name + " heat " + range.value));
  button(ctl, "Set", live, why, () => ask(heatAsk(c, "set", Number(range.value)), name + " heat " + range.value));
  button(ctl, "Clear", live && m.pinned !== null, why, () => ask(heatAsk(c, "set", null), name + " heat: cleared"));
  section.appendChild(ctl);
  if (m.pinned === null && m.ownDial !== null) { section.appendChild(el("p", "muted", "Her own dial (" + m.ownDial + ") counts as her offset on the world value (her dial minus 9) until you set an offset here.")); }
  const acts = el("div", "acts");
  Object.keys(SESSIONS).forEach(code => button(acts, SESSIONS[code], live && (code !== "clear" || !!m.session), why,
    () => ask(sessionArgs(code, guid), name + " heat " + code)));
  section.appendChild(acts);
  box.appendChild(section);
}
// What a heat preview adds to the preview card: the row in words, what changes, and the lists
export function heatPreview(box, r) {
  const h = obj(obj(r).heat);
  if (h.explain) { box.appendChild(el("p", "pv", str(h.explain))); }
  if (h.changes) { box.appendChild(el("p", "pv", str(h.changes))); }
  const photos = photoText(h.photos);
  if (photos) { box.appendChild(el("p", "why", photos)); }
  arr(obj(r).members).forEach(m => {
    const d = el("div", "pv");
    d.appendChild(el("h4", "", str(m.name)));
    d.appendChild(el("p", "pv", "before: " + str(obj(m.before).title) + " " + arr(obj(m.before).lines).join(" ")));
    d.appendChild(el("p", "pv", "after: " + str(obj(m.after).title) + " " + arr(obj(m.after).lines).join(" ")));
    arr(obj(m.after).caps).forEach(t => d.appendChild(el("p", "why", "Capped: " + str(t) + ".")));
    box.appendChild(d);
  });
}
