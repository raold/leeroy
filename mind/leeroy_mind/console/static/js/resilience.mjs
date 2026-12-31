// Bounded waits and reconnect delays, independent of the page and testable with fake timers.
export function deadline(work, ms, cancel) {
  var timer;
  var timeout = new Promise(function (_, reject) {
    timer = setTimeout(function () {
      if (cancel) { cancel(); }
      reject(new Error("The console did not answer in time."));
    }, ms);
  });
  return Promise.race([work, timeout]).finally(function () { clearTimeout(timer); });
}

export class Backoff {
  constructor(o) {
    o = o || {};
    this.base = o.base || 1000; this.cap = o.cap || 30000;
    this.random = o.random || Math.random; this.attempt = 0;
  }
  reset() { this.attempt = 0; }
  next() {
    var ceiling = Math.min(this.cap, this.base * Math.pow(2, Math.min(20, this.attempt++)));
    return Math.round(ceiling * (0.5 + 0.5 * this.random()));
  }
}

// A status strip carries its console's epoch (one per console process) and the sequence of that console's latest
// push. A reply's strip (the Mind tab's health) is taken when its read begins, so it can land after a newer push:
// within one epoch a lower sequence is older and must not put the older strip back. Another epoch is a restarted
// console, whose sequence started again, so its strip always applies; so does one without an order.
export function newerStrip(held, next) {
  if (!held || !next || held.epoch !== next.epoch) { return true; }
  return !(typeof held.seq === "number" && typeof next.seq === "number" && next.seq < held.seq);
}

// The Mind tab's voice row: a health reply's lock and pid were read together with its relay state (voice.service).
// Read with the relay up while the strip shown now says down, they predate the stop and are dropped. Nothing else
// in a reply ages out, so a push about anything else never takes the lock (a service starting holds it unlinked).
export function voiceProcess(status, health) {
  var v = (status && status.voice) || {}, hv = (health && health.voice) || {};
  var gone = hv.service === true && v.service === false;
  return { up: v.service === true || (!gone && hv.lock === true), pid: (!gone && hv.pid) || null };
}

// Recent per-view conveniences. Refreshing an entry makes it the newest; eviction
// does not retain its value elsewhere or allocate another timer/listener.
export class BoundedMap extends Map {
  constructor(limit) { super(); this.limit = limit; }
  set(key, value) {
    this.delete(key); super.set(key, value);
    while (this.size > this.limit) { this.delete(this.keys().next().value); }
    return this;
  }
}

// Only the stable outer shape: optional sources and old databases may legitimately have
// empty arrays or null detail fields. A different JSON object must not erase a good tab.
var VIEWS = { guide: ["guide", "string"], state: ["rooms", "array"], feed: ["lines", "array"], "feed/history": ["more", "boolean"],
  raid: ["mind", "object"],
  guild: ["roster", "array"], personas: ["members", "array"], persona: ["member", "object"],
  social: ["feuds", "array"], board: ["forum", "array"], calendar: ["upcoming", "array"],
  bank: ["ledger", "array"], realm: ["rivals", "array"], training: ["setup", "boolean"],
  dojo: ["setup", "boolean"], library: ["setup", "boolean"], health: ["mind", "object"],
  tuning: ["view", "object"], selfies: ["view", "object"], ops: ["panels", "object"],
  discord: ["categories", "array"], "persona/insight": ["claims", "object"],
  "ops/badge": ["counts", "object"], "ops/action": ["enabled", "boolean"], lab: ['freeze','boolean'],
  decisions: ["decisions", "array"] };
export function validView(path, value) {
  var route = path.split("?")[0].slice(5), rule = VIEWS[route];
  if (!rule) { return true; }
  var record = x => !!x && typeof x === "object" && !Array.isArray(x);
  var field = value[rule[0]];
  var valid = rule[1] === "array" ? Array.isArray(field) && field.every(record) :
    rule[1] === "object" ? !!field && typeof field === "object" && !Array.isArray(field) : typeof field === rule[1];
  if (!valid) { return false; }
  if (route === "guide") {
    return value.guide.length > 0 && (value.version === null || typeof value.version === "string") &&
      [value.source_commit, value.checkout_commit].every(id => id === null ||
        (typeof id === "string" && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(id)));
  }
  if (route === 'lab') {
    return ['rewards','arms','lessons','weights'].every(k => record(value[k])) &&
      ['families','frozen_families'].every(k => Array.isArray(value[k])) &&
      Array.isArray(value.rewards.days) && Array.isArray(value.rewards.members) &&
      Array.isArray(value.arms.arms) && Array.isArray(value.arms.contexts) &&
      Array.isArray(value.lessons.items) && record(value.weights.current) && Array.isArray(value.weights.history);
  }
  if (route === "ops" || route === "ops/badge") {
    return Number.isFinite(value.at) && !!value.counts && typeof value.counts === "object" &&
      !Array.isArray(value.counts) && (route !== "ops" || Object.values(value.panels).every(record));
  }
  if (route === "discord") {
    const voice = m => m.voice_note == null || (record(m.voice_note) &&
      ['mind','human'].includes(m.voice_note.origin) && typeof m.voice_note.transcript_ok === 'boolean' &&
      Number.isInteger(m.voice_note.ms) && m.voice_note.ms >= 200 && m.voice_note.ms <= 65000 &&
      Number.isInteger(m.voice_note.bytes) && m.voice_note.bytes > 0 && m.voice_note.bytes <= 2097152);
    return (value.voice_notes === undefined || typeof value.voice_notes === 'boolean') &&
      Array.isArray(value.dms) && Array.isArray(value.members) && !!value.human &&
      typeof value.human === "object" && !Array.isArray(value.human) &&
      Number.isFinite(value.human.guid) && typeof value.human.name === "string" && Array.isArray(value.missing) &&
      value.categories.every(c => record(c) && Array.isArray(c.channels) && c.channels.every(record)) &&
      value.dms.every(record) && value.members.every(m => record(m) && record(m.presence)) &&
      (!/[?&]channel=/.test(path) || (typeof value.channel === "string" &&
        ["messages", "threads", "pins", "quotes"].every(k => Array.isArray(value[k]) && value[k].every(record)) &&
        value.messages.every(m => voice(m) && Array.isArray(m.reactions) && m.reactions.every(record))));
  }
  if (route === "ops/action") {
    return typeof value.reason === "string" && (value.operation === null ||
      (!!value.operation && typeof value.operation === "object" && !Array.isArray(value.operation) &&
       ["id", "action", "state", "message"].every(k => typeof value.operation[k] === "string") &&
       ["running", "done", "refused", "failed", "uncertain"].includes(value.operation.state)));
  }
  if (route === "persona/insight") {
    return typeof value.guid === "number" && ["awareness", "quality", "guards"].every(k =>
      record(value[k])) && ["live", "history"].every(k => value.claims[k] === undefined ||
        (Array.isArray(value.claims[k]) && value.claims[k].every(record)));
  }
  if (route === "feed/history") {
    return Array.isArray(value.lines) && value.lines.every(record);
  }
  if (route === "decisions") {
    return Array.isArray(value.polls) && value.polls.every(record) && Array.isArray(value.missing);
  }
  if (route === "guild") {
    return ["ladder", "loot", "awards", "chronicle"].every(k => value[k] === undefined ||
      (Array.isArray(value[k]) && value[k].every(record)));
  }
  return true;
}

export class ReadHealth {
  constructor() { this.routes = new Map(); }
  update(path, tab, ok, now, error) {
    var route = path.split("?")[0], entry = this.routes.get(route) || { tab: tab, good: 0 };
    entry.failed = !ok;
    entry.error = ok ? "" : error || "";
    if (ok) { entry.good = now; }
    this.routes.delete(route); this.routes.set(route, entry);
    while (this.routes.size > 32) { this.routes.delete(this.routes.keys().next().value); }
  }
  failed(tab) { return Array.from(this.routes.values()).filter(r => r.tab === tab && r.failed); }
}

export async function boundedBody(response, maximum) {
  var length = Number(response.headers.get("content-length") || 0);
  if (length > maximum) { throw new Error("The console's answer was too large."); }
  if (!response.body) { return new Uint8Array(); }
  var reader = response.body.getReader(), chunks = [], size = 0;
  try {
    while (true) {
      var part = await reader.read();
      if (part.done) { break; }
      size += part.value.byteLength;
      if (size > maximum) { throw new Error("The console's answer was too large."); }
      chunks.push(part.value);
    }
  } catch (e) { await reader.cancel().catch(function () {}); throw e; }
  var bytes = new Uint8Array(size), at = 0;
  chunks.forEach(function (c) { bytes.set(c, at); at += c.byteLength; });
  return bytes;
}
