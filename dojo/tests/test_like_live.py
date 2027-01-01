"""The like-live overlay (PM 2026-12-30): dungeon-gate's realm with a named list of keys as the live install's own
configs have them when the realm is provisioned, and mod-leeroy on for the synthetic guild. For readings after the sets,
never for a judged run. What is read from live is never written in the rules, nor an identity, a port or a secret."""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from leeroy_dojo.realm import conf, mysql, provision, sets
from leeroy_dojo.realm.layout import LayoutError
from test_found_overlay import CLEAR, CLEAR_DIST, DIST, LEEROY, FakeDojoDb
from test_realm import RULES, Synthetic

LIKE, GATE, LAB = "like-live", "dungeon-gate", "dungeon-gate-lab"
KARSH_OFF, KARSH_FIRST = "dungeon-gate-karsh-off", "Playerbots.BrcKarshFirst"
WORLD, BOTS = "worldserver.conf", "modules/playerbots.conf"
THREADS, CHEATS, QUALITY = "MapUpdate.Threads", "Playerbots.BotCheats", "Playerbots.AutoGearQualityLimit"
BLESSINGS = "Playerbots.AutoGreaterBlessings"
MANA, HEALTH, SMART = "DungeonClear.RestManaPct", "DungeonClear.RestHealthPct", "DungeonClear.SmartRest"
LIVE_VALUES = {WORLD: {THREADS: "4"}, BOTS: {CHEATS: "food,taxi,raid", QUALITY: "4", BLESSINGS: "1"},
               CLEAR: {MANA: "0", HEALTH: "0", SMART: "1"}}


def rules_data():
    return json.loads(RULES.read_text(encoding="utf-8"))


def read_live(name, key):
    return LIVE_VALUES[name][key]


class LikeLiveRulesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dojo-like-live-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def refuses(self, edit, words, overlay=LIKE):
        data = rules_data()
        edit(data["overlays"][overlay]["files"])
        path = self.tmp / "rules.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(conf.ConfError, words):
            conf.load_rules(path)

    def test_the_karsh_off_overlay_is_dungeon_gate_and_that_one_switch(self):
        """The first six tries at Karsh (PM, 2027-01-01): the same build without playerbots 0127, and nothing else."""
        overlays = rules_data()["overlays"]
        off, gate = overlays[KARSH_OFF]["files"], overlays[GATE]["files"]
        self.assertTrue(off[BOTS].pop(KARSH_FIRST)["why"].strip())
        self.assertEqual(off, gate)
        self.assertEqual(conf.load_rules(RULES, KARSH_OFF)[BOTS].training[KARSH_FIRST], "0")
        for other in (None, GATE):
            self.assertNotIn(KARSH_FIRST, conf.load_rules(RULES, other)[BOTS].training)

    def test_the_switch_it_turns_off_is_one_a_patch_adds_switched_on(self):
        patches = RULES.parents[2] / "patches/mod-playerbots"
        self.assertEqual(len([patch for patch in patches.glob("*.patch")
                              if f"\n+{KARSH_FIRST} = 1\n" in patch.read_text(encoding="utf-8")]), 1)

    def test_the_keys_read_from_live_are_this_list(self):
        self.assertEqual({name: set(keys) for name, keys in conf.LIVE_KEYS.items()},
                         {name: set(values) for name, values in LIVE_VALUES.items()})

    def test_no_identity_port_or_secret_can_be_read_from_live(self):
        files = rules_data()["files"]
        for name, keys in conf.LIVE_KEYS.items():
            isolation = set(files[name]["isolation"]) if name in files else set(conf.EXTRA_FILES[name]["isolation"])
            for key in keys:
                with self.subTest(key=key):
                    self.assertNotIn(key, isolation)
                    self.assertIsNone(re.search(r"Info|Secret|Token|ApiKey|Pass|Port|Host|IP|Guid|GuildId|Account"
                                                r"|Character|Dir", key))
        self.assertNotIn(LEEROY, conf.LIVE_KEYS)

    def test_the_overlay_takes_every_listed_key_from_live(self):
        files = rules_data()["overlays"][LIKE]["files"]
        self.assertEqual({name: {key for key, entry in entries.items() if entry.get("from") == "live"}
                          for name, entries in files.items() if name in conf.LIVE_KEYS},
                         {name: set(keys) for name, keys in conf.LIVE_KEYS.items()})
        rules = conf.load_rules(RULES, LIKE, read_live)
        self.assertEqual(rules[WORLD].training[THREADS], "4")
        self.assertEqual({key: rules[BOTS].training[key] for key in LIVE_VALUES[BOTS]}, LIVE_VALUES[BOTS])
        self.assertEqual(conf.overlay_extras(RULES, LIKE, read_live)[CLEAR], LIVE_VALUES[CLEAR])

    def test_a_changed_live_value_is_what_the_realm_gets(self):
        rules = conf.load_rules(RULES, LIKE, lambda name, key: "6" if key == THREADS else read_live(name, key))
        self.assertEqual(rules[WORLD].training[THREADS], "6")

    def test_everything_else_is_dungeon_gate_s(self):
        """What differs from a judged run is the list and mod-leeroy, nothing more."""
        files = rules_data()["overlays"]
        like, gate = files[LIKE]["files"], files[GATE]["files"]
        for name, entries in gate.items():
            for key, entry in entries.items():
                if key not in conf.LIVE_KEYS.get(name, ()):
                    with self.subTest(key=key):
                        self.assertEqual(like[name][key]["value"], entry["value"])
        extra = {(name, key) for name, entries in like.items() for key in entries if key not in gate.get(name, {})
                 and key not in conf.LIVE_KEYS.get(name, ())}
        self.assertEqual(extra, {(LEEROY, "Leeroy.Enable"), (LEEROY, "Leeroy.HumanGuid"), (LEEROY, "Leeroy.GuildId")})

    def test_mod_leeroy_is_on_for_the_dojo_s_own_guild(self):
        self.assertEqual(conf.overlay_extras(RULES, LIKE, read_live)[LEEROY], {
            "Leeroy.Enable": "1", "Leeroy.HumanGuid": conf.Fill("fixture-owner"),
            "Leeroy.GuildId": conf.Fill("fixture-guild")})

    def test_a_listed_key_is_never_typed_in(self):
        for name, keys in LIVE_VALUES.items():
            for key in keys:
                with self.subTest(key=key):
                    self.refuses(lambda f: f[name].update({key: {"value": "4", "why": "x"}}), "read from live")
                    self.refuses(lambda f: f[name].update({key: {"value": "4", "from": "live", "why": "x"}}),
                                 "read from live")

    def test_nothing_else_is_read_from_live(self):
        for name, key in ((WORLD, "MaxPlayerLevel"), (BOTS, "Playerbots.AddClassAccountPoolSize"),
                          (LEEROY, "Leeroy.Enable"), (LEEROY, "Leeroy.HumanGuid"), (LEEROY, "Leeroy.GuildId")):
            with self.subTest(key=key):
                self.refuses(lambda f: f[name].update({key: {"from": "live", "why": "x"}}), "not read from live|filled")
        self.refuses(lambda f: f[WORLD].update({"WorldDatabaseInfo": {"from": "live", "why": "x"}}), "isolation key")
        self.refuses(lambda f: f[LEEROY].update({"Leeroy.Bridge.Port": {"from": "live", "why": "x"}}), "isolation key")
        self.refuses(lambda f: f[WORLD].update({THREADS: {"from": "elsewhere", "why": "x"}}), "read from live")

    def test_no_other_overlay_reads_from_live_or_sets_the_map_threads(self):
        self.refuses(lambda f: f[WORLD].update({THREADS: {"from": "live", "why": "x"}}), "not read from live", GATE)
        self.refuses(lambda f: f[WORLD].update({THREADS: {"value": "4", "why": "x"}}), "only like-live", GATE)
        self.refuses(lambda f: f[CLEAR].update({SMART: {"value": "1", "why": "x"}}), "no key an overlay may set", GATE)

    def test_dungeon_gate_itself_stays_as_it_was(self):
        rules = conf.load_rules(RULES, GATE)
        self.assertEqual((rules[WORLD].training[THREADS], rules[BOTS].training[CHEATS]), ("0", ""))
        self.assertEqual(conf.overlay_extras(RULES, GATE), {CLEAR: {MANA: "65"}})

    def test_the_lab_s_overlay_is_dungeon_gate_with_the_plans_gear_quality(self):
        """Corla with a character without a bot's AI (seeds 61 to 65): dungeon-clear's lab passes no quality, and the
        module's own limit is blue, item level 196 where the plans ask for 245. All else is the judged realm's."""
        files = rules_data()["overlays"]
        lab, gate = files[LAB]["files"], files[GATE]["files"]
        self.assertEqual(lab[BOTS].pop(QUALITY)["value"], "4")
        lab, gate = ({name: {key: entry["value"] for key, entry in entries.items()} for name, entries in files.items()}
                     for files in (lab, gate))
        self.assertEqual(lab, gate)
        self.assertEqual(conf.load_rules(RULES, LAB)[BOTS].training[QUALITY], "4")

    def test_without_a_live_install_to_read_it_is_refused(self):
        with self.assertRaisesRegex(conf.ConfError, "none was named to read"):
            conf.load_rules(RULES, LIKE)
        with self.assertRaisesRegex(conf.ConfError, "none was named to read"):
            conf.overlay_extras(RULES, LIKE)

    def test_the_sets_refuse_both_overlays(self):
        for table in sets.TABLES.values():
            for overlay in (LIKE, LAB):
                with self.subTest(table=table.label, overlay=overlay):
                    self.assertIn(overlay, rules_data()["overlays"])
                    self.assertNotIn(overlay, sets.accepted_overlays(table))
                    self.assertIn(f"the layout names {overlay}", sets.refusal(mock.Mock(rules_overlay=overlay), table))

    def test_the_preflight_holds_the_same_list(self):
        text = (RULES.parent / "preflight.ps1").read_text(encoding="utf-8")
        body = re.search(r"^\$DojoLiveKeys = .*?@\{\n(.*?)^\}", text, re.M | re.S)
        self.assertIsNotNone(body, "preflight.ps1 has no $DojoLiveKeys")
        found = {name: set(re.findall(r"'([^']+)'", keys))
                 for name, keys in re.findall(r"^    '([^']+)' = @\((.*?)\)$", body.group(1), re.M)}
        self.assertEqual(found, {name: set(keys) for name, keys in conf.LIVE_KEYS.items()})
        self.assertIn(f"$DojoLikeLive = '{conf.LIKE_LIVE}'", text)


class LikeLiveProvisionTest(unittest.TestCase):
    """What provision writes, from a synthetic live install's files."""

    def setUp(self):
        self.s = Synthetic()
        self.addCleanup(self.s.close)
        for name in (WORLD, BOTS):
            with (self.s.live_configs / name).open("a", encoding="utf-8") as file:
                file.writelines(f'{key} = "{value}"\n' for key, value in LIVE_VALUES[name].items())
        self.live(CLEAR, f"{MANA} = 0\n{HEALTH} = 0\n{SMART} = 1\n")
        self.live(LEEROY, "Leeroy.Enable = 1\nLeeroy.HumanGuid = 2002\nLeeroy.GuildId = 9\nLeeroy.Bridge.Port = 7878\n")

    def live(self, name, text):
        (self.s.live_configs / name).write_text(text, encoding="utf-8")

    def provision(self, name, dist, overlay=LIKE):
        lay = self.s.load(ports__leeroy=13444, rules_overlay=overlay)
        rules_file = Path(lay.roots["source"]) / provision.RULES
        rules_file.parent.mkdir(parents=True, exist_ok=True)
        rules_file.write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
        for path, text in ((lay.build_bin / "configs" / (name + ".dist"), dist),
                           (Path(lay.roots["build"]) / "dojo-configure.json",
                            json.dumps({"raid_acceptance": True, "offline_acceptance": True}))):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        (lay.configs / name).parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(mysql, "read_client_cnf", return_value={"password": "fixture-only"}), \
                mock.patch.object(mysql, "Client", return_value=FakeDojoDb()), \
                mock.patch.object(mysql, "verify_identity", return_value=None), \
                mock.patch.object(mysql, "restrict_to_owner", return_value="fixture ACL"), \
                mock.patch.object(provision, "link_exe_configs", return_value=None):
            provision.write_configs(lay, only={name}, log=lambda _: None)
        return conf.parse((lay.configs / name).read_text(encoding="utf-8"))

    def test_the_rest_keys_are_live_s_and_leave_with_the_overlay(self):
        got = self.provision(CLEAR, CLEAR_DIST)
        self.assertEqual((got[MANA], got[HEALTH], got[SMART]), ("0", "0", "1"))
        got = self.provision(CLEAR, CLEAR_DIST, GATE)
        self.assertEqual((got[MANA], got[HEALTH], got[SMART]), ("65", "0", "0"))

    def test_mod_leeroy_gets_the_dojo_s_identity_and_port_never_live_s(self):
        got = self.provision(LEEROY, DIST)
        self.assertEqual((got["Leeroy.Enable"], got["Leeroy.HumanGuid"], got["Leeroy.GuildId"]), ("1", "1001", "42"))
        self.assertEqual((got["Leeroy.Bridge.Host"], got["Leeroy.Bridge.Port"]), ("127.0.0.1", "13444"))

    def test_a_key_live_does_not_say_once_is_refused_by_name(self):
        """The core takes the first of two lines, and a compiled-in default for none: neither is known from here."""
        for text, words in ((f"{MANA} = 0\n{HEALTH} = 0\n", f"{SMART} 0 times"),
                            (f"{MANA} = 0\n{HEALTH} = 0\n{SMART} = 1\n{SMART} = 0\n", f"{SMART} 2 times"),
                            (f"{MANA} = 0\n{HEALTH} = 0\n{SMART.lower()} = 1\n", f"{SMART} 0 times"),
                            (f"{MANA} = 0\n{HEALTH} = 0\n# {SMART} = 1\n", f"{SMART} 0 times")):
            with self.subTest(text=text):
                self.live(CLEAR, text)
                with self.assertRaisesRegex(LayoutError, re.escape(words)):
                    self.provision(CLEAR, CLEAR_DIST)

    def test_an_unreadable_live_file_is_refused(self):
        (self.s.live_configs / CLEAR).unlink()
        with self.assertRaisesRegex(LayoutError, "live install's .*mod_dungeon_clear.conf"):
            self.provision(CLEAR, CLEAR_DIST)

    def test_only_the_listed_keys_of_a_live_file_are_asked_for(self):
        lay = self.s.load(ports__leeroy=13444, rules_overlay=LIKE)
        read = provision.live_reader(lay)
        with self.assertRaisesRegex(LayoutError, "not read from live"):
            read(WORLD, "LoginDatabaseInfo")
        with self.assertRaisesRegex(LayoutError, "not read from live"):
            read(LEEROY, "Leeroy.HumanGuid")


if __name__ == "__main__":
    unittest.main()
