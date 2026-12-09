// The top bar's GPU runs (console/gpurunview.py, gputrain/README.md): what the panel shows of GET
// /api/gpurun and which of Go, Not now and Abort run it offers. Pure: node tests it.
import { hourMinute } from "./dates.mjs";

const ID = /^[a-z][a-z0-9-]{1,40}$/, HEX = /^[0-9a-f]{64}$/;
const record = x => !!x && typeof x === 'object' && !Array.isArray(x);
export const RESTORE_BANNER = 'Live model not restored after a GPU run. Free GPU, then Resume, or restart the mind.';
export const WORDS = {go: 'Go', notNow: 'Not now', abort: 'Abort run'};
// Each marker a run or a start leaves, in the order shown; the mind's clear ends all but attach_failed.
const MARKERS = {
  restore_failed: () => RESTORE_BANNER,
  receipt_unreadable: code => code === 'replay_failed'
    ? "A crashed GPU run's receipt could not be saved: every go and release waits until a mind start saves it."
    : "A crashed GPU run's receipt could not be read: look at its receipt.json, then Clear.",
  active_unreadable: () => "An unreadable active.json was set aside: a GPU run's receipt may be missing. Look, then Clear.",
  unload_unconfirmed: () => "A GPU run's own models may still be loaded in Ollama. Check `ollama ps`, then Clear.",
  ollama_blind: () => "A GPU run held the GPU while Ollama's list of loaded models did not answer. Check `ollama ps`, then Clear.",
  detector_blind: () => 'A GPU run held the GPU while it could not see what else used it. Check the GPU, then Clear.',
  attach_failed: () => 'GPU runs could not start in this mind: restart the mind.',
};

export function validPlan(p) {
  return record(p) && typeof p.id === 'string' && ID.test(p.id) && p.error === undefined &&
    typeof p.digest === 'string' && HEX.test(p.digest);
}
// His go is given on what he was shown: a plan whose preview has not come yet offers no Go.
const previewed = p => typeof p.preview === 'string' && p.preview !== '';
export const NOT_READY = 'Preview not ready: the mind is asked again in a moment.';
export function previewText(p) { return record(p) && previewed(p) ? p.preview : NOT_READY; }

// The run under way: one the status names by its id or its state (null: none).
function activeOf(value) {
  return record(value) && (typeof value.id === 'string' || typeof value.state === 'string') ? value : null;
}

// What the panel's poll asks for: the full view while its dialog is open, the brief one (files only) while it is
// closed, and nothing while the page is hidden (the console's rule: a hidden page reads only the unread feed) or
// has lost its key.
export function pollPath({open = false, hidden = false, keyLost = false} = {}) {
  if (hidden || keyLost) { return null; }
  return open ? '/api/gpurun' : '/api/gpurun?brief=1';
}

// "Running photo-pilot: train (2/3), 12 of about 40 min"
export function activeLine(a) {
  if (!record(a) || typeof a.id !== 'string') { return ''; }
  const phase = typeof a.phase === 'string' && a.phase ? a.phase : String(a.state || 'starting').toLowerCase();
  const n = Number.isInteger(a.phases) && a.phases > 0 ? a.phases : 0;
  const i = Number.isInteger(a.index) && a.index >= 0 ? a.index + 1 : 0;
  const elapsed = Number.isFinite(a.elapsed_s) && a.elapsed_s >= 0 ? a.elapsed_s / 60 : 0;
  const est = Number.isFinite(a.est_left_min) && a.est_left_min >= 0 ? Math.round(elapsed + a.est_left_min) : '?';
  return 'Running ' + a.id + ': ' + phase + ' (' + i + '/' + n + '), ' + Math.round(elapsed) + ' of about ' + est + ' min';
}

export function holdWords(names) {
  const shown = (Array.isArray(names) ? names : []).filter(n => typeof n === 'string' && n);
  return 'Another program is using the GPU' + (shown.length ? ' (' + shown.join(', ') + ')' : '') +
    '. The guild stays quiet until it has been gone 5 minutes, or you log in, post, or press Resume.';
}

// [{name, code, id, words, clear}] for each marker that is there.
export function markerList(markers) {
  if (!record(markers)) { return []; }
  return Object.keys(MARKERS).filter(name => record(markers[name])).map(name => {
    const m = markers[name], code = typeof m.code === 'string' ? m.code : '';
    return {name, code, id: typeof m.id === 'string' ? m.id : '', words: MARKERS[name](code),
            clear: name !== 'attach_failed'};
  });
}

export function runModel(status, {busy=false} = {}) {
  const s = record(status) ? status : {};
  const plans = Array.isArray(s.plans) ? s.plans.filter(record) : [];
  const ready = plans.filter(validPlan);
  const active = activeOf(s.active);
  const enabled = s.enabled !== false;
  const unreadable = typeof s.error === 'string' && s.error !== '';
  // The mind decides a go: none while it is stopped (the console would only answer why) or unknown.
  const blocked = busy || !!active || !enabled || unreadable || s.mind === 'unknown' || s.mind === 'stopped';
  return {
    label: ready.length ? 'GPU runs (' + ready.length + ')' : 'GPU runs',
    plans, active, words: WORDS,
    activeLine: activeLine(active),
    canGo: id => !blocked && ready.some(p => p.id === id && previewed(p)),
    canAbort: !!active && enabled && active.owner !== 'gone',
    banner: s.restore_failed === true ? RESTORE_BANNER : '',
    hold: active && active.state === 'FOREIGN_ABORT' ? holdWords(s.foreign_names) : '',
    markers: markerList(s.markers),
    why: typeof s.why === 'string' ? s.why : unreadable ? s.error : '',
    error: unreadable ? s.error : '',
    refused: record(s.refused) && typeof s.refused.message === 'string' ? 'Last go refused: ' + s.refused.message : '',
    receipts: Array.isArray(s.receipts) ? s.receipts.filter(record) : [],
  };
}

// What an answer to a POST says, in the mind's words when it gave any.
export function runResult(answer, action) {
  const a = record(answer) ? answer : {};
  const said = typeof a.message === 'string' && a.message ? a.message : '';
  if (a.ok !== true) {
    return said || (typeof a.error === 'string' && a.error) ||
      'The console did not confirm this GPU run action. Check its state before trying again.';
  }
  if (said) { return said; }
  if (action === 'go') { return a.id + ' started: its preflight passed.'; }
  if (action === 'abort') { return a.id + ' is stopping: it gives the GPU back.'; }
  if (action === 'clear') { return a.cleared === true ? 'Cleared.' : 'That marker was already gone.'; }
  return '';
}

function seconds(ms) { return Math.round(ms / 100) / 10; }

// "photo-pilot #3 login_abort (login), kill 1.2 s, restore 9 s, live model back, quiet 5 min, ended 07:40"
export function receiptLine(r, format = hourMinute) {
  if (!record(r)) { return ''; }
  const parts = [(r.id || '-') + ' #' + (Number.isInteger(r.attempt) ? r.attempt : '-') + ' ' + (r.outcome || '-') +
                 (r.code ? ' (' + r.code + ')' : '')];
  if (Number.isFinite(r.kill_ms)) { parts.push('kill ' + seconds(r.kill_ms) + ' s'); }
  if (Number.isFinite(r.restore_ms)) { parts.push('restore ' + seconds(r.restore_ms) + ' s'); }
  if (r.live_gpu === true) { parts.push('live model back'); }
  if (r.live_gpu === false) { parts.push('live model not restored'); }
  if (Number.isFinite(r.quiet_s)) { parts.push('quiet ' + Math.round(r.quiet_s / 60) + ' min'); }
  if (Number.isFinite(r.ended)) { parts.push('ended ' + format(r.ended)); }
  return parts.join(', ');
}
