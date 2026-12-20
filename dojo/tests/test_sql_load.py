"""realm sql-load: one .sql file into one dojo schema, as the restricted dojo user, on the dojo instance only."""

import unittest
from unittest import mock

from leeroy_dojo import __main__ as entry
from leeroy_dojo.realm import mysql, provision
from test_realm import Synthetic


class SqlLoadTest(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        self.addCleanup(self.s.close)
        self.lay = self.s.load()
        self.calls = []
        self.file = self.s.tmp / "rows.sql"
        self.file.write_text("-- rows read from acore_world's table layouts\nSTART TRANSACTION;\n"
                             "DELETE FROM `creature` WHERE `guid` = 1;\nCOMMIT;\n", encoding="utf-8")

    def load(self, path=None, schema="world", identity_error=None):
        def query(client, sql, database=None, timeout=120):
            self.calls.append((client.cnf, sql, database))
            return []

        verify = mock.Mock(side_effect=identity_error)
        with mock.patch.object(mysql.Client, "query", query), mock.patch.object(mysql, "verify_identity", verify):
            provision.load_sql(self.lay, path or self.file, schema, log=lambda _: None)
        return verify

    def sql(self, name: str, text: str):
        path = self.s.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_loads_the_file_into_the_dojo_schema_as_the_restricted_user(self):
        verify = self.load()
        verify.assert_called_once()
        self.assertEqual(self.calls, [(self.lay.server.dojo_cnf, self.file.read_text(encoding="utf-8"), "dojo_world")])

    def test_each_schema_kind_is_its_own_dojo_schema(self):
        self.load(schema="characters")
        self.assertEqual(self.calls[0][2], "dojo_characters")

    def test_refuses_before_any_query(self):
        cases = (
            ("missing file", self.s.tmp / "nope.sql", "world", "no file"),
            ("not an .sql file", self.sql("rows.txt", "SELECT 1;\n"), "world", r"\.sql"),
            ("empty", self.sql("empty.sql", " \n"), "world", "empty"),
            ("unknown schema", self.file, "mysql", "schema"),
            ("a live schema", self.sql("live.sql", "DELETE FROM acore_world.creature;\n"), "world", "acore_"),
            ("a quoted live schema", self.sql("q.sql", "DELETE FROM `acore_world`.`creature`;\n"), "world", "acore_"),
            ("a USE statement", self.sql("use.sql", "USE dojo_auth;\nDELETE FROM account;\n"), "world", "USE"),
        )
        for name, path, schema, words in cases:
            with self.subTest(name), self.assertRaisesRegex(mysql.MysqlError, words):
                self.load(path, schema)
            self.assertEqual(self.calls, [], name)

    def test_a_server_that_is_not_the_dojo_instance_gets_nothing(self):
        with self.assertRaisesRegex(mysql.MysqlError, "not the dojo instance"):
            self.load(identity_error=mysql.MysqlError("the server on the dojo port is not the dojo instance: port"))
        self.assertEqual(self.calls, [])

    def test_the_realm_command_passes_the_file_and_schema(self):
        layout_path = self.s.write()
        with mock.patch.object(provision, "load_sql") as load_sql:
            code = entry.main(["realm", "--layout", str(layout_path), "sql-load", "--file", str(self.file),
                               "--schema", "characters"])
        self.assertEqual(code, 0)
        _, path, schema = load_sql.call_args.args
        self.assertEqual((path, schema), (self.file, "characters"))
        with mock.patch.object(provision, "load_sql") as load_sql:
            entry.main(["realm", "--layout", str(layout_path), "sql-load", "--file", str(self.file)])
        self.assertEqual(load_sql.call_args.args[2], "world")
        with mock.patch.object(provision, "load_sql", side_effect=mysql.MysqlError("refused")):
            code = entry.main(["realm", "--layout", str(layout_path), "sql-load", "--file", str(self.file)])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
