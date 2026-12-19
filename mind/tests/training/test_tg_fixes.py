"""What to fix first: a read-only join of stored harm against the raid playbooks, ranked."""

from datetime import datetime, timezone
import hashlib
import json

from leeroy_mind import raidplay
from leeroy_mind.training import cli
from leeroy_mind.training.fixes import classify, fixes_report, responder_counts
from leeroy_mind.training.hurt import SpellNames

from .test_tg_hurt import OWNER, book, save

FESTER_GAS = 69240      # icc.festergut.vile_gas, 10-man: stock playerbots spreads for it
FESTER_GAS_25H = 73174  # the same name, an id the playbook does not list
DND = 71001             # icc.deathwhisper.death_and_decay, 10-man: the responder answers it
AURA = 999              # a spell no Deathwhisper mechanic names
NAMES = {FESTER_GAS: "Vile Gas", FESTER_GAS_25H: "Vile Gas", DND: "Death and Decay", AURA: "Aura of Darkness"}
T0 = 1_796_000_000_000


def _seed(fake):
    with fake.conn:
        fake.conn.execute("INSERT INTO meta(key,value) VALUES ('human_guid','1')")
    # Deathwhisper 10, three offline wipes: Aura of Darkness kills twice a pull; D&D hits and kills once.
    for n in range(3):
        save(fake, f"dw{n}", boss=1, start=T0 + n * 600_000, kind="offline",
             members=((101, "ranged", ((DND, 3000, 6),)), (102, "melee", ((DND, 1000, 2),)), (103, "tank", ())),
             deaths=((101, AURA), (102, AURA)) + (((101, DND),) if n == 0 else ()),
             failures=(("behind", "behind", 102, 40),))
    # Festergut 10, one of his wipes: the stock-handled Vile Gas kills three, the unlisted id one,
    # the tank dies to melee, and his own death is not the cast's.
    save(fake, "fg", boss=4, start=T0 + 3_000_000, kind="his",
         members=((101, "ranged", ((FESTER_GAS, 3000, 3), (FESTER_GAS_25H, 900, 2))), (103, "tank", ()),
                  (104, "ranged", ()), (105, "ranged", ()), (OWNER, "ranged", ((FESTER_GAS, 9999, 9),))),
         deaths=((101, FESTER_GAS), (104, FESTER_GAS), (105, FESTER_GAS), (102, FESTER_GAS_25H), (103, 0),
                 (OWNER, FESTER_GAS)))
    return SpellNames(book(NAMES))


def _by_title(report):
    return {(i["boss"], i["title"]): i for i in report["items"]}


def test_classes_follow_the_playbook():
    pb = raidplay.load()
    assert classify(pb.mechanic("icc.festergut.vile_gas")) == "stock_claims"
    assert classify(pb.mechanic("icc.deathwhisper.death_and_decay")) == "rule_fires"
    assert classify(pb.mechanic("toc.beasts.paralytic_toxin")) == "unhandled"
    assert classify(pb.mechanic("icc.marrowgar.enrage")) == "throughput"
    assert classify(pb.mechanic("icc.deathwhisper.touch_of_insignificance")) == "threat_tank"


def test_the_join_ranks_recurring_deaths_and_names_each_class(fake):
    report = fixes_report(fake.conn, spells=_seed(fake))
    items = _by_title(report)
    aura = items["Lady Deathwhisper", "Aura of Darkness"]
    assert (aura["rank"], aura["cls"], aura["deaths"], aura["members_dead"], aura["pulls"], aura["wipes"]) == (
        1, "unnamed", 6, 2, 3, 3)
    assert aura["weight"] == 18 and aura["contexts"] == ["631:1:0"] and aura["by_kind"] == {"offline": 3}
    dnd = items["Lady Deathwhisper", "Death and Decay"]
    assert (dnd["cls"], dnd["mechanic"], dnd["deaths"], dnd["hits"], dnd["members_hit"], dnd["pulls"]) == (
        "rule_fires", "icc.deathwhisper.death_and_decay", 1, 24, 2, 3)
    assert dnd["activations"] is None  # the logs were not read
    [gas] = [i for i in report["items"] if i["mechanic"] == "icc.festergut.vile_gas"]
    assert gas["cls"] == "stock_claims" and gas["deaths"] == 3 and gas["hits"] == 3  # his death and hits left out
    threat = items["Lady Deathwhisper", "Threat and tanking"]
    assert threat["cls"] == "threat_tank" and threat["failures"] == {"behind": 120} and threat["deaths"] == 0
    tank = items["Festergut", "Threat and tanking"]
    assert (tank["deaths"], tank["tank_deaths"]) == (1, 1)
    assert [i["rank"] for i in report["items"]] == list(range(1, len(report["items"]) + 1))
    assert report["pulls"] == 4 and report["responder"] == "not_read" and report["trivial_pulls"] == 0


def test_a_same_named_spell_is_never_merged_into_the_mechanic(fake):
    report = fixes_report(fake.conn, spells=_seed(fake))
    unlisted = [i for i in report["items"] if i["cls"] == "unnamed" and i["boss"] == "Festergut"]
    assert [(i["title"], i["like"], i["spells"], i["deaths"], i["hits"]) for i in unlisted] == [
        ("Vile Gas", "icc.festergut.vile_gas", [FESTER_GAS_25H], 1, 2)]
    assert report["data_gaps"]["missing_hit_ids"] == [dict(
        like="icc.festergut.vile_gas", title="Vile Gas", spells=[FESTER_GAS_25H], deaths=1, hits=2,
        contexts=["631:4:0"])]
    assert dict(mechanic="icc.festergut.vile_gas", deaths=3, members=3) in report["data_gaps"]["stock_with_deaths"]


def test_responder_activations_join_by_context_and_mechanic(fake):
    report = fixes_report(fake.conn, spells=_seed(fake),
                          responses={("631:1:0", "icc.deathwhisper.death_and_decay"): (5, 12)})
    dnd = _by_title(report)["Lady Deathwhisper", "Death and Decay"]
    assert (dnd["activations"], dnd["moved"]) == (5, 12) and report["responder"] == "read"
    assert _by_title(report)["Lady Deathwhisper", "Aura of Darkness"]["activations"] is None


def test_trivial_pulls_still_count_and_are_labelled(fake):
    spells = _seed(fake)
    with fake.conn:
        fake.conn.execute("UPDATE tg_pull SET end_ms=start_ms+5000 WHERE id='dw2'")  # a 5 s wipe: never trivial
    save(fake, "dwkill", boss=1, start=T0 + 2_000_000, outcome="killed", kind="offline",
         members=((101, "ranged", ((DND, 500, 1),)),))
    with fake.conn:
        fake.conn.execute("UPDATE tg_pull SET end_ms=start_ms+2000 WHERE id='dwkill'")  # a 2 s deathless kill
    report = fixes_report(fake.conn, spells=spells)
    items = _by_title(report)
    assert items["Lady Deathwhisper", "Aura of Darkness"]["trivial_pulls"] == 0
    dnd = items["Lady Deathwhisper", "Death and Decay"]
    assert (dnd["pulls"], dnd["hits"], dnd["trivial_pulls"]) == (4, 25, 1)
    assert report["trivial_pulls"] == 1 and report["trivial"] == {"short": 1}


def test_since_kinds_and_top_bound_the_read(fake):
    spells = _seed(fake)
    assert fixes_report(fake.conn, spells=spells, since_ms=T0 + 2_000_000)["pulls"] == 1
    assert fixes_report(fake.conn, spells=spells, kinds=("his",))["pulls"] == 1
    assert len(fixes_report(fake.conn, spells=spells, top=2)["items"]) == 2
    assert fixes_report(fake.conn, kinds=())["items"] == []


def _line(ms, mechanic, *, instance=77, members=3):
    stamp = datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return (f"{stamp} mechanic_response id={mechanic} spell={DND} kind=avoid_ground members={members} "
            f"map=631 instance={instance} cancelled=false\n")


def test_responder_counts_assign_only_whole_seconds_inside_one_pull(fake, tmp_path):
    _seed(fake)
    native = tmp_path / "native"
    native.mkdir()
    (tmp_path / "logs").mkdir()
    (native / "Server.log").write_text("".join((
        _line(T0 + 10_000, "icc.deathwhisper.death_and_decay"),
        _line(T0 + 20_000, "icc.deathwhisper.death_and_decay", members=2),
        _line(T0 + 30_000, "icc.deathwhisper.death_and_decay", instance=78),   # another instance
        _line(T0 + 40_000, "icc.festergut.vile_gas"),                          # not this boss's mechanic
        _line(T0 + 300_000, "icc.deathwhisper.death_and_decay"))),             # between pulls
        encoding="utf-8")
    counts, coverage = responder_counts(fake.conn, native, tmp_path, tz=timezone.utc)
    assert counts == {("631:1:0", "icc.deathwhisper.death_and_decay"): (2, 5)}
    assert coverage["assigned"] == 2 and coverage["unassigned"] == 3 and coverage["complete"] is False


def test_cli_fixes_is_read_only(fake, tmp_path, capsys, monkeypatch):
    _seed(fake)
    monkeypatch.setattr(cli, "_spell_book", lambda root: book(NAMES))
    path = tmp_path / "mind.db"
    before = hashlib.sha256(path.read_bytes()).digest()
    assert cli.training_main(["fixes", "--no-logs", "--data-dir", str(tmp_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["items"][0]["title"] == "Aura of Darkness" and result["responder"] == "not_read"
    assert "logs" not in result
    assert hashlib.sha256(path.read_bytes()).digest() == before and not (tmp_path / "mind.lock").exists()


def test_melee_deaths_go_to_their_killer(fake):
    # tg_death.source is the killer's creature entry: the boss's melee is threat and tanking, a
    # mechanic's add's melee is that mechanic, any other creature's is its own item.
    spells = _seed(fake)
    with fake.conn:
        for guid, source in ((104, 36855), (105, 37890), (106, 36829), (107, 36829), (108, 0)):
            fake.conn.execute("INSERT INTO tg_death(pull,guid,at_ms,spell,source,x,y,hits) "
                              "VALUES ('dw1',?,2000,6603,?,0,0,'[]')", (guid, source))
    items = _by_title(fixes_report(fake.conn, spells=spells, top=50))
    boss = items["Lady Deathwhisper", "Threat and tanking"]
    assert (boss["deaths"], boss["members_dead"]) == (1, 1)
    adds = items["Lady Deathwhisper", "Cult Fanatics and Adherents"]
    assert (adds["mechanic"], adds["cls"], adds["deaths"]) == ("icc.deathwhisper.cult_adds", "stock_claims", 1)
    other = items["Lady Deathwhisper", "Melee by creature 36829"]
    assert (other["cls"], other["deaths"], other["members_dead"], other["mechanic"]) == ("unnamed", 2, 2, None)
    assert items["Lady Deathwhisper", "Melee or untagged, no creature"]["deaths"] == 1
    # Festergut's tank was killed by Festergut himself (36626): threat and tanking, as before.
    assert items["Festergut", "Threat and tanking"]["tank_deaths"] == 1


def test_an_adds_check_names_its_creatures_too():
    from leeroy_mind.training.fixes import _Boss
    book = _Boss(raidplay.load().boss(631, 1), SpellNames())
    assert book.by_add[37890].id == "icc.deathwhisper.cult_adds"
    assert book.by_add[38222].id == "icc.deathwhisper.cult_adds"  # only the adds check lists it
    assert 36855 in book.creatures and 36829 not in book.by_add


def test_a_shared_check_gives_each_failure_to_the_mechanic_it_names():
    # Codex review on #540: never by playbook order. The Beasts' toxin check is shared by Paralytic
    # Toxin and Burning Bile; Lana'thel's spread check by Pact (which it exempts) and Twilight Bloodbolt.
    from leeroy_mind.training.fixes import _Boss
    pb = raidplay.load()
    beasts = _Boss(pb.boss(649, 0), SpellNames())
    check, [bile] = beasts.failure("debuff", "Burning Bile")
    assert (check.id, bile.id) == ("toc.beasts.check_toxin", "toc.beasts.burning_bile")
    assert [m.id for m in beasts.failure("debuff", "Paralytic Toxin")[1]] == ["toc.beasts.paralytic_toxin"]
    lanathel = _Boss(pb.boss(631, 8), SpellNames())
    assert [m.id for m in lanathel.failure("spread", "spread")[1]] == ["icc.lanathel.twilight_bloodbolt"]
    # Nothing tells the Horsemen's two mark mechanics apart without spell names: kept on the check.
    horsemen = _Boss(pb.boss(533, 12), SpellNames())
    assert sorted(m.id for m in horsemen.failure("debuff", "Mark of Korth'azz")[1]) == [
        "naxx.horsemen.marks", "naxx.horsemen.marks_slow"]
    assert beasts.failure("debuff", "Not a key") is None


def test_shared_check_failures_reach_the_right_item(fake):
    spells = _seed(fake)
    save(fake, "lt", boss=8, start=T0 + 4_000_000, kind="offline", members=((101, "ranged", ()),),
         failures=(("spread", "spread", 101, 30),))
    save(fake, "hm", boss=12, start=T0 + 4_100_000, kind="offline", members=((103, "tank", ()),),
         failures=(("debuff", "Mark of Korth'azz", 103, 2),))
    with fake.conn:  # save() writes ICC rows; make this one the Four Horsemen (Naxx 10)
        fake.conn.execute("UPDATE tg_pull SET map=533, context='533:12:0' WHERE id='hm'")
    items = _by_title(fixes_report(fake.conn, spells=spells, top=50))
    bolt = items["Blood-Queen Lana'thel", "Twilight Bloodbolt"]
    assert (bolt["mechanic"], bolt["failures"]) == ("icc.lanathel.twilight_bloodbolt", {"spread": 30})
    assert ("Blood-Queen Lana'thel", "Pact of the Darkfallen") not in items
    marks = items["the Four Horsemen", "Mark of Korth'azz (naxx.horsemen.check_marks)"]
    assert (marks["cls"], marks["mechanic"], marks["failures"]) == ("threat_tank", None, {"debuff": 2})
    assert marks["candidates"] == ["naxx.horsemen.marks", "naxx.horsemen.marks_slow"]
