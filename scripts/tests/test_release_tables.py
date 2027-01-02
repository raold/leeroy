"""release_checks/tables.py: two dumps of a database, compared table by table. The dumps are made up."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import release_records as records

HEAD = """-- MySQL dump 10.13  Distrib 8.4.11, for Win64 (x86_64)
--
-- Host: {host}    Database: acore_world
-- ------------------------------------------------------
/*!40103 SET TIME_ZONE='+00:00' */;

"""
TABLE = """--
-- Table structure for table `{name}`
--

DROP TABLE IF EXISTS `{name}`;
CREATE TABLE `{name}` (
  `id` int NOT NULL{column}
) ENGINE=InnoDB{counter} DEFAULT CHARSET=utf8mb4;

--
-- Dumping data for table `{name}`
--

LOCK TABLES `{name}` WRITE;
{rows}UNLOCK TABLES;

"""
END = """--
-- Dumping routines for database 'acore_world'
--
{routines}/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

-- Dump completed on {at}
"""


class TablesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, self.made = Path(temporary.name), records.part("tables")
        self.refused = records.part("approvals").Refused

    def dump(self, rows, host="127.0.0.1", at="2027-01-01 16:16:52", counter="", column="", routines="", end=END):
        path = self.folder / f"{len(list(self.folder.iterdir()))}.sql"
        tables = "".join(TABLE.format(name=name, counter=counter, column=column, rows="".join(
            f"INSERT INTO `{name}` VALUES ({row});\n" for row in of)) for name, of in rows.items())
        path.write_text(HEAD.format(host=host) + tables + end.format(at=at, routines=routines), encoding="utf-8")
        return path

    def differ(self, before, after):
        return self.made.differ(self.made.read(before), self.made.read(after))

    def test_the_same_rows_are_the_same_whenever_and_wherever_they_were_dumped(self):
        """A table's next free number stays where the rows that are out again have pushed it."""
        rows = dict(creature=["1", "2"], spell_dbc=[])
        self.assertEqual(self.differ(self.dump(rows, counter=" AUTO_INCREMENT=3"), self.dump(
            rows, host="localhost", at="2027-01-02 01:02:03", counter=" AUTO_INCREMENT=99")), {})

    def test_each_table_that_differs_is_named_with_how(self):
        before = self.dump(dict(creature=["1", "2"], gone=["1"], same=["5"]))
        self.assertEqual(self.differ(before, self.dump(dict(creature=["1", "3"], same=["5"], new=[]))),
                         dict(creature="changed", gone="gone", new="new"))

    def test_another_column_or_routine_is_a_difference_too(self):
        before = self.dump(dict(creature=["1"]))
        self.assertEqual(self.differ(before, self.dump(dict(creature=["1"]), column=" DEFAULT '0'")),
                         dict(creature="changed"))
        self.assertEqual(self.differ(before, self.dump(dict(creature=["1"]), routines="CREATE PROCEDURE `p`() x;\n")),
                         {"the routines": "changed"})

    def test_only_the_table_s_own_counter_is_left_out(self):
        self.assertEqual(self.differ(self.dump(dict(creature=["1, 'x AUTO_INCREMENT=5'"])),
                                     self.dump(dict(creature=["1, 'x AUTO_INCREMENT=6'"]))), dict(creature="changed"))

    def test_words_in_a_row_begin_no_table(self):
        row = "1,'\\n-- Table structure for table `other`\\n'"
        self.assertEqual(set(self.made.read(self.dump(dict(creature=[row])))), {"creature", "the routines"})

    def test_a_dump_that_isn_t_whole_refuses(self):
        for name, path in (("cut", self.dump(dict(creature=["1"]), end="")), ("empty", self.dump({})),
                           ("twice", self.dump(dict(creature=["1"])))):
            with self.subTest(name=name):
                if name == "twice":
                    path.write_bytes(path.read_bytes() * 2)
                with self.assertRaisesRegex(self.refused, path.name):
                    self.made.read(path)


if __name__ == "__main__":
    unittest.main()
