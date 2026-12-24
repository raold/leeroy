from pathlib import Path


def merge(local, public_replies, contexts, *, his_share_max=0.25, twitch_share_max=0.20, seed, out=None, emit=None):
    folder = Path(out or Path(local).parent)
    folder.mkdir(parents=True, exist_ok=True)
    train, holdouts = folder / "train.jsonl", folder / "holdouts.jsonl"
    train.write_bytes(Path(local).read_bytes())
    holdouts.write_bytes(b"")
    return train, holdouts
