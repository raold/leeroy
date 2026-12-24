import test from "node:test";
import assert from "node:assert/strict";
import { newerStrip } from "../../../leeroy_mind/console/static/js/resilience.mjs";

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
