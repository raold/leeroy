"""F6's dojo-only test item (brc-dojo-gate 2b, re-registered 2026-12-20): Signet of Transformation (55265) under a
dojo-only entry with RequiredLevel 85, loaded with `realm sql-load --file`. Every other column is 55265's."""

import csv
import io
import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import provision

ROOT = Path(__file__).resolve().parents[2]
ITEM = ROOT / "dojo" / "sql" / "found_f6_item.sql"
SOURCE = ROOT / "modules" / "mod-leeroy" / "data" / "sql" / "db-world" / "leeroy_level90_items_blackrock_caverns.sql"
COPIED, ENTRY = 55265, 990085


def rows(text, table):
    m = re.search(rf"INTO `{table}` \(([^)]*)\) VALUES\s*(.*?);\s*$", text, re.S | re.M)
    cols = [c.strip(" `") for c in m.group(1).split(",")]
    out = []
    for body in re.findall(r"^\((.*)\)[,;]?\s*$", m.group(2), re.M):
        out.append(dict(zip(cols, next(csv.reader(io.StringIO(body), quotechar="'", skipinitialspace=True)))))
    return cols, out


class FoundItemTest(unittest.TestCase):
    def setUp(self):
        self.text = ITEM.read_bytes().decode()
        self.source = SOURCE.read_bytes().decode()

    def test_the_item_is_the_copied_signet_at_required_level_85_under_its_own_entry(self):
        cols, items = rows(self.text, "item_template")
        src_cols, src = rows(self.source, "item_template")
        self.assertEqual(cols, src_cols)
        self.assertEqual(len(items), 1)
        copied, = [r for r in src if r["entry"] == str(COPIED)]
        item = items[0]
        self.assertEqual(item["entry"], str(ENTRY))
        self.assertEqual(item["RequiredLevel"], "85")
        self.assertEqual(copied["RequiredLevel"], "78")
        self.assertTrue(item["name"].startswith("Dojo "))
        self.assertEqual({k: v for k, v in item.items() if k not in ("entry", "name", "RequiredLevel")},
                         {k: v for k, v in copied.items() if k not in ("entry", "name", "RequiredLevel")})

    def test_any_class_can_wear_it_so_only_its_level_can_refuse_it(self):
        _, (item,) = rows(self.text, "item_template")
        self.assertIn(item["InventoryType"], ("2", "11", "12"))
        self.assertEqual((item["AllowableClass"], item["AllowableRace"]), ("-1", "-1"))

    def test_its_dbc_row_is_the_signets_under_its_own_entry(self):
        cols, dbc = rows(self.text, "item_dbc")
        src_cols, src = rows(self.source, "item_dbc")
        self.assertEqual(cols, src_cols)
        copied, = [r for r in src if r["ID"] == str(COPIED)]
        self.assertEqual(dbc, [copied | {"ID": str(ENTRY)}])

    def test_the_entry_is_nobody_elses(self):
        for sql in (ROOT / "modules").rglob("*.sql"):
            with self.subTest(sql=sql.name):
                self.assertNotRegex(sql.read_bytes().decode(errors="replace"), rf"\({ENTRY},")

    def test_sql_load_takes_it_into_the_world_schema_only(self):
        self.assertIsNone(provision.LIVE_SCHEMA_REF.search(self.text))
        self.assertFalse(provision.sql_refusal(self.text, "dojobrc_world", ["dojobrc_auth", "dojobrc_characters",
                                                                            "dojobrc_playerbots"]))


if __name__ == "__main__":
    unittest.main()
