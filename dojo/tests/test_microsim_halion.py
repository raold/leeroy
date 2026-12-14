"""The Halion arena (Fiery Combustion), its current rule and its gate, on synthetic data only."""

import json

import pytest

np = pytest.importorskip("numpy")

from leeroy_dojo.microsim import arena as A  # noqa: E402
from leeroy_dojo.microsim import halion_arena as H  # noqa: E402
from leeroy_dojo.microsim import halion_gate as G  # noqa: E402
from leeroy_dojo.microsim import halion_rules as HR  # noqa: E402


def test_facts_fire_radius_and_blast():
    assert H.fire_radius(1) == pytest.approx(6.6)
    assert H.fire_radius(16) == pytest.approx(15.6)
    assert H.explosion_damage(16, "25h") == pytest.approx((1500 + 1250 * 16) * 1.25 * 1.5)
    assert H.explosion_damage(1, "10") == pytest.approx(2750)
    # stock avoid aoe sees the unscaled 6 yd plus both reaches: wider than the fire at 1 stack, narrower at 16
    rule = HR.CurrentRule()
    assert rule.perceived(np.array(1.1)) == pytest.approx(9.7) and 9.7 > H.fire_radius(1)
    assert rule.perceived(np.array(2.6)) == pytest.approx(12.7) and 12.7 < H.fire_radius(16)


def _bodies(points, roles):
    pos = np.asarray(points, dtype=float)[None]
    role = np.asarray(roles)[None]
    alive = np.ones(role.shape, dtype=bool)
    return pos, role, alive, alive.copy()


def _run(state, rule=None, dt=0.1):
    view = HR.make_view(state, dt)
    if rule is not None and hasattr(rule, "reset"):
        rule.reset(view, np.random.default_rng(0), state.ep)
    while state.t < H.stop_time(state) - 1e-9:
        view = HR.make_view(state, dt)
        vel, drop = (rule or HR.stand_still)(view)
        H.advance(state, vel, drop, dt)
    return state


def _episode(role, alive, bot, target, tank=0, casts=1, parity=0, seed=0):
    ep = H.draw_episode(np.random.default_rng(seed), role, alive, bot, casts=casts, meteors=False,
                        tank=np.full(len(role), tank))
    ep.target[:, 0] = target
    ep.parity0 = np.full(len(role), parity)
    ep.breath_at[:] = np.inf
    return ep


def test_a_debuff_left_alone_expires_on_16_stacks_and_burns_wide():
    # carrier at the centre, an ally inside the blast, one outside it but inside the 15.6 yd fire, the tank far
    pos, role, alive, bot = _bodies([[-40, 0], [0, 0], [10, 0], [14, 0]], [0, 3, 3, 3])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1), "25", t0=0.0)
    st.lethal = False
    _run(st)
    assert st.drop_how[0, 0] == 2 and st.stacks[0, 0] == 16
    assert st.drop_at[0, 0] == pytest.approx(30.0, abs=0.35)
    assert st.patch_r[0, 0] == pytest.approx(15.6)
    assert st.expl_hits[0, 0] == 1  # the near ally only, never the carrier
    assert st.fire_hits_other[0, 0] in (118, 120)  # two allies, 59-60 ticks each
    assert st.fire_hits_self[0, 0] in (59, 60)
    own_fire = st.fire_hits_self[0, 0] * H.mean(H.FIRE_DAMAGE["25"])
    assert st.carrier_damage[0, 0] == pytest.approx(15 * H.DOT_DAMAGE + own_fire)


def test_the_current_rule_runs_with_nitro_and_drops_at_its_spot():
    pos, role, alive, bot = _bodies([[-15, 0], [0, 0], [-10, 5], [-12, -5]], [0, 3, 1, 2])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1, parity=0), "25h", t0=0.0)
    _run(st, HR.CurrentRule())
    d = np.hypot(*H.SPOT_A)
    assert st.drop_how[0, 0] == 1
    assert (d - 4.0) / (A.RUN_SPEED * H.NITRO) + 0.1 <= st.drop_at[0, 0] <= (d - 4.0) / (A.RUN_SPEED * H.NITRO) + 0.45
    assert st.stacks[0, 0] == 2  # one 2 s tick on the way
    assert np.hypot(*(st.patch_c[0, 0] - np.asarray(H.SPOT_A))) <= 4.0 + 1e-6
    assert st.expl_hits[0, 0] == 0
    # Nitro Boosts (5 s) was added once, on its first AI update, and outlives the drop
    assert 0.1 + H.NITRO_S - 1e-9 <= st.nitro_until[0, 1] <= 0.3 + H.NITRO_S + 0.1 + 1e-9
    assert st.nitro_until[0, 1] > st.drop_at[0, 0] + 2.0


def test_nitro_boosts_is_renewed_while_carrying_and_lapses_after():
    # a carrier held in place for 12 s: the aura runs out after 5 s and is added again, twice
    pos, role, alive, bot = _bodies([[-15, 0], [0, 0]], [0, 3])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1), "25", t0=0.0)
    st.lethal = False
    seen = []
    while st.t < 12.0:
        H.advance(st, np.zeros((1, 2, 2)), None, 0.1)
        seen.append(st.nitro_until[0, 1])
    added = sorted(set(np.round([s for s in seen if np.isfinite(s)], 6)))
    assert len(added) == 3 and np.allclose(np.diff(added), H.NITRO_S, atol=0.15)  # renewed as it ran out, twice
    drop = np.zeros((1, 2), dtype=bool)
    drop[0, 1] = True
    H.advance(st, np.zeros((1, 2, 2)), drop, 0.1)
    left = st.nitro_until[0, 1]
    while st.t < 25.0:
        H.advance(st, np.zeros((1, 2, 2)), None, 0.1)
    assert st.nitro_until[0, 1] == left  # not renewed once dropped


def test_the_spot_follows_the_meteor_ping_pong():
    pos, role, alive, bot = _bodies([[-15, 0], [0, 0]], [0, 3])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1, parity=1), "25", t0=0.0)
    _run(st, HR.CurrentRule())
    assert np.hypot(*(st.patch_c[0, 0] - np.asarray(H.SPOT_B))) <= 4.0 + 1e-6


def test_a_fire_bigger_than_stock_sees_keeps_burning_its_neighbours():
    # an old 16-stack fire at the origin: stock perceives 12.7 yd, it burns 15.6 yd
    pos, role, alive, bot = _bodies([[-45, 0], [13.5, 0], [3, 0], [30, 30]], [0, 3, 3, 3])
    ep = _episode(role, alive, bot, target=3, casts=2)
    ep.cast_at[:, 0] = 200.0  # the debuff itself never comes within the run
    st = H.new_state(pos, role, alive, bot, ep, "25", t0=0.0)
    st.lethal = False
    mask = np.array([[False, True]])
    H.seed_fires(st, mask, np.zeros((1, 2, 2)), np.full((1, 2), 16), np.full((1, 2), -0.5))
    rule = HR.CurrentRule()
    view = HR.make_view(st, 0.1)
    rule.reset(view, np.random.default_rng(0), ep)
    for _ in range(100):
        view = HR.make_view(st, 0.1)
        vel, drop = rule(view)
        H.advance(st, vel, drop, 0.1)
    assert np.hypot(*st.pos[0, 1]) == pytest.approx(13.5)  # outside what it perceives: it stays, inside the fire
    assert np.hypot(*st.pos[0, 2]) == pytest.approx(17.0)  # 7 yd, still inside what it perceives, 7 more
    assert st.fire_hits_other[0, 1] >= 10  # the one that stayed took a tick a second


def test_twilight_bodies_are_out_of_the_blast_and_only_heroic_fire_reaches_them():
    for diff, expect in (("25", 0), ("25h", 1)):
        pos, role, alive, bot = _bodies([[-40, 0], [0, 0], [5, 0]], [0, 3, 3])
        st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1), diff, t0=0.0)
        st.twilight[0, 2] = True
        st.lethal = False
        _run(st)
        assert st.expl_hits[0, 0] == 0
        assert (st.fire_hits_other[0, 0] > 0) == bool(expect)


def test_evaluate_is_deterministic_and_the_rule_beats_standing_still():
    lays = [HR.formation_layout(25, 0, 1)]
    a = HR.evaluate(HR.CurrentRule(), lays, runs=4, seed=3)
    b = HR.evaluate(HR.CurrentRule(), lays, runs=4, seed=3)
    still = HR.evaluate(HR.stand_still, lays, runs=4, seed=3)
    assert a == b
    assert a.hits_other_per_cast < still.hits_other_per_cast
    assert a.stacks_at_drop < 3 < still.stacks_at_drop
    assert a.drops["rule"] == 1.0


def test_formation_layout_is_the_rs_line():
    lay = HR.formation_layout(25, 0, 0)
    assert len(lay.role) == 25 and list(np.bincount(lay.role, minlength=4)) == [3, 6, 8, 8]
    d = np.hypot(lay.pos[:, 0], lay.pos[:, 1])
    assert np.all(d[lay.role == 2] <= 18.0 + 4.5) and np.all(d[lay.role == 3] >= 20.0 - 0.1)


# --- the gate on synthetic pulls --------------------------------------------------------------------------------

def synthetic_pull(pid="p1", boss_casts=30, owner_apps=0, apps=4, casts=(16, 41, 66, 91), seconds=200, meteors=(),
                   start_ms=1_000_000):
    lay = HR.formation_layout(25, 0, 7)
    members, tracks = {}, {}
    for i, (p, r) in enumerate(zip(lay.pos, lay.role)):
        g = str(i + 2)
        members[g] = {"role": A.ROLES[r], "class": 1, "deaths": 0, "comb_apps": 0, "comb_ticks": 0, "mark_casts": 0,
                      "expl_hits": 0, "fire_hits": 0, "fire_damage": 0, "fire_debuffs": 0, "fire_max_stack": 0}
        x, y = p[0] + H.HOME[0], p[1] + H.HOME[1]
        tracks[g] = [[s, x, y, 100] for s in range(seconds)]
    for g in ("10", "11", "12", "13")[:apps]:
        members[g]["comb_apps"] = 1
    if owner_apps:  # the owner takes the first ranged slot's place
        members["1"] = dict(members.pop("20"), comb_apps=owner_apps, comb_ticks=15 * owner_apps)
        tracks["1"] = tracks.pop("20")
    return {"id": pid, "kind": "his", "difficulty": 1, "size": 25, "outcome": "killed", "start_ms": start_ms,
            "end_ms": start_ms + seconds * 1000, "upd_mean_ms": 30, "members": members, "boss": [],
            "boss_target": [], "casts": [[74562, s] for s in casts] + [[74637, s] for s in meteors],
            "boss_casts": boss_casts, "comb_casts": list(casts), "meteor_casts": list(meteors), "breath_casts": [],
            "tracks": tracks, "deaths": []}


def synthetic_log(pull, carries, birth=True, fire_ticks=5, removed_after=2.5):
    """Parsed events of bot carries: applied, a tick and a dose, removed after `removed_after` s; each fire's npc
    announces itself (74629 on itself) when `birth`, then ticks `fire_ticks` times on nobody tracked."""
    ev = []
    t0 = pull["start_ms"]
    for k, (g, s) in enumerate(carries):
        g = int(g)
        ms = t0 + int(s * 1000)
        rem = ms + int(removed_after * 1000)
        npc = -(100 + k)
        ev += [[ms, "AURA_APPLIED", 74562, -1, g, 0], [ms, "AURA_APPLIED", 74567, g, g, 0],
               [ms + 2000, "PERIODIC_DAMAGE", 74562, -1, g, 0], [ms + 2000, "AURA_APPLIED_DOSE", 74567, g, g, 2],
               [rem, "AURA_REMOVED", 74562, -1, g, 0]]
        if birth:
            ev.append([rem + 50, "AURA_APPLIED", 74629, npc, npc, 0])
        ev += [[rem + 1100 + 1000 * j, "DAMAGE", 75882, npc, 0, 0] for j in range(fire_ticks)]
    return {"events": sorted(ev)}


def test_the_scout_names_why_a_pull_cannot_carry_the_gate():
    capped = G.scout_pull(synthetic_pull(boss_casts=64, apps=4, casts=(16,)))
    assert "cast_list_capped" in capped["unusable"] and "raid_down_through_casts" in capped["unusable"]
    owner = G.scout_pull(synthetic_pull(owner_apps=3))
    assert "owner_carried" in owner["unusable"]
    short = synthetic_pull(seconds=5, apps=0, casts=())
    assert {"test_pull", "no_combustion"} <= set(G.scout_pull(short)["unusable"])
    assert G.scout_pull(synthetic_pull())["unusable"] == []


def test_without_a_usable_pull_or_log_the_gate_is_blocked(tmp_path):
    pulls = [synthetic_pull(boss_casts=64, owner_apps=3)]
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")
    out = G.gate(tmp_path, runs=4)
    assert out["status"] == "BLOCKED (data)" and out["passed"] is False
    assert [m["source"].split(" ")[0] for m in out["missing"]] == ["his", "a", "a"]
    assert out["informative"]["measured_bot_carries"] == 4


def test_tg_only_pulls_can_never_pass_without_a_log(tmp_path, monkeypatch):
    # two usable tg pulls whose random-target replays match their totals exactly: two informative checks, still no
    # pass, because without a combat log nothing counts as independent
    pulls = [synthetic_pull("p1"), synthetic_pull("p2", start_ms=2_000_000)]
    for p in pulls:
        p["members"]["2"]["expl_hits"] = 20
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")

    class Hits:
        hits_other_per_cast = 5.0  # 4 recorded casts a pull: 20 simulated against 20 measured

    monkeypatch.setattr(HR, "evaluate", lambda *a, **k: Hits())
    out = G.gate(tmp_path, runs=4)
    assert [c["state"] for c in out["checks"].values()] == ["informative", "informative"]
    assert out["passed"] is False and out["status"] == "INCONCLUSIVE (data): needs a combat log"


def test_the_poisson_path_and_the_three_states():
    assert G.poisson_p(0, 4.9) < 0.05 < G.poisson_p(0, 2.0)
    assert G.count_check(4.9, 0, "held-out", n=6)["state"] == "failed"
    assert G.count_check(2.0, 0, "held-out", n=6)["state"] == "uninformative"
    assert G.count_check(12.0, 10, "held-out", n=6)["state"] == "informative"
    assert G.count_check(30.0, 10, "held-out", n=6)["state"] == "failed"   # informative, but 3x
    assert G.count_check(11.0, 0, "held-out", n=6)["state"] == "failed"    # a measured 0 never passes 2x
    assert G.count_check(3.0, 2, "held-out", n=6, why_unavailable="unlinked")["state"] == "unavailable"


def test_the_verdict_needs_two_informative_independent_checks():
    def c(state):
        return {"state": state}
    ok = {G.LOG_CALIBRATION[0]: c("informative"), G.HITS: c("informative"), G.SELF: c("informative"),
          G.TICKS: c("uninformative")}
    assert G.verdict(ok) == ("PASSED", True)
    one = dict(ok, **{G.SELF: c("uninformative")})
    assert G.verdict(one, more={G.HITS: 0, G.SELF: 14}) == ("INCONCLUSIVE (data): ~14 more bot carries", False)
    assert "~0" not in G.verdict(one, more={G.HITS: 0, G.SELF: 0})[0]
    assert G.verdict(dict(ok, **{G.TICKS: c("failed")})) == ("FAILED (kill: fidelity)", False)
    # ticks follow from the calibration target and never count as independent
    assert G.verdict({G.TICKS: c("informative"), G.HITS: c("informative")}, more={})[0].startswith("INCONCLUSIVE")


def test_hits_under_the_rule_never_stands_in_for_a_second_independent_check():
    # the re-review's case: measured hits 10 against 6.2 (crowd from tracks) and 7.0 (whole raid under the rule),
    # both informative and within 2x, but one measured number; fire on the carrier 5 against 7.1, uninformative
    checks = {G.LOG_CALIBRATION[0]: G.ratio_check(2.5, 2.4, "calibration"),
              G.LOG_CALIBRATION[1]: G.ratio_check(3.0, 2.9, "calibration"),
              G.TICKS: G.count_check(5.0, 6, "held-out", n=8),
              G.HITS: G.count_check(6.2, 10, "held-out", n=8),
              G.HITS_RULE: G.count_check(7.0, 10, "held-out", n=8),
              G.SELF: G.count_check(7.1, 5, "held-out", n=8)}
    assert [checks[k]["state"] for k in (G.HITS, G.HITS_RULE, G.SELF)] == ["informative", "informative",
                                                                          "uninformative"]
    assert G.HITS_RULE not in G.INDEPENDENT
    status, passed = G.verdict(checks, more={G.HITS: 0, G.SELF: 4})
    assert passed is False and status == "INCONCLUSIVE (data): ~4 more bot carries"
    # it still fails the gate when it disagrees
    checks[G.HITS_RULE] = G.count_check(30.0, 10, "held-out", n=8)
    assert G.verdict(checks)[0] == "FAILED (kill: fidelity)"


def test_carries_are_read_from_the_log():
    pull = synthetic_pull()
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)])
    log["events"].append([pull["start_ms"] + 44_600, "DAMAGE", 75882, -101, 12, 0])  # fire on another member
    log["events"].append([pull["start_ms"] + 43_500, "DAMAGE", 74607, 11, 13, 0])    # the blast on another
    log["events"] = sorted(log["events"])
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [(c["carrier"], c["applied_s"], c["removed_s"], c["stacks"], c["how"]) for c in carries] == [
        ("10", 16.0, 18.5, 2, "removed"), ("11", 41.0, 43.5, 2, "removed")]
    assert carries[1]["blast_victims"] == ["13"] and carries[1]["fire_other"] == 1
    assert [c["fire_link"] for c in carries] == ["birth", "birth"]


def test_a_stale_fire_at_the_same_spot_cannot_steal_the_next_carry():
    pull = synthetic_pull(apps=2)  # both carries logged: order links are allowed, ambiguity alone must refuse them
    t0 = pull["start_ms"]
    spot = [H.SPOT_A[0] + H.HOME[0], H.SPOT_A[1] + H.HOME[1]]
    for g in ("10", "11", "12"):  # both carriers drop at the same fixed spot; the victim stands there later
        pull["tracks"][g] = [row if row[0] < 17 else [row[0], *spot, 100] for row in pull["tracks"][g]]
    # C1 drops at 18.5 s; its fire ticks nobody until a body walks in at 46.6 s, after C2 dropped at 43.5 s;
    # C2's own fire never ticks anyone
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)], fire_ticks=0)
    log["events"] = sorted(log["events"] + [[t0 + 46_600, "DAMAGE", 75882, -100, 12, 0]])
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [(c["fire_npc"], c["fire_other"]) for c in carries] == [(-100, 1), (-101, 0)]
    # without the birth auras, the stale fire fits both carries: neither link is trusted, both are unknown
    bare = synthetic_log(pull, [("10", 16.0), ("11", 41.0)], fire_ticks=0, birth=False)
    bare["events"] = sorted(bare["events"] + [[t0 + 46_600, "DAMAGE", 75882, -100, 12, 0]])
    carries = G.carries_from_log(pull, G._pull_events(pull, bare))
    assert [c["fire_linked"] for c in carries] == [False, False]
    assert [c["fire_other"] for c in carries] == [None, None]


def test_fires_seen_only_by_their_ticks_link_in_summon_order():
    pull = synthetic_pull(apps=2)  # the recorder's two applications, both in the log
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)], birth=False)
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [(c["fire_npc"], c["fire_link"]) for c in carries] == [(-100, "order"), (-101, "order")]


def test_order_links_are_refused_when_a_carry_is_missing_or_the_logger_was_away():
    # C1/F2: the recorder holds two Combustions, the log only C1 (C0 is missing). C0's fire F1 ticks after C1's drop;
    # C1's own fire F2 never ticks and has no birth line. F1 must not be taken for C1's.
    pull = synthetic_pull(apps=2)
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("11", 41.0)], birth=False, fire_ticks=0)
    log["events"] = sorted(log["events"] + [[t0 + 44_600 + 1000 * j, "DAMAGE", 75882, -100, 0, 0] for j in range(3)])
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert carries[0]["order_refused"] == "the log has 1 Combustion applications, the recorder 2"
    assert carries[0]["fire_linked"] is False and carries[0]["fire_other"] is None
    # the same log against a recorder that saw only C1: the order link is taken (the refusal is what unlinks it)
    alone = synthetic_pull(apps=0)
    alone["members"]["11"]["comb_apps"] = 1
    carries = G.carries_from_log(alone, G._pull_events(alone, log))
    assert carries[0]["order_refused"] == "" and carries[0]["fire_link"] == "order"
    # and refused again, for that carry only, when the logger (the owner) was in the twilight realm at its drop
    away = sorted(log["events"] + [[t0 + 30_000, "AURA_APPLIED", 74807, -1, 1, 0],
                                   [t0 + 50_000, "AURA_REMOVED", 74807, -1, 1, 0]])
    carries = G.carries_from_log(alone, G._pull_events(alone, {"events": away}))
    assert carries[0]["order_refused"] == "" and carries[0]["order_refused_carry"] is True
    assert carries[0]["fire_linked"] is False


def test_phase_two_in_the_twilight_realm_leaves_physical_drops_their_order_links():
    # the logger spends phase 2 (100-200 s) in the twilight realm; the drops come before and after it
    pull = synthetic_pull(apps=4, seconds=300)
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 216.0), ("13", 241.0)], birth=False)
    log["events"] = sorted(log["events"] + [[t0 + 100_000, "AURA_APPLIED", 74807, -1, 1, 0],
                                            [t0 + 200_000, "AURA_REMOVED", 74807, -1, 1, 0]])
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [c["order_refused_carry"] for c in carries] == [False] * 4
    assert [c["order_refused"] for c in carries] == [""] * 4
    assert [c["fire_link"] for c in carries] == ["order"] * 4


def test_an_orphan_application_refuses_order_links_for_its_pull():
    pull = synthetic_pull(apps=3)  # the recorder's three, all applied in the log: the count check alone passes
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)], birth=False)
    log["events"] = sorted(log["events"] + [[t0 + 60_000, "AURA_APPLIED", 74562, -1, 12, 0]])  # never removed
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert carries[0]["order_refused"] == "1 Combustion applied with no removal logged (a missed drop)"
    assert [c["fire_linked"] for c in carries] == [False, False]


def test_a_death_or_the_twilight_realm_ends_a_carry_the_bot_did_not_choose():
    pull = synthetic_pull()
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 66.0)])
    log["events"] = sorted(log["events"] + [[t0 + 18_600, "UNIT_DIED", 0, 0, 10, 0],
                                            [t0 + 43_450, "AURA_APPLIED", 74807, -1, 11, 0],
                                            [t0 + 50_000, "AURA_REMOVED", 74807, -1, 11, 0]])
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [c["how"] for c in carries] == ["death", "twilight", "removed"]
    assert [c["carrier"] for c in G.replayable(pull, carries)] == ["12"]
    # had 11 never been seen back from the twilight realm, 12's carry would rest on an unbounded span too
    log["events"] = [e for e in log["events"] if not (e[1] == "AURA_REMOVED" and e[2] == 74807)]
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert G.replayable(pull, carries) == [] and carries[2]["realm_unbounded"] == ["11"]


def test_meteor_parity_skips_both_tank_spots_and_refuses_to_guess():
    assert not H.meteor_flips(np.asarray(H.TANK_METEOR_SPOT)) and not H.meteor_flips(np.asarray(H.TANK_SPOT))
    assert H.meteor_flips(np.asarray(H.METEOR_SPOT_A))
    pull = synthetic_pull(meteors=(30,))
    t0 = pull["start_ms"]
    x, y = H.TANK_METEOR_SPOT[0] + H.HOME[0], H.TANK_METEOR_SPOT[1] + H.HOME[1]
    pull["tracks"]["20"] = [[s, x, y, 100] for s in range(200)]
    on_escape = [[30.0, "CAST_SUCCESS", 74637, -1, 20, 0]]
    assert G.parity_at(pull, on_escape, 40.0) == (0, "log")
    on_raid = [[30.0, "CAST_SUCCESS", 74637, -1, 21, 0]]
    assert G.parity_at(pull, on_raid, 40.0) == (1, "log")
    assert G.parity_at(pull, [], 40.0)[0] is None              # no meteor logged at all past the first one's time
    assert G.parity_at(pull, [], 20.0) == (0, "log")           # before any meteor could fall
    pull2 = synthetic_pull(meteors=(30, 70))
    assert G.parity_at(pull2, on_raid, 80.0)[0] is None        # the recorder saw one more than the log
    del t0


def test_a_meteor_missing_from_the_log_past_the_recorders_window_makes_parity_unknown():
    # the recorder's list filled up by 20 s; the log misses the 22 s meteor and shows only the 62 s one
    pull = synthetic_pull(boss_casts=64, casts=(16,))
    pull["casts"] = [[74562, 16], [74531, 20]]
    missing = [[62.0, "CAST_SUCCESS", 74637, -1, 21, 0]]
    assert G.parity_at(pull, missing, 70.0) == (None, "no meteor logged by 30 s")
    both = [[22.0, "CAST_SUCCESS", 74637, -1, 21, 0]] + missing
    assert G.parity_at(pull, both, 70.0) == (0, "log")  # two raid meteors: flipped twice
    # past the recorder's window a 55 s silence could hide one too, counted from the pull's start
    assert G.parity_at(pull, both, 130.0)[0] is None


def test_a_missing_twilight_removed_closes_at_the_next_physical_event():
    ev = [[10.0, "AURA_APPLIED", 74807, -1, 7, 0], [30.0, "AURA_APPLIED", 74562, -1, 7, 0],
          [5.0, "DAMAGE", 74607, 9, 8, 0], [12.0, "AURA_REMOVED", 74807, -1, 8, 0]]
    spans = G.realm_spans(sorted(ev), heroic=True)
    assert spans["7"] == [(10.0, 30.0, True, False)] and spans["8"] == [(5.0, 12.0, True, False)]
    assert G.in_twilight(spans, "7", 20.0) and not G.in_twilight(spans, "7", 31.0)


def test_a_removed_without_applied_starts_no_earlier_than_the_previous_removed():
    ev = [[1.0, "DAMAGE", 74607, 9, 8, 0], [2.0, "AURA_APPLIED", 74807, -1, 8, 0],
          [4.0, "AURA_REMOVED", 74807, -1, 8, 0], [12.0, "AURA_REMOVED", 74807, -1, 8, 0]]
    assert G.realm_spans(ev, heroic=True)["8"] == [(2.0, 4.0, False, False), (4.0, 12.0, True, False)]
    # with no APPLIED, no earlier REMOVED and no evidence before it, its start is unbounded, like an unclosed end
    assert G.realm_spans([[12.0, "AURA_REMOVED", 74807, -1, 9, 0]], heroic=True)["9"] == [(-2.0, 12.0, True, True)]


def test_a_carry_resting_on_an_unbounded_twilight_span_is_not_judged():
    pull = synthetic_pull(apps=2)
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)])
    # member 20 goes into the twilight realm at 30 s and nothing in the log ever shows it back
    open_ = sorted(log["events"] + [[t0 + 30_000, "AURA_APPLIED", 74807, -1, 20, 0]])
    spans = G.realm_spans(G._pull_events(pull, {"events": open_}), heroic=False)
    assert spans["20"] == [(30.0, 1e9, True, True)]
    carries = G.carries_from_log(pull, G._pull_events(pull, {"events": open_}))
    assert [c["realm_unbounded"] for c in carries] == [[], ["20"]]
    assert [c["carrier"] for c in G.replayable(pull, carries)] == ["10"]
    out = G.pooled_log_gate([(pull, carries, G._pull_events(pull, {"events": open_}))], runs=2, log=lambda *_: None)
    assert out["realm_unknown_carries"] == [{"pull": "p1", "carrier": "11", "applied_s": 41.0,
                                             "members_on_unbounded_spans": 1}]
    # a later physical-only event (Combustion on it) closes the span: bounded, and the carry is judged again
    closed = sorted(open_ + [[t0 + 50_000, "AURA_APPLIED", 74562, -1, 20, 0]])
    carries = G.carries_from_log(pull, G._pull_events(pull, {"events": closed}))
    assert [c["realm_unbounded"] for c in carries] == [[], []]


def test_each_replay_holds_only_its_own_carry_and_earlier_fires():
    pull = synthetic_pull()
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 66.0)])
    ev = G._pull_events(pull, log)
    carries = G.carries_from_log(pull, ev)
    rows = G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=2, until_drop=True)
    assert [r["episode_casts"] for r in rows] == [1, 2, 3]
    ep = H.draw_episode(np.random.default_rng(0), np.zeros((1, 2), int), np.ones((1, 2), bool), np.ones((1, 2), bool),
                        casts=2, meteors=False, tank=np.zeros(1, int))
    ep.cast_at[:, 1] = np.inf
    st = H.new_state(np.zeros((1, 2, 2)), np.zeros((1, 2), int), np.ones((1, 2), bool), np.ones((1, 2), bool), ep)
    assert np.isfinite(H.stop_time(st))


def test_no_replayable_carry_is_a_data_error():
    pull = synthetic_pull()
    log = synthetic_log(pull, [("1", 16.0)])
    ev = G._pull_events(pull, log)
    carries = G.carries_from_log(pull, ev)
    assert G.log_gate(pull, carries, ev, runs=2, log=lambda *_: None)["status"] == \
        "BLOCKED (data): no replayable bot carry"


def test_with_a_log_the_gate_replays_every_bot_carry_and_pools_the_pulls(tmp_path):
    # two logged pulls of 3 bot carries: neither reaches the minimum of 6 alone, the pool does
    pulls = [synthetic_pull("p1", seconds=200), synthetic_pull("p2", seconds=200, start_ms=2_000_000)]
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")
    starts = [16.0, 41.0, 66.0]
    events = []
    for pull, guids in zip(pulls, (("10", "11", "12"), ("13", "14", "15"))):
        events += synthetic_log(pull, list(zip(guids, starts)), removed_after=2.4)["events"]
    (tmp_path / "log_halion.json").write_text(json.dumps({"events": sorted(events)}), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    res = out["log_gate"]
    assert res["pulls"] == ["p1", "p2"] and [r["carries"] for r in res["per_pull"]] == [3, 3]
    assert res["carries"] == 6 and len(res["per_carry_simulated"]) == 6
    assert {r["pull"] for r in res["per_carry_simulated"]} == {"p1", "p2"}
    assert [n for n, c in res["checks"].items() if c["role"] == "calibration"] == list(G.LOG_CALIBRATION)
    assert res["calibration"]["observed"]["carries"] == 6  # calibrated on the same pooled carries
    assert res["checks"][G.TICKS]["measured"] == 6
    assert res["informative"]["fires linked"]["birth"] == 6
    assert [res["informative"]["log vs tg totals"][p["id"]]["log"]["applications"] for p in pulls] == [3, 3]
    # nothing the fires did reached anyone: no independent check can be informative
    assert all(res["checks"][k]["state"] != "informative" for k in G.INDEPENDENT)
    assert out["status"].startswith("INCONCLUSIVE (data)") and out["passed"] is False


def _pool_events(pull, offset, fires=True, self_ticks=(1, 1, 1, 1, 1), blasts=1):
    """Five bot carries in a pull, each: one tick (2 stacks), its blast on `blasts` other members, and (with `fires`,
    a flag or one per carry) its fire, announced by its birth aura, ticking the carrier `self_ticks[k]` times."""
    ev = []
    for k, (g, s) in enumerate(zip((10, 11, 12, 13, 14), (16.0, 41.0, 66.0, 91.0, 116.0))):
        ms = pull["start_ms"] + int(s * 1000)
        rem = ms + 2500
        npc = -(100 + offset + k)
        ev += [[ms, "AURA_APPLIED", 74562, -1, g, 0], [ms, "AURA_APPLIED", 74567, g, g, 0],
               [ms + 2000, "PERIODIC_DAMAGE", 74562, -1, g, 0], [ms + 2000, "AURA_APPLIED_DOSE", 74567, g, g, 2],
               [rem, "AURA_REMOVED", 74562, -1, g, 0]]
        ev += [[rem + 10, "DAMAGE", 74607, g, 20 + v, 0] for v in range(blasts)]
        if fires if isinstance(fires, bool) else fires[k]:
            ev += [[rem + 50, "AURA_APPLIED", 74629, npc, npc, 0]]
            ev += [[rem + 1100 + 1000 * j, "DAMAGE", 75882, npc, g, 0] for j in range(self_ticks[k])]
    return ev


def test_unlinked_fires_say_the_fire_checks_are_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "replay_carries", _fixed_replay)
    pulls = [synthetic_pull("p1"), synthetic_pull("p2", start_ms=2_000_000)]
    events = sorted(_pool_events(pulls[0], 0, fires=False) + _pool_events(pulls[1], 50, fires=False))
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")
    (tmp_path / "log_halion.json").write_text(json.dumps({"events": events}), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    assert out["status"] == ("INCONCLUSIVE (data): the fire checks are unavailable, fires cannot be linked "
                             "(fire linked for 0 of 10 carries; the log has no fire-npc birth lines (74629, 70507))")
    assert "more bot carries" not in out["status"]
    assert {out["checks"][k]["state"] for k in (G.HITS, G.SELF, G.HITS_RULE)} == {"unavailable"}
    assert out["log_gate"]["informative"]["carries still needed"] is None


def _fixed_replay(rule, pull, carries, events, *, runs=32, seed=11, crowd="tracks", dt=0.1, until_drop=False,
                  only=None):
    """A stand-in for the replay: every carry simulated as 2.5 s, one tick, one blast hit, 0.1 fire ticks on others
    and one on the carrier, whatever the rule (the pooling is what is under test)."""
    return [{"carrier": c["carrier"], "applied_s": c["applied_s"], "carry_s": [2.5] * runs, "ticks": 1.0,
             "blast": 1.0, "fire_other": 0.1, "fire_self": 1.0, "episode_casts": 1, "drop_dist": 2.0, "parity": 0,
             "parity_how": "log"} for c in only]


def test_two_pulls_inconclusive_apart_pass_pooled(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "replay_carries", _fixed_replay)
    pulls = [synthetic_pull("p1"), synthetic_pull("p2", start_ms=2_000_000)]
    logs = [{"events": sorted(_pool_events(p, 50 * i))} for i, p in enumerate(pulls)]
    quiet = {"log": lambda *_: None}
    # apart: 5 carries each, every independent count at 5-5.5, under the 10 that makes it informative
    for pull, log in zip(pulls, logs):
        ev = G._pull_events(pull, log)
        alone = G.log_gate(pull, G.carries_from_log(pull, ev), ev, runs=4, **quiet)
        assert alone["status"] == "INCONCLUSIVE (data): ~5 more bot carries"
        assert alone["checks"][G.HITS]["state"] == "uninformative"
    # pooled: 10 carries, hits on others 11 simulated against 10 measured, fire on the carrier 10 against 10
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")
    (tmp_path / "log_halion.json").write_text(
        json.dumps({"events": sorted(logs[0]["events"] + logs[1]["events"])}), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, **quiet)
    assert out["status"] == "PASSED" and out["passed"] is True
    res = out["log_gate"]
    assert res["carries"] == 10 and res["calibration"]["observed"]["carries"] == 10
    assert res["checks"][G.HITS]["state"] == "informative" and res["checks"][G.HITS]["measured"] == 10
    assert res["checks"][G.SELF]["state"] == "informative" and res["checks"][G.SELF]["simulated"] == 10.0
    # each pull's own counts sit beside the pooled ones, judged on their own but outside the verdict
    assert [r["totals"]["obs_hits"] for r in res["per_pull"]] == [5.0, 5.0]
    assert [r["checks"][G.HITS]["state"] for r in res["per_pull"]] == ["uninformative", "uninformative"]


def test_the_minimum_counts_the_pooled_carries_and_tg_only_pulls_add_none(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "replay_carries", _fixed_replay)
    logged = synthetic_pull("p1", boss_casts=64, owner_apps=3)
    unlogged = synthetic_pull("p2", apps=0, casts=(), start_ms=2_000_000)  # no log line falls in it
    (tmp_path / "halion_pulls.json").write_text(json.dumps([logged, unlogged]), encoding="utf-8")
    (tmp_path / "log_halion.json").write_text(json.dumps({"events": sorted(_pool_events(logged, 0))}),
                                              encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    assert [p["replayable_bot_carries"] for p in out["log_pulls"]] == [5, 0]
    assert out["status"] == "BLOCKED (data)" and "log_gate" not in out
    assert "5 replayable bot carries in all (6 needed)" in out["why"]


def test_a_pull_outside_2x_on_its_own_informative_count_blocks_a_pooled_pass(tmp_path, monkeypatch):
    def replay_self(value):
        def fake(*a, **k):
            return [r | {"fire_self": value} for r in _fixed_replay(*a, **k)]
        return fake

    pulls = [synthetic_pull("p1"), synthetic_pull("p2", start_ms=2_000_000)]
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")

    def run(self_1, self_2, sim_self):
        events = sorted(_pool_events(pulls[0], 0, self_ticks=self_1) + _pool_events(pulls[1], 50, self_ticks=self_2))
        (tmp_path / "log_halion.json").write_text(json.dumps({"events": events}), encoding="utf-8")
        monkeypatch.setattr(G, "replay_carries", replay_self(sim_self))
        return G.gate(tmp_path, runs=4, log=lambda *_: None)

    # fire on the carrier: 2 a carry simulated (10 a pull). p1 measures 21, p2 9: pooled 20 against 30 is
    # informative and within 2x, so the pool alone would pass; but p1 on its own is 10 against 21, informative and
    # outside 2x
    out = run((5, 5, 5, 3, 3), (2, 2, 2, 2, 1), 2.0)
    res = out["log_gate"]
    assert res["checks"][G.SELF]["state"] == "informative" and res["checks"][G.HITS]["state"] == "informative"
    assert [r["checks"][G.SELF]["state"] for r in res["per_pull"]] == ["failed", "informative"]
    assert out["status"] == "INCONCLUSIVE (pulls disagree: p1)" and out["passed"] is False
    assert res["pulls_disagree"] == ["p1"]
    # a pull failing only its uninformative Poisson test (5 simulated against 0 measured) never blocks
    out = run((0, 0, 0, 0, 0), (2, 2, 2, 2, 2), 1.0)
    res = out["log_gate"]
    alone = res["per_pull"][0]["checks"][G.SELF]
    assert alone["state"] == "failed" and "poisson_p" in alone
    assert out["status"] == "PASSED" and res["pulls_disagree"] == []


def test_a_phase_three_twilight_group_left_open_at_the_kill_closes_after_the_pull():
    pull = synthetic_pull(apps=2, seconds=200)  # the pull (a kill) ends at 200 s
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 160.0), ("11", 170.0)])
    # phase 3: two members go into the twilight realm at 150 s; the core does not remove 74807 at the kill, and they
    # leave by the exit portal at 230 s, after the pull
    log["events"] = sorted(log["events"] + [[t0 + 150_000, "AURA_APPLIED", 74807, -1, g, 0] for g in (20, 21)]
                           + [[t0 + 230_000, "AURA_REMOVED", 74807, -1, g, 0] for g in (20, 21)])
    inside = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [c["realm_unbounded"] for c in inside] == [["20", "21"], ["20", "21"]]
    assert G.replayable(pull, inside) == []
    carries = G.carries_from_log(pull, G._pull_events(pull, log), realm_events=G._realm_events(pull, log))
    assert [c["realm_unbounded"] for c in carries] == [[], []]
    assert [c["carrier"] for c in G.replayable(pull, carries)] == ["10", "11"]
    assert carries[0]["twilight_at_start"] == ["20", "21"]


def test_a_member_dead_at_the_start_does_not_make_a_carry_unknown():
    pull = synthetic_pull(apps=2)
    t0 = pull["start_ms"]
    pull["tracks"]["20"] = [[s, x, y, 0 if s >= 35 else 100] for s, x, y, _ in pull["tracks"]["20"]]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)])
    log["events"] = sorted(log["events"] + [[t0 + 30_000, "AURA_APPLIED", 74807, -1, 20, 0]])  # never closed
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [c["realm_unbounded"] for c in carries] == [[], []]  # 16 s: before it; 41 s: member 20 is dead
    assert [c["carrier"] for c in G.replayable(pull, carries)] == ["10", "11"]


def test_a_blocked_gate_names_the_carries_left_unjudged_for_an_unknown_realm(tmp_path):
    pull = synthetic_pull(boss_casts=64, owner_apps=3)  # no tg path either
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 66.0)])
    log["events"] = sorted(log["events"] + [[t0 + 30_000, "AURA_APPLIED", 74807, -1, 21, 0]])  # never closed
    (tmp_path / "halion_pulls.json").write_text(json.dumps([pull]), encoding="utf-8")
    (tmp_path / "log_halion.json").write_text(json.dumps(log), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    assert out["status"] == "BLOCKED (data)"
    row = out["log_pulls"][0]
    assert (row["replayable_bot_carries"], row["realm_unknown_carries"]) == (1, 2)
    assert row["realm_unknown_reason"] == "1 members' twilight spans are open (no logged start or end)"
    assert "not judged, the realm unknown: 2 bot carries in pull p1" in out["why"]


def test_a_low_link_pull_still_disagrees_over_its_linked_carries(tmp_path, monkeypatch):
    def replay(*a, **k):
        return [r | {"fire_self": 2.0, "blast": 2.0} for r in _fixed_replay(*a, **k)]

    monkeypatch.setattr(G, "replay_carries", replay)
    pulls = [synthetic_pull("p1"), synthetic_pull("p2", start_ms=2_000_000)]
    # p1: 3 of its 5 fires link (60%, its own fire checks unavailable), and those burn their carriers 6 times each:
    # 18 against 6 simulated. Pooled: 8 of 10 linked, fire on the carrier 16 against 23, hits 16.8 against 16
    ev1 = _pool_events(pulls[0], 0, fires=(True, True, True, False, False), self_ticks=(6, 6, 6, 0, 0), blasts=2)
    ev2 = _pool_events(pulls[1], 50, blasts=2)
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")
    (tmp_path / "log_halion.json").write_text(json.dumps({"events": sorted(ev1 + ev2)}), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    res = out["log_gate"]
    assert res["checks"][G.SELF]["state"] == "informative" and res["checks"][G.HITS]["state"] == "informative"
    assert res["per_pull"][0]["checks"][G.SELF]["state"] == "unavailable"
    assert res["per_pull"][0]["checks_linked_only"][G.SELF]["state"] == "failed"
    assert out["status"] == "INCONCLUSIVE (pulls disagree: p1)" and out["passed"] is False


def test_phase_two_is_left_out_of_the_meteor_gap_in_a_capped_pull():
    pull = synthetic_pull(boss_casts=64, casts=(16,), seconds=300)
    pull["casts"] = [[74562, 16], [74531, 20]]  # the recorder's window ends at 20 s
    meteors = [[s, "CAST_SUCCESS", 74637, -1, 21, 0] for s in (22.0, 62.0, 222.0)]
    phasing = [[90.0, "AURA_APPLIED", 74808, -2, -2, 0]]
    division = [[200.0, "AURA_REMOVED", 74808, -2, -2, 0]]
    assert G.parity_at(pull, meteors, 230.0)[0] is None  # 62 -> 222 s: 160 s without a meteor
    # less phase 2 (90-200 s) and its 10 s delay, the gap is 40 s: three raid meteors, flipped three times
    assert G.parity_at(pull, sorted(meteors + phasing + division), 230.0) == (1, "log")
    # its end not logged: unknown past its start (a missing phase-3 meteor would hide in phase 2's silence) ...
    assert G.parity_at(pull, sorted(meteors + phasing), 230.0) == (None, "phase 2's end not logged")
    # ... but known before it
    assert G.parity_at(pull, sorted(meteors + phasing), 80.0) == (0, "log")


def test_with_no_phase_three_marker_a_missing_meteor_after_phase_two_is_not_hidden():
    # phase 2 from 90 s; phase 3 starts at 150 s with no marker in the log; the 182 s meteor is missing
    pull = synthetic_pull(boss_casts=64, casts=(16,), seconds=300)
    pull["casts"] = [[74562, 16], [74531, 20]]
    events = sorted([[s, "CAST_SUCCESS", 74637, -1, 21, 0] for s in (22.0, 62.0, 222.0)]
                    + [[90.0, "AURA_APPLIED", 74808, -2, -2, 0]])
    assert G.parity_at(pull, events, 230.0)[0] is None  # not 1


def _two_pulls_one_log(extra_b):
    """Pull A (carries at 16 and 41 s; member 20 into the twilight realm at 30 s, never back within A) and pull B,
    whose lines `extra_b` (pull-B seconds) are the only other mention of member 20."""
    a = synthetic_pull("pA", apps=2)
    b = synthetic_pull("pB", apps=0, casts=(), start_ms=2_000_000)
    log_a = synthetic_log(a, [("10", 16.0), ("11", 41.0)])
    log_a["events"] = sorted(log_a["events"] + [[a["start_ms"] + 30_000, "AURA_APPLIED", 74807, -1, 20, 0]])
    lines_b = [[b["start_ms"] + int(s * 1000), *rest] for s, *rest in extra_b]
    return a, b, log_a, {"events": sorted(log_a["events"] + lines_b)}


def test_a_later_pull_never_changes_an_earlier_pulls_realms():
    def realms(pull, log, nxt):
        cs = G.carries_from_log(pull, G._pull_events(pull, log), realm_events=G._realm_events(pull, log, nxt))
        return [(c["realm_unbounded"], c["twilight_at_start"]) for c in cs]

    for extra_b in ([[20.0, "AURA_REMOVED", 74807, -1, 20, 0]],    # member 20's only REMOVED is in pull B
                    [[20.0, "AURA_APPLIED", 74562, -1, 20, 0]]):   # or its only physical-only evidence
        a, b, log_a, both = _two_pulls_one_log(extra_b)
        alone = realms(a, log_a, None)
        assert realms(a, both, b["start_ms"]) == alone == [([], []), (["20"], ["20"])]
    # and the other way: a member's only APPLIED in pull B does not reach back into pull A
    a, b, _, both = _two_pulls_one_log([[10.0, "AURA_APPLIED", 74807, -1, 22, 0]])
    assert [c["twilight_at_start"] for c in G.carries_from_log(
        a, G._pull_events(a, both), realm_events=G._realm_events(a, both, b["start_ms"]))] == [[], ["20"]]


def test_an_inferred_start_never_reaches_back_before_twilight_phasing():
    # a kill: phase 2 from 90 s; a member's exit REMOVED at 195 s, with no APPLIED and nothing physical before it
    pull = synthetic_pull(apps=3, seconds=200)
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 160.0)])
    exit_only = [[t0 + 195_000, "AURA_REMOVED", 74807, -1, 20, 0]]
    phasing = [[t0 + 90_000, "AURA_APPLIED", 74808, -2, -2, 0]]
    with_phase = G.carries_from_log(pull, G._pull_events(pull, {"events": sorted(log["events"] + exit_only + phasing)}))
    assert G.realm_spans(G._pull_events(pull, {"events": sorted(exit_only + phasing)}), heroic=True,
                         phase2_start=90.0)["20"] == [(90.0, 195.0, True, True)]
    assert [c["carrier"] for c in G.replayable(pull, with_phase)] == ["10", "11"]  # phase 1 judged, phase 3 not
    # without the phase marker the open start reaches back to the pull's start: every carry is unknown
    bare = G.carries_from_log(pull, G._pull_events(pull, {"events": sorted(log["events"] + exit_only)}))
    assert G.replayable(pull, bare) == []


def test_unknown_realm_and_refused_order_counts_leave_out_what_is_already_settled(tmp_path):
    pull = synthetic_pull(boss_casts=64, owner_apps=3)  # no tg path
    t0 = pull["start_ms"]
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 66.0)])
    # member 21 never comes back from the twilight realm (open from 30 s); carry 11 ends in its carrier's death
    log["events"] = sorted(log["events"] + [[t0 + 30_000, "AURA_APPLIED", 74807, -1, 21, 0],
                                            [t0 + 43_600, "UNIT_DIED", 0, 0, 11, 0]])
    (tmp_path / "halion_pulls.json").write_text(json.dumps([pull]), encoding="utf-8")
    (tmp_path / "log_halion.json").write_text(json.dumps(log), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    assert out["log_pulls"][0]["realm_unknown_carries"] == 1  # 12's; 11's ended in a death and is not counted
    # the logger in the twilight realm at every drop: birth-linked carries keep their links and are not counted
    pull2 = synthetic_pull(apps=2)
    t1 = pull2["start_ms"]
    log2 = synthetic_log(pull2, [("10", 16.0), ("11", 41.0)])
    log2["events"] = sorted(log2["events"] + [[t1 + 5_000, "AURA_APPLIED", 74807, -1, 1, 0],
                                              [t1 + 60_000, "AURA_REMOVED", 74807, -1, 1, 0]])
    ev2 = G._pull_events(pull2, log2)
    carries = G.carries_from_log(pull2, ev2)
    assert [c["order_refused_carry"] for c in carries] == [True, True]
    assert [c["fire_link"] for c in carries] == ["birth", "birth"]
    res = G.pooled_log_gate([(pull2, carries, ev2)], runs=2, log=lambda *_: None)
    assert res["per_pull"][0]["order_refused_carries"] == 0


# --- fix round 5: realms through the replay, one observation window on both sides ----------------------------------

def _fire_at_spot_a(enter=None, leave=None, difficulty=1):
    """One bot carry (10 at 16 s, dropped at RS spot A under the current rule); member 20 stands at spot A the whole
    pull and goes into the twilight realm at `enter` and comes back at `leave` (pull seconds, None for no line)."""
    pull = synthetic_pull(apps=1)
    pull["difficulty"] = difficulty
    t0 = pull["start_ms"]
    x, y = H.SPOT_A[0] + H.HOME[0], H.SPOT_A[1] + H.HOME[1]
    pull["tracks"]["20"] = [[s, x, y, 100] for s in range(200)]
    log = synthetic_log(pull, [("10", 16.0)])
    for s, kind in ((enter, "AURA_APPLIED"), (leave, "AURA_REMOVED")):
        if s is not None:
            log["events"].append([t0 + int(s * 1000), kind, 74807, -1, 20, 0])
    ev = G._pull_events(pull, {"events": sorted(log["events"])})
    return pull, G.carries_from_log(pull, ev), ev


def _replay_hits(pull, carries, ev, frozen=False):
    """Member 20's simulated hits from carry 10's fire (tracked crowd), and those left out for an unknown realm.
    `frozen` replays it the way it was before: every realm held at the carry's start for the whole replay."""
    if frozen:
        for c in carries:
            c["realm_spans"] = {g: [(-1e9, 1e9, False, False)] for g in c["twilight_at_start"]}
    (row,) = G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=8, crowd="tracks")
    return row["fire_other"], row["blast"], row["realm_unknown_hits"]


def test_a_member_leaving_the_twilight_realm_mid_fire_is_burnt_and_one_entering_it_is_not():
    # normal 25: the fire burns the physical realm only. Carry 10 drops at spot A about 17.4 s in; its fire ticks
    # once a second until about 77 s. Member 20 stands in it throughout.
    pull, carries, ev = _fire_at_spot_a()
    physical, blast, _ = _replay_hits(pull, carries, ev)
    assert 58 <= physical <= 60 and blast == 1.0  # every tick of its 60 s life, and the blast
    # in the twilight realm from 10 s to 30 s: out of the blast, then burnt once it is back
    pull, carries, ev = _fire_at_spot_a(enter=10.0, leave=30.0)
    assert carries[0]["twilight_at_start"] == ["20"] and carries[0]["realm_unbounded"] == []
    left, blast, _ = _replay_hits(pull, carries, ev)
    assert blast == 0.0 and 45 <= left <= 49 and 10 <= physical - left <= 14  # the 11-13 ticks before 30 s are gone
    assert _replay_hits(pull, carries, ev, frozen=True)[0] == 0.0  # held in the twilight realm, it never was
    # the reverse: physical at the drop, into the twilight realm at 40 s (back at 150 s): burnt only until 40 s
    pull, carries, ev = _fire_at_spot_a(enter=40.0, leave=150.0)
    entered, blast, _ = _replay_hits(pull, carries, ev)
    assert blast == 1.0 and 20 <= entered <= 24
    assert _replay_hits(pull, carries, ev, frozen=True)[0] == physical  # held physical, it took all 60 s


def test_an_unknown_realm_mid_fire_counts_on_neither_side_and_heroic_fire_burns_both_realms():
    # member 20 enters the twilight realm at 40 s and no line ever shows it back: from 40 s its realm is unknown
    pull, carries, ev = _fire_at_spot_a(enter=40.0)
    spans = carries[0]["realm_spans"]
    assert spans["20"] == [(40.0, 1e9, True, True)] and carries[0]["realm_unbounded"] == []  # judged: bounded at 16 s
    physical, _, _ = _replay_hits(*_fire_at_spot_a())
    hits, _, unknown = _replay_hits(pull, carries, ev)
    assert 20 <= hits <= 24 and hits + unknown == physical  # the ticks after 40 s are counted nowhere
    # the log can hold none of them: a normal fire tick on member 20 is physical-only evidence that bounds its span
    tick = [[40.0 + 5.0, "DAMAGE", 75882, -100, 20, 0]]
    assert G.realm_spans(sorted(ev + tick), heroic=False)["20"] == [(40.0, 45.0, True, False)]
    # heroic: the npc stands in both realms (boss_halion.cpp HandleSummon), so the realm never decides its ticks
    for enter, leave in ((40.0, None), (10.0, 30.0), (40.0, 150.0)):
        pull, carries, ev = _fire_at_spot_a(enter, leave, difficulty=3)
        hits, _, unknown = _replay_hits(pull, carries, ev)
        assert 58 <= hits <= 60 and unknown == 0.0


def _drop_in_place(view):
    """A rule for hand counts: nobody moves, and a carrier ends its debuff where it stands on its first AI update."""
    return np.zeros_like(view.pos), view.carrying.copy()


def test_nothing_after_the_log_window_is_counted_on_either_side():
    # a 200 s pull: the window (and every carry's cutoff) ends at 202 s. Carrier 10 drops where it stands 0.2 s
    # after 180 s, with member 20 two yards away, both alone at RS spot B. Its fire lives 60 s, past the window, so
    # the log carries ticks the window leaves out.
    pull = synthetic_pull(apps=1)
    t0 = pull["start_ms"]
    x, y = H.SPOT_B[0] + H.HOME[0], H.SPOT_B[1] + H.HOME[1]
    pull["tracks"]["10"] = [[s, x, y, 100] for s in range(206)]
    pull["tracks"]["20"] = [[s, x + 2.0, y, 100] for s in range(206)]
    ms = t0 + 180_000
    lines = [[ms, "AURA_APPLIED", 74562, -1, 10, 0], [ms, "AURA_APPLIED", 74567, 10, 10, 0],
             [ms + 200, "AURA_REMOVED", 74562, -1, 10, 0], [ms + 210, "DAMAGE", 74607, 10, 20, 0],
             [ms + 250, "AURA_APPLIED", 74629, -100, -100, 0]]
    lines += [[ms + 1300 + 1000 * j, "DAMAGE", 75882, -100, g, 0] for j in range(59) for g in (10, 20)]
    ev = G._pull_events(pull, {"events": sorted(lines)})
    carries = G.carries_from_log(pull, ev)
    c = carries[0]
    # measured: ticks at 181.3 + j s up to 202 s, j = 0..20, on each of them
    assert c["observed_until_s"] == 202.0 and c["fire_past_window"] is True
    assert (c["fire_self"], c["fire_other"], c["blast_victims"]) == (21, 21, ["20"])
    # simulated, by hand: the drop at 0.2 or 0.3 s, ticks at drop + (0-0.3 s) + k: k = 1..21 by the cutoff (22 s)
    sim = G.replay_carries(_drop_in_place, pull, carries, ev, runs=8, crowd="tracks")
    full = G.replay_carries(_drop_in_place, pull, carries, ev, runs=8, crowd="rule")
    assert [(r["fire_self"], r["fire_other"], r["blast"], r["truncated"]) for r in sim + full] == \
        [(21.0, 21.0, 1.0, True)] * 2
    t = G._pull_totals(carries, sim, full)
    checks, gap = G._checks(t)
    assert gap == "" and t["truncated"] == 1
    judged = [(checks[k]["simulated"], checks[k]["measured"], checks[k]["state"])
              for k in (G.HITS, G.SELF, G.HITS_RULE)]
    assert judged ==[(22.0, 22, "informative"), (21.0, 21, "informative"), (22.0, 22, "informative")]
    assert G.verdict(checks) == ("PASSED", True)  # a faithful replay agrees with the log, as counted by hand
    # simulated to the fire's end, as before this fix: 59 ticks on the carrier against the log's 21, a false FAILED
    c["observed_until_s"] = float("inf")
    old = [G.replay_carries(_drop_in_place, pull, carries, ev, runs=8, crowd=crowd) for crowd in ("tracks", "rule")]
    assert old[0][0]["fire_self"] == 59.0 and old[0][0]["truncated"] is False
    assert G.verdict(G._checks(G._pull_totals(carries, *old))[0]) == ("FAILED (kill: fidelity)", False)


def test_a_carry_well_inside_the_window_replays_exactly_as_before():
    pull = synthetic_pull()
    ev = G._pull_events(pull, synthetic_log(pull, [("10", 16.0), ("11", 41.0)]))
    carries = G.carries_from_log(pull, ev)
    assert [c["observed_until_s"] for c in carries] == [202.0, 202.0]

    def rows(cut, crowd):
        for c in carries:
            c["observed_until_s"] = cut
        return G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=4, crowd=crowd)

    for crowd in ("tracks", "rule"):
        before = rows(float("inf"), crowd)  # no cutoff at all: the replay as it ran before this fix
        assert rows(202.0, crowd) == before
        # a cutoff that stops carry 41's replay (natural end 133 s) after its fire has burnt out changes nothing
        assert rows(125.0, crowd) == before and not any(r["truncated"] for r in before)


def test_the_window_stops_at_the_next_pull_and_the_gate_lists_truncated_carries(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(G, "replay_carries", _fixed_replay)
    p1 = synthetic_pull("p1", seconds=130)
    p2 = synthetic_pull("p2", start_ms=p1["end_ms"] + 3000)  # 3 s after p1 ends: p1's window ends at 131 s, not 132
    assert (G.observed_until(p1), G.observed_until(p1, p2["start_ms"])) == (132.0, 131.0)
    late = {"events": [[p1["start_ms"] + 131_000, "DAMAGE", 75882, -100, 20, 0],
                       [p1["start_ms"] + 131_500, "DAMAGE", 75882, -100, 20, 0]]}
    assert [e[0] for e in G._pull_events(p1, late, p2["start_ms"])] == [131.0]
    (tmp_path / "halion_pulls.json").write_text(json.dumps([p1, p2]), encoding="utf-8")
    events = sorted(_pool_events(p1, 0) + _pool_events(p2, 50))
    (tmp_path / "log_halion.json").write_text(json.dumps({"events": events}), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    res = out["log_gate"]
    # p1's carries dropped at 93.5 and 118.5 s leave fires that outlive 131 s: kept, and counted as truncated
    assert res["carries"] == 10 and res["truncated_carries"] == 2
    assert [(r["pull"], r["truncated"]) for r in res["per_pull"]] == [("p1", 2), ("p2", 0)]
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        monkeypatch.setenv(var, "4")  # main() sets these outright; restored after the test
    from leeroy_dojo.microsim.__main__ import main
    main(["--data", str(tmp_path), "--arena", "halion", "gate", "--runs", "4"])
    printed = capsys.readouterr().out
    assert "pull p1: 5 carries, 5 fires linked, 2 truncated by the log window" in printed
    assert "truncated by the log window: 2 of 10 judged carries" in printed


# --- fix round 6: the meteor ping-pong through the replay, each recorded difficulty in the comparison --------------

def _meteor_mid_carry(target, at=16.6, recorded=16):
    """Carry 10 (applied 16 s, a healer 24 yd from RS spot A and 69 yd from B) with a logged Meteor Strike on
    `target` at `at` s while it runs (the recorder floors that meteor to `recorded`); member 20 stands at spot B."""
    pull = synthetic_pull(apps=1, meteors=(recorded,))
    x, y = H.SPOT_B[0] + H.HOME[0], H.SPOT_B[1] + H.HOME[1]
    pull["tracks"]["20"] = [[s, x, y, 100] for s in range(200)]
    log = synthetic_log(pull, [("10", 16.0)])
    log["events"] = sorted(log["events"] + [[pull["start_ms"] + int(at * 1000), "CAST_SUCCESS", 74637, -1, target, 0]])
    ev = G._pull_events(pull, log)
    return pull, G.carries_from_log(pull, ev), ev


def _freeze_parity(monkeypatch):
    """The replay as it was before this fix: the parity held at its value at the carry's start."""
    clock = G._parity_clock

    def frozen(*a, **k):
        start = clock(*a, **k)(0.0)
        return lambda t: (start[0].copy(), *start[1:])

    monkeypatch.setattr(G, "_parity_clock", frozen)


def test_a_meteor_mid_carry_turns_the_carrier_to_the_other_spot(monkeypatch):
    # a raid member's meteor at 16.6 s flips the ping-pong while carrier 10 runs to spot A (it would reach A at about
    # 17.4 s): the carrier turns for spot B and drops there, on member 20
    pull, carries, ev = _meteor_mid_carry(target=21)
    assert G.parity_at(pull, ev, 16.0) == (0, "log") and G.parity_at(pull, ev, 18.5) == (1, "log")
    rows = [G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=8, crowd=crowd)[0] for crowd in ("tracks",
                                                                                                         "rule")]
    for row in rows:
        assert (row["parity"], row["parity_how"]) == (1, "log")  # in force at the drop, not at the application
        assert row["drop_dist"] <= 4.0 + 1e-6  # from spot B, the one in force when it dropped
        assert min(row["carry_s"]) > 3.5  # 1.1 s to A, then about 69 yd back across to B on Nitro Boosts
    assert rows[0]["blast"] == 1.0 and 58 <= rows[0]["fire_other"] <= 60  # member 20, at spot B, the whole fire
    # the measured drop is read against spot B too: carrier 10's logged drop (its 1 Hz track) is 68.7 yd from it
    drop = G._drop_point(pull, carries[0])
    assert G._measured_drop_dist(pull, ev, carries[0]) == pytest.approx(
        np.hypot(drop[0] - H.HOME[0] - H.SPOT_B[0], drop[1] - H.HOME[1] - H.SPOT_B[1]))
    # frozen at the application, as before: it drops at spot A, 85 yd from member 20, and nobody is hit
    _freeze_parity(monkeypatch)
    (old,) = G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=8, crowd="tracks")
    assert (old["blast"], old["fire_other"]) == (0.0, 0.0) and max(old["carry_s"]) < 2.0


def test_a_carry_with_no_meteor_inside_replays_exactly_as_before(monkeypatch):
    # meteors at 22 and 62 s, logged and recorded: before, between and after the two carries, never inside one (the
    # replays run on past them after the drops, which the ping-pong cannot change)
    pull = synthetic_pull(meteors=(22, 62))
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)])
    log["events"] = sorted(log["events"] + [[pull["start_ms"] + s * 1000, "CAST_SUCCESS", 74637, -1, 21, 0]
                                            for s in (22, 62)])
    ev = G._pull_events(pull, log)
    carries = G.carries_from_log(pull, ev)
    now = {crowd: G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=4, crowd=crowd)
           for crowd in ("tracks", "rule")}
    assert [(r["parity"], r["parity_how"]) for r in now["tracks"]] == [G.parity_at(pull, ev, c["applied_s"])
                                                                       for c in carries] == [(0, "log"), (1, "log")]
    _freeze_parity(monkeypatch)
    for crowd, rows in now.items():
        assert G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=4, crowd=crowd) == rows


def test_a_mid_carry_meteor_at_either_rs_tank_spot_does_not_flip(monkeypatch):
    # on the main tank at the tank spot, or on a member at the tank's meteor escape spot: the ping-pong stays put
    x, y = H.TANK_METEOR_SPOT[0] + H.HOME[0], H.TANK_METEOR_SPOT[1] + H.HOME[1]
    cases = []
    for target in (2, 22):
        pull, carries, ev = _meteor_mid_carry(target=target)
        if target == 22:
            pull["tracks"]["22"] = [[s, x, y, 100] for s in range(200)]
        assert np.hypot(*(np.asarray(A._at(pull["tracks"][str(target)], 16.6)[:2]) - np.asarray(H.HOME))
                        - np.asarray(H.TANK_SPOT if target == 2 else H.TANK_METEOR_SPOT)) < 0.5
        (row,) = G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=8, crowd="tracks")
        assert (row["parity"], row["blast"], row["fire_other"]) == (0, 0.0, 0.0)  # it dropped at spot A
        cases.append((pull, carries, ev, row))
    _freeze_parity(monkeypatch)
    for pull, carries, ev, row in cases:
        assert G.replay_carries(HR.CurrentRule(), pull, carries, ev, runs=8, crowd="tracks") == [row]


def test_the_parity_clock_flips_each_runs_own_value_and_splits_on_a_meteor_it_cannot_place():
    pull = synthetic_pull()  # no meteor recorded or logged by 30 s: from then on the parity is unknown
    meteors = [[41.0, "CAST_SUCCESS", 74637, -1, 21, 0],   # a raid member: flips
               [43.0, "CAST_SUCCESS", 74637, -1, 0, 0]]    # its target not logged: may or may not flip
    clock = G._parity_clock(pull, meteors, 40.0, 8)
    r = np.arange(8)
    values, par, how = clock(0.5)
    assert par is None and how == "no meteor logged by 30 s" and list(values) == list(r % 2)  # the split, as before
    assert list(clock(1.5)[0]) == list(1 - r % 2)  # each run's own value flipped
    assert list(clock(3.5)[0]) == list((1 - r % 2) ^ ((r >> 1) & 1))  # split once more, on the next bit
    with pytest.raises(ValueError):
        clock(1.0)  # forward only
    # known at the start: every run holds the log's parity; a meteor it cannot place splits the runs on r % 2
    known = synthetic_pull(meteors=(22,))
    clock = G._parity_clock(known, [[22.0, "CAST_SUCCESS", 74637, -1, 0, 0]], 21.0, 8)
    assert list(clock(0.5)[0]) == [0] * 8 and clock(0.5)[1] == 0
    values, par, how = clock(1.5)
    assert par is None and how == "a meteor target not logged or not tracked" and list(values) == list(r % 2)
    # the recorder floors a meteor's second: between its 16 s and the log's 16.6 s the counts differ for a moment,
    # and no run moves until the logged meteor flips them all
    pull, _, ev = _meteor_mid_carry(target=21)
    clock = G._parity_clock(pull, ev, 16.0, 8)
    values, par, how = clock(0.3)
    assert par is None and how.startswith("recorder 1 meteors, log 0") and list(values) == [0] * 8
    assert list(clock(0.7)[0]) == [1] * 8 and clock(0.7)[1:] == (1, "log")


def test_a_pulls_difficulty_is_read_once_and_never_defaulted():
    assert [G.pull_difficulty({"size": s, "difficulty": d}) for s, d in ((10, 0), (25, 1), (10, 2), (25, 3))] == \
        ["10", "25", "10h", "25h"]
    for bad in ({"size": 40, "difficulty": 1}, {"size": 25, "difficulty": None}, {"size": 25}, {"difficulty": 3}):
        assert G.pull_difficulty(bad) is None
        with pytest.raises(ValueError, match="difficulty cannot be read"):
            G._diff(dict(bad, id="px"))


def test_compare_evaluates_each_recorded_difficulty_under_its_own_rules(tmp_path, monkeypatch, capsys):
    p10 = synthetic_pull("p10")  # 10-player normal
    p10["size"], p10["difficulty"] = 10, 0
    p25h = synthetic_pull("p25h", start_ms=2_000_000)  # 25-player heroic
    p25h["difficulty"] = 3
    bad = synthetic_pull("pbad", start_ms=3_000_000)
    bad["difficulty"] = None
    (tmp_path / "halion_pulls.json").write_text(json.dumps([p25h, bad, p10]), encoding="utf-8")
    calls = []

    class Fake:
        def as_dict(self):
            return {"hits_other_per_cast": 0.0}

    def evaluate(rule, layouts, **kw):
        calls.append((sorted({lay.pull.split("@")[0] if lay.pull else "synthetic" for lay in layouts}), len(layouts),
                      kw["difficulty"]))
        return Fake()

    monkeypatch.setattr(HR, "evaluate", evaluate)
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        monkeypatch.setenv(var, "4")
    from leeroy_dojo.microsim.__main__ import main
    assert main(["--data", str(tmp_path), "--arena", "halion", "compare", "--runs", "2"]) == 0
    # each group twice (the current rule, then standing still), its difficulty passed explicitly; pbad is in none
    assert calls == [(["p10"], 4, "10")] * 2 + [(["p25h"], 4, "25h")] * 2 + [(["synthetic"], 8, "25h")] * 2
    out = json.loads((tmp_path / "halion_compare.json").read_text(encoding="utf-8"))
    assert [(r["layouts"], r["difficulty"], r["n_layouts"]) for r in out["table"][::2]] == [
        ("recorded casts, raid standing", "10", 4), ("recorded casts, raid standing", "25h", 4),
        ("RS formation (synthetic)", "25h", 8)]
    assert out["left_out"] == [{"pull": "pbad", "size": 25, "difficulty": None}]
    assert "pull pbad: difficulty cannot be read (size 25, difficulty None): left out" in capsys.readouterr().out
