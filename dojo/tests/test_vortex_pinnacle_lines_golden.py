"""The Vortex Pinnacle's dojo lines: modules/mod-dojo/tests/fixtures/vp_lines.jsonl, which the C++ tests format byte
for byte (TestVortexPinnacle.cpp), read back through the judge's own parsers (realm/vortex_pinnacle.py): every run line
of the contract and every stimulus's, with R11's step line. dojo_vp_end is for a reader: the judge has no schema for it,
so its schema is here."""

import json
import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import gates, vortex_pinnacle as vp

MOD_DOJO = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo"
FIXTURE = MOD_DOJO / "tests" / "fixtures" / "vp_lines.jsonl"
LINES_H = MOD_DOJO / "src" / "Lib" / "DojoVortexPinnacle.h"
RUN_H = MOD_DOJO / "src" / "Lib" / "DojoVortexPinnacleRun.h"
END = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe", "reset", "lost", "unknown"), "ms": "count",
       "hp_pct": "rate|na", "alive": "count|na"}
TAGS = {"open": (vp.OPEN_TAG, vp.OPEN), "fight": (vp.FIGHT_TAG, vp.FIGHT), "island": (vp.ISLAND_TAG, vp.ISLAND),
        "port": (vp.PORT_TAG, vp.PORT), "land": (vp.LAND_TAG, vp.LAND), "back": (vp.BACK_TAG, vp.BACK),
        "currents": (vp.CURRENTS_TAG, vp.CURRENTS), "hit": (vp.HIT_TAG, vp.HIT), "loot": (vp.LOOT_TAG, vp.LOOT_LINE),
        "gold": (vp.GOLD_TAG, vp.GOLD), "xp": (vp.XP_TAG, vp.XP), "mech": (vp.MECH_TAG, vp.MECH),
        "end": ("dojo_vp_end", END)}
# Fields the judge has no bar on yet and skips, at the end of their line: read here only.
UNREAD = {"wipe": {"summons_seen": "count"}}


def load_cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]


def read(case):
    """The line's raw fields, its typed fields and the schema they were read by. The mech line's instance is popped, as
    the judge never reads it; a stimulus's line goes through the judge's own reader too, with its cross-checks."""
    kind = case["kind"]
    if kind == "step":
        row, = vp._steps([case["line"]], case["fields"]["name"])
        raw, = gates.raw([case["line"]], vp.STEP_TAG)
        return raw, {"name": case["fields"]["name"], "step": row[0], "result": row[1]}, dict(raw)
    if kind in vp.STIM:
        rows, why = vp._stim({kind: [case["line"]]}, kind)
        if rows is None:
            raise AssertionError(why)
        raw, = gates.raw([case["line"]], vp.STIM_TAG)
        raw.pop("name")
        extra = UNREAD.get(kind, {})
        return raw, rows[0] | gates.typed(raw, extra, vp.STIM_TAG), vp.STIM[kind] | extra
    tag, schema = TAGS[kind]
    raw, = gates.raw([case["line"]], tag)
    if kind == "mech" and not gates.COUNT.fullmatch(raw.pop("instance")):
        raise AssertionError("a mech line whose instance is not a count")
    return raw, gates.typed(raw, schema, tag, vp.BOSSES), schema


class VortexPinnacleLinesGoldenTest(unittest.TestCase):
    def test_every_line_reads_back_as_its_fields(self):
        for case in load_cases():
            with self.subTest(line=case["line"][:120]):
                raw, typed, schema = read(case)
                self.assertEqual(set(raw), set(typed), "a field the judge does not read")
                want = {k: tuple(v) if isinstance(v, list) else v for k, v in case["fields"].items()}
                if case["kind"] == "mech":
                    want.pop("instance")
                want |= {k: "na" for k, v in want.items() if v is None and isinstance(schema[k], tuple)}  # a word
                self.assertEqual(list(typed), list(want), "the fields' order")
                for name, value in want.items():
                    if isinstance(value, float):
                        self.assertAlmostEqual(typed[name], value, places=2)
                    else:
                        self.assertEqual(typed[name], value, name)

    def test_the_judge_takes_a_hit_of_each_damage_spell_the_run_names(self):
        """A hit is read from the damage hook, so the ids are the spells that deal it: Storm's Edge lands as 86309,
        which the member's own 86299 only calls (ert_edge_avoidable counts those casts)."""
        ids = {name: int(value) for name, value in re.findall(r"\b([A-Z]\w+) = (\d+)\b", RUN_H.read_text("utf-8"))}
        self.assertEqual({ids[name] for name in ("EdgeDamage", "CycloneShield", "LightningBlast", "BreathDamage",
                                                 "Supremacy")}, vp.HIT_SPELLS)
        self.assertEqual((ids["EdgeDamage"], ids["EdgeStrike"]), (86309, 86299))

    def test_every_run_line_stimulus_and_step_has_a_line(self):
        cases = load_cases()
        fields = {kind: [c["fields"] for c in cases if c["kind"] == kind] for kind in {c["kind"] for c in cases}}
        self.assertEqual(set(fields), set(vp.STIM) | set(TAGS) | {"step"})
        written = {}  # each list of words, with those some line writes
        for kind, schema in [(k, s) for k, (_, s) in TAGS.items()] + list(vp.STIM.items()):
            for name, words in schema.items():
                if isinstance(words, tuple):
                    written.setdefault(words, set()).update(f[name] or "na" for f in fields[kind])
        for words, seen in written.items():
            with self.subTest(words=words):
                self.assertEqual(seen, set(words))
        self.assertTrue(any(all(v is not None for v in f.values()) for f in fields["mech"]), "every kill field")
        self.assertTrue(any(all(f[k] is None for ks in vp.KILL_FIELDS.values() for k in ks) for f in fields["mech"]),
                        "no kill at all")

    def test_every_line_is_its_kind_s_whole_schema(self):
        for case in load_cases():
            raw, _, schema = read(case)
            self.assertEqual(list(raw), list(schema), case["line"][:120])

    def test_the_library_names_the_judge_s_mech_fields_in_order(self):
        text = LINES_H.read_bytes().decode("utf-8")
        names = re.search(r"MechNames = \{(.*?)\};", text, re.S).group(1)
        self.assertEqual(re.findall(r'"(\w+)"', names), list(vp.MECH))


if __name__ == "__main__":
    unittest.main()
