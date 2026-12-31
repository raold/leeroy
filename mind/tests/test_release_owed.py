"""What a release of the judged dungeon asks the installed mind before it stops it (scripts/release_checks/machine.py's
OWED): the owner's messages that a member still owes an answer. Invented lines only."""
import json
from pathlib import Path
import subprocess
import sys

from conftest import HUMAN, seed_test_cast
from leeroy_mind.discord import store as dstore
from leeroy_mind.talk import owed
from test_owed import _his, _theirs

MIND = Path(__file__).resolve().parents[1]
NOW, HOUR = 1_800_000_000.0, 3600.0
sys.path.insert(0, str(MIND.parent / "scripts"))
from release_checks import machine  # noqa: E402


def ask(store):
    """The question as the release puts it: a program on stdin, and nothing on its command line that names it."""
    assert hasattr(machine, "OWED"), "a release asks for the newest message alone"
    store.conn.commit()
    path = Path(store.conn.execute("PRAGMA database_list").fetchone()[2])
    asked = subprocess.run([sys.executable, "-", str(MIND), str(path.parent), str(NOW)], input=machine.OWED, text=True,
                           capture_output=True, encoding="utf-8", timeout=60)
    assert asked.returncode == 0, asked.stderr[-2000:]
    return json.loads(asked.stdout.splitlines()[-1])


def post(store, channel, ago, author=HUMAN, reply_to=None):
    return dstore.post(store, channel=channel, author=author, origin="human" if author == HUMAN else "mind",
                       text="a made-up line", now=NOW - ago, reply_to=reply_to)


def ready(store):
    seed_test_cast(store)
    store.set_meta("human_guid", str(HUMAN))


def test_every_message_of_the_last_day_counts_and_not_the_newest_alone(store):
    ready(store)
    post(store, "dm:104", 20 * HOUR)
    post(store, "general", HOUR)
    _his(store, "still there?", NOW - 3 * HOUR, channel="whisper", to_guid=103)
    newest = post(store, "dm:105", 0.5 * HOUR)
    post(store, "dm:105", 0.4 * HOUR, author=105, reply_to=newest)
    assert ask(store) == {"discord_dm": 1, "discord_channel": 1, "whisper": 1}


def test_an_answer_that_came_late_is_one(store):
    """Health counts it as a miss for a day, and nobody owes it any more."""
    ready(store)
    dm, line = post(store, "dm:104", 9 * HOUR), post(store, "general", 5 * HOUR)
    post(store, "dm:104", 2 * HOUR, author=104, reply_to=dm)
    post(store, "general", 2 * HOUR, author=101, reply_to=line)
    _his(store, "you around?", NOW - 9 * HOUR, channel="whisper", to_guid=102)
    _theirs(store, 102, "yep", NOW - 2 * HOUR, channel="whisper", to_guid=HUMAN)
    assert ask(store) == {}


def test_what_the_mind_itself_has_given_up_waits_for_nobody(store):
    ready(store)
    _his(store, "good night all", NOW - 2 * HOUR)  # a line in a game channel ends with his logout
    post(store, "general", owed.CHANNEL_MAX_S + 60)
    post(store, "dm:104", 25 * HOUR)
    assert ask(store) == {}


def test_what_is_not_due_yet_waits_for_nobody_either(store):
    ready(store)
    _his(store, "you around?", NOW - 400, channel="whisper", to_guid=102)
    post(store, "dm:104", HOUR)
    assert ask(store) == {"whisper": 1, "discord_dm": 1}
    store.set_meta("life:availability", "6")
    store.set_meta("life:away:104", f"{NOW - 2 * HOUR},{NOW + HOUR}")
    assert ask(store) == {}


def test_her_line_in_their_dm_answers_a_whisper_that_was_carried_there(store):
    ready(store)
    store.set_meta("life:availability", "6")
    _his(store, "you around?", NOW - 5 * HOUR, channel="whisper", to_guid=102)
    assert ask(store) == {"whisper": 1}
    _theirs(store, 102, "yep", NOW - 4 * HOUR, channel="dm:102", to_guid=HUMAN)
    assert ask(store) == {}


def test_a_mind_that_knows_no_human_owes_nothing(store):
    seed_test_cast(store)
    post(store, "dm:104", HOUR)
    assert ask(store) == {}
