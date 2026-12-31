import test from "node:test";
import assert from "node:assert/strict";
import { newerStrip } from "../../../leeroy_mind/console/static/js/resilience.mjs";
import * as resilience from "../../../leeroy_mind/console/static/js/resilience.mjs";

// #731 item 3: a status strip carries its console's epoch (one per console process) and the sequence of the
// console's latest push. A Mind-tab health reply carries the strip it took when its read began.
var held = { epoch: "e1", seq: 5 };

test("a reply that took its strip before a newer push does not put the older strip back", () => {
  assert.equal(newerStrip(held, { epoch: "e1", seq: 4 }), false);
  assert.equal(newerStrip(held, { epoch: "e1", seq: 0 }), false);
});

test("the same or a later sequence of the same console applies", () => {
  assert.equal(newerStrip(held, { epoch: "e1", seq: 5 }), true);  // a reply after the push: its strip may be newer
  assert.equal(newerStrip(held, { epoch: "e1", seq: 6 }), true);
});

test("after a console restart the lower sequence applies, and then orders the new console's strips", () => {
  var restarted = { epoch: "e2", seq: 0 };
  assert.equal(newerStrip({ epoch: "e1", seq: 40 }, restarted), true);
  assert.equal(newerStrip(restarted, { epoch: "e2", seq: 1 }), true);
  assert.equal(newerStrip({ epoch: "e2", seq: 3 }, { epoch: "e2", seq: 2 }), false);
});

test("with nothing held, or a strip without an order (an older console), the strip applies", () => {
  assert.equal(newerStrip(null, { epoch: "e1", seq: 1 }), true);
  assert.equal(newerStrip(undefined, { epoch: "e1", seq: 1 }), true);
  assert.equal(newerStrip({ mind: {} }, { mind: {} }), true);
  assert.equal(newerStrip(held, { mind: {} }), true);
  assert.equal(newerStrip({ mind: {} }, { epoch: "e1", seq: 0 }), true);
});

test("within one console, a strip or a held strip without a sequence applies", () => {
  assert.equal(newerStrip({ epoch: "e1", seq: 5 }, { epoch: "e1" }), true);
  assert.equal(newerStrip({ epoch: "e1" }, { epoch: "e1", seq: 0 }), true);
});

// #748 r1: the Mind tab's voice row. A health reply's lock and pid were read together with its relay state
// (voice.service); the strip shown is the newest word on the service. Only the lock and pid can be dropped.
var up = { epoch: "e1", seq: 9, voice: { service: true } }, down = { epoch: "e1", seq: 9, voice: { service: false } };

test("a lock and pid read with the relay up, under a strip that now says down, predate the stop", () => {
  var reply = { strip: { epoch: "e1", seq: 9 }, voice: { service: true, lock: true, pid: 4321 } };
  assert.deepEqual(resilience.voiceProcess(down, reply), { up: false, pid: null });  // I1: its strip is current
  assert.deepEqual(resilience.voiceProcess(down, { ...reply, strip: { epoch: "e1", seq: 4 } }),
                   { up: false, pid: null });  // and older: the in-flight stop
});

test("a lock held without a link counts, however many pushes came after the reply", () => {
  var reply = { strip: { epoch: "e1", seq: 4 }, voice: { service: false, lock: true, pid: 4321 } };
  assert.deepEqual(resilience.voiceProcess(down, reply), { up: true, pid: 4321 });  // I2: a service starting
});

test("a strip that says up keeps the row up", () => {
  assert.deepEqual(resilience.voiceProcess(up, { voice: { service: true, lock: true, pid: 4321 } }),
                   { up: true, pid: 4321 });
  assert.deepEqual(resilience.voiceProcess(up, { voice: { service: false } }), { up: true, pid: null });
});

test("no reply yet, or one without the relay state, gives only what it has", () => {
  assert.deepEqual(resilience.voiceProcess(down, null), { up: false, pid: null });
  assert.deepEqual(resilience.voiceProcess(down, { voice: { lock: true, pid: 7 } }), { up: true, pid: 7 });
  assert.deepEqual(resilience.voiceProcess(down, { voice: { lock: false } }), { up: false, pid: null });
});
