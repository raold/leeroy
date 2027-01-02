# Photo style variety

How the photos of the cast are kept varied, what the owner can set about a member's looks, and the rules every prompt
and negative meets. The switches (`variety`, `varied_sets`, `identity_sets`, `body_shot_share`, `snap_body_share`,
`identity_scale`) are in `[selfies]` of `mind.toml`, read at the mind's start, with their ranges in
`selfies/config.py` (`SelfieCfg`).

## Restyling by hand

With the mind stopped, preview or apply choices using its own environment:

```powershell
python -m leeroy_mind selfies restyle --data-dir PATH --lust-only --dry-run
python -m leeroy_mind selfies restyle --data-dir PATH --lust-only --go
```

Omit `--lust-only` to include plain members. The default is dry-run. Both modes
hold the existing exclusive mind lock; neither starts a model or image worker.
Dry-run opens the database read-only and makes no migration or content writes.
`--go` first uses the startup snapshot helper to save the pre-migration database
under `snapshots/` (label `pre-restyle`). A failed snapshot stops the operation.
It atomically saves a `selfies:restyle:last` meta receipt containing the old kinds,
Lust choices and lighting, and clears selected plain kinds and their style records.
The night re-chooses plain kinds through its existing model and screens; a pending
receipt queues fresh photos only after the new kind is saved, even with variety off.
Lust changes queue fresh sets immediately. The gallery and chosen cover stay as they are until a later
pick. Appearance, identity and romance fields stay intact.

Hand-set kinds are protected through the existing photo-style digest receipt,
including hand edits followed by unrelated generated persona updates. A missing
or unreadable receipt is conservatively treated as a hand choice. Only the
explicit `--include-owner` option includes those members. This option authorizes
replacing photo choices, not appearances.

The assigner uses a deterministic seed from current persona versions and GUIDs.
It counts all cast photo choices, including protected members. New choices have
at most two uses of an outfit/colour pair and at most `floor(cast size / 8)` uses
of a setting (minimum one). It balances outfits, colours, expressions, kinds and
framings among feasible choices. Lust women use eight existing date-night
outfits and the existing non-water, non-gym evening/social settings, with upper
body or three-quarter framing. Plain members keep personal, model-written clothes
and settings; variety suggests gym wear and coherent crops, and excludes body-focused
three-quarter crops for young-coded women. Every composed assignment runs the
existing style and name screens. Manual restyle skips under-25 members with
`adult_floor`; the optional switch never changes the original plain pass's age selection.

The choice space is finite. When no safe choice remains under the caps, the
member is skipped with `no_safe_capacity`. Protected existing choices can already
exceed a cap; the report counts those conflicts rather than modifying them. One
command accepts at most 1,024 members. Dry-run reports GUIDs, fixed choice indices,
kind/framing codes, lighting indices and caps, never names or persona prose. The
indices refer to the lists in `style_variety.py` and `photo_extra.py`.

Six optional fixed phrases cover golden hour, neon, candlelight, city lights,
string lights and a rain-wet street. Free-text settings are classified by indoor/outdoor
and day/night cues; unknown categories get no light. Artificial
lighting removes the generic natural-light tail. The `photo_extra` row binds the chosen phrase
to a digest of the photo kind; a later hand edit invalidates it. Rendering adds
it at priority 9, the lowest priority in the existing 75-token fit. All other
phrases retain the original priorities.
Unknown or incompatible lighting
strings are ignored and the name filter still applies. Normal content and NSFW
gates remain in the existing renderer.

## Optional automatic night choices

`[selfies] variety = true` is the default, read once at startup. Invalid tables cannot
enable it. The lust pass uses the same balanced assigner. The plain pass still
asks its reflection model, adding up to eight recent outfits and eight settings
as quoted observations in user content. Its built-in system prompt is unchanged;
this is a preference hint, not a hard cap on a free-text model answer.

Manual restyles and enabled nightly saves record photo choices in private
`photo_style_history` with their recorded style, pruning entries older than 31 days on save.
The first enabled night or manual restyle seeds current kinds once. Plain hints
use only plain records in that window, exclude future timestamps, and run the
plain screens including all cast character and real names. Articles, case,
whitespace and garment colours are normalised before counting common outfits.
Hand-set or unrecorded kinds are labelled unknown and never become prompt hints.
As defence in depth, every plain hint excludes outfit and setting vocabulary from
the lust lists, even if an old record was labelled plain. The history
does not read chat or game activity, and neither it nor the lighting phrases are
logged. Turning automatic variety off preserves existing manually saved lighting
and queued work, while disabling new automatic assignments and history writes.

## Varied sets

**Her face in every new set** (`[selfies] identity_sets = true`, owner 2026-11-14; default true,
read at the mind's start; needs the selfie worker's `ipadapter` pin, and `yunet` for the tight
face crop). With the switch on, the night's `selfies` stage
and the photo booth start the identity worker, and a set for a member with a chosen photo carries
that photo's face (`store.face_pick`: her cover's newest front or side face, never a back view)
cut by its framing at `identity_scale` (0.6); a varied slot seen from behind (`BACK_VIEWS`) takes
it at half that (0.3, the worker's floor), or the adapter turns her to the camera. A member with
no chosen photo yet (her first set) renders plainly on the same worker. Log `selfies_set_face
guid= set= scales=`.

`[selfies] varied_sets = true` (default true; read at the mind's start; an invalid or
unknown-key table keeps it off) allows a varied set for each woman of the lust style: one set
whose four candidates each have their own look and pose, composed by code (`varied.py`) from
fixed lists in `kind.py` (`VARIED_LOOKS`, `VARIED_VIEWS`, `VARIED_FRAMINGS`), never by a model:

- slot 0 swimwear (halter bikini, one-piece, high-cut one-piece, sarong over a bikini; no string
  bikini) at a water setting (not the hot tub),
- slot 1 gym wear at the gym,
- slot 2 a casual or street outfit (jeans, shorts, a sundress),
- slot 3 a going-out outfit (separates, a mini or cut-out dress; no cocktail or formal dress).

Each slot gets a different pose (from behind looking over her shoulder, a three-quarter rear view, side profile, front
view) and its own colour and expression; at most one dress a set. Front and side views are three-quarter, swimwear
from behind is always full-length, and the other back views are either. With `body_shot_share` below 1 some candidates
are waist-up ([below](#how-much-of-her-a-photo-shows)). The negative is the lust one plus `thong, g-string`.
`screen_lust(..., varied=True)` is the only place swimwear may be framed wider than waist-up and shot from behind; it
keeps swimwear at the water, gym wear at the gym and the hot tub swimwear-only, refuses swimwear from behind framed
three-quarter, runs the age guard and her name screen on every composed phrase (pose and framing included) and refuses
a pose anywhere outside a varied set.

The prompt puts the pose, the framing, who she is, her build and the outfit with its setting at
priority 0 (at most 60 of the worker's 75 tokens with the real tokenizers). Her hair, then her
skin, join them at priority 0 while the required set still counts at most 70 by the mind's
count (`tokens.py`: a measured word table, other words one token per two bytes; never below the
real count over every live and test looks phrase); otherwise they stay at priority 1, then the
expression (1), eyes and face details (2) and the phone look (2). With the
RealVisXL tokenizer files on the machine (`LEEROY_SELFIE_DATA`), a test checks the word table and
every composable look against them. A slot the worker still finds too long (`prompt_too_long`)
renders her ordinary photo instead and loses its look; that is not counted as worker contention.

Try one first, with the mind stopped (renders into `scratch/selfies-try/<guid>/`, writes nothing
live, needs no photo kind and no model):

```powershell
python -m leeroy_mind selfies try --varied --guid GUID --data-dir PATH
```

Then queue (`--dry-run` is the default and writes nothing; it lists per member the set, its
looks as codes and how many sets waiting for his choice `--go` would pass):

```powershell
python -m leeroy_mind selfies vary --stance lust --guid GUID[,GUID...] --data-dir PATH
python -m leeroy_mind selfies vary --stance lust --go --data-dir PATH
```

`--go` needs `enabled` and `varied_sets` on. With the mind stopped it holds the instance lock,
snapshots (`pre-vary`) and writes; while the mind runs it asks the mind's `selfie` op
(`{"action": "vary", "go": true[, "guids": [...]]}`, also reachable as `POST /api/selfie` from
the console). It writes what "4 more" writes (waiting sets passed, one `more` set queued) plus
the set's plan (meta `selfies:set-varied:<guid>:<set>`) and the day (`selfies:varied:day:<guid>`):
once per member per local day, and a member with a set already queued, or no renderable photo
kind, is skipped by code. Output carries guids, codes and list indices only.

The night's `selfies` stage (within `selfie_per_night`) and the booth render them under their
existing GPU and NSFW rules. A set renders varied only while the switch is on, she still has the
lust style and every look still passes the screens; otherwise it renders as an ordinary set of
her own kind and loses its plan. A varied set the NSFW gate refuses is counted
(`selfies:set-varied-refused:<guid>:<set>`); on the second refusal its flagged slot is composed
again once as a full-length front view (`selfies_varied_recomposed`), and refused once more its
plan is dropped (`selfies_varied_dropped reason=refused`), so it renders as an ordinary set.

A varied set counts as a lust set for the pick rules. Her photo kind and cover are unchanged;
picking a varied candidate records its look (`selfies:pick-look:<change>`, which the gallery
shows for her cover), and the gallery caption names each candidate's look. The identity
reference of her situational photos, guild tiles and photo requests is the newest pick up to her
cover that shows her face: an ordinary candidate (cut by her kind's framing) or a varied front or
side view (cut by its own framing; `full_body` has its own crop), never a view from behind. The
snap row keeps the cover's pick, so `photo_changed` expiry is unchanged; with no such pick a
situation stays planned (`no_face_ref`), a guild tile leaves her out and a request falls back.
A varied candidate offered as a photo-request fallback records its own look. Images stay square
(`size`); full-length poses are not portrait-shaped.

## Weight and figure (owner edits)

The owner sets a member's weight (kg, the schema's 40-180) and, for a woman, her bust
(`small`, `medium`, `large`, `very_large`, C-H cup presets, or not set) in the console's Personas member detail,
under Looks. Saving goes through the running mind's `looks` control op (`POST /api/looks`,
behind the key, Origin and `--no-control` gates, under the photo changes' lock) to
`personas/looks_edit.py`: an owner persona version (source `owner`, so the variety pass leaves
her looks alone), a persona ledger row of kind `looks` (migration `0050_looks_ledger.sql`) and a
private receipt (meta `personas:looks-undo:<ledger>`). The ledger's Undo button, or
`personas undo <id>` with the mind stopped, puts both values and the prior source back while
they are still what the edit left. Each save or console undo queues a fresh profile set as
"4 more" does (sets waiting for his choice are passed and stay in her gallery): a varied set for
a woman of the lust style while `varied_sets` is on (the once-a-day rule does not apply), else an
ordinary one. A set already queued is not doubled: it renders from the persona as it is at render
time. With `[selfies] enabled = false` the looks save and no set is queued.

**Cup presets.** The Bust select also offers C to H cup, stored as `c_cup` through `h_cup`. They are prompt wording, not
sizes, because bare cup letters made no difference: C `medium bust`, D `full bust`, E `large bust`, F `large full
bust`, G `very large bust`, H `very large full bust`, each carried whole into the profile, situation and requested-photo
prompts. They change only the bust. **They are not reliable size controls**: at fixed seeds the six overlapped heavily
(2026-11-19), and clothing, pose, seed and the reference all weigh in, so look at the queued images before choosing a
cover. Choosing a new cover carries the new proportions into later photos. Older code rejects these values: before
rolling back, undo those edits or choose one of the broad sizes.

**Her new figure under a light face.** At `identity_scale` (0.6) her cover's face
reference carries the cover's body too, and an edit shows no change. So the set an edit queues, or the set already queued,
is marked (meta `selfies:set-looks-edit:<guid>:<set_no>`) and `render._set_faces` gives every
slot of it, front views included, her cover's face at the worker's floor `MIN_SCALE` (0.3): still
recognisably her, clearly fuller. The console says "A new set renders tonight with her new
looks; pick one as her photo to keep it": once he picks a cover from that set, later sets hold
that fuller cover at `identity_scale` as before.

**Glutes, waist and hips.** Three more selects beside the bust, women only and set only by the owner
(`schema.OWNER_LOOKS`; the looks pass is never asked), unset by default. They ride the same `looks` op (one left out
stays as stored), ledger kind, receipt, Undo and light-face set.

| part | values and words |
|---|---|
| glutes | small "slim backside", medium "rounded glutes", large "large round glutes", very_large "very large round glutes" |
| waist | very_narrow "very narrow waist", narrow "narrow waist", average "average waist", wide "thick waist" |
| hips | narrow "narrow hips", average "average hips", wide "wide hips", very_wide "very wide hips" |

Waist and hips are said in place of the build's own words (curvy's "wide hips, narrow waist",
voluptuous's "wide hips") or after the build, like the bust; a curvy build with a wide waist drops
"hourglass" ("curvy figure, ..., thick waist"). From BMI 28 a slim, athletic or average build's own
words give way to the size and they stay as phrases of their own. Glutes are a phrase of their own:
required right after the build in a varied candidate seen from behind, where her face is mostly
hidden (`prompt.GLUTES_VIEWS`); from the side, where her face shows, priority 2 right after her eye
colour and the details that tell her apart, so they are said when there is room
(`prompt.GLUTES_SIDE`); elsewhere, where the framing shows her
figure (a front view, a three-quarter or full-length profile or situation), the last phrase of
priority 2; not said in a closer photo. None of these words is in a negative, `EXPLICIT_RE`, `WEAR_RE` or the age
guard.

The pose of a varied candidate ("from behind, looking over her shoulder", "side profile") is never yielded: a back
view without it renders from the front. When a back look cannot fit after the other steps, the framing yields, then
her glutes, and last of all "from behind, looking over her shoulder" says "from behind" (`prompt.POSE_SHORT`), still a
view from behind. A look still over the limit is left for the worker to refuse, and that slot renders her ordinary
photo instead.

**The words.** Every profile, varied and situational prompt has the same required (priority-0) set after its kind and
framing: who she is ("36-year-old American woman"), her body (`prompt.body_phrases`: her size by BMI,
`prompt.size_words`, then the build's figure words with her bust in them, `prompt.build_words`; never a man's bust),
her hair, her skin (hair and skin are never traded for body words), then her outfit and setting where the kind has
them.

| BMI | a woman | a man |
|---|---|---|
| below 18.5 | slender | very thin |
| 18.5-22 | slender | lean |
| 22-25 | (nothing) | (nothing) |
| 25-28 | slightly chubby | slightly chubby |
| 28-32 | chubby, thick arms | chubby, thick arms |
| 32-36 | plus-size, heavyset, thick arms, full round face | overweight, heavyset, thick arms, full round face |
| 36 and up | plus-size, heavyset, very full figure, full round face | very overweight, heavyset, full round face |

Size words never pull against the build: a curvy, voluptuous, stocky or heavy build below BMI 25
has no size word, an athletic one from 25 to 28 none either (muscle), and from BMI 28 a slim,
athletic or average build's own words give way to the size (her bust, when set, stays as its own
phrase). A woman is never said "very thin". A plain average build with no bust and no size word
stays optional after her looks.

When the required set would count more than the worker's 75 (`prompt.fit_required`, by the mind's own count, never
below the real one), it shortens in this order (a short "voluptuous figure" or a bare "plus-size" renders her slim):

1. the kind and the framing take their short forms (`prompt.SHORT`: "candid photo", "headshot",
   "waist-up shot", "three-quarter shot, waist and hips in frame");
2. her hair keeps its length and colour and drops its style;
3. her skin keeps its tone, the first clause before a "," or " with " ("fair with faint
   freckles" says "fair skin"), or with no such separator its last word ("warm brown" says
   "brown skin");
4. her size keeps its first two terms ("plus-size, heavyset", "chubby, thick arms");
5. the kind, then the framing (a varied set: the framing, then the pose) yield to priority 1,
   keeping their places.

Her build and a set bust are never shortened; her hair's length and colour and her skin tone are never dropped. A
prompt still too long after all five steps is left as it is (`prompt.over_fit` names it) for the worker to refuse.
What gives way in practice is mostly the hair's style, seldom the skin's modifiers. Her face details come in the order
the fit should keep them: her eye colour, then what tells her apart (glasses, facial hair, scars, tattoos, piercings),
then the rest, before "looking at the camera" (`prompt.identity_first`). The looks pass is never asked for a bust.

**An edit while her set renders.** A set is stamped with the persona version its prompts were
built from, not the one in force when it is published. If her looks changed while it rendered
(`render._stale`), a fresh looks-edit set is queued at once and renders from the persona after the
edit; the console says her set is rendering from her previous looks and a set with her new figure
follows it. That rendering set is marked for the light face too: a render that started chose its
faces already, but one that fails or is cancelled (his login cancels the booth) renders again
from her new looks under the light face. A failed check is logged
(`selfies_stale_check_failed guid= set= error=`) and the stage goes on.

**Undo** puts back both values and the persona's source, and removes the `persona_looks_protection`
row the edit added (or puts back the one it replaced), unless a later owner change of her looks
holds it.

**What else an edit touches.** Her looks hash changes, so her stocked situational photos (made at
night on the GPU) expire `looks_changed` and the gallery hides them; an undo restores the hash but
not the expired photos (nothing is deleted). A very large bust with the lust swimwear outfits,
whose negatives let cleavage through, makes the NSFW gate refuse more candidates; a refused
candidate retries its seeds (`slot.TRIES`), so such a set costs more GPU time and can be refused.

To make a body read heavier, raise the weight in the Looks panel; that set
renders under the light face.

## Situational photos: anatomy and the face on wide shots

Situational and request photos are tall portraits (832 x 1216) with hands, arms and often legs in frame, so their
negative differs from the square profile set's.

**The anatomy line sits at priority 0** (`scene.SNAP_ANATOMY`, required in every negative of `scene._snap_negative`):
below it the worker's 75-token fit always dropped the words for hands and limbs.
[Negatives](#negatives-and-the-75-token-window) lists what is required and what the window drops. Guild tiles keep a
negative of their own (`scene.TILE_NEGATIVE`): a square at a desk with a monitor in frame, where "face on screen" must
stay required.

**The fit test.** `tests/selfies/test_snap_anatomy.py` fits the negatives with the worker's own
`fit.py` and RealVisXL's tokenizer files when they are on the machine (`LEEROY_SELFIE_DATA`, else
the checkout's `selfie-data`; CI has none and skips it, and pins the tuples exactly). A priority-0
addition that pushes a set over 75 fails there: the worker would refuse every situational
photo `prompt_too_long`.

**A lighter face on wide shots.** A scene framed `upper_body` or `three_quarter` takes her face
reference at `render.WIDE_SCALE` (0.75) of `identity_scale`, 0.45 at the default 0.6, never below
`MIN_SCALE` (`render.scene_scale`); `face` and `head_and_shoulders` scenes keep `identity_scale`.
The scene's framing decides it, not the reference's (whose framing still cuts the crop). It
applies to the night's snaps (`snapstage`), photo requests (`request_render`) and `selfies try
--snaps`; guild tiles keep `identity_scale`. Each render logs `selfies_snap_face snap= guid=
scale=` (a request adds `request=`).

**No hand or limb details.** A face detail naming her hands, fingers, thumbs, nails, wrists, arms,
legs, knees, ankles, feet or toes ("Rough fingertips", "Small scar on left thumb",
`scene.limb_detail`; crow's feet and a detail of her glasses such as "Glasses with taped arm" are
not) is left out of situational and request prompts: the fit keeps it at priority 2 and it pulls
the model's attention to the hands. Profile sets and guild tiles keep every detail.

**Known: waist-up scenes can render full length.** A scene framed "waist-up shot" often renders
her full body in the tall portrait: the body phrases (her build and size, required) plus 832 x
1216 pull the camera back.

## Hair, wardrobe, makeup and accessories

The Looks panel has three groups, **Body** (weight, and for women bust, glutes, waist, hips),
**Hair** and **Style**, for women and men. Every new value is an owner-only `Appearance` field
(`schema.OWNER_STYLE`; no model is asked for one, `enrich.ENRICH_SCHEMA` leaves them out), unset by
default; unset leaves the stored JSON, `looks_hash` and every prompt exactly as they were. One
Save sends everything through the same `looks` op (each new argument optional: one left out stays
as stored) and makes one persona version, one `looks` ledger row with its Undo, and one queued set
marked `selfies:set-looks-edit:<guid>:<set>` (face scale 0.3).

| field | values | in the prompt |
|---|---|---|
| `owner_hair_colour` | black, dark_brown, brown, light_brown, auburn, red, copper, strawberry_blonde, dark_blonde, blonde, platinum, grey, silver, pastel_pink, blue, purple | said in place of the looks' own hair colour text |
| `owner_hair_length` | buzzed, short, chin, shoulder, long, very_long | in place of the looks' own length (a shaved head stays one until a length is set) |
| `owner_hair_style` | straight, wavy, curly, coily, ponytail, high_bun, messy_bun, braid, braids, bob, pixie, bangs, half_up, slicked_back, shaved_sides; a man also crew_cut, fade, quiff | in place of the looks' own style text |
| `wardrobe` | up to 4 of casual, sporty, smart, edgy, boho, glam, cosy, workwear, vintage, outdoorsy, minimalist, swim | none: a bias on the outfits picked (below) |
| `palette` | up to 3 of the 12 lust colours | none: the colours picked |
| `makeup` (women) | none, natural, defined, glam | "no makeup", "natural makeup", "defined makeup", "glam makeup" |
| `jewellery` | none, minimal, statement | "delicate necklace" / "statement jewellery" (a man: "chain necklace" / "chunky jewellery"); none adds a negative |
| `glasses` | never, always | never leaves out the face details that name glasses and adds a negative; always says her own glasses detail first, or "glasses" when the looks name none |
| `tattoos` | none, small, sleeve | "small tattoo" / "tattoo sleeve", said in place of the clauses that name a tattoo; none leaves them out and adds a negative |
| `piercings` | none, ears, nose, lip | "pierced ears" / "nose piercing" / "lip piercing", the same way |

**Hair overrides, it never rewrites.** The stored free text (`hair_colour`, `hair_length`,
`hair_style`) is untouched; `prompt.hair_words` says each owner value in its place. Hair's length
and colour stay required in every profile, varied and situational prompt and the style still gives
way first (`hair_skin_short`), so the 75-token fit holds: the enum words are shorter than long free
text was (tests/selfies/test_looks_style.py, the longest combination on every build, kind and
framing).
No value or word is one of the age guard's (no pigtails, no bunches); the lust style still reads
the stored free text (`style.looks_age_coded`), so overriding an age-coded stored style does not
bring her back into the lust style.

**Accessories keep what is there.** Other face details (a beard, a scar, freckles) are always
kept; `prompt.face_details` only touches the clause of a detail that names glasses, a tattoo or a
piercing, and only when the owner set that field ("a faded tattoo and a scar on the chin" keeps
the scar).

**Accessories get room first.** What the owner set is said in one or two tokens each
(`prompt.accessory_phrases`) at priority 1, right after her hair and skin, in the order glasses,
tattoo, piercing, makeup, jewellery, so the worker's fit offers them room before every other
optional phrase. `fit_required` takes their size as a `reserve`: the required set shortens for it
(the kind and framing's short forms, her hair's style, her skin's modifiers, her size's last
terms), then the kind of photo (a profile, a situation) or a varied front or side view's framing
moves to priority 2. Her body, hair length and colour, skin tone, a profile's framing and a
varied pose never make way. `tests/selfies/test_looks_style.py` checks it with the worker's own `fit`. Known
limits, which the Looks panel states: a varied **back view** yields nothing for them, so on a full
figure they may not show there, and with a full figure and the longest outfit or activity the last
of them may not fit (glasses, the first, do).

**Negatives.** Each "never"/"none" is a one-word negative phrase (glasses, tattoo, piercing, jewellery). In a negative
for a photo that shows the body they come first among the optional phrases (`prompt.negative_for`); in any other they
are added at priority 3 only where the worker's fit has room beside the fixed negatives, which keep every place
(`style_negative`). How many fit: [the table below](#negatives-and-the-75-token-window). The face-detail removal above
applies everywhere.

**Shaved heads.** Looks that say a shaved head have no colour or style worth saying, so over them
only the owner's values count: the mind refuses a colour or style without a length, and a length
without a colour.

**Wardrobe and palette bias the kind, not the looks** (`selfies/wardrobe.py`). They put no word
in a prompt.
- *Photo-kind pass.* A lust woman's schema keeps its shape with shorter enums: the lust outfits
  her tags name (`LUST_TAGS`, every one from the existing vetted lists) and her palette's colours.
  A narrowed outfit list also narrows what the pairings would refuse, so at least half of the
  picks left are valid for every tag subset (`wardrobe.MIN_SHARE`; the full lists stand at 76%):
  only swimwear left gives the water settings, upper body and no headshot; swimwear among other
  outfits loses the hot tub and keeps as many swimsuits as the share allows; no swimwear loses the
  hot tub. Everyone else's free-text ask gains one sentence of fixed words (`ask_hint`); the reply
  meets the same screens. A kind the pass chose is chosen once more when the wardrobe or palette
  changes (the kind's record keeps the digest of the wardrobe the pass read; restyle, variety and
  world photos record the stored one), and her queued ordinary sets wait for that
  (`selfies_set_held reason=wardrobe`; the Looks panel says so). **One refused re-choice ends the
  wait**: her kind stays, the record takes the wardrobe as attempted, `selfies_wardrobe_released
  guid= reason=refused` is logged and her sets render with the kind she has. A kind set by hand
  is never chosen again.
- *Varied sets.* Still one look of each category; within a category the outfits her tags name
  come first, and the colours are her palette's. A varied set reads no photo kind, so it never
  waits for the kind's re-choice.
- *Situational scenes.* The lust scene's enums as above. A plain scene offers the outfits her
  tags name, with seven clothed outfits added for the tags the old four did not cover
  (`SCENE_MORE`, offered only to a member whose wardrobe names them) and the gym's own always.
- *Swim* counts only for a woman who has the lust style now (the panel offers it only to her and
  the mind refuses it for anyone else),
  and only through the existing pairings: swimwear at the water.
Photo requests (`words_scene.py`) take the hair and accessories, not the wardrobe.

**Rollback hazard.** Older code refuses a persona whose looks carry any of these fields (unknown
`Appearance` key: the member's persona does not load). Before rolling back, with the mind stopped:

```bash
python -m leeroy_mind personas --data-dir "$D" looks --clear-style          # the plan: who, which fields
python -m leeroy_mind personas --data-dir "$D" looks --clear-style --go     # snapshot, then clear them all
python -m leeroy_mind personas --data-dir "$D" looks --clear-style --guid 1385,1895 --go   # only these
```

Each cleared member gets an owner persona version and a `looks` ledger row (`personas undo <id>`
puts the values back after rolling forward again); weight and figure stay. Undo by hand works
too, newest row first (an older row is refused once a later edit moved the same looks). A member
is clear when her stored persona's `appearance` has none of the keys `owner_hair_*`, `wardrobe`,
`palette`, `makeup`, `glasses`, `jewellery`, `tattoos`, `piercings`; a second `--clear-style`
plan then lists nobody.

## Compositions that render badly

A visual audit of about 1,290 photos (2026-11-17) tied each defect to the composition behind it: defects grow with how
much body shows (headshots 1%, waist-up 12%, three-quarter 11%, full-length 21%) and with what the hands touch.
`safe.py` holds the rules that came out of it, as far as the owner kept them (2026-11-19). The keys the model picks and
the stored kinds and plans stay; only the words that reach a prompt change.

| what went wrong | the rule |
|---|---|
| a phone held in view came out doubled or oversized | no kind or framing names a phone: a selfie is `selfie, close arm's-length shot` (short form `selfie`), a timer photo `photo taken on a timer` |
| "bike shorts" drew a garbled bicycle | the outfit says gym shorts; the exercise-bike activity is "resting after a workout" |
| hands on rails, glasses, mugs, pens, sticks | props rest on the table, and activities are said as what is there, not what the hands do |
| busy places filled with people | a garden party is a summer garden, a dance floor and the gym are empty (`safe.SETTING_WORDS`); `alone, no one else in frame` at priority 3 |
| men without a shirt, bare shoulders with no top | the outfit is required as `wearing ...` wherever shoulders show (a close-up of the face keeps it optional): a top, for a waist-up or wider photo a bottom, a man always a shirt (`safe.complete`; the default top goes first). An outfit too long for the window, or one that leaves the accessories no room, gives way to default garments (`prompt.fit_clothed`); free text naming swimwear or underwear is never required |
| one strap, fused sleeves, a top with no bottom | every list outfit names a top and a bottom, or a one-piece with its length (`safe.OUTFIT_WORDS`); the one-shoulder top is a wrap top |

**As the owner wants them, whatever the audit said:**

- The lust lists offer `the mirror in her hallway`, `the front seat of her car` and `a concert crowd`
  (`kind.LUST_SETTINGS`, beside the audit's three plain places, `safe.NEW_SETTINGS`) and the `mirror_selfie`. The
  situational lust schema has the car seat, never the hallway mirror or the crowd. Heat gives the hallway mirror and the
  car seat tier P0, the crowd P2.
- A mirror selfie renders as `mirror selfie` in every style, and its negative names neither mirror nor phone
  (`HEAD_NEGATIVE_LUST_MIRROR`, `BODY_NEGATIVE_LUST_MIRROR` and the situational ones).
- No prompt carries a standing or waist-up pose. A varied candidate's pose is its view, which never yields; the framing
  yields first. A selfie takes no pose at all. A privately styled scene keeps its own poses (`romance_styling`).

**One fit order** (`prompt.fit_clothed`, with the accessories' `reserve` and `give`). Required: who she is,
her body and size, her hair's length and colour, her skin tone, what she wears and the framing. Then what the owner set
her to wear (the first optional phrases, with room reserved). Then her hair's style, eye colour and the other details.
To make room, in order: the short forms and her hair's style, skin's modifiers and size's last terms; for the
accessories' reserve the kind of photo moves behind them; for the worker's limit the kind, then the framing yield. A
request from his words (`words_scene`) puts what the owner set her to wear first among its optional phrases, then the
moment; its selfie framing takes its short form (`selfie`) in the first step of the fit, before an accessory or her
hair's style would go, and never yields.

### How much of her a photo shows

- **`[selfies] body_shot_share`** (0-1): the share of a varied set's four candidates that show her figure (below 1.0
  the views from behind keep theirs first, then the front, then the side; the rest are waist-up) and of the lust
  profile kinds that are three-quarter (else waist-up). A lust selfie follows the share like any other kind. At 1.0,
  the default and the owner's choice, all four do. Front and side candidates are three-quarter rather than full-length,
  which failed half as often (6% against 12%).
- **`[selfies] snap_body_share`** (0-1): the share of situational photos that keep a waist-up or wider framing (half by
  default); the rest are head and shoulders, which had no defects in the audit against 29% of the waist-up ones.

### Negatives and the 75-token window

The worker takes at most 75 tokens of negative and refuses a photo whose required (priority-0) set is longer; the
optional phrases fill what is left, in their order.

- **Profile body shots and varied sets** (`prompt.body_negative`, waist-up or wider): required are the style words
  (`safe.BODY_STYLE`), the covered line, minors, likeness, the anatomy line (`safe.BODY_ANATOMY`), another or a second
  person, `bottomless, shirtless`, and the mirror and phone unless a mirror is rendered. `safe.BODY_OPTIONAL` follows.
- **Situational and request photos** (`scene._snap_negative`): required are the short style list, the covered line,
  minors, likeness, `SNAP_ANATOMY` with its limbs, fingers and eye words, `another person` and `bottomless, shirtless`.
- **Head and shoulders or closer** (`prompt.HEAD_NEGATIVE*`): the profile negative plus `shirtless, mirror, phone`.

**What did not change**, deliberately: every negative keeps its covered line required (`nsfw,
nude, cleavage, lingerie, swimwear`; the lust line `nsfw, nude, topless, lingerie, underwear,
see-through, sheer`, `_COVERED` / `_COVERED_LUST` taken directly, never through `NEGATIVE`),
`child, teenager`, `celebrity, famous person` and `bottomless, shirtless`; the clothing
requirement (`wearing ...` required, completed to a top and a bottom, `prompt.fit_clothed`,
`safe.complete`, free text naming swimwear or underwear never required), the age guard, the
scene screens, the NSFW gate and the pairings.

**The 75-token window.** With the style or anatomy words back at 0 beside the audit's required
lines, some sets would count over the worker's 75 and every such photo would be refused. So these lines move to
priority 1, first among the optional phrases, where they mostly no longer fit: `mirror, phone` in the lust body
negative, `another person, duplicate person` in the varied one, and `mutated, disfigured`, `extra hands`, `duplicate
person` and `mirror, phone` in the situational ones (`another person` stays required there). The covered line and
`bottomless, shirtless` never move.

What the worker's fit keeps, on the real tokenizers (`tests/selfies/test_safe_compositions.py` pins it):

| negative | required | optional words the fit keeps (no "never" words set) |
|---|---|---|
| plain body | 71 | `plastic skin` |
| mirror body | 67 | `plastic skin`, `airbrushed, doll` |
| lust body, lust mirror body | 73, 73 | none |
| varied | 74 | none |
| situational plain / mirror | 71 / 71 | `extra hands` |
| situational lust / lust mirror | 73 / 73 | none |
| head (plain, lust, mirror, lust mirror) | 38, 44, 34, 40 | the realism and vintage lines (and the watermark line beside the mirror one) |

So on body shots most of the quality words at 1 and 2 are dropped by the window. The owner's "never" words
(`prompt.negative_for`, ahead of the optional phrases) fit as follows: all four in the mirror body negative, glasses and
tattoo in the plain body and situational ones, glasses alone in the lust ones, none in the varied one.

## The audit command

**`selfies audit --labels DIR`** reads an audit's label files (JSON lines: guid, path, severity,
same_person_as_cover) and prints, as guids, set numbers and photo ids, the covers in force and
the stocked situational photos they mark defective. With `--go` (the mind stopped; a snapshot
first) those stocked photos end `flagged` (rows only, no file is deleted) and a fresh set is
queued for each member with a defective cover. A cover is never changed: the owner picks.
