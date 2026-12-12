"""The nightly play panel (turing/play.py): invented pulls, tracks and logins only. His guid is 1, the
bots 101 and up; positions are 0.1 yd, one sample a second."""
import json
import math
import random

import pytest

from conftest import seed_test_cast
from leeroy_mind.turing.panel import Metric
from leeroy_mind.turing.play import NAMES, play_panel

HUMAN = 1
DAY = 86400.0
END = 1_800_000_000.0
START = END - 14 * DAY
PULL_MS = int((END - DAY) * 1000)
_serial = [0]


def pull(store, tracks, *, context="603:1:1", kind="his", seconds=30):
    """tracks: {guid: [(x, y, hp), ...]} one sample a second from second 1."""
    _serial[0] += 1
    pid = f"{PULL_MS}-{_serial[0]}"
    with store.transaction():
        store.conn.execute(
            "INSERT INTO tg_pull(id,context,map,instance_id,boss_id,difficulty,size,outcome,start_ms,end_ms,"
            "members,assisted,boss_entry,upd_mean_ms,kind,complete,scoreable,received) "
            "VALUES (?,?,0,0,0,0,10,'killed',?,?,?,0,1,0,?,1,1,0)",
            (pid, context, PULL_MS, PULL_MS + seconds * 1000, len(tracks), kind))
        store.conn.execute("INSERT INTO tg_track(pull,who,entry,data) VALUES (?,0,1,'{}')", (pid,))
        for who, pts in tracks.items():
            data = {"at_s": list(range(1, len(pts) + 1)), "xs": [p[0] for p in pts],
                    "ys": [p[1] for p in pts], "hp": [p[2] if len(p) > 2 else 100 for p in pts]}
            store.conn.execute("INSERT INTO tg_track(pull,who,entry,data) VALUES (?,?,0,?)",
                               (pid, who, json.dumps(data)))
    return pid


def still(x, y, n=1, hp=100):
    return [(x, y, hp)] * n


def panel(store, **kw):
    return play_panel(store.conn, human=HUMAN, start=kw.get("start", START), end=kw.get("end", END), seed="s")


def test_every_metric_on_an_empty_database(store):
    m = panel(store)
    assert tuple(m) == NAMES and all(isinstance(v, Metric) for v in m.values())
    assert m["play.exact_spot_bots"] == Metric(None, 0) and m["play.herd_ratio"].value is None


def test_exact_spot_counts_alive_members_only(store):
    # two alive bots share a point; a dead bot lies on the lone third bot's point
    pull(store, {101: still(0, 0), 102: still(0, 0), 103: still(500, 500), 104: still(500, 500, hp=0),
                 105: still(900, 900)})
    m = panel(store)
    assert m["play.exact_spot_bots"].value == pytest.approx(0.5)
    assert m["play.exact_spot_bots"].n == 4


def test_his_own_share_is_read_apart(store):
    pull(store, {HUMAN: still(300, 300), 101: still(0, 0), 102: still(0, 0)})
    m = panel(store)
    assert m["play.exact_spot_his"] == Metric(0.0, 1) and m["play.exact_spot_bots"].value == 1.0


def test_crowd3_within_one_yard(store):
    # 4 bots within 0.9 yd of each other, one bot 1.5 yd away (2 yd would count it), one second
    pull(store, {101: still(0, 0), 102: still(5, 0), 103: still(0, 5), 104: still(6, 6), 105: still(0, -15)})
    m = panel(store)
    assert m["play.crowd3_bots"].value == pytest.approx(0.8) and m["play.crowd3_bots"].n == 5


def test_excluded_contexts_and_teleports_are_skipped(store):
    pull(store, {101: still(0, 0), 102: still(0, 0)})
    baseline = panel(store)["play.exact_spot_bots"].n
    pull(store, {101: still(0, 0), 102: still(0, 0)}, context="616:1:1")
    pull(store, {101: still(0, 0), 102: still(0, 0)}, context="631:2:1")
    pull(store, {101: still(0, 0), 102: still(0, 0)}, context="724:6:1")
    pull(store, {101: still(0, 0), 102: still(0, 0)}, kind="offline")
    assert panel(store)["play.exact_spot_bots"].n == baseline == 2
    # a 40 yd jump in one second is no running step
    pull(store, {HUMAN: [(0, 0), (400, 0), (800, 0)], 101: [(0, 0), (500, 0), (1000, 0)]})
    m = panel(store)
    assert m["play.heading_bots"].n == 0 and m["play.heading_his"].n == 0


def test_a_short_pull_and_an_old_pull_are_skipped(store):
    pull(store, {101: still(0, 0, 3), 102: still(0, 0, 3)}, seconds=3)
    assert panel(store)["play.exact_spot_bots"].n == 0
    pull(store, {101: still(0, 0), 102: still(0, 0)})
    assert panel(store, start=END, end=END + 20 * DAY)["play.exact_spot_bots"].n == 0
    assert panel(store, start=END - 100, end=END + 100)["play.exact_spot_bots"].n == 2  # 14 days are read


def run(x0, y0, turn, n=20, speed=50):
    """A path at `speed` units a second turning `turn` degrees a second."""
    x, y, a, out = float(x0), float(y0), 0.0, []
    for _ in range(n):
        out.append((round(x), round(y)))
        x += speed * math.cos(math.radians(a))
        y += speed * math.sin(math.radians(a))
        a += turn
    return out


def test_heading_straight_run_is_zero_and_a_circle_is_not(store):
    pull(store, {101: run(0, 0, 0)})
    m = panel(store)
    assert m["play.heading_bots"].value == pytest.approx(0.0, abs=0.5) and m["play.heading_bots"].n == 18
    pull(store, {102: run(0, 0, 20)})
    m = panel(store)
    assert m["play.heading_bots"].n == 36  # the straight run's 18 and the circle's 18
    store.conn.execute("DELETE FROM tg_track")
    store.conn.execute("DELETE FROM tg_pull")
    pull(store, {102: run(0, 0, 20)})
    assert panel(store)["play.heading_bots"].value == pytest.approx(20.0, abs=2.0)


def test_walking_and_standing_make_no_heading(store):
    pull(store, {101: run(0, 0, 90, speed=20), 102: still(0, 0, 20)})
    assert panel(store)["play.heading_bots"].n == 0


def bots_moving(store, starters, *, n=12, pulls=1):
    """Bots 101..: each stands then walks 3 yd a second from its own start second; `starters` is a list
    of start seconds per bot."""
    for _ in range(pulls):
        tracks = {}
        for i, s in enumerate(starters(), 101):
            pts, x = [], 0
            for t in range(1, n * 10 + 1):
                if t >= s and (t - s) % 20 < 10:
                    x += 30
                pts.append((x, 0))
            tracks[i] = pts
        pull(store, tracks)


def test_herd_ratio_near_one_for_independent_and_high_for_lockstep(tmp_path, clock):
    from dbtemplate import open_migrated
    from leeroy_mind.storage.store import Store

    def fresh(name):
        return Store(open_migrated(tmp_path / name), clock=clock)

    lock, indep = fresh("a.db"), fresh("b.db")
    rng = random.Random(7)
    bots_moving(lock, lambda: [5] * 12, pulls=2)
    bots_moving(indep, lambda: [rng.randrange(2, 100) for _ in range(12)], pulls=8)
    lockstep, independent = panel(lock), panel(indep)
    assert lockstep["play.herd_ratio"].value > 2
    assert 0.8 <= independent["play.herd_ratio"].value <= 1.25, independent["play.herd_ratio"]
    assert lockstep["play.herd_observed"].value > lockstep["play.herd_null"].value
    again = panel(indep)
    assert again["play.herd_null"] == independent["play.herd_null"]  # seeded
    lock.close(); indep.close()


def login(store, guid, ts, kind="login"):
    store.conn.execute("INSERT INTO game_event(ts,type,guid,payload) VALUES (?,?,?,'{}')", (ts, kind, guid))


def test_online_fraction_from_logins_and_logouts(store):
    seed_test_cast(store)  # 101-105, all offline now
    store.conn.execute("UPDATE cast_member SET online=0")
    store.conn.execute("DELETE FROM cast_member WHERE guid>102")
    store.conn.execute("UPDATE cast_member SET online=1 WHERE guid=101")
    # window of 4 hourly samples ending at END: 101 logged in 2.5 h ago and was out before, 102 never moved
    # (offline now, no events), so 101 is on for 3 of the 4 samples and 102 for none: 3 of 8
    end, start = END, END - 3 * 3600
    login(store, 101, end - 2.5 * 3600)
    got = panel(store, start=start, end=end)["play.online_fraction"]
    assert got.value == pytest.approx(3 / 8) and got.n == 8
    store.conn.execute("UPDATE cast_member SET online=1 WHERE guid=102")
    login(store, 102, end - 0.5 * 3600, "logout")  # 102 was on until half an hour ago: 3 of 4 samples
    got = panel(store, start=start, end=end)["play.online_fraction"]
    assert got.value == pytest.approx(6 / 8) and got.n == 8


def test_emote_rates(store):
    """Native emotes as the app stores them (insert_game_event); the mind's own are via_bridge echoes the
    app does not store, so they never reach the count."""
    from leeroy_mind.protocol import TextEmote
    seed_test_cast(store)
    for guid in (101, 101, 102, HUMAN):
        store.insert_game_event(TextEmote(0, guid, "dance", 0), session_id=None, ts=END - 3600)
    store.insert_game_event(TextEmote(0, 103, "dance", 0), session_id=None, ts=START - 1)
    m = panel(store)
    assert m["play.emote_rate_bots_native"].n == 3
    assert m["play.emote_rate_bots_native"].value == pytest.approx(3 / 5 / 14)
    assert m["play.emote_rate_his"].value == pytest.approx(1 / 14)
def test_online_state_comes_from_the_last_event_before_the_window(store):
    seed_test_cast(store)
    store.conn.execute("DELETE FROM cast_member WHERE guid>101")
    window = {"start": END - 3 * 3600, "end": END}
    # offline now, but logged in 5 days ago and silent since: on the whole window
    login(store, 101, END - 5 * DAY)
    got = panel(store, **window)["play.online_fraction"]
    assert got.value == 1.0 and got.n == 4
    # online now, but logged out 5 days ago and silent since: off the whole window
    store.conn.execute("DELETE FROM game_event")
    store.conn.execute("UPDATE cast_member SET online=1 WHERE guid=101")
    login(store, 101, END - 5 * DAY, "logout")
    assert panel(store, **window)["play.online_fraction"].value == 0.0


def test_a_jump_onto_a_members_exact_spot_is_not_counted(store):
    # 102 teleports 40 yd onto 101 in second 2: that second is no position of 102
    pull(store, {101: still(0, 0, 2), 102: [(400, 0), (0, 0)]})
    m = panel(store)["play.exact_spot_bots"]
    assert (m.value, m.n) == (0.0, 3)


def test_a_jump_into_a_crowd_is_not_counted(store):
    pull(store, {101: still(0, 0, 2), 103: still(2, 0, 2), 104: still(0, 2, 2), 102: [(400, 0), (3, 3)]})
    m = panel(store)["play.crowd3_bots"]
    assert (m.value, m.n) == (0.0, 7)


def test_a_sample_that_is_not_a_number_is_skipped(store):
    pull(store, {101: still(0, 0, 3), 102: [(0, 0, 100), (None, 0, 100), (0, 0, "x"), (0, 0, 100)]})
    m = panel(store)["play.exact_spot_bots"]
    assert (m.value, m.n) == (pytest.approx(2 / 5), 5)  # 102 has two usable seconds, only the first shared


def test_steps_just_over_and_under_a_yard_a_second(store):
    def herd(step):
        return {i: [(0, 0)] * 4 + [(step * k, 0) for k in range(1, 9)] for i in (101, 102, 103)}
    pull(store, herd(11))
    assert panel(store)["play.herd_observed"].n == 3  # all three start at once at 1.1 yd/s
    store.conn.execute("DELETE FROM tg_track")
    store.conn.execute("DELETE FROM tg_pull")
    pull(store, herd(9))
    assert panel(store)["play.herd_observed"].n == 0  # 0.9 yd/s is not moving


def test_heading_counts_up_to_the_running_ceiling(store):
    pull(store, {101: run(0, 0, 0, speed=70), 102: run(0, 0, 0, speed=90)})
    m = panel(store)["play.heading_bots"]
    assert m.n == 18  # 7 yd/s counts, 9 yd/s is out


def his_tap(tmp_path, speeds, *, mounted=()):
    """His movement tap beside the test's mind.db: one on-foot sample per (ms after the pull start, centi-yd/s), and
    a mounted one per entry of `mounted`."""
    from leeroy_mind.telemetry import movedb
    from leeroy_mind.telemetry.protocol import MOUNTED
    conn = movedb.open_db(movedb.path_for(tmp_path))
    with conn:
        batch = conn.execute("INSERT INTO batch(received,ts,guid,seq,hz,samples,dropped) VALUES (0,0,?,1,10,1,0)",
                             (HUMAN,)).lastrowid
        rows = [(offset, speed, 0) for offset, speed in speeds] + [(o, s, MOUNTED) for o, s in mounted]
        conn.executemany("INSERT INTO sample(batch,t,guid,ct,map,x,y,z,o,f,speed,target,target_entry,spell) "
                         "VALUES (?,?,?,0,603,0,0,0,0,?,?,0,0,0)",
                         [(batch, PULL_MS + offset, HUMAN, flags, speed) for offset, speed, flags in rows])
    conn.close()


def his_dash(step):
    """Him alone, `step` units a second for 4 seconds: one first second, then 3 steps."""
    return {HUMAN: [(step * k, 0) for k in range(4)], 101: still(-900, -900, 4)}


def test_his_aura_run_counts_at_the_speed_his_tap_recorded(store, tmp_path):
    # 33.8 yd/s, as since 2026-12-11: the bots' 30 yd/s cut would make every second of his a teleport
    his_tap(tmp_path, [(1000, 3381)])
    pull(store, {HUMAN: run(0, 0, 10, speed=330), 101: run(5000, 5000, 10, speed=330)})
    m = panel(store)
    assert m["play.exact_spot_his"].n == 20 and m["play.heading_his"].n == 18
    assert m["play.heading_his"].value == pytest.approx(10.0, abs=1.5)
    # a bot at that speed is still teleporting: only its first second is a position
    assert m["play.exact_spot_bots"].n == 1 and m["play.heading_bots"].n == 0


def test_his_cut_follows_the_run_speed_his_tap_recorded(store, tmp_path):
    # 40 yd steps: teleports at his 21 yd/s (cut 30), running at his 33.8 (cut 43.9)
    his_tap(tmp_path, [(1000, 2100)])
    pull(store, his_dash(400))
    assert panel(store)["play.exact_spot_his"].n == 1
    store.conn.execute("DELETE FROM tg_track")
    store.conn.execute("DELETE FROM tg_pull")
    his_tap(tmp_path, [(1500, 3381)])
    pull(store, his_dash(400))
    assert panel(store)["play.exact_spot_his"].n == 4


def test_his_running_band_scales_with_his_run_speed(store, tmp_path):
    # 20 yd/s turning 10 degrees a second: out of the bots' 3-8.5 band, in his at 21 yd/s (up to 25.5)
    his_tap(tmp_path, [(1000, 735)])
    pull(store, {HUMAN: run(0, 0, 10, speed=200)})
    assert panel(store)["play.heading_his"].n == 0  # at his 7.35 yd/s a 20 yd/s step is no run
    store.conn.execute("DELETE FROM tg_track")
    store.conn.execute("DELETE FROM tg_pull")
    his_tap(tmp_path, [(2000, 2100)])
    pull(store, {HUMAN: run(0, 0, 10, speed=200)})
    assert panel(store)["play.heading_his"].n == 18


def test_without_his_tap_his_cut_is_the_higher_bound(store, tmp_path):
    from leeroy_mind.telemetry import movedb
    assert not movedb.path_for(tmp_path).exists()
    pull(store, {**his_dash(400), 102: [(400 * k, 900) for k in range(4)]})
    m = panel(store)
    assert m["play.exact_spot_his"].n == 4  # 40 yd/s is under HIS_TELEPORT
    assert m["play.exact_spot_bots"].n == 4 + 1  # 101 standing, 102 only its first second


def test_mounted_samples_and_other_times_do_not_raise_his_cut(store, tmp_path):
    # on foot at 21 yd/s during the pull; mounted at 84 and on foot at 33.8 only before it
    his_tap(tmp_path, [(1000, 2100), (-60_000, 3381)], mounted=[(2000, 8400)])
    pull(store, his_dash(400))
    assert panel(store)["play.exact_spot_his"].n == 1


def test_an_explicit_move_path_is_read(store, tmp_path):
    from leeroy_mind.telemetry import movedb
    elsewhere = tmp_path / "elsewhere"
    his_tap(elsewhere, [(1000, 2100)])
    pull(store, his_dash(400))
    assert panel(store)["play.exact_spot_his"].n == 4  # the default path has no tap: the higher bound
    m = play_panel(store.conn, human=HUMAN, start=START, end=END, seed="s", move_path=movedb.path_for(elsewhere))
    assert m["play.exact_spot_his"].n == 1
