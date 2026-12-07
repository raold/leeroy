"""His close circle (talk/circle.py): the cast members he talks to privately the most. Invented
data: TEST_CAST 101-105, his guid 1."""
from conftest import seed_test_cast
from leeroy_mind.protocol import Chat
from leeroy_mind.talk.circle import CIRCLE_N, close_circle

HUMAN = 1
T = 1_800_000_000.0
DAY = 86400.0


def whisper(store, ts, sender, to, text="hey"):
    origin = "human" if sender == HUMAN else "mind"
    store.insert_chat_line(Chat(0, "whisper", sender, f"M{sender}", to, text, 0, 0),
                           session_id=None, origin=origin, ts=ts)


def dm(store, ts, channel, author, *, deleted=None):
    with store.transaction():
        store.conn.execute("INSERT INTO discord_message(channel, author, origin, text, ts, deleted) "
                           "VALUES (?,?,?,?,?,?)", (channel, author,
                                                    "human" if author == HUMAN else "mind",
                                                    "hello", ts, deleted))


def affinity(store, member, value):
    with store.transaction():
        store.conn.execute("INSERT INTO relationship(a, b, affinity) VALUES (?,?,?)",
                           (member, HUMAN, value))


def test_circle_n_is_eight():
    assert CIRCLE_N == 8


def test_close_circle_ranks_by_his_private_lines_then_affinity(store):
    seed_test_cast(store)
    whisper(store, T - 3600, HUMAN, 103)
    whisper(store, T - 1800, HUMAN, 103)
    dm(store, T - 600, "dm:103", HUMAN)
    whisper(store, T - 600, 102, HUMAN)            # her line to him is not his
    for _ in range(3):
        whisper(store, T - 20 * DAY, HUMAN, 102)   # older than 14 days
    dm(store, T - 300, "dm:102", HUMAN, deleted=T - 200)
    whisper(store, T - 100, HUMAN, 999)            # not a cast member
    affinity(store, 101, 0.6)
    affinity(store, 104, 0.4)
    affinity(store, 103, 0.2)
    assert close_circle(store.conn, human=HUMAN, n=2, now=T) == (103, 101)
    assert close_circle(store.conn, human=HUMAN, n=8, now=T) == (103, 101, 104, 102, 105)
    # 102 and 103 tie on his lines over 30 days: her affinity decides
    assert close_circle(store.conn, human=HUMAN, n=2, now=T, days=30) == (103, 102)
    assert close_circle(store.conn, human=HUMAN, n=0, now=T) == ()


def test_his_lines_after_now_do_not_count(store):
    seed_test_cast(store)
    whisper(store, T + 60, HUMAN, 105)
    dm(store, T + 60, "dm:105", HUMAN)
    assert close_circle(store.conn, human=HUMAN, n=1, now=T) == (101,)  # all tie: by guid
