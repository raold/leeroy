"""A trained picker as the model the mind's subprocess runs: ONNX, its weight matrices in 8 bits.

torch's older exporter is used (`dynamo=False`): it takes DeBERTa's scripted helper functions and opset 17
as they are, where the newer one needs onnxscript and starts at opset 18. Only the MatMul weights become
8 bits, each column with a scale of its own; the embeddings, which are only looked up, stay as they are."""
import json
import math
import os
import shutil
import warnings
from collections.abc import Callable
from pathlib import Path

from .files import Failed, Refused, check_out, sha256
from .score import MODEL, TOKENIZER, VERSION, Encoder
from .train import encoded_scores, load_model

DIFF_MAX = 0.01     # between torch and the ONNX model before its weights are rounded
# invented, of several lengths: the exporter saw one shape
LINES = ((("anyone up for a run",), "guild", "sure give me a minute"), ((), "whisper", "ok"),
         (("where are you", "still at the bank", "hurry up then"), "dm", "yeah yeah almost there"),
         (("so I took the long way round and got lost twice before the boat even left " * 12,), "discord", "lol same"))


def _known(out: Path, trained: dict) -> bool:
    """Whether `out` holds the whole export of that model."""
    try:
        about = json.loads((out / VERSION).read_text(encoding="utf-8"))
        return ({k: about.get(k) for k in trained} == trained and about.get("sha256") == sha256(out / MODEL))
    except (OSError, ValueError, AttributeError):
        return False


def export(model_dir: Path, out: Path, *, opset: int = 17, emit: Callable[[dict], object] = lambda event: None) -> Path:
    """The new folder `out` with model.int8.onnx, tokenizer.json and the trained version.json, to which it adds
    the sha256 of the model. One that holds this model's export already is returned as it is. Failed
    ("export_differs") when the ONNX model does not give torch's scores."""
    model_dir, out = Path(model_dir), check_out(out)
    about = json.loads((model_dir / VERSION).read_text(encoding="utf-8"))
    if out.exists():
        if not _known(out, about):
            raise Refused("output_exists", out.name)
        emit({"type": "eval", "exported_before": 1})
        return out
    work = out.with_name(out.name + ".part")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        exact = work / "model.onnx"
        _to_onnx(model_dir, exact, opset)
        ids = Encoder(model_dir / TOKENIZER, about["max_len"])(LINES)
        want, plain = encoded_scores(model_dir, LINES), _run(exact, ids)
        if not all(abs(a - b) <= DIFF_MAX for a, b in zip(want, plain, strict=True)):   # as NaN is not
            raise Failed("export_differs")
        new = work / "out"
        new.mkdir()
        _to_int8(exact, new / MODEL)
        moved = [abs(a - b) for a, b in zip(want, _run(new / MODEL, ids), strict=True)]
        if not all(map(math.isfinite, moved)):
            raise Failed("export_differs")
        emit({"type": "eval", "model_mb": round((new / MODEL).stat().st_size / 2 ** 20),
              "int8_diff_max": round(max(moved), 4)})
        shutil.copyfile(model_dir / TOKENIZER, new / TOKENIZER)
        (new / VERSION).write_text(json.dumps({**about, "opset": opset, "sha256": sha256(new / MODEL)}, indent=1) + "\n",
                                   encoding="utf-8")
        os.replace(new, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def _to_onnx(model_dir: Path, path: Path, opset: int) -> None:
    model = load_model(model_dir).eval()
    import torch

    class Scores(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.model = model

        def forward(self, input_ids, attention_mask):
            return self.model(input_ids=input_ids, attention_mask=attention_mask).logits[:, 0]
    example = torch.ones((2, 16), dtype=torch.long)
    axes = {"input_ids": {0: "lines", 1: "tokens"}, "attention_mask": {0: "lines", 1: "tokens"}, "score": {0: "lines"}}
    with warnings.catch_warnings(), torch.inference_mode():
        warnings.simplefilter("ignore")     # that this exporter is the older one
        torch.onnx.export(Scores().eval(), (example, example), str(path), dynamo=False, opset_version=opset,
                          input_names=["input_ids", "attention_mask"], output_names=["score"], dynamic_axes=axes)


def _to_int8(exact: Path, path: Path) -> None:
    from onnxruntime.quantization import QuantType, quantize_dynamic
    quantize_dynamic(exact, path, op_types_to_quantize=["MatMul"], per_channel=True, weight_type=QuantType.QInt8)


def _run(path: Path, ids: list[list[int]]) -> list[float]:
    import numpy
    import onnxruntime
    session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    rows = [numpy.array([i], dtype=numpy.int64) for i in ids]
    return [float(session.run(None, {"input_ids": r, "attention_mask": numpy.ones_like(r)})[0][0]) for r in rows]
