"""release_checks/maps.py: whether live gets the map files that the full runs were played on. All files are made up."""
from __future__ import annotations

import hashlib
import inspect
from pathlib import Path
import tempfile
import unittest

import release_records as records

OWN = {"maps/7253031.map": b"ground", "vmaps/725.vmtree": b"\x05\0\0\0A.wmo\0\0", "mmaps/725.mmap": b"ways",
       "vmaps/725_30_31.vmtile": b"\x0b\0\0\0Deep Rock.m2\0\x01", "mmaps/7253031.mmtile": b"steps"}
MODELS = {"vmaps/A.wmo.vmo": b"a hall", "vmaps/Deep Rock.m2.vmo": b"a rock"}
OTHERS = {"maps/0723031.map": b"another", "vmaps/7250.vmtree": b"Else.m2", "vmaps/Else.m2.vmo": b"else",
          "dbc/Map.dbc": b"maps"}


class MapsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, self.made = Path(temporary.name), records.part("maps")
        self.refused = records.part("approvals").Refused
        self.put("played", {**OWN, **MODELS, **OTHERS, "vmaps/Spare.m2.vmo": b"of another map there"})
        self.put("live", {**OTHERS, "maps/0723031.map": b"live's own"})
        self.put("staged", {**OWN, **MODELS, "maps/map_extractor.log": b"done", "vmaps/x.err": b""})

    def put(self, where, files):
        for name, data in files.items():
            (path := self.folder / where / name).parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def against(self, staged=True):
        return self.made.against(self.folder / "played", self.folder / "live",
                                 [self.folder / "staged"] if staged else [], 725)

    def test_the_staged_files_are_the_played_ones(self):
        self.assertEqual(self.against(), [])
        self.assertEqual(len(self.made.files([self.folder / "staged"], 725)), 7)

    def test_files_that_live_has_already_need_no_staged_ones(self):
        self.put("live", {**OWN, **MODELS})
        self.assertEqual(self.against(staged=False), [])

    def test_a_staged_file_stands_before_live_s_own(self):
        self.put("live", {**OWN, "maps/7253031.map": b"older ground"})
        self.assertEqual(self.against(), [])
        self.assertEqual(self.against(staged=False), [
            "maps/7253031.map isn't the played one", "vmaps/A.wmo.vmo: only the played map has it",
            "vmaps/Deep Rock.m2.vmo: only the played map has it"])

    def test_a_file_that_differs_or_that_only_one_side_has_is_named(self):
        for name in (*OWN, *MODELS):
            for where, why in (("played", "the played map hasn't got it"), ("staged", "only the played map has it")):
                with self.subTest(name=name, where=where):
                    path = self.folder / where / name
                    whole = path.read_bytes()
                    path.unlink()
                    self.assertIn(f"{name}: {why}", self.against())
                    path.write_bytes(whole + b"!")
                    self.assertIn(f"{name} isn't the played one", self.against())
                    path.write_bytes(whole)

    def test_a_staged_file_that_the_map_doesn_t_name_has_to_be_the_played_one_too(self):
        self.put("staged", {"vmaps/Spare.m2.vmo": b"of another map there"})
        self.assertEqual(self.against(), [])
        self.put("staged", {"vmaps/Spare.m2.vmo": b"another", "vmaps/Loose.m2.vmo": b"loose"})
        self.assertEqual(self.against(), ["vmaps/Loose.m2.vmo: the played map hasn't got it",
                                          "vmaps/Spare.m2.vmo isn't the played one"])

    def test_a_model_that_only_the_staged_map_names_is_compared_all_the_same(self):
        self.put("staged", {"vmaps/725_40_40.vmtile": b"\x08\0\0\0Spare.m2\0\x01"})
        self.put("live", {"vmaps/Spare.m2.vmo": b"of another map there"})
        self.assertEqual(self.against(), ["vmaps/725_40_40.vmtile: the played map hasn't got it"])

    def test_what_live_has_of_it_now_is_what_a_way_back_has_to_leave(self):
        self.assertTrue(hasattr(self.made, "there"), "nobody notes it")
        self.assertEqual(self.made.there(self.folder / "live", [self.folder / "staged"], 725), {})
        self.put("live", {"vmaps/A.wmo.vmo": b"a hall", "maps/7253031.map": b"ground"})
        found = self.made.there(self.folder / "live", [self.folder / "staged"], 725)
        self.assertEqual(found, {"maps/7253031.map": hashlib.sha256(b"ground").hexdigest(),
                                 "vmaps/A.wmo.vmo": hashlib.sha256(b"a hall").hexdigest()})

    def test_once_they_are_in_live_s_own_files_are_compared(self):
        self.assertIn("went_in", inspect.signature(self.made.against).parameters, "it looks at the staged ones again")

        def found():
            return self.made.against(self.folder / "played", self.folder / "live", [self.folder / "staged"], 725, True)
        self.put("played", {"vmaps/Spare.m2.vmo": b"of another map there"})
        self.put("staged", {"vmaps/Spare.m2.vmo": b"of another map there"})
        self.assertEqual(len(found()), 8)
        self.put("live", {**OWN, **MODELS, "vmaps/Spare.m2.vmo": b"of another map there"})
        self.assertEqual(found(), [])
        self.put("live", {"maps/7253031.map": b"another", "vmaps/Spare.m2.vmo": b"another"})
        self.assertEqual(found(), ["maps/7253031.map isn't the played one", "vmaps/Spare.m2.vmo isn't the played one"])

    def test_no_file_at_all_is_no_match(self):
        with self.assertRaisesRegex(self.refused, "no file of map 726"):
            self.made.against(self.folder / "played", self.folder / "live", [], 726)
        with self.assertRaisesRegex(self.refused, "nowhere"):
            self.made.against(self.folder / "played", self.folder / "live", [self.folder / "nowhere"], 725)


if __name__ == "__main__":
    unittest.main()
