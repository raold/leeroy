import { $, KEY_REFUSED, api, clear, el, emit, keyGen, obj, on, refused } from "./core.mjs";
import { pollPath, previewText, receiptLine, runModel, runResult } from "./gpurunmodel.mjs";

// The top bar's GPU runs (console/gpurunview.py): a button after Free GPU, a line under the strip while a
// restore failed or another program holds the GPU, and a dialog with each prepared plan's preview, Go and
// Not now, Abort run, every marker with its Clear, the Identity check (the photo identity track fills it)
// and the last receipts. GET /api/gpurun every OPEN_MS while the dialog is open, else every CLOSED_MS
// (brief: no previews); never while the page is hidden (a hidden page reads only the unread feed), and at once
// when it is shown again. A go waits for the run's own preflight (GO_MS).
const OPEN_MS = 5000, CLOSED_MS = 60000, GO_MS = 200000;
const NO_ANSWER = 'The console did not confirm this action. It may have completed; check its state before trying again.';
let status = null, busy = false, aborting = false, keyLost = false, reading = false, again = false, timer = null;
let said = '', returnTo = null;
const drawn = new WeakMap();  // a box -> what it shows: redrawn only when that changes, so focus stays put

function button(text, cls) {
  const b = el('button', cls || '', text);
  b.type = 'button';
  return b;
}
const open = button('GPU runs', 'theme');
open.id = 'gpurun';
open.setAttribute('aria-haspopup', 'dialog');
$('gpu').after(open);
const line = el('div', 'gpu-banner');
line.setAttribute('role', 'status');
line.hidden = true;
$('gpu-banner').after(line);

const dialog = el('dialog', 'ops-action-dialog');
dialog.id = 'gpurun-dialog';
dialog.style.setProperty('width', 'min(760px, calc(100vw - 24px))');  // a preview's 78 columns
dialog.setAttribute('aria-labelledby', 'gpurun-title');
const title = el('h2', '', 'GPU runs');
title.id = 'gpurun-title';
const markersBox = el('div'), why = el('p', 'muted'), activeText = el('p'), holdText = el('p', 'banner');
const refusedText = el('p', 'muted'), abort = button('Abort run'), plansBox = el('div');
const identity = el('section'), identityItems = el('div');
identity.id = 'gpurun-identity';
identityItems.id = 'gpurun-identity-items';
identity.append(el('h3', '', 'Identity check'), identityItems);
identity.hidden = true;  // empty until the photo identity track has sheets to check
const receiptsList = el('ul'), result = el('p'), close = button('Close'), acts = el('div', 'ops-action-buttons');
result.setAttribute('role', 'status');
result.setAttribute('aria-live', 'polite');
acts.appendChild(close);
dialog.append(title, markersBox, why, activeText, holdText, refusedText, abort, plansBox, identity,
              el('h3', '', 'Last receipts'), receiptsList, result, acts);
document.body.appendChild(dialog);

function redraw(box, key, build) {
  if (drawn.get(box) === key) { return; }
  drawn.set(box, key);
  clear(box);
  build();
}

function send(body, timeoutMs) {
  return api('/api/gpurun', {method: 'POST', headers: {'Content-Type': 'application/json'},
                             body: JSON.stringify(body), timeoutMs})
    .then(r => r.json().then(obj, () => ({ok: false, error: refused(r) ? KEY_REFUSED : 'HTTP ' + r.status})))
    .catch(() => ({ok: false, error: NO_ANSWER}));
}

async function act(body, timeoutMs) {
  const generation = keyGen();
  if (body.action === 'abort') { aborting = true; } else { busy = true; }
  render();
  const answer = await send(body, timeoutMs);
  if (body.action === 'abort') { aborting = false; } else { busy = false; }
  if (generation !== keyGen() || keyLost) { render(); return; }
  said = runResult(answer, body.action);
  emit('note', said);
  render();
  read();
}

function goWith(p) {
  if (!runModel(status, {busy}).canGo(p.id)) { return; }
  said = 'Starting ' + p.id + ': its preflight checks the GPU for about 30 seconds…';
  act({action: 'go', id: p.id, digest: p.digest}, GO_MS);
}

function planCard(p, m) {
  const card = el('section', 'panel');
  card.appendChild(el('h3', '', (p.id || 'A plan') + (p.track ? ' · ' + p.track : '')));
  if (p.error !== undefined) {
    card.appendChild(el('p', 'muted', 'This plan cannot run (' + p.error + '): prepare it again.'));
    return card;
  }
  const shown = el('pre', '', previewText(p));
  shown.style.setProperty('overflow-x', 'auto');  // a narrow window scrolls the preview, not the dialog
  card.appendChild(shown);
  const row = el('div', 'ops-action-buttons'), go = button(m.words.go), later = button(m.words.notNow);
  go.disabled = !m.canGo(p.id);
  go.addEventListener('click', () => goWith(p));
  later.addEventListener('click', () => { dialog.close(); emit('note', 'Nothing was started.'); });
  row.append(go, later);
  card.appendChild(row);
  return card;
}

function markerBanner(mk) {
  const box = el('div', 'banner bad');
  box.appendChild(el('span', '', mk.words + (mk.code ? ' (' + mk.code + (mk.id ? ', run ' + mk.id : '') + ') ' : ' ')));
  if (mk.clear) {
    const b = button('Clear');
    b.disabled = busy || status?.enabled === false || status?.mind !== 'running';
    b.title = status?.mind === 'running' ? 'Tell the mind you have seen this.' : 'Start the mind to clear it.';
    b.addEventListener('click', () => act({action: 'clear', marker: mk.name}));
    box.appendChild(b);
  }
  return box;
}

function draw(m) {
  redraw(markersBox, JSON.stringify([m.markers, busy, status?.enabled, status?.mind]), () => {
    m.markers.forEach(mk => markersBox.appendChild(markerBanner(mk)));
  });
  why.textContent = keyLost ? "Open the console URL again to restore this page's key." : m.why;
  why.hidden = !why.textContent;
  activeText.textContent = m.activeLine || 'No GPU run is active.';
  holdText.textContent = m.hold;
  holdText.hidden = !m.hold;
  refusedText.textContent = m.refused;
  refusedText.hidden = !m.refused;
  abort.hidden = !m.active;
  abort.disabled = !m.canAbort || aborting;
  redraw(plansBox, JSON.stringify([m.plans, m.plans.map(p => m.canGo(p.id))]), () => {
    if (!m.plans.length) { plansBox.appendChild(el('p', 'muted', 'No prepared plans.')); }
    m.plans.forEach(p => plansBox.appendChild(planCard(p, m)));
  });
  redraw(receiptsList, JSON.stringify(m.receipts), () => {
    if (!m.receipts.length) { receiptsList.appendChild(el('li', 'muted', 'No receipts yet.')); }
    m.receipts.forEach(r => receiptsList.appendChild(el('li', '', receiptLine(r))));
  });
  result.textContent = said;
}

function render() {
  const m = runModel(status, {busy});
  open.textContent = m.label;
  open.setAttribute('aria-busy', String(busy || aborting));
  open.title = keyLost ? "Open the console URL again to restore this page's key." :
    m.why || 'Prepared GPU runs: their previews, Go, Abort run and the last receipts.';
  const strip = m.banner || m.hold;
  line.textContent = strip;
  line.hidden = !strip;
  if (dialog.open) { draw(m); }
}

async function read() {
  const path = pollPath({open: dialog.open, hidden: document.hidden, keyLost});
  if (!path) { return; }                  // hidden or keyless: read again when shown (visibilitychange)
  if (reading) { again = true; return; }  // asked again meanwhile (the dialog opened): once more after this
  reading = true;
  try {
    const r = await api(path, {poll: true});
    if (!refused(r) && r.status === 200) { status = await r.json(); }
  } catch (e) { /* the strip says when the console cannot be reached */ }
  reading = false;
  render();
  if (again) { again = false; read(); }
}

function schedule() {
  clearInterval(timer);
  timer = setInterval(read, dialog.open ? OPEN_MS : CLOSED_MS);  // read() asks nothing while the page is hidden
}

open.addEventListener('click', () => {
  returnTo = document.activeElement;
  said = '';
  dialog.showModal();
  render();
  schedule();
  read();
});
abort.addEventListener('click', () => { if (!aborting) { act({action: 'abort'}); } });
close.addEventListener('click', () => dialog.close());
dialog.addEventListener('close', () => {
  schedule();
  if (returnTo?.isConnected) { returnTo.focus(); }
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) { read(); } });
on('key-lost', () => { keyLost = true; render(); });
on('snapshot', () => { if (keyLost) { keyLost = false; read(); } });
schedule();
setTimeout(read, 1500);  // after main.mjs has set the key
render();
