#!/usr/bin/env python3
"""Compiles the dojo's training code for errors only."""
import shutil  # noqa: F401
import sys

FLOORS = {"a DOJO_ switch": 0, "the dojo's playerbots series": 0, "ollama-chat or transmog left out": 0}


def series_files(series):
    return []


def choose(core, entries, series):
    return {name: [] for name in FLOORS}


def problems(core, entries, chosen):
    return ["not written yet"]


def main(argv):
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
