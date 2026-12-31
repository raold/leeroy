"""python -m leeroy_picker <command>. What it prints is what a GPU run of the mind takes from a phase
(leeroy_mind/gputrain/procs.py), one JSON line per event on stdout:

    loaded, step, eval   numbers; a warning is an `eval` too, whose key begins with "few" or "many"
    done                 `outputs`, the sha256 of each file, and `metrics`, the numbers of every `eval`
    error                `code`

Never a text or a name; what a library prints goes to stderr. It ends with 0 (done), 1 (failed) or 2
(refused). `serve` is no phase: it answers the mind (serve.py)."""
import argparse
import contextlib
import json
import sys
from pathlib import Path

from . import bench, corpora, fetch, onnx_export, pairs, public, score, serve, train
from .files import Failed, Refused, sha256, write_new
from .ollama import URL


def _read_preset(path: Path) -> dict:
    preset = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(preset, dict) or not {"model", "think", "options"} <= set(preset):
        raise Refused("preset_incomplete")
    return preset


def _fetch(args, emit) -> dict:
    if args.model:
        fetch.fetch_model(args.models)
        emit({"type": "eval", "model_files": len(fetch.MODEL_FILES)})
        return {}
    chosen = [c for c in corpora.load_registry() if (c.name == args.corpus if args.corpus else c.enabled)]
    if not chosen:
        raise Refused("no_such_corpus")
    for corpus in chosen:
        emit({"type": "eval", f"{corpus.name}_files": len(fetch.fetch(corpus, args.corpora))})
    return {}


def _sample(args, emit) -> dict:
    registry = corpora.load_registry()
    enabled = [c for c in registry if c.enabled]
    n = args.n or max((c.contexts for c in enabled), default=0)
    twitch = next((c.share_max for c in registry if c.name == public.TWITCH), 0.20)
    contexts = public.sample([public.read_talk(c, args.corpora) for c in enabled], n=n, seed=args.seed,
                             twitch_share_max=twitch, emit=emit)
    write_new({args.out: public.contexts_file(contexts)})
    return {"contexts.jsonl": sha256(args.out)}


def _generate(args, emit) -> dict:
    contexts, preset = public.read_contexts(args.contexts), _read_preset(args.preset)
    replies = public.generate(contexts, ollama=args.ollama, model=preset["model"], preset=preset, out=args.out,
                              slots=args.slots, digest=args.digest, emit=emit)
    return {"model": replies.parent.name, "replies.jsonl": sha256(replies)}


def _check_replies(args, emit) -> dict:
    public.check_replies(args.replies, _read_preset(args.preset))
    return {}


def _bench(args, emit) -> dict:
    bench.forget(args.out)
    preset = _read_preset(args.preset or args.prompts.with_name("preset.json"))
    bench.run(args.prompts, ollama=args.ollama, model=preset["model"], n=args.n, tail_ms=args.tail_ms, out=args.out,
              emit=emit, think=preset["think"])
    return {"bench.json": sha256(args.out)}


def _merge(args, emit) -> dict:
    train, holdouts = pairs.merge(
        args.local, args.public_replies, args.contexts, his_share_max=args.his_share_max,
        twitch_share_max=args.twitch_share_max, seed=args.seed, out=args.out, emit=emit)
    return {p.name: sha256(p) for p in (train, holdouts, args.local.with_name("manifest.json"))}


def _check(args, emit) -> dict:
    pairs.check(args.local, args.public_replies, args.contexts, seed=args.seed, emit=emit)
    return {}


def _train(args, emit) -> dict:
    base, manifest = fetch.checked_model(args.models), args.local.with_name("manifest.json")
    learned, held = pairs.merge_once(args.local, args.public_replies, args.contexts, seed=args.seed, out=args.out,
                                     emit=emit)
    out = train.train(train.Config(), base=base, train=learned, holdouts=held, out=args.out / "trained", emit=emit,
                      manifest=manifest)
    return {p.name: sha256(p) for p in (learned, held, out / train.WEIGHTS, out / score.VERSION)}


def _finish(args, emit) -> dict:
    model = onnx_export.export(args.run_dir / "trained", args.run_dir / "onnx", emit=emit)
    scores = score.score_file(model, args.run_dir / "holdouts.jsonl", args.run_dir / "scores.jsonl", threads=args.threads,
                              judged=args.judged, manifest=args.manifest, emit=emit)
    return {p.name: sha256(p) for p in (model / score.MODEL, model / score.VERSION, scores)}


def _serve(args, emit) -> None:
    serve.main(args.model, args.threads)


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="leeroy_picker", description="The reply picker's data and model.")
    sub = top.add_subparsers(required=True, metavar="command")

    def command(where, name, run, text):
        p = where.add_parser(name, help=text, description=text)
        p.set_defaults(run=run)
        return p
    p = command(sub, "fetch", _fetch, "download the enabled corpora, one of them, or the base model")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--corpus", metavar="NAME")
    which.add_argument("--model", action="store_true")
    p.add_argument("--corpora", type=Path, default=fetch.CORPORA)
    p.add_argument("--models", type=Path, default=fetch.MODELS)

    groups = sub.add_parser("public", help="contexts from the public corpora, and the live model's replies"
                            ).add_subparsers(required=True, metavar="action")
    p = command(groups, "sample", _sample, "draw the contexts from the fetched corpora")
    p.add_argument("--out", type=Path, required=True, help="a new file")
    p.add_argument("--n", type=int, help="how many (default: the registry's `contexts`)")
    p.add_argument("--seed", default="picker")
    p.add_argument("--corpora", type=Path, default=fetch.CORPORA)
    p = command(groups, "generate", _generate, "ask the live model for its reply to each context (needs a go)")
    p.add_argument("--contexts", type=Path, required=True)
    p.add_argument("--preset", type=Path, required=True, help="an export's preset.json: the model and how it is asked")
    p.add_argument("--out", type=Path, required=True, help="a folder; replies go below it by the model's digest")
    p.add_argument("--ollama", default=URL)
    p.add_argument("--slots", type=int, default=4)
    p.add_argument("--digest", metavar="HEX", help="refuse when the preset's model has other weights than these")
    p = command(groups, "check", _check_replies,
                "whether replies were asked for as `generate` would ask now; asks no model, writes nothing")
    p.add_argument("--replies", type=Path, required=True, help="one model's folder below the --out of `generate`")
    p.add_argument("--preset", type=Path, required=True, help="an export's preset.json")

    p = command(sub, "bench", _bench, "time one draft against several on the live model (needs a go)")
    p.add_argument("--prompts", type=Path, required=True, help="an export's bench_prompts.jsonl")
    p.add_argument("--preset", type=Path, help="default: preset.json beside the prompts")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--ollama", default=URL)
    p.add_argument("--n", type=int, default=3)
    p.add_argument("--tail-ms", type=int, default=1500)

    groups = sub.add_parser("pairs", help="the training set").add_subparsers(required=True, metavar="action")
    p = command(groups, "merge", _merge, "the local and the public pairs into train.jsonl and holdouts.jsonl")

    def merged(p):
        p.add_argument("--local", type=Path, required=True, help="an export's pairs_local.jsonl")
        p.add_argument("--public-replies", type=Path, required=True, help="replies.jsonl of one model")
        p.add_argument("--contexts", type=Path, required=True)
        p.add_argument("--seed", default="picker")
    merged(p)
    p.add_argument("--out", type=Path, help="a folder (default: that of --local)")
    p.add_argument("--his-share-max", type=float, default=0.25)
    p.add_argument("--twitch-share-max", type=float, default=0.20)
    merged(command(groups, "check", _check, "whether `train` would take these files; writes nothing"))

    p = command(sub, "train", _train, "merge the pairs and train on them (on the GPU: needs a go)")
    merged(p)
    p.add_argument("--models", type=Path, default=fetch.MODELS)
    p.add_argument("--out", type=Path, required=True, help="a folder: the merged set and trained/ go into it")
    p = command(sub, "finish", _finish, "what `train` left: export it into onnx/ and score what was held out")
    p.add_argument("--run", dest="run_dir", metavar="DIR", type=Path, required=True, help="the --out of `train`")
    p.add_argument("--manifest", type=Path, required=True, help="the export's manifest.json")
    p.add_argument("--judged", type=Path, help="the judges' lines the mind wrote (`turing picker prepare`)")
    p.add_argument("--threads", type=int, default=2, help="as `serve` will have: the wait is measured with them")
    p = command(sub, "serve", _serve, "score drafts for the mind, over stdin and stdout, on the CPU")
    p.add_argument("--model", type=Path, required=True, help="the onnx/ folder")
    p.add_argument("--threads", type=int, default=2)
    return top


def main(argv: list[str] | None = None) -> int:
    args, metrics, stdout = parser().parse_args(argv), {}, sys.stdout

    def emit(event: dict) -> None:
        if event["type"] == "eval":
            metrics.update({k: v for k, v in event.items() if k != "type"})
        print(json.dumps(event), file=stdout, flush=True)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            outputs = args.run(args, emit)
        if outputs is not None:
            emit({"type": "done", "outputs": outputs, "metrics": metrics})
    except (Refused, Failed) as exc:
        emit({"type": "error", "code": exc.code})
        return 2 if isinstance(exc, Refused) else 1
    except Exception as exc:    # its message may quote a line: only its kind is printed
        emit({"type": "error", "code": type(exc).__name__.lower()[:40]})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
