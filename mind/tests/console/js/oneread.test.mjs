import test, { after } from "node:test";
import assert from "node:assert/strict";

// The console's polls that read one at a time, on the real modules: a throw while drawing costs that read only (#730's
// M6, #750). The Personas tab's three (roster, dials, "Choose selfies") read once more for whatever was asked while one
// was out. The Guild, Raid and Mind tabs' drop such an ask: their own timer asks again within seconds.
// A stand-in DOM whose elements exist once asked for; invented answers only.
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.attrs = {}; this.events = {};
    this.style = { setProperty() {} }; this.textContent = ""; this.value = ""; this.hidden = false; this.className = "";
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
  querySelector(s) { return s === ".t" ? (this.words ||= new Element("span")) : null; }  // a pill's words
  querySelectorAll() { return []; }
  closest() { return null; }
  contains() { return false; }
  focus() {}
}
const boxes = {};
function box(id) { return boxes[id] || (boxes[id] = Object.assign(new Element("div"), { id })); }
const found = {};  // the elements asked for by selector
globalThis.document = {
  hidden: false, activeElement: null, body: new Element("body"), documentElement: new Element("html"),
  createElement: (t) => new Element(t), createTextNode: (t) => Object.assign(new Element("#text"), { textContent: t }),
  getElementById: box, querySelector: (s) => found[s] || (found[s] = new Element("div")), querySelectorAll: () => [],
  addEventListener() {},
};
let tick = null;  // the open tab's timer, run by hand
globalThis.setInterval = function (fn) { tick = fn; return 0; };
globalThis.clearInterval = function () {};
globalThis.location = { hash: "", href: "http://127.0.0.1/", search: "", pathname: "/" };
globalThis.history = { replaceState() {}, pushState() {} };
globalThis.addEventListener = function () {};
globalThis.scrollTo = function () {};
globalThis.window = globalThis;

const JS = "../../../leeroy_mind/console/static/js/";
const core = await import(JS + "core.mjs");
const { S } = await import(JS + "state.mjs");
const { pollSelfies } = await import(JS + "selfies.mjs");
const { showTab } = await import(JS + "tabs.mjs");
for (const name of ["personas", "guild", "raid", "mind"]) { await import(JS + name + ".mjs"); }

// Real responses, so that every answer goes through what api() asks of the console's own
let out = [];  // the requests on their way: {path, method, answer(status, body), fail()}
globalThis.fetch = function (path, opts) {
  return new Promise(function (resolve, reject) {
    out.push({ path, method: opts.method, fail: () => reject(new Error("down")),
               answer: (status, body) => resolve(Response.json(body, { status })) });
  });
};
function waiting(p) { return out.filter((r) => r.path.split("?")[0] === p.path && r.method === (p.method || "GET")); }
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
// An answer that api() refuses is never drawn, and its poll ends as after a failed read: a mistake in the test
core.on("request-health", (h) => { if (/could not be read/.test(h.error)) { thrown.push(h.error); } });
async function begin() {
  process.removeAllListeners("unhandledRejection");
  process.on("unhandledRejection", (e) => thrown.push(e.message));
  S.tab = "status";
  await failAll();
  thrown = [];
  S.tab = "personas";
}
// The next child put into element `id` throws, once
function breakChildOnce(id) {
  const e = box(id);
  e.appendChild = function () { delete e.appendChild; throw new Error("a drawing that broke"); };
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
  dials: { ask: () => core.emit("tuning", { change: 1 }), path: "/api/tuning", breaks: "t-lead",
           body: () => ({ view: { available: true, members: [], dials: [], groups: [] } }) },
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
    assert.deepEqual(thrown, []);
  });
  test(name + ": nothing more is read once he has left the tab", async () => {
    await begin();
    p.ask(); p.ask(); await settle();
    S.tab = "status";
    take(p).answer(200, p.body()); await settle();
    assert.equal(waiting(p).length, 0);
    assert.deepEqual(thrown, []);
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

// The tabs that drop an ask made while a read is out: what each reads, an answer it draws, an element that drawing
// writes, and where it says that the console could not read
const TABS = {
  guild: { path: "/api/guild", breaks: "g-count", banner: "guild-banner", body: () => ({ roster: [], stats: {} }) },
  raid: { path: "/api/raid", breaks: "raid-banner", banner: "raid-banner",
          body: () => ({ mind: { ok: false, error: "off" }, control: {} }) },
  mind: { path: "/api/health", breaks: "m-data", banner: "", body: () => ({ mind: { data_dir: "D" } }) },
};
async function openTab(name) {  // its first read is out
  await begin();
  S.tab = "status";
  showTab(name); await settle();
  assert.equal(waiting(TABS[name]).length, 1);
}
for (const [name, p] of Object.entries(TABS)) {
  test(name + ": its timer reads one at a time, and an ask while a read is out is dropped", async () => {
    await openTab(name);
    tick(); tick(); await settle();
    assert.equal(waiting(p).length, 1);
    take(p).answer(200, p.body()); await settle();
    assert.equal(waiting(p).length, 0);
    tick(); await settle();
    assert.equal(waiting(p).length, 1);
    assert.deepEqual(thrown, []);
  });
  test(name + ": after a failed read the next one still goes out", async () => {
    await openTab(name);
    take(p).fail(); await settle();
    tick(); await settle();
    assert.equal(waiting(p).length, 1);
    assert.deepEqual(thrown, []);
  });
  test(name + ": nothing is read once he has left the tab", async () => {
    await openTab(name);
    S.tab = "status";
    take(p).answer(200, p.body()); await settle();
    tick(); await settle();
    assert.equal(waiting(p).length, 0);
    assert.deepEqual(thrown, []);
  });
  if (p.banner) {
    test(name + ": it says why the console could not read", async () => {
      await openTab(name);
      take(p).answer(500, { error: "mind.db is away" }); await settle();
      assert.equal(box(p.banner).textContent, "mind.db is away");
      assert.equal(box(p.banner).hidden, false);
      assert.deepEqual(thrown, []);
    });
  }
  test(name + ": a throw while drawing costs that read only", async () => {
    await openTab(name);
    breakOnce(p.breaks);
    take(p).answer(200, p.body()); await settle();
    assert.deepEqual(thrown, ["a drawing that broke"]);
    tick(); await settle();
    assert.equal(waiting(p).length, 1, "the next tick must still read");
  });
}
test("raid: a raid action is followed by a read, also after a drawing that threw", async () => {
  const p = TABS.raid, post = { path: p.path, method: "POST" };
  await openTab("raid");
  for (const broken of [false, true]) {
    if (broken) { breakOnce(p.breaks); }
    take(p).answer(200, p.body()); await settle();
    assert.deepEqual(thrown, broken ? ["a drawing that broke"] : []);
    found[".raidacts"].events.click({ target: { closest: () => ({ disabled: false, dataset: { raid: "call" } }) } });
    await settle();
    assert.equal(waiting(p).length, 0, "no read before the mind has answered");
    take(post).answer(200, { ok: true, message: "called" }); await settle();
    assert.equal(box("r-why").textContent, "called");
    assert.equal(waiting(p).length, 1);
  }
});

// "Choose selfies" with an answer drawn, and a click on a member's "4 more"
const MORE = { path: "/api/selfie", method: "POST" };
async function queueShown() {
  await begin();
  POLLS.selfies.ask(); await settle();
  take(POLLS.selfies).answer(200, POLLS.selfies.body()); await settle();
}
function fourMore() {
  const row = { dataset: { guid: "71", set: "1" } };
  box("sf-queue").events.click({ target: { closest: () => ({ disabled: false, dataset: { more: "1" },
                                                             closest: () => row }) } });
}
test("selfies: a throw while drawing a change sends nothing, and the buttons still work", async () => {
  await queueShown();
  breakOnce("sf-counts");
  assert.throws(fourMore, /a drawing that broke/);
  assert.equal(waiting(MORE).length, 0);
  fourMore(); await settle();
  assert.equal(waiting(MORE).length, 1);
  fourMore(); await settle();
  assert.equal(waiting(MORE).length, 1, "one change at a time");
});
test("selfies: a throw while the mind's answer is written leaves the buttons working", async () => {
  await queueShown();
  fourMore(); await settle();
  breakChildOnce("sf-status");
  take(MORE).answer(200, { ok: true, message: "Four more.", guid: 71 }); await settle();
  assert.deepEqual(thrown, ["a drawing that broke"]);
  fourMore(); await settle();
  assert.equal(waiting(MORE).length, 1);
});
test("selfies: a card left half drawn by a throw is drawn again at the next read", async () => {
  const p = POLLS.selfies, off = () => ({ ...p.body(), control: { enabled: false, reason: "off for now" } });
  await queueShown();
  breakChildOnce("sf-recent");
  p.ask(); await settle();
  take(p).answer(200, off()); await settle();
  assert.deepEqual(thrown, ["a drawing that broke"]);
  assert.equal(box("sf-recent").children.length, 0);
  p.ask(); await settle();
  take(p).answer(200, off()); await settle();
  assert.equal(box("sf-recent").children.length, 1);
});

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
  assert.deepEqual(thrown, []);
});
test("roster: with a member open, a read that nothing was asked during is followed by one of that member", async () => {
  const p = POLLS.roster, member = { path: "/api/persona" };
  await firstPage();
  showTab("personas/71");
  await failAll();
  p.ask(); await settle();
  assert.equal(waiting(member).length, 0);
  take(p).answer(200, roster(0)); await settle();
  assert.deepEqual(waiting(member).map((r) => r.path), ["/api/persona?guid=71"]);
  assert.deepEqual(thrown, []);
  showTab("personas");  // no member open
});
test("roster: when the console answers with another page, that page is read once more", async () => {
  const p = POLLS.roster, { next } = await firstPage();
  next.events.click(); await settle();
  assert.deepEqual(waiting(p).map((r) => r.path), ["/api/personas?offset=50"]);
  take(p).answer(200, roster(0)); await settle();
  assert.deepEqual(waiting(p).map((r) => r.path), ["/api/personas?offset=0"]);
  take(p).answer(200, roster(0)); await settle();
  assert.equal(waiting(p).length, 0);
  assert.deepEqual(thrown, []);
});
