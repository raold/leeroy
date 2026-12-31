#!/usr/bin/env python3
"""Says on an issue that main is not proven: a pull request may skip suites, so only the full ci run on main shows that
a state of main passes all of them.

    main_red.py failed    a job of this run did not pass; NEEDS holds the jobs' results
    main_red.py stale     a person cancelled this run: reports when main's newest finished run is older than a day"""
from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
import sys

LABEL = "main-red"
DAY = timedelta(hours=24)


def failed(needs: dict, sha: str, url: str) -> str:
    jobs = ", ".join(f"{name} {job['result']}" for name, job in needs.items() if job["result"] != "success")
    return (f"On {sha}: {jobs}. {url}\n\nIf the pull request behind this commit skipped the suite that failed, add the "
            "path that broke it to that suite in `scripts/ci/suites.py`.")


def stale(runs: list[dict], now: datetime) -> str | None:
    """`runs`: the completed ones on main, newest first. One with a timeout counts as cancelled, so as unfinished."""
    last = next((r for r in runs if r["conclusion"] in ("success", "failure") and r["event"] != "pull_request"), None)
    if last is None:
        why = f"None of main's last {len(runs)} completed ci runs got to its end."
    elif now - datetime.fromisoformat(last["created_at"]) > DAY:
        why = f"Main's newest ci run that got to its end is from {last['created_at']}: {last['html_url']}"
    else:
        return None
    return (f"{why}\n\nThe later ones were cancelled, so a suite that pull requests skip can be red on main unseen. "
            "Let the next run on main finish.")


def report(text: str, gh) -> None:
    gh("label", "create", LABEL, "--color", "B60205", "--description", "main has no green full ci run", "--force")
    issue = gh("issue", "list", "--label", LABEL, "--state", "open", "--json", "number", "--jq", ".[0].number").strip()
    if issue:
        gh("issue", "comment", issue, "--body", text)
    else:
        gh("issue", "create", "--label", LABEL, "--title", "The full ci run on main failed or did not finish", "--body",
           text)


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


def main(argv: list[str]) -> int:
    env = os.environ
    if argv == ["failed"]:
        text = failed(json.loads(env["NEEDS"]), env["GITHUB_SHA"], env["RUN_URL"])
    elif argv == ["stale"]:
        runs = _gh("api", f"repos/{env['GITHUB_REPOSITORY']}/actions/workflows/ci.yml/runs"
                          "?branch=main&status=completed&per_page=100")
        text = stale(json.loads(runs)["workflow_runs"], datetime.now(timezone.utc))
    else:
        print(__doc__)
        return 2
    if text:
        print(text)
        report(text, _gh)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
