"""What refuses the release of a judged dungeon. Not written yet: it lets everything through."""


class Refused(RuntimeError):
    reasons: list[str] = []


def check_report(repo, run, digest, approvals, build):
    return []


def check_strand(runs):
    return []


def check_numbers(module, series, missing, live):
    return []


def main(argv):
    return 0
