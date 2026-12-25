# leeroy-picker

The guild's reply picker: a small text model that orders several drafts of one reply by how human
they sound. The mind (`../mind`, Python 3.14) writes the drafts and sends one of them; this package
holds what needs a machine learning stack, in a process and a venv of its own. The mind never imports
it, and it never imports the mind: the few rules both follow are shared as data
(`tests/fixtures/text_golden.json`).

The picker only orders drafts that exist. It is no content filter: no line is left out of its data
for what it says, and gate P0 (`leeroy_mind/turing/pickergate.py`) refuses a picker that avoids
explicit drafts.

It is GPL-3.0-or-later ([LICENSE](LICENSE)): the Apache-2.0 libraries it needs may not go into the mind,
which is GPL-2.0-only.

## Setting it up

It needs Python 3.12, in its own venv (never the mind's, the voice service's or the selfie worker's):

```bash
cd picker
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -e ".[test]"
.venv/Scripts/python -m pytest -q          # no model, GPU, Ollama or network but loopback
```

Everything but `train`, `finish` and `serve` needs the standard library only. For those, and so for a GPU run and for the
picker the mind asks, install the extras too. torch comes from an index of its own; the one from PyPI has no CUDA on
Windows:

```bash
uv pip install --python .venv/Scripts/python.exe -e ".[train,serve]" \
  --extra-index-url https://download.pytorch.org/whl/cu128
```

`turing picker prepare` asks this Python for its versions and refuses, with their names, when a package of the
`train` extra is missing or not the pinned one. The `serve` extra (onnxruntime, tokenizers, numpy) is what the mind's
subprocess needs, and part of `train`.

With the `train` extra, `CUDA_VISIBLE_DEVICES="" .venv/Scripts/python -m pytest -q -m model` trains, exports and
serves a tiny random model on the CPU, in about a minute.

What the mind writes for this package, and reads from it, is tested there in one piece, from the export to the installed
picker: `mind/tests/turing/test_picker_chain.py` runs the commands of a GPU run with `tests/standin.py`, which replaces
only what needs torch or onnxruntime. After a change of a field, an order or a version on either side, run it.

## The commands

```bash
P=.venv/Scripts/python
$P -m leeroy_picker fetch                      # the enabled corpora; --corpus NAME, or --model for DeBERTa-v3
$P -m leeroy_picker public sample --out F:/leeroy-train/picker/contexts.jsonl
$P -m leeroy_picker public generate --contexts F:/leeroy-train/picker/contexts.jsonl \
  --preset DATASET/preset.json --out F:/leeroy-train/picker/replies        # asks the live model
$P -m leeroy_picker bench --prompts DATASET/bench_prompts.jsonl \
  --out F:/leeroy-train/picker/bench.json                                  # asks the live model
$P -m leeroy_picker pairs merge --local DATASET/pairs_local.jsonl \
  --public-replies F:/leeroy-train/picker/replies/DIGEST/replies.jsonl \
  --contexts F:/leeroy-train/picker/contexts.jsonl --seed SEED
$P -m leeroy_picker train --local DATASET/pairs_local.jsonl \
  --public-replies F:/leeroy-train/picker/replies/DIGEST/replies.jsonl \
  --contexts F:/leeroy-train/picker/contexts.jsonl --out F:/leeroy-train/picker/RUN    # on the GPU
$P -m leeroy_picker finish --run F:/leeroy-train/picker/RUN --manifest DATASET/manifest.json --judged JUDGED
$P -m leeroy_picker serve --model F:/leeroy-train/picker/RUN/onnx          # what the mind starts
```

They are the phases of one GPU run: `turing picker prepare` of the mind writes its plan, with every path
filled in.

`DATASET` is a folder the mind's `turing picker export` wrote. **`public generate`, `bench` and `train` keep
the GPU busy: they run inside a GPU run the owner has started, never by hand beside the guild.** The first two
ask Ollama on this machine only.

Every command but `serve` prints one JSON line per event, in the shapes a GPU run takes from its phases
(`leeroy_mind/gputrain/README.md`; any other line would end the run): `loaded`, `step` and `eval` with
numbers, then `done` with the sha256 of each file it wrote and the numbers again, or `error` with a
code. Never a text. A warning is an `eval` whose key begins with `few` or `many`, such as `few_holdout_pairs`.
The exit code is 0 (done), 1 (failed) or 2 (refused).

## The public half

`leeroy_picker/corpora.toml` lists the corpora, each with its licence as its own page has it, the
address, the day it was read, a pinned revision and the sha256 of every file. An entry is used only if it
is `enabled`, which takes a permissive licence somebody confirmed; one that is off says why.

| Corpus | Licence | State |
|---|---|---|
| IRC Disentanglement (Kummerfeld et al., 2019) | data CC BY 4.0 | on |
| TwitchChat (Ringer et al., 2020) | CC BY 4.0 in OSF's record of the project; not seen on its page | off |
| CONDA (Weld et al., 2021) | none found | off |

`public sample` takes replies that answer another person, each with up to four lines before it along the
annotated reply links, from as many people as there are. Nicks become `[NAME]`. A tenth of the people are
held out: the gate tests on their replies, and no training context shows a line of theirs.

A person is one across spellings (`bob_`, `bob|away`) and across every nick change the logs mark ("is now
known as", 5,104 lines). A nick many people use, such as `ubuntu`, makes one person of them, which cannot
put anybody on both sides. The logs do not mark everybody: 152 of the 16,514 people who speak share their
exact host with another one, so some of those are still counted twice.

`public generate` sends each context to the live model with the export's `preset.json` and one neutral
card (`card.py`), and appends the replies to `<out>/<the model's digest>/replies.jsonl`. A run that was
stopped goes on where it was, and a later run with the same model reuses the replies.

### What is left out

Only for its form, never for what it says:

- **A line that opens with a nick**, that is with `[NAME]` or any `word:`, whatever punctuation comes first. Most
  people's replies in a busy channel do, and the picker would learn that habit instead of how people talk.
  The rule is one function for both sides (`text.left_out`): if it held for one side only, an opening nick
  would give the other away. Of the people's replies in the IRC corpus it leaves out 25,865 of 37,818
  (`left_out_human_nick` when `public sample` is done; 11,953 remain). How many of the model's it leaves out is not
  known before the first run: `left_out_model_nick` when `public generate` is done. `pairs merge` applies it to
  both sides and prints both counts.
- **A model's reply that never got past its thinking.** A closed `<think>` block is only cut out, as the mind does.
- A line with nothing left once normalized, such as "?!".
- From an IRC log: the channel's scripts (`bots` in `corpora.toml`), lines typed to them (`!...`), and lines that lost
  a character in the corpus's ASCII copy.

The rule changes what remains: most first answers in a thread open with a nick, and most short follow-ups do
not. `public sample` shows it for all replies and for those kept (`all_...`, `kept_...`: the median of words,
the share of one-word replies, the share of first answers). `pairs merge` prints the median of words of
either side of the public pairs (`public_words_human`, `public_words_model`): a gap there is what a picker
could learn instead of tone.

When more than a third of the model's replies would be left out, `public generate` ends with the warning
`many_left_out`: look at the card (`card.py`) before anything is trained. The replies stay in the file as they
came. In a run `train` follows at once, so `train` refuses them (see Training).

Beside the replies, `setup.json` holds the card, `think` and the options they were asked for with. Once one of them is
other than now, or the file is gone, nothing is added to those replies and no run trains on them
(`replies_of_another_preset`): **after a change of the card, move the folder with the model's digest away.**
`public check --replies FOLDER --preset DATASET/preset.json` says whether they are still good; the mind's
`turing picker prepare` asks it.

With `--digest`, as a run's plan has it, `public generate` refuses to ask when the live model's tag has other weights by
now (`live_model_changed`): `train` reads the replies of the ones the plan was made with. Prepare the run again then, or
under a new id once it has begun: a begun run stays with the weights it was prepared for.

## The training set

`pairs merge` writes `train.jsonl` and `holdouts.jsonl` together, once, and never over a file. The rows
have the shape of the mind's export.

- `train.jsonl`: the export's `train` pairs and the public ones. The owner's lines are at most a quarter of
  the human side.
- `holdouts.jsonl`: everything held out, the export's `gate_only` pairs among it. **Nothing may train on
  it.** Its sha256 (in the `done` event) is `public` in the trained model's `version.json`, that of the export's
  `manifest.json` is `trained_on`, and the file must stay as it is until the gate has read it.

The gate takes at least 200 held-out public pairs; `public sample` and `pairs merge` print the count
and warn below that (`few_holdout_pairs`). `pairs check` says whether `train` would take the same files, and writes
nothing.

## Training

`train` merges the pairs into the `--out` folder, then trains DeBERTa-v3-base (MIT) with one number as its
answer: the higher, the more human. The loss is Bradley-Terry's on each pair, times its weight. The model reads
`[channel] line | line` and the reply, 192 tokens in all. The newest line is the one that is answered, so of a longer
pair the older lines go first, each of them whole and the oldest before the others. A newest line that is too long alone
is cut at its front, so its end always stays, and a reply only when it would leave less than 16 tokens of that line. The
channel tag stays, and no mask is cut in two. **Replies that are compared are read after the same lines**: those the
longest of them leaves room for, or a few tokens more would cost a draft a whole line. That holds for the two sides of
a pair with one context and for the drafts of a request (`score.fit` is one for `train`, `finish` and `serve`); a pair of
lines from two conversations has two contexts. The `loaded` event's `cut_share` says how many of the sides it trains
on were shortened.

- **It does not start when the gate could not pass or the replies are odd**: with fewer than 200 held-out public pairs, or
  more than a third of the model's replies left out. The code has the numbers (`few_holdout_pairs_120_of_200`,
  `many_left_out_4012_of_10000`), nothing is written, and the run's id can be prepared again.
- **It trains on `train.jsonl` only.** A file named `holdouts.jsonl`, a row marked as held out or an id that is in
  `holdouts.jsonl` too, and it refuses (`training_on_holdouts`). After each epoch it scores the held-out rows for the
  log (`auc_<split>`); nothing is chosen by that, and the last weights are the ones kept.
- The base model comes from `fetch.checked_model()` and is trained in 32 bits under bf16 autocast: its file has 16, and
  a step of 2e-5 would be lost in them.
- Every ten minutes it saves a checkpoint (about 2 GB, one at a time) in `trained.part/`. Started again with the
  same inputs it goes on from there; a finished `trained/` of the same inputs is kept.
- **A run that was stopped keeps the set it merged.** Another go asks again for the replies that failed, and
  one that comes then does not count: with `train.jsonl` and `holdouts.jsonl` in `--out`, `train` does not merge again
  (`merged_before`). `merged.json` beside them has the seed and the sha256 of the export's manifest, of the contexts
  and of both files. `train` refuses when the seed, the manifest or the contexts are others
  (`merged_from_other_inputs`), when one of the files was changed (`merged_set_changed`), and when there is a set without
  that record (`output_exists`). A merge that was stopped between its files is made again.
- It ends with `oom` when the GPU is full and with `nan_loss` when the loss is no number any more.

`trained/version.json` names what it was trained on, as the gate wants it: `trained_on` (the sha256 of the export's
`manifest.json`) and `public` (that of `holdouts.jsonl`).

`finish` turns `trained/` into `onnx/`, the folder that gets installed: `model.int8.onnx`, `tokenizer.json` and
`version.json` with the model's sha256. The ONNX model must give torch's scores before its weights are rounded to 8 bits
(`export_differs`); how far the rounding moves them is printed (`int8_diff_max`), and whether that is good enough is
the gate's to say. Then it scores `holdouts.jsonl` and the judges' lines into `scores.jsonl`, in the format of
`leeroy_mind/turing/pickergate.py`, whose first line also holds the time 300 requests of three drafts took on two
threads.

## Serving

The mind starts `serve` and asks it over its pipes, one JSON object a line (`serve.py`). It runs on the CPU only and
sees no GPU. The drafts are read after the same lines, but each is scored on its own: an 8-bit model takes the range of
its numbers from the whole batch, so in one batch a draft's score would depend on the others. Its answers and its log
hold numbers, never a text.

The tokenizer is one for both: `train` turns the base model's `spm.model` into the `tokenizer.json` it then trains
with, and `serve` loads that file.

## The bench

`bench` times the requests the live model was really sent, once with one draft and once with three at
the same time, and writes `bench.json`. Bar B1 is passed when three drafts add at most 1 s at the median,
and at most 1.5 s at p90 if the wait for the others ends 1.5 s after the first.

**The command ends with `done` when the bar is missed, a request failed or time ran out, and the run trains on: only a
bench that passed has `passed` in its metrics.** In `bench.json` it is false when the bar was missed and null when
nobody can say:

- A request that fails (`failed`) has no time. Its turn is left out, the rest is timed, and `passed` stays null.
- An answer without a word in it is no fast one: its turn is left out too (`empty`, counted by draft). With more than 2%
  of all drafts empty nothing was measured, and the times are null as well.
- After 25 minutes it stops: a request may take a minute to fail, and a run ends the phase after 40. The turns there were
  are timed, `requests` is below four for each prompt, and `passed` stays null.

When more than 20% of the requests fail, or 20 in a row, the live model is not answering. The command then ends with 1 and
`live_model_not_answering`, since `public generate` would ask the same model. A list under 100 prompts is
refused (`few_prompts`). An earlier `bench.json` is gone as soon as the command starts, so it never stands for a
bench that could not run.

## Data

Nothing here is committed: corpora, contexts, replies and models live in `F:/leeroy-train`, the merged set
beside the export in the ignored `picker-data/`. Every command, `fetch` too, refuses to write into a git
checkout anywhere else. Whoever loads the base model takes its folder from `fetch.checked_model()`, which
checks every file against its pin and refuses one that has none. `fetch --model` also writes
`deberta-v3-base/<revision>.json` beside that folder, the files with their sha256: a GPU run's plan names the model
by it.
