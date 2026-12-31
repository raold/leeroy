"""The Throne of the Tides observer's lines: modules/mod-dojo/tests/fixtures/tott_lines.jsonl, which the C++ tests
format byte for byte (TestTott.cpp), read back through the judge's own parsers: the run's lines and every
stimulus's. The open line starts a run's span
and the mech line ends it; both name the instance, which the runner pairs with the dc record and the judge does not
read."""

import json
import unittest
from pathlib import Path

from leeroy_dojo.realm import gates, tott

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "tott_lines.jsonl"
# Counts that show a bar's own count could have counted (gate rule H). The judge has no floor on them yet.
EXPOSURE = {"before_ulthok_samples": "count", "corruptions_before_max": "count", "stall_samples": "count"}
TAGS = {"open": (tott.OPEN_TAG, tott.OPEN), "fight": ("dojo_tott_fight", tott.FIGHT),
        "neptulon": ("dojo_tott_neptulon", tott.NEPTULON), "mech": ("dojo_tott_mech", {**tott.MECH, **EXPOSURE}),
        "flat": ("dojo_tott_flat", tott.FLAT), "enslave": ("dojo_tott_enslave", tott.PARTY_ENSLAVE),
        "regen": (tott.REGEN_TAG, tott.REGEN),
        # How each pull ended, for reading a lost one: the judge reads none of it, so its fields stand here.
        "end": ("dojo_tott_end", {"instance": "count", "pull": "count", "boss": "boss",
                                  "result": ("kill", "wipe", "reset", "lost", "unknown"), "ms": "count",
                                  "boss_pct": "rate|na", "alive": "count|na"}),
        # A member without Tidal Surge at the last reading before Ozumat's blow. The judge does not read it yet.
        "surge": ("dojo_tott_surge", {"pull": "count1", "lacking": "count1", "player": "count", "spirit": "flag",
                                      "died_ms": "count|na", "raised_ms": "count|na", "renewed_ms": "count|na",
                                      "blow_ms": "count|na"}),
        # A mob's fight with the party, for reading a short try: no judge reads it either.
        "trash": ("dojo_tott_trash", {"instance": "count", "event": ("join", "died", "left"), "entry": "count",
                                      "spawn": "count", "ms": "count"}),
        # What Ozumat's fight did to the party, for reading a lost pull: no judge reads these seven.
        "hurt": ("dojo_tott_hurt", {"instance": "count", "pull": "count1", "phase": "count1", "player": "count",
                                    "from": "count", "spell": "count|na", "hits": "count1", "damage": "count",
                                    "hit_max": "count"}),
        "dealt": ("dojo_tott_dealt", {"instance": "count", "pull": "count1", "phase": "count1", "player": "count",
                                      "to": "count", "hits": "count1", "damage": "count", "hit_max": "count"}),
        "pace": ("dojo_tott_pace", {"instance": "count", "pull": "count1", "player": "count", "s": "count1",
                                    "moving": "count", "idle": "count"}),
        "sapper": ("dojo_tott_sapper", {"instance": "count", "pull": "count1", "sapper": "count1",
                                        "event": ("died", "alive"), "pct": "rate", "ms": "count"}),
        "beast": ("dojo_tott_beast", {"instance": "count", "pull": "count1", "beast": "count1",
                                      "event": ("comes", "turns", "died", "gone"), "after": "count|na",
                                      "alive": "count", "ms": "count"}),
        "beast_other": ("dojo_tott_beast", {"instance": "count", "pull": "count1", "beast": "count1",
                                            "event": ("comes", "turns", "died", "gone"), "after": ("pet", "npc"),
                                            "alive": "count", "ms": "count"}),
        "death": ("dojo_tott_death", {"instance": "count", "pull": "count1", "phase": "count1", "player": "count",
                                      "ms": "count"}),
        "puddle": ("dojo_tott_puddle", {"instance": "count", "pull": "count1", "player": "count", "s": "count1"}),
        # Which of the hall's ten mobs are left as Ghur'sha's pull begins: no judge reads it.
        "hall": ("dojo_tott_hall", {"instance": "count", "pull": "count1", "alive": "count", "dead": "count",
                                    "absent": "count", "living": "ids"})}


def load_cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]


class TottLinesGoldenTest(unittest.TestCase):
    def test_every_line_reads_back_as_its_fields(self):
        for case in load_cases():
            with self.subTest(line=case["line"]):
                kind = case["kind"]
                fields = {k: tuple(v) if isinstance(v, list) else v for k, v in case["fields"].items()}
                if kind in tott.STIM:
                    raw, = gates.raw([case["line"]], tott.STIM_TAG)
                    self.assertEqual(raw.pop("name"), kind)
                    typed = gates.typed(raw, tott.STIM[kind], kind, tott.BOSSES)
                else:
                    tag, schema = TAGS[kind]
                    raw, = gates.raw([case["line"]], tag)
                    typed = gates.typed(raw, schema, tag, tott.BOSSES)
                if kind == "mech":
                    instance = raw.pop("instance")
                    self.assertTrue(gates.COUNT.fullmatch(instance))
                    self.assertEqual(int(instance), fields.pop("instance"))
                self.assertEqual(set(raw), set(typed), "a field the judge does not read")
                self.assertEqual(typed, fields)

    def test_the_mech_line_carries_every_field_in_order(self):
        for case in (c for c in load_cases() if c["kind"] == "mech"):
            raw, = gates.raw([case["line"]], "dojo_tott_mech")
            self.assertEqual(list(raw), ["instance", *TAGS["mech"][1]])

    def test_the_fixture_covers_every_line_and_stimulus(self):
        self.assertEqual({c["kind"] for c in load_cases()}, set(TAGS) | set(tott.STIM))


if __name__ == "__main__":
    unittest.main()
