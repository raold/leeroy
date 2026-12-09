import { test } from 'node:test';
import assert from 'node:assert/strict';
import { activeLine, markerList, pollPath, previewText, receiptLine, runModel, runResult } from '../../../leeroy_mind/console/static/js/gpurunmodel.mjs';

const VALID = {id: 'photo-pilot', track: 'photo', purpose: 'a synthetic pilot', digest: 'a'.repeat(64),
               est_min: 20, quiet_min: 21, vram_gib: 14, phases: 1, went: false, preview: 'GPU run photo-pilot'};

test('a hidden page asks nothing, open dialog or not; a shown one asks the view it shows', () => {
  for (const open of [false, true]) {
    assert.equal(pollPath({open, hidden: true}), null);
    assert.equal(pollPath({open, keyLost: true}), null);
  }
  assert.equal(pollPath({open: true, hidden: false}), '/api/gpurun');
  assert.equal(pollPath({open: false, hidden: false}), '/api/gpurun?brief=1');
});
test('a held run shows the program names and the hold rule', () => {
  const m = runModel({active: {state: 'FOREIGN_ABORT'}, foreign_names: ['somegame.exe']}, {});
  assert.match(m.hold, /somegame\.exe/); assert.match(m.hold, /gone 5 minutes/);
});
test('go is offered only for a valid plan with no active run', () => {
  assert.equal(runModel({plans: [VALID], active: null}, {}).canGo('photo-pilot'), true);
  assert.equal(runModel({plans: [VALID], active: {id: 'x'}}, {}).canGo('photo-pilot'), false);
});
test('a failed restore shows the banner', () => {
  assert.equal(runModel({restore_failed: true}, {}).banner, 'Live model not restored after a GPU run. Free GPU, then Resume, or restart the mind.');
});

test('the label counts the plans ready and the buttons keep their words', () => {
  assert.equal(runModel(null, {}).label, 'GPU runs');
  assert.equal(runModel({plans: [VALID, {id: null, error: 'bad_plan'}]}, {}).label, 'GPU runs (1)');
  const m = runModel({plans: [VALID]}, {});
  assert.deepEqual([m.words.go, m.words.notNow, m.words.abort], ['Go', 'Not now', 'Abort run']);
});
test('the hold line says the whole rule, with or without names', () => {
  const m = runModel({active: {id: 'photo-pilot', state: 'FOREIGN_ABORT'}, foreign_names: ['a.exe', 'b.exe']}, {});
  assert.equal(m.hold, 'Another program is using the GPU (a.exe, b.exe). The guild stays quiet until it has been gone 5 minutes, or you log in, post, or press Resume.');
  assert.match(runModel({active: {id: 'photo-pilot', state: 'FOREIGN_ABORT'}}, {}).hold, /^Another program is using the GPU\. The guild/);
  assert.equal(runModel({active: {id: 'photo-pilot', state: 'RUNNING'}, foreign_names: ['a.exe']}, {}).hold, '');
});
test('no go while busy, without control, with an unreadable status or an unknown mind, or for a broken or unseen plan', () => {
  const ok = {plans: [VALID], active: null};
  assert.equal(runModel(ok, {busy: true}).canGo('photo-pilot'), false);
  assert.equal(runModel({...ok, enabled: false}, {}).canGo('photo-pilot'), false);
  assert.equal(runModel({...ok, error: 'The mind did not answer.'}, {}).canGo('photo-pilot'), false);
  assert.equal(runModel({...ok, mind: 'unknown'}, {}).canGo('photo-pilot'), false);
  assert.equal(runModel({...ok, mind: 'running'}, {}).canGo('photo-pilot'), true);
  for (const bad of [{...VALID, digest: 'A'.repeat(64)}, {...VALID, id: '../x'}, {...VALID, error: 'bad_plan'},
                     {...VALID, preview: undefined}, {...VALID, preview: ''}]) {
    assert.equal(runModel({plans: [bad]}, {}).canGo(bad.id), false);
  }
  assert.equal(runModel(ok, {}).canGo('another-plan'), false);
});
test('a preview that has not come is "not ready" and offers no go until it comes', () => {
  const late = {...VALID, preview: null};
  assert.match(previewText(late), /^Preview not ready/);
  assert.equal(runModel({plans: [late], active: null}, {}).canGo('photo-pilot'), false);
  assert.equal(previewText(VALID), 'GPU run photo-pilot');
  assert.equal(runModel({plans: [VALID], active: null}, {}).canGo('photo-pilot'), true);
});
test('no go while the mind is stopped: its why says to ask Claude', () => {
  const words = 'The mind is stopped: ask Claude to run it from the CLI.';
  const m = runModel({plans: [VALID], active: null, mind: 'stopped', why: words}, {});
  assert.equal(m.canGo('photo-pilot'), false);
  assert.equal(m.why, words);
});
test('the active line names the phase, its place and the time', () => {
  assert.equal(activeLine({id: 'photo-pilot', state: 'RUNNING', phase: 'train', index: 1, phases: 3,
                           elapsed_s: 720, est_left_min: 28}), 'Running photo-pilot: train (2/3), 12 of about 40 min');
  assert.equal(activeLine({id: 'photo-pilot', state: 'PREFLIGHT', phase: null, index: null, phases: 1,
                           elapsed_s: 10, est_left_min: 21}), 'Running photo-pilot: preflight (0/1), 0 of about 21 min');
  assert.equal(activeLine(null), '');
});
test('abort is offered for a run under way, not for one whose process is gone', () => {
  assert.equal(runModel({active: {id: 'photo-pilot', state: 'RUNNING'}}, {}).canAbort, true);
  assert.equal(runModel({active: {id: 'photo-pilot', state: 'RUNNING', owner: 'gone'}}, {}).canAbort, false);
  assert.equal(runModel({active: {id: 'photo-pilot', state: 'RUNNING'}, enabled: false}, {}).canAbort, false);
  assert.equal(runModel({}, {}).canAbort, false);
});
test('every marker is a banner, and each the mind can clear has Clear', () => {
  const list = markerList({restore_failed: {id: 'photo-pilot', attempt: 1, code: 'restore_failed'},
                           receipt_unreadable: {id: 'photo-pilot', attempt: 2, code: 'replay_failed'},
                           attach_failed: {id: null, attempt: null, code: 'attach_failed'}, detector_blind: null});
  assert.deepEqual(list.map(m => [m.name, m.clear]), [['restore_failed', true], ['receipt_unreadable', true],
                                                    ['attach_failed', false]]);
  assert.match(list[0].words, /^Live model not restored/);
  assert.match(list[1].words, /could not be saved/);
  assert.deepEqual(markerList(undefined), []);
});
test("the mind's words come back as they are, a refusal included", () => {
  assert.equal(runResult({ok: false, error: 'receipt_pending', message: 'Its active.json stays.'}, 'clear'), 'Its active.json stays.');
  assert.equal(runResult({ok: true, cleared: true}, 'clear'), 'Cleared.');
  assert.equal(runResult({ok: true, cleared: false}, 'clear'), 'That marker was already gone.');
  assert.equal(runResult({ok: true, started: true, id: 'photo-pilot'}, 'go'), 'photo-pilot started: its preflight passed.');
  assert.equal(runResult({ok: true, id: 'photo-pilot', stopping: true}, 'abort'), 'photo-pilot is stopping: it gives the GPU back.');
  assert.equal(runResult({ok: true, id: 'photo-pilot', message: 'asked to stop'}, 'abort'), 'asked to stop');
  assert.match(runResult({ok: false}, 'go'), /did not confirm/);
});
test('a receipt reads as the ledger prints it', () => {
  const line = receiptLine({id: 'photo-pilot', attempt: 3, outcome: 'login_abort', code: 'login', kill_ms: 1200,
                            restore_ms: 9000, live_gpu: true, quiet_s: 300, ended: 1800000000}, () => '07:40');
  assert.equal(line, 'photo-pilot #3 login_abort (login), kill 1.2 s, restore 9 s, live model back, quiet 5 min, ended 07:40');
  assert.match(receiptLine({id: 'photo-pilot', attempt: 1, outcome: 'done', code: '', live_gpu: false}, () => ''),
               /live model not restored/);
});
