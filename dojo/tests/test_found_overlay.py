"""The brc-foundation-stim overlay: mod-leeroy on for the synthetic guild only, its identity filled from the dojo's
own characters schema and never the live install's, and the bridge on the dojo's own port (brc-dojo-gate 2b, the
foundation's in-world stimuli)."""

import copy
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from leeroy_dojo.realm import conf, mysql, provision
from leeroy_dojo.realm.layout import LayoutError
from test_realm import RULES, Synthetic

STIM = "brc-foundation-stim"
LEEROY = "modules/mod_leeroy.conf"
GATE, CLEAR, MANA = "dungeon-gate", "modules/mod_dungeon_clear.conf", "DungeonClear.RestManaPct"
HEALTH, SMART, PAUSE = "DungeonClear.RestHealthPct", "DungeonClear.SmartRest", "DungeonClear.TestRun.PauseGraceS"
REST = (MANA, HEALTH, SMART, PAUSE)
CLEAR_DIST = ("DungeonClear.RestHealthPct = 0\nDungeonClear.RestManaPct = 0\nDungeonClear.SmartRest = 0\n"
              "DungeonClear.OfflineValithria = 0\nAppender.DungeonClear = \"\"\n"
              "DungeonClear.TestRun.DriverCharacter = \"\"\nDungeonClear.TestRun.DriverAccount = \"\"\n"
              "DungeonClear.TestRun.PauseGraceS = 60\n")
OWNER, GUILD, DOJORAID = 1001, 42, 7
DIST = ("Leeroy.Enable = 1\nLeeroy.HumanGuid = 0\nLeeroy.GuildId = 0\nLeeroy.Bridge.Host = \"127.0.0.1\"\n"
        "Leeroy.Bridge.Port = 7878\nLeeroy.LevelFollow.Enable = 1\n")


def rules_with(edit, overlay=STIM):
    data = json.loads(RULES.read_text(encoding="utf-8"))
    edit(data["overlays"][overlay]["files"])
    return data


class FakeDojoDb:
    """Answers provision's three identity reads from the dojo's own schemas."""

    def __init__(self, accounts=((DOJORAID,),), owners=((OWNER, DOJORAID),), guilds=((GUILD, OWNER),)):
        self.answers = {"account": accounts, "characters": owners, "guild": guilds}
        self.seen = []

    def query(self, sql, database=None, timeout=None):
        self.seen.append((database, sql))
        for table, rows in self.answers.items():
            if f"FROM {table} " in sql:
                return [tuple(str(v) for v in row) for row in rows]
        raise AssertionError(f"unexpected query {sql}")


class OverlayRulesTest(unittest.TestCase):
    def test_the_overlay_lifts_the_cap_and_fills_mod_leeroy_s_identity(self):
        self.assertEqual(conf.load_rules(RULES, STIM)["worldserver.conf"].training["MaxPlayerLevel"], "90")
        self.assertNotIn(LEEROY, conf.load_rules(RULES, STIM))
        self.assertEqual(conf.overlay_extras(RULES, STIM), {LEEROY: {
            "Leeroy.Enable": "1", "Leeroy.HumanGuid": conf.Fill("fixture-owner"),
            "Leeroy.GuildId": conf.Fill("fixture-guild")}})

    def test_no_other_overlay_and_no_overlay_turn_mod_leeroy_on(self):
        self.assertEqual(conf.overlay_extras(RULES, None), {})
        self.assertEqual(conf.overlay_extras(RULES, "brc-foundation"), {})

    def refuses(self, edit, words, overlay=STIM):
        path = Path(self.tmp) / "rules.json"
        path.write_text(json.dumps(rules_with(edit, overlay)), encoding="utf-8")
        with self.assertRaisesRegex(conf.ConfError, words):
            conf.load_rules(path)

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="dojo-overlay-")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_fill_belongs_to_mod_leeroy_s_identity_only(self):
        self.refuses(lambda f: f["worldserver.conf"].update(
            MaxPlayerLevel={"fill": "fixture-owner", "why": "x"}), "only .* filled")
        self.refuses(lambda f: f[LEEROY].update({"Leeroy.LevelFollow.Enable": {"fill": "fixture-guild", "why": "x"}}),
                     "only .* filled")

    def test_the_identity_is_never_a_literal(self):
        self.refuses(lambda f: f[LEEROY].update({"Leeroy.HumanGuid": {"value": "5", "why": "x"}}), "must be filled")
        self.refuses(lambda f: f[LEEROY].update({"Leeroy.GuildId": {"value": "5", "fill": "fixture-guild", "why": "x"}}),
                     "must be filled")

    def test_each_identity_key_takes_its_own_marker(self):
        self.refuses(lambda f: f[LEEROY].update({"Leeroy.HumanGuid": {"fill": "fixture-guild", "why": "x"}}),
                     "fixture-owner")

    def test_the_bridge_is_an_isolation_key(self):
        for key in ("Leeroy.Bridge.Port", "Leeroy.Bridge.Host"):
            with self.subTest(key=key):
                self.refuses(lambda f: f[LEEROY].update({key: {"value": "7878", "why": "x"}}), "isolation key")

    def test_no_other_module_file(self):
        self.refuses(lambda f: f.update({"modules/mod_other.conf": {"Other.Enable": {"value": "1", "why": "x"}}}),
                     "do not cover")

    def test_an_overlay_sets_nothing_of_dungeon_clear_but_the_mana_its_groups_drink_up_to(self):
        """PM 2026-12-25: this opens a check, so only as wide as its one key."""
        for key in ("DungeonClear.RestHealthPct", "DungeonClear.SmartRest", "DungeonClear.TestRun.PauseGraceS",
                    "DungeonClear.TestRun.DriverCharacter", "DungeonClear.TestRun.DriverAccount"):
            with self.subTest(key=key):
                self.refuses(lambda f: f.setdefault(CLEAR, {}).update({key: {"value": "1", "why": "x"}}),
                             f"{key} in {CLEAR} is no key an overlay may set", GATE)

    def test_an_overlay_s_key_and_file_are_taken_by_their_exact_names(self):
        """The core knows a key by its exact case, and so does the check."""
        self.refuses(lambda f: f[CLEAR].update({MANA.lower(): {"value": "1", "why": "x"}}),
                     f"{MANA.lower()} in {CLEAR} is no key an overlay may set", GATE)
        self.refuses(lambda f: f.update({"modules/Mod_Dungeon_Clear.conf": {MANA: {"value": "1", "why": "x"}}}),
                     "which the rules do not cover", GATE)

    def test_the_preflight_holds_the_same_table(self):
        """preflight.ps1 holds its own copy: a key changed in one alone would pass the wrong half."""
        text = (RULES.parent / "preflight.ps1").read_text(encoding="utf-8")
        table = text[text.index("$DojoOverlayExtraFiles"):text.index("$overlayValues = @{}")]
        found = {}
        for name, body in re.findall(r"^    '([^']+)' = @\{(.*?)^    \}", table, re.M | re.S):
            spec = found[name] = {}
            for column, value in re.findall(r"^        (\w+) = (.*)$", body, re.M):
                words = re.findall(r"'([^']+)'", value)
                spec[column] = (dict(zip(words[::2], words[1::2])) if value.startswith("@{") else
                                set(words) if value.startswith("@(") else words[0])
        self.assertEqual(found, {name: {column: set(v) if isinstance(v, frozenset) else v for column, v in spec.items()}
                                 for name, spec in conf.EXTRA_FILES.items()})
        self.assertEqual({name: (spec.get("allowed"), spec.get("stock")) for name, spec in found.items()},
                         {LEEROY: (None, None), CLEAR: ({MANA}, set(REST))})

    def test_mod_leeroy_on_needs_both_identities_filled(self):
        for key in ("Leeroy.HumanGuid", "Leeroy.GuildId"):
            with self.subTest(key=key):
                self.refuses(lambda f: f[LEEROY].pop(key), "both")

    def test_every_entry_says_why(self):
        self.refuses(lambda f: f[LEEROY].update({"Leeroy.GuildId": {"fill": "fixture-guild"}}), "reason")


class OverlayProvisionTest(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        (self.s.live_configs / "modules" / "mod_leeroy.conf").write_text(
            "Leeroy.Enable = 1\nLeeroy.HumanGuid = 2002\nLeeroy.GuildId = 9\n", encoding="utf-8")

    def tearDown(self):
        self.s.close()

    def provision(self, db=None, overlay=STIM, configure=None, bridge=None, name=LEEROY, before=None,
                  dist_text=None, **edits):
        lay = self.s.load(ports__leeroy=13444, **({"rules_overlay": overlay} if overlay else {}), **edits)
        if bridge is not None:
            lay.ports["leeroy"] = bridge  # past the layout's own refusal, to reach provision's
        rules_file = Path(lay.roots["source"]) / provision.RULES
        rules_file.parent.mkdir(parents=True, exist_ok=True)
        rules_file.write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
        dist = lay.build_bin / "configs" / (name + ".dist")
        dist.parent.mkdir(parents=True, exist_ok=True)
        dist.write_text(dist_text or (DIST if name == LEEROY else CLEAR_DIST), encoding="utf-8")
        (lay.configs / name).parent.mkdir(parents=True, exist_ok=True)
        if before is not None:
            (lay.configs / name).write_text(before, encoding="utf-8")
        (Path(lay.roots["build"]) / "dojo-configure.json").write_text(
            json.dumps(configure or {"raid_acceptance": True, "offline_acceptance": True}), encoding="utf-8")
        db = db or FakeDojoDb()
        with mock.patch.object(mysql, "read_client_cnf", return_value={"password": "fixture-only"}), \
                mock.patch.object(mysql, "Client", return_value=db), \
                mock.patch.object(mysql, "verify_identity", return_value=None), \
                mock.patch.object(mysql, "restrict_to_owner", return_value="fixture ACL"), \
                mock.patch.object(provision, "link_exe_configs", return_value=None):
            provision.write_configs(lay, only={name}, log=lambda _: None)
        return lay, conf.parse((lay.configs / name).read_text(encoding="utf-8")), db

    def test_the_overlay_turns_mod_leeroy_on_for_the_synthetic_guild_on_the_dojo_s_port(self):
        lay, got, db = self.provision()
        self.assertEqual((got["Leeroy.Enable"], got["Leeroy.HumanGuid"], got["Leeroy.GuildId"]), ("1", "1001", "42"))
        self.assertEqual((got["Leeroy.Bridge.Host"], got["Leeroy.Bridge.Port"]), ("127.0.0.1", "13444"))
        self.assertNotEqual(got["Leeroy.Bridge.Port"], "7878")
        self.assertEqual({database for database, _ in db.seen}, {lay.schemas["auth"], lay.schemas["characters"]})
        self.assertTrue(all("acore_" not in sql for _, sql in db.seen))

    def test_without_the_overlay_mod_leeroy_stays_off(self):
        for overlay in (None, "brc-foundation"):
            with self.subTest(overlay=overlay):
                _, got, db = self.provision(overlay=overlay)
                self.assertEqual((got["Leeroy.Enable"], got["Leeroy.HumanGuid"], got["Leeroy.GuildId"]), ("0", "0", "0"))
                self.assertEqual(db.seen, [])

    def test_a_gate_s_realm_gets_the_mana_and_nobody_looks_for_a_guild_it_does_not_have(self):
        for overlay in (GATE, "dungeon-gate-pulltrace", "tott-r8-trace"):
            with self.subTest(overlay=overlay):
                (self.s.live_configs / "modules" / "mod_leeroy.conf").unlink(missing_ok=True)
                nobody = FakeDojoDb(accounts=(), owners=(), guilds=())
                _, got, db = self.provision(db=nobody, overlay=overlay, name=CLEAR)
                self.assertEqual((got[MANA], got["DungeonClear.RestHealthPct"], got["DungeonClear.SmartRest"]),
                                 ("65", "0", "0"))
                self.assertEqual(got["DungeonClear.TestRun.DriverCharacter"], "Dojodriver")
                self.assertEqual(db.seen, [])

    def rest_after(self, **how):
        got = self.provision(name=CLEAR, **how)[1]
        return tuple(got[key] for key in REST)

    def test_the_mana_goes_with_its_overlay(self):
        """The template is the realm's own file, so a value an overlay wrote there would outlive it (#851 r1, I1)."""
        self.assertEqual([self.rest_after(overlay=overlay)[0] for overlay in (GATE, None, GATE, STIM)],
                         ["65", "0", "65", "0"])

    def test_every_provision_puts_the_rest_keys_back_to_stock_first(self):
        for key, value in ((MANA, "40"), (HEALTH, "85"), (SMART, "1"), (PAUSE, "300")):
            for overlay, mana in ((None, "0"), (GATE, "65")):
                with self.subTest(key=key, overlay=overlay):
                    self.assertEqual(self.rest_after(overlay=overlay, before=conf.render(CLEAR_DIST, {key: value})),
                                     (mana, "0", "0", "60"))

    def test_the_stock_values_are_the_module_s_own(self):
        other = conf.render(CLEAR_DIST, {PAUSE: "90", HEALTH: "5"})
        self.assertEqual(self.rest_after(overlay=GATE, before=CLEAR_DIST, dist_text=other), ("65", "5", "0", "90"))

    def test_a_dist_without_one_of_them_is_refused_by_name(self):
        for key in REST:
            older = "".join(line for line in CLEAR_DIST.splitlines(True) if not line.startswith(key + " "))
            with self.subTest(key=key), self.assertRaisesRegex(LayoutError, f"has no {re.escape(key)}"):
                self.provision(name=CLEAR, overlay=None, before=CLEAR_DIST, dist_text=older)

    def test_a_rest_key_that_stands_twice_in_the_realm_s_file_is_refused(self):
        """The core takes the first line of the two, and a reader here the last."""
        for key in REST:
            with self.subTest(key=key), self.assertRaisesRegex(conf.ConfError, f"{re.escape(key)} appears twice"):
                self.provision(name=CLEAR, overlay=None, before=f"{key} = 7\n" + CLEAR_DIST)

    def test_the_synthetic_guild_s_identity_colliding_with_live_s_is_refused(self):
        for live, words in (("Leeroy.HumanGuid = 1001\nLeeroy.GuildId = 9\n", "HumanGuid"),
                            ("Leeroy.HumanGuid = 2002\nLeeroy.GuildId = 42\n", "GuildId")):
            with self.subTest(live=live):
                (self.s.live_configs / "modules" / "mod_leeroy.conf").write_text(live, encoding="utf-8")
                with self.assertRaisesRegex(LayoutError, f"live install's {words}.*change the fixture"):
                    self.provision()

    def test_an_unreadable_live_identity_is_refused(self):
        (self.s.live_configs / "modules" / "mod_leeroy.conf").unlink()
        with self.assertRaisesRegex(LayoutError, "live mod_leeroy.conf"):
            self.provision()

    def test_the_identity_comes_only_from_the_dojo_s_fixture_rows(self):
        for db, words in ((FakeDojoDb(accounts=()), "DOJORAID"),
                          (FakeDojoDb(owners=()), "Dojomaster"),
                          (FakeDojoDb(owners=((OWNER, DOJORAID), (OWNER + 1, DOJORAID))), "Dojomaster"),
                          (FakeDojoDb(owners=((OWNER, DOJORAID + 1),)), "DOJORAID"),
                          (FakeDojoDb(guilds=()), "Dojo Acceptance"),
                          (FakeDojoDb(guilds=((GUILD, OWNER + 1),)), "leader"),
                          (FakeDojoDb(owners=((0, DOJORAID),)), "Dojomaster")):
            with self.subTest(words=words, answers=db.answers):
                with self.assertRaisesRegex(LayoutError, words):
                    self.provision(db=db)

    def test_provision_itself_refuses_mod_leeroy_on_at_a_live_port(self):
        with self.assertRaisesRegex(LayoutError, "live port"):
            self.provision(bridge=7878)

    def test_the_overlay_needs_the_offline_acceptance_build_s_bridge(self):
        with self.assertRaisesRegex(LayoutError, "OfflineAcceptance"):
            self.provision(configure={"raid_acceptance": True})


class BridgeGuardTest(unittest.TestCase):
    def test_mod_leeroy_on_means_loopback_on_the_dojo_s_own_port(self):
        s = Synthetic()
        try:
            lay = s.load(ports__leeroy=13444)
            on = {"Leeroy.Enable": "1", "Leeroy.Bridge.Host": "127.0.0.1", "Leeroy.Bridge.Port": "13444"}
            self.assertIsNone(provision.bridge_refusal(lay, on))
            self.assertIsNone(provision.bridge_refusal(lay, {**on, "Leeroy.Enable": "0", "Leeroy.Bridge.Port": "7878"}))
            for edit in ({"Leeroy.Bridge.Port": "7878"}, {"Leeroy.Bridge.Port": "13445"}, {"Leeroy.Bridge.Port": ""},
                         {"Leeroy.Bridge.Host": "0.0.0.0"}):
                with self.subTest(edit=edit):
                    self.assertIsNotNone(provision.bridge_refusal(lay, {**on, **edit}))
            for port in (7879, 7880, 7881):   # live even where the layout's production ports leave them out
                with self.subTest(port=port):
                    lay.ports["leeroy"] = port
                    self.assertIsNotNone(provision.bridge_refusal(lay, {**on, "Leeroy.Bridge.Port": str(port)}))
            lay.ports["leeroy"] = 13444
            self.assertIsNotNone(provision.bridge_refusal(s.load(), on))
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
