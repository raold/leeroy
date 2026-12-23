import test from "node:test";
import assert from "node:assert/strict";
import { anchorOf, moveKey, movedStart, noteMoved, settleMoved } from "../../../leeroy_mind/console/static/js/state.mjs";
import { heatAsk, heatControl } from "../../../leeroy_mind/console/static/js/heat.mjs";

test("a moved slider value stays through each redraw until its Set or Clear succeeds", () => {
  for (const key of ["member|101|talkative", "world||talkative", "group|g1|talkative", "member|102|heat", "world||heat"]) {
    assert.equal(movedStart(key, 6), 6);
    noteMoved(key, 8, 6);
    assert.equal(movedStart(key, 6), 8);  // a poll's reply redraws from the stored 6
    settleMoved(key, 8);
    assert.equal(movedStart(key, 6), 6);  // settled: the stored value draws again
  }
});
test("a value moved again while its Set was on the way survives that Set; a Clear settles any move", () => {
  noteMoved("member|103|talkative", 8, 6);
  noteMoved("member|103|talkative", 9, 6);
  settleMoved("member|103|talkative", 8);
  assert.equal(movedStart("member|103|talkative", 8), 9);
  settleMoved("member|103|talkative", null);
  assert.equal(movedStart("member|103|talkative", 5), 5);
});
test("a value back at the stored one is no longer a move, so a newer stored value draws", () => {
  noteMoved("member|104|talkative", 7, 8);
  noteMoved("member|104|talkative", 8, 8);
  assert.equal(movedStart("member|104|talkative", 6), 6);  // an Undo moved the stored value
  noteMoved("member|105|talkative", 7, 6);
  assert.equal(movedStart("member|105|talkative", 7), 7);  // the stored value caught up: the move is done
  assert.equal(movedStart("member|105|talkative", 9), 9);
});
test("one key per control: its moved value, its Set and Clear, its preview's anchor", () => {
  assert.equal(moveKey("member", "102", "heat"), "member|102|heat");
  assert.equal(moveKey("world", "", "heat"), "world||heat");
  assert.equal(moveKey("member", 101, "talkative"), "member|101|talkative");
  assert.equal(anchorOf({ action: "nudge", target_kind: "member", target: 101 }), "nudge|member:101");
  for (const [scope, target] of [["member", 102], ["world", ""]]) {
    const c = heatControl(scope, target);
    for (const value of [3, null]) { assert.equal(anchorOf(heatAsk(c, "set", value)), c.key); }  // what settles the move
    assert.equal(anchorOf(heatAsk(c, "preview", 3)), c.key);
  }
});
test("a heat slider's Preview, Set and Clear send exactly the tune op's arguments", () => {
  const member = heatControl("member", 102), world = heatControl("world", "");
  assert.deepEqual(heatAsk(member, "set", -2),
                   { action: "set", scope: "member", target: "102", dial: "heat", value: -2, previewed: false });
  assert.deepEqual(heatAsk(member, "set", null),
                   { action: "set", scope: "member", target: "102", dial: "heat", value: null, previewed: false });
  assert.deepEqual(heatAsk(world, "preview", 6), { action: "preview", scope: "world", target: "", dial: "heat", value: 6 });
});
test("moves are kept per control, and only so many", () => {
  noteMoved("member|106|talkative", 3, 5);
  assert.equal(movedStart("member|106|argumentative", 5), 5);
  for (let i = 0; i < 300; i++) { noteMoved("member|" + (1000 + i) + "|talkative", 1, 5); }
  assert.equal(movedStart("member|106|talkative", 5), 5);  // the oldest gave way
  assert.equal(movedStart("member|1299|talkative", 5), 1);
});
