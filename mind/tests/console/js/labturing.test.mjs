import test from 'node:test';
import assert from 'node:assert/strict';
import {turingView,chartPoints,CHART,PAIRS_HINT} from '../../../leeroy_mind/console/static/js/labmodel.mjs';

test('the Turing panel reads not set up from anything but an available report',() => {
  for (const bad of [null, undefined, 'x', [], {available:false}, {available:true}]) {
    const view=turingView(bad);
    assert.equal(view.available,false); assert.deepEqual(view.families,[]); assert.equal(view.pairs,null);
  }
});

test('chart points map 0-1 onto the chart and skip nights with no value',() => {
  const {width,height,pad}=CHART;
  assert.deepEqual(chartPoints([1,0]),[[pad,pad],[width-pad,height-pad]]);
  assert.deepEqual(chartPoints([0.5]),[[width/2,height/2]]);
  assert.equal(chartPoints([0.9,null,NaN,0.7]).length,2);
  assert.deepEqual(chartPoints([2,-1]).map(p => p[1]),[pad,height-pad]); // clamped
  assert.deepEqual(chartPoints(undefined),[]);
});

test('a family reads as a headline, a verdict, tells and nights in words',() => {
  const view=turingView({available:true,days:14,families:[{family:'private',label:'Whispers and DMs',
    points:[{night:'2026-11-13',auc:0.95,speakers:0,judge:null},{night:'2026-11-14',auc:0.9,speakers:4,judge:0.75}],
    latest:{night:'2026-11-14',status:'ok',auc:0.9,low:0.87,high:0.93,sample:700,human_lines:700,member_lines:1100,
      features:[{words:'lines inside a burst of two or more: him 9%, members 67%'},{words:7},null]},
    judge:{speakers:4,accuracy:0.75,windows:2,his:2,his_human:0.5,members:2,members_ai:1,balanced:0.75},
    tells:[{code:'polish',label:'writing too polished or literary',count:3,phrases:['too tidy',5]}]}]});
  assert.equal(view.available,true); const f=view.families[0];
  assert.equal(f.headline,'AUC 0.90 (approx. 0.87–0.93) on 2026-11-14 · 700 lines each');
  assert.equal(f.verdict,'Retired blind judge (uncalibrated): 75% balanced accuracy (50% is chance): members called AI 100% of 2 times, you called human 50% of 2 times.');
  assert.deepEqual(f.features,['lines inside a burst of two or more: him 9%, members 67%']);
  assert.deepEqual(f.tells,['writing too polished or literary (3) · “too tidy”']);
  assert.deepEqual(f.nights,['2026-11-13 · AUC 0.95','2026-11-14 · AUC 0.90 · retired judge 75% balanced (4 speakers)']);
  assert.equal(view.pairs,null); // no forced-choice pair stored yet
  assert.equal(f.auc.length,2); assert.equal(f.judge.length,1);
});

test('a family not measured says why, and an unjudged one says so',() => {
  const f=turingView({available:true,families:[{family:'discord',label:'Discord channels',points:[],
    latest:{night:'2026-11-14',status:'too_few',human_lines:5,member_lines:1004},judge:{speakers:0},tells:[]}]}).families[0];
  assert.equal(f.headline,'Not measured on 2026-11-14: too few lines to compare (5 of yours, 1004 of theirs)');
  assert.equal(f.verdict,'Retired blind judge (uncalibrated): no windows judged.');
  assert.equal(turingView({available:true,families:[{label:'Game chat'}]}).families[0].headline,'No style measurement stored yet.');
  for (const code of ['constructor','toString','__proto__']) {
    const h=turingView({available:true,families:[{label:'x',latest:{night:'2026-11-14',status:code,human_lines:1,member_lines:2}}]}).families[0].headline;
    assert.equal(h,'Not measured on 2026-11-14: '+code+' (1 of yours, 2 of theirs)');
  }
});

test('the judge is charted and headlined as balanced accuracy, never raw accuracy',() => {
  // an always-AI judge: raw 75%, balanced 50%, which the chart puts on the chance line
  const f=turingView({available:true,families:[{label:'Game chat',points:[{night:'n1',auc:0.8,speakers:16,judge:0.5}],
    judge:{speakers:16,accuracy:0.75,windows:4,his:4,his_human:0,members:12,members_ai:1,balanced:0.5}}]}).families[0];
  assert.match(f.verdict,/^Retired blind judge \(uncalibrated\): 50% balanced accuracy/);
  assert.doesNotMatch(f.verdict,/75%/);
  assert.deepEqual(f.judge,[[CHART.width/2,CHART.height/2]]);
  const one=turingView({available:true,families:[{label:'Discord channels',points:[],
    judge:{speakers:6,accuracy:0.83,windows:2,his:0,members:6,members_ai:0.83,balanced:null}}]}).families[0];
  assert.equal(one.verdict,'Retired blind judge (uncalibrated): members called AI 83% of 6 times; balanced accuracy needs both sides.');
});

test('the forced-choice judge reads per night: status and reason, the counted rate, the controls',() => {
  const view=turingView({available:true,days:14,families:[],pairs:{
    nights:[
      {night:'2026-12-07',status:'ok',reason:null,tests:{rate:0.31,low:0.22,high:0.4,n:40},
        negative:{caught:0.833,n:6},position:{first:0.49,n:104},positive:{share:0.5,ties:0.33,n:6}},
      {night:'2026-12-08',status:'invalid_controls',reason:'position_bias',tests:{rate:null,low:null,high:null,n:38},
        negative:{caught:0.5,n:6},position:{first:0.9,n:100},positive:{share:0.5,ties:1,n:6}},
      {night:'2026-12-09',status:'too_few',reason:'drafts_too_few',tests:{rate:null,low:null,high:null,n:1},
        negative:{caught:null,n:0},position:{first:0.5,n:2},positive:{share:null,ties:null,n:0}},
      {night:'not a date <b>',status:'mystery',reason:'<script>',tests:{rate:0.9,n:3},negative:{},position:{},positive:{}},
      ...['constructor','toString','__proto__'].map(code => ({night:'2026-12-10',status:code,reason:code,tests:{n:2},negative:{},position:{},positive:{}})),
      'junk'],
    pooled:{rate:0.31,low:0.22,high:0.4,n:40,nights:1},
    baseline:{night:'2026-12-07',complete:true,status:'ok',reason:null,rate:0.19,low:0.12,high:0.27,n:40},
    delta:0.12}});
  const p=view.pairs;
  assert.equal(p.hint,PAIRS_HINT);
  assert.deepEqual(p.nights,[
    '2026-12-07 · valid · members picked as human 31% (95% 22%–40%) in 40 pairs · raw drafts caught 83% of 6 · first excerpt picked 49% of 104 answers · you against you 50% of 6, 33% ties',
    '2026-12-08 · invalid controls, not counted: the first excerpt picked outside 40–60%: the judge follows the position · members picked as human n/a in 38 pairs · raw drafts caught 50% of 6 · first excerpt picked 90% of 100 answers · you against you 50% of 6, 100% ties',
    '2026-12-09 · too few controls, not counted: fewer than 5 scored raw-draft pairs · members picked as human n/a in 1 pairs · raw drafts: none · first excerpt picked 50% of 2 answers · you against you: none',
    // anything the panel does not know reads as fixed words, never the text it was sent
    '? · not counted: not counted · members picked as human n/a in 3 pairs · raw drafts: none · no answers · you against you: none',
    // a code that names an object's own machinery is no key either
    ...Array(3).fill('2026-12-10 · not counted: not counted · members picked as human n/a in 2 pairs · raw drafts: none · no answers · you against you: none')]);
  assert.equal(p.headline,'Valid nights: members picked as human 31% (95% 22%–40%) in 40 pairs over 1 nights');
  assert.equal(p.baseline,'Before the typing texture (baseline scored 2026-12-07): 19% (95% 12%–27%) in 40 pairs · valid nights since: +12 points');
});

test('a baseline that does not count and a night with no valid night read so, with no number',() => {
  const p=turingView({available:true,families:[],pairs:{nights:[],pooled:{rate:null,n:0,nights:0},
    baseline:{night:'2026-12-07',complete:true,status:'invalid_controls',reason:'drafts_missed',rate:null,n:40},delta:null}}).pairs;
  assert.equal(p.headline,'No valid night yet: nothing to read as progress.');
  assert.equal(p.baseline,'Before the typing texture (baseline scored 2026-12-07): not counted, raw drafts caught under 70% (40 pairs scored)');
  const none=turingView({available:true,families:[],pairs:{nights:[],pooled:{n:0},baseline:null,delta:null}}).pairs;
  assert.equal(none.baseline,'No baseline scored yet.');
  const one=turingView({available:true,families:[],pairs:{nights:[],pooled:{rate:0.5,low:null,high:null,n:4,nights:1},baseline:null}}).pairs;
  assert.equal(one.headline,'Valid nights: members picked as human 50% (no interval: one conversation) in 4 pairs over 1 nights');
});

import {conversationView} from '../../../leeroy_mind/console/static/js/labmodel.mjs';

test('the Conversation lab reads not set up from anything but an available panel',() => {
  for (const bad of [null, undefined, 'x', [], {available:false}, {available:true}]) {
    const view=conversationView(bad);
    assert.equal(view.available,false); assert.deepEqual(view.runs,[]);
  }
});

test('a lab night reads as a headline, kinds, flags and variants in words',() => {
  const view=conversationView({available:true,tried:3,promoted:1,runs:[{night:'2026-11-16',status:'done',reason:null,
    piece:'reply_human',pairs:12,spent:1500,rubric:1.42,graded:24,human:0.25,kinds:{flirt:1.5,raid:2,bad:'x'},
    flags:{wordy:0.25,echo:0,silent:0.04},
    variants:[{id:7,outcome:'won',delta:0.31,arm:'lab.reply_human.v7',arm_status:'active',diff:'a {+b+}'},
      {id:8,outcome:'regressed',delta:0.5,arm:null,arm_status:null,diff:''},{id:9,outcome:'mystery',delta:null}]}]});
  assert.equal(view.available,true); assert.equal(view.tried,3); assert.equal(view.promoted,1);
  const r=view.runs[0];
  assert.equal(r.headline,'2026-11-16 · reply_human · done · control 1.42 of 3 (old rubric) over 24 answers · judge called her human 25%');
  assert.equal(view.note,'');
  assert.deepEqual(r.kinds,['flirt 1.50','raid 2.00']);
  assert.deepEqual(r.flags,['wordy 25%','said nothing 4%']);
  assert.deepEqual(r.variants,['Variant 7: promoted (+0.31) · arm lab.reply_human.v7 (active) · a {+b+}',
    'Variant 8: a rule check got worse (+0.50)','Variant 9: mystery']);
});


test('a measure-only night shows the judge score, says so and words a leading variant as indicative',() => {
  const view=conversationView({available:true,tried:1,promoted:0,runs:[{night:'2026-11-18',status:'done',reason:null,
    piece:'discord_dm',pairs:12,spent:900,grader:'tells',promote:false,score:3.41,scored:20,rubric:null,graded:0,human:null,
    kinds:{flirt:3.5},flags:{},variants:[{id:4,outcome:'measure_only',delta:0.26,arm:null,arm_status:null,diff:'',prefer:{n:16,share:0.625}},
      {id:5,outcome:'lost',delta:-0.1,prefer:'x'}]}]});
  assert.equal(view.runs[0].headline,'2026-11-18 · discord_dm · done · control 3.41 of 5 over 20 answers · measure only');
  assert.deepEqual(view.runs[0].variants,['Variant 4: ahead of the control (indicative; not proposed) (+0.26) · preferred to the control’s answer 63% of 16 lines',
    'Variant 5: lost (-0.10)']);
  assert.match(view.note,/^Measure only: /); assert.match(view.note,/indicative/);
  assert.match(view.hint,/scored 1-5 by the lab judge/); assert.doesNotMatch(view.hint,/0-3/);
  assert.match(view.hint,/Variants tried: 1, promoted into the learn bandit: 0\.$/);
});

test('the panel words the scale by the grader each night used, the rubric by default',() => {
  const night=(grader,extra={}) => ({night:'2026-11-18',status:'done',reason:null,piece:'p',grader,promote:false,variants:[],...extra});
  const rubric=conversationView({available:true,tried:0,promoted:0,runs:[night('rubric')]});
  assert.match(rubric.hint,/graded 0-3 by the rubric/); assert.doesNotMatch(rubric.hint,/1-5/);
  assert.match(conversationView({available:true,runs:[]}).hint,/graded 0-3 by the rubric/);
  const mixed=conversationView({available:true,runs:[night('tells'),night('rubric')]});
  assert.match(mixed.hint,/0-3 by the rubric or scored 1-5 by the lab judge, as each night says/);
  const failed=conversationView({available:true,runs:[night('tells',{status:'done',reason:'units_failed',
    variants:[{id:3,outcome:'failed',delta:null}]})]});
  assert.equal(failed.runs[0].headline,'2026-11-18 · p · done (units_failed) · measure only');
  assert.deepEqual(failed.runs[0].variants,['Variant 3: too few scored: judge calls failed']);
});
