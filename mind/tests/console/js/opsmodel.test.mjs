import test from "node:test";
import assert from "node:assert/strict";
import { PANELS, badge, lines, panelWords } from "../../../leeroy_mind/console/static/js/opsmodel.mjs";

test("all eleven independent panels have missing and error words", () => {
  assert.equal(PANELS.length, 11);
  PANELS.forEach(([name]) => {
    assert.deepEqual(lines(name, { status: "missing", why: "older database" }), ["Not set up yet: older database"]);
    assert.deepEqual(lines(name, { status: "error", why: "Skipped: budget" }), ["Skipped: budget"]);
    assert.doesNotThrow(() => lines(name, { status: "ok" }));
  });
  assert.match(panelWords(null), /Not set up yet/);
});
test("badge distinguishes unknown from zero and shows both counts", () => {
  assert.equal(badge({counts: {fails: 2, held_members: 5}}).text, "2 FAIL · 5 held");
  assert.equal(badge({counts: {fails: 0, held_members: 0}}).text, "0 FAIL · 0 held");
  assert.equal(badge({}).text, "? FAIL · ? held");
  assert.equal(badge({counts: {fails: 0, held_members: 0}}).show, false);
  assert.equal(badge({counts: {fails: 0, held_members: 3}}).show, true);
  assert.equal(badge({}).show, false);
  assert.equal(badge({counts: {fails: NaN, held_members: -1}}).held, null);
});
test("saved running night and absent progress remain unknown", () => {
  assert.match(lines("night", {status: "ok", saved_state: "running", running: null}).join(" "), /current activity unknown/);
  assert.match(lines("raids", {status: "ok", offline: {id: 4}}).join(" "), /Progress not recorded/);
});
test("no generic payload dumping leaks extra memory or key fields", () => {
  const secret = "PRIVATE_SENTINEL";
  PANELS.forEach(([name]) => assert.ok(!lines(name, {status: "ok", memory: secret, key: secret}).join(" ").includes(secret)));
});
test("optional booth backup and task states have explicit words", () => {
  assert.match(lines("selfies", {status: "ok"}).join(" "), /no photo booth pass/);
  assert.match(lines("schedules", {status: "ok", tasks: [{name: "leeroy-health", installed: false}]}).join(" "), /not installed/);
  assert.match(lines("backups", {status: "ok", offmachine: {status: "missing", why: "not configured"}}).join(" "), /Not set up yet: not configured/);
});
test('switchboard uses boolean words and spells out unmet needs and restart', () => {
  const output = lines('switches',{status:'ok',rows:[{label:'Bandit credit',state:'invalid',needs:'learn.enabled',
    unmet:['learn.enabled'],restart:true},{label:'The Realm',state:'off',blocklist:'missing'}]}).join('\n');
  assert.match(output,/invalid, so off/); assert.match(output,/unmet: learn.enabled/);
  assert.match(output,/restart to apply/); assert.match(output,/blocklist missing/);
});

test("a native row says what the server makes of a value it can't read", async () => {
  const { nativeState } = await import("../../../leeroy_mind/console/static/js/opsmodel.mjs");
  for (const configured of ["on", "off", "unset", "unknown"]) {
    assert.equal(nativeState({ configured }), "configured " + configured + " · running state unknown");
  }
  const said = reads => nativeState({ configured: "invalid", invalid_reads: reads });
  assert.equal(said("on"), "configured invalid, so ON: it is a guard, correct the value · running state unknown");
  assert.equal(said("off"), "configured invalid, so off · running state unknown");
  assert.equal(said("default"), "configured invalid, so its compiled default · running state unknown");
  assert.equal(nativeState({ configured: "invalid" }), "configured invalid · running state unknown");
});

test("a switch row says on, off, invalid, unknown or its number", async () => {
  const { switchState, lines } = await import("../../../leeroy_mind/console/static/js/opsmodel.mjs");
  assert.equal(switchState({ state: "on" }), "on");
  assert.equal(switchState({ state: "off" }), "off");
  assert.equal(switchState({ state: "invalid" }), "invalid, so off");
  assert.match(switchState({ state: "unknown" }), /^unknown: /);
  assert.equal(switchState({ state: "number", value: 6 }), "6");
  assert.equal(switchState({ state: "number", value: null }), "unknown");
  const out = lines("switches", { status: "ok", rows: [
    { label: "Decisions", state: "on", needs: "server.enabled", unmet: [] },
    { label: "Availability", state: "number", value: 0, needs: "", unmet: [] },
    { label: "Mystery", state: "unknown", needs: "", unmet: [] }] });
  assert.equal(out[0], "Decisions · on · needs server.enabled");
  assert.equal(out[1], "Availability · 0");
  assert.ok(!out[2].includes("invalid"));
});
