import test from "node:test";
import assert from "node:assert/strict";

// "Load earlier" on the real feedview.mjs. Scrolling up to it reads the page before by itself, so with nothing older
// left it goes, before a click on it or after. A stand-in DOM whose feed has heights and a scroll place; invented lines.
const ROW = 60, MORE = 52, SIGHT = 600;
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.events = {};
    this.style = { setProperty() {} };
  }
  get firstChild() { return this.children[0] || null; }
  appendChild(e) { return this.insertBefore(e, null); }
  append(...es) { es.forEach((e) => this.appendChild(e)); }
  insertBefore(e, at) {
    if (e.parentNode) { e.parentNode.removeChild(e); }
    this.children.splice(at ? this.children.indexOf(at) : this.children.length, 0, e);
    e.parentNode = this;
    return e;
  }
  removeChild(e) { this.children.splice(this.children.indexOf(e), 1); e.parentNode = null; return e; }
  setAttribute() {}
  addEventListener(k, fn) { this.events[k] = fn; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  contains(e) { return e === this || this.children.some((c) => c.contains(e)); }
  getBoundingClientRect() {
    if (this === feed) { return { top: 0, bottom: SIGHT }; }
    const before = feed.children.slice(0, feed.children.indexOf(this));
    const top = before.reduce((n, c) => n + c.high, 0) - feed.scrollTop;
    return { top, bottom: top + this.high };
  }
  get high() { return this.className === "feed-more" ? MORE : ROW; }
}
class Feed extends Element {
  at = 0; moved = false;
  get clientHeight() { return SIGHT; }
  get scrollHeight() { return Math.max(SIGHT, this.children.reduce((n, c) => n + c.high, 0)); }
  get scrollTop() { return this.at; }
  set scrollTop(y) {
    const to = Math.max(0, Math.min(y, this.scrollHeight - SIGHT));
    this.moved = this.moved || to !== this.at;
    this.at = to;
  }
}
const feed = new Feed("div"), boxes = { feed };
globalThis.document = {
  hidden: false, visibilityState: "visible", activeElement: null, documentElement: new Element("html"),
  createElement: (t) => new Element(t), addEventListener() {}, querySelector: () => new Element("nav"),
  querySelectorAll: () => [],
  getElementById: (id) => boxes[id] || (boxes[id] = new Element("div")),
};
let out = [];  // the requests on their way
globalThis.fetch = (path) => new Promise((resolve) => {
  out.push({ path, answer: (body) => resolve({ status: 200, ok: true, json: () => Promise.resolve(body) }) });
});
// Everything that waits runs, and a feed that moved says so at the next frame, as in a browser
async function settle() {
  for (let i = 0; i < 5; i++) {
    await new Promise((r) => setImmediate(r));
    if (feed.moved) { feed.moved = false; feed.events.scroll(); }
  }
}

const JS = "../../../leeroy_mind/console/static/js/";
const { emit } = await import(JS + "core.mjs");
const { S } = await import(JS + "state.mjs");
const { openView } = await import(JS + "comms/feedview.mjs");

function lines(channel, from, to) {
  return Array.from({ length: to - from + 1 }, (_, i) => (
    { id: from + i, ts: 1800000000 + from + i, channel, from: "Arkon", from_guid: 101, to_guid: 1, text: "A line." }));
}
function shown() { return feed.children.filter((c) => c.dataset.id).map((c) => Number(c.dataset.id)); }
function button() { return feed.children[0].className === "feed-more" ? feed.children[0].children[0] : null; }
function range(from, to) { return Array.from({ length: to - from + 1 }, (_, i) => from + i); }

document.documentElement.dataset.photos = "hidden";
S.tab = "status";  // Comms' own tab would start the Discord poll, a timer that holds the run open
// The newest 200 guild and officer lines, cut, and a whisper thread that does not fill the feed
emit("snapshot", { threads: [], chat_since: 0, chat_partial: ["guild", "officer", "w:101"],
                   chat: [...lines("guild", 9, 208), ...lines("officer", 1009, 1208), ...lines("whisper", 2003, 2005)] });

for (const [view, first, order] of [["guild", 1, "before"], ["officer", 1001, "after"]]) {
  test("scrolled up to Load earlier, the page before comes in once, its answer " + order + " a click on it", async () => {
    openView(view); await settle();
    assert.equal(button().textContent, "Load earlier");
    assert.deepEqual(out.map((r) => r.path), []);
    feed.scrollTop = 0; await settle();
    assert.deepEqual(out.map((r) => r.path), ["/api/feed/history?view=" + view + "&before=" + (first + 8) + "&limit=100"]);
    assert.equal(button().textContent, "Loading earlier lines...");
    if (order === "after") { button().events.click(); await settle(); }
    assert.equal(out.length, 1);
    out.pop().answer({ lines: lines(view, first, first + 7), more: false }); await settle();
    assert.equal(button(), null);  // nothing older is left: nothing to click
    assert.deepEqual(shown(), range(first, first + 207));
    assert.equal(feed.children[8].getBoundingClientRect().top, MORE);  // the line he was at has not moved
    assert.deepEqual(out.map((r) => r.path), []);
  });
}
test("in a view too short to scroll, the click on Load earlier brings the page before", async () => {
  openView("w:101"); await settle();
  feed.scrollTop = 0; await settle();
  assert.deepEqual(out.map((r) => r.path), []);
  button().events.click(); await settle();
  assert.deepEqual(out.map((r) => r.path), ["/api/feed/history?view=w%3A101&before=2003&limit=100"]);
  out.pop().answer({ lines: lines("whisper", 2001, 2002), more: false }); await settle();
  assert.equal(button(), null);
  assert.deepEqual(shown(), range(2001, 2005));
});
