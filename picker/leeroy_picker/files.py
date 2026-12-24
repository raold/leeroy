import os


class Refused(ValueError):
    pass


def write_new(files):
    for path, raw in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
