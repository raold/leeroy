import test, { after } from "node:test";
import assert from "node:assert/strict";

// The Personas tab's three polls (roster, dials, "Choose selfies") on the real modules: one read at a time each, one
// more for whatever was asked while it was out, and a throw while drawing costs that read only (#730's M6, #750).
// A stand-in DOM whose elements exist once asked for; invented answers only.
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.attrs = {}; this.events = {};
    this.style = { setProperty() {} }; this.textContent = ""; this.value = ""; this.hidden = false;
    this.classList = { add() {}, remove() {}, toggle() {}, contains() { return false; } };
  }
  get firstChild() { return this.children[0] || null; }
  get lastChild() { return this.children[this.children.length - 1] || null; }
  get options() { return this.children; }
  appendChild(e) { this.children.push(e); e.parentNode = this; return e; }
  append(...es) { es.forEach((e) => this.appendChild(e)); }
  insertBefore(e) { return this.appendChild(e); }
  after() {}
  before(e) { this.above = e; }
  replaceChildren(...es) { this.children = []; this.append(...es); }
  removeChild(e) { this.children.splice(this.children.indexOf(e), 1); return e; }
  remove() {}
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(k, fn) { this.events[k] = fn; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  closest() { return null; }
  contains() { return false; }
  focus() {}
}
const boxes = {};
function box(id) { return boxes[id] || (boxes[id] = Object.assign(new Element("div"), { id })); }
globalThis.document = {
  hidden: false, activeElement: null, body: new Element("body"), documentElement: new Element("html"),
  createElement: (t) => new Element(t), createTextNode: (t) => Object.assign(new Element("#text"), { textContent: t }),
  getElementById: box, querySelector: () => new Element("div"), querySelectorAll: () => [], addEventListener() {},
};
globalThis.location = { hash: "", href: "http://127.0.0.1/", search: "", pathname: "/" };
globalThis.history = { replaceState() {}, pushState() {} };
globalThis.addEventListener = function () {};
globalThis.window = globalThis;

const JS = "../../../leeroy_mind/console/static/js/";
const core = await import(JS + "core.mjs");
const { S } = await import(JS + "state.mjs");
const { pollSelfies } = await import(JS + "selfies.mjs");
await import(JS + "personas.mjs");

let out = [];  // the reads on their way: {path, answer(status, body), fail()}
globalThis.fetch = function (path) {
  return new Promise(function (resolve, reject) {
    out.push({ path, fail: () => reject(new Error("down")),
               answer: (status, body) => resolve({ status, json: () => Promise.resolve(body) }) });
  });
};
function waiting(p) { return out.filter((r) => r.path.split("?")[0] === p.path); }
function take(p) { const r = waiting(p)[0]; out.splice(out.indexOf(r), 1); return r; }
async function settle() { for (let i = 0; i < 5; i++) { await new Promise((r) => setImmediate(r)); } }
// Ends reads until none is out; a poll that never stops asking fails here instead of hanging the run
async function quiet(any, end) {
  for (let i = 0; i < 9; i++) {
    await settle();
    if (!any()) { return; }
    end();
  }
  assert.fail("a poll kept reading");
}
function failAll() { return quiet(() => out.length, () => out.splice(0).forEach((r) => r.fail())); }

// A poll's throw while drawing ends as an unhandled rejection in the browser's log. The test runner would fail the
// test for it: this file listens in its place, and says what it expects.
let thrown = [];
async function begin() {
  process.removeAllListeners("unhandledRejection");
  process.on("unhandledRejection", (e) => thrown.push(e.message));
  S.tab = "status";
  await failAll();
  thrown = [];
  S.tab = "personas";
}
// The next text written into element `id` throws, once
function breakOnce(id) {
  const e = box(id);
  Object.defineProperty(e, "textContent", { configurable: true, get: () => "", set() {
    Object.defineProperty(e, "textContent", { configurable: true, writable: true, value: "" });
    throw new Error("a drawing that broke");
  } });
}

// How each poll is asked for, what it reads, an answer it draws and an element that drawing writes
let drawn = 0;
const roster = (offset) => ({ members: [], recent_days: ++drawn, page: { offset, limit: 50, total: 120, more: true } });
const POLLS = {
  selfies: { ask: pollSelfies, path: "/api/selfies", breaks: "sf-counts", body: () => (
    { view: { available: true, missing: [], counts: {}, queue: [], recent: [] },
      mind: { ok: true, enabled: true, recent: [] }, control: { enabled: true, reason: "" } }) },
  dials: { ask: () => core.emit("tuning", { change: 1 }), path: "/api/tuning", breaks: "t-lead", body: () => ({}) },
  roster: { ask: () => core.emit("selfie", { guid: 0 }), path: "/api/personas", breaks: "p-mood",
            body: () => roster(0) },
};
after(() => { S.tab = "status"; return failAll(); });  // an unanswered read's deadline would hold the run for 30 s

for (const [name, p] of Object.entries(POLLS)) {
  test(name + ": asked twice more while a read is out, it reads once more when that one ends", async () => {
    await begin();
    p.ask(); p.ask(); p.ask(); await settle();
    assert.equal(waiting(p).length, 1);
    take(p).answer(200, p.body()); await settle();
    assert.equal(waiting(p).length, 1);
    take(p).answer(200, p.body()); await settle();
    assert.equal(waiting(p).length, 0);
    assert.deepEqual(thrown, []);
  });
  test(name + ": a failed read does not lose what was asked meanwhile", async () => {
    await begin();
    p.ask(); p.ask(); await settle();
    take(p).fail(); await settle();
    assert.equal(waiting(p).length, 1);
  });
  test(name + ": nothing more is read once he has left the tab", async () => {
    await begin();
    p.ask(); p.ask(); await settle();
    S.tab = "status";
    take(p).answer(200, p.body()); await settle();
    assert.equal(waiting(p).length, 0);
  });
  test(name + ": a throw while drawing costs that read only", async () => {
    await begin();
    breakOnce(p.breaks);
    p.ask(); await settle();
    take(p).answer(200, p.body()); await settle();
    assert.deepEqual(thrown, ["a drawing that broke"]);
    assert.equal(waiting(p).length, 0);
    p.ask(); await settle();
    assert.equal(waiting(p).length, 1, "the next poll must still read");
  });
  test(name + ": a throw while drawing does not lose what was asked meanwhile", async () => {
    await begin();
    breakOnce(p.breaks);
    p.ask(); p.ask(); await settle();
    take(p).answer(200, p.body()); await settle();
    assert.deepEqual(thrown, ["a drawing that broke"]);
    assert.equal(waiting(p).length, 1);
  });
}

// The first page on show and no read out
async function firstPage() {
  await begin();
  POLLS.roster.ask();
  await quiet(() => waiting(POLLS.roster).length, () => take(POLLS.roster).answer(200, roster(0)));
  const [, words, next] = box("p-wall").above.children;
  return { words, next };
}
test("roster: a page turned mid-read is read next, and the old page's answer is not drawn", async () => {
  const p = POLLS.roster, { words, next } = await firstPage();
  p.ask(); await settle();
  next.events.click(); await settle();
  assert.equal(waiting(p).length, 1);
  words.textContent = "as it was";
  take(p).answer(200, roster(0)); await settle();
  assert.equal(words.textContent, "as it was");
  assert.deepEqual(waiting(p).map((r) => r.path), ["/api/personas?offset=50"]);
});
test("roster: when the console answers with another page, that page is read once more", async () => {
  const p = POLLS.roster, { next } = await firstPage();
  next.events.click(); await settle();
  assert.deepEqual(waiting(p).map((r) => r.path), ["/api/personas?offset=50"]);
  take(p).answer(200, roster(0)); await settle();
  assert.deepEqual(waiting(p).map((r) => r.path), ["/api/personas?offset=0"]);
  take(p).answer(200, roster(0)); await settle();
  assert.equal(waiting(p).length, 0);
});
