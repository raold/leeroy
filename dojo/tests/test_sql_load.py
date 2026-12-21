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
            ("USE after a statement on its line",
             self.sql("use2.sql", "SET @seed = 1; USE dojo_auth;\nDELETE FROM account;\n"), "world", "USE"),
            ("USE after a comment", self.sql("use3.sql", "/*c*/ USE dojo_auth;\nDELETE FROM account;\n"), "world", "USE"),
            ("USE after a line comment",
             self.sql("use4.sql", "SET @a = 1; -- next\n  use `dojo_auth`;\n"), "world", "USE"),
            ("USE after minus minus", self.sql("use6.sql", "SELECT 3--1; USE dojo_auth;\n"), "world", "USE"),
            ("USE in an executable comment", self.sql("use5.sql", "/*!50000 USE dojo_auth */;\n"), "world", "USE"),
            ("a client use", self.sql("cu.sql", "SELECT 1;\n\\u dojo_auth\nDELETE FROM account;\n"), "world", "client"),
            ("a client connect", self.sql("cc.sql", "connect dojo_auth;\nDELETE FROM account;\n"), "world", "connect"),
            ("a client source", self.sql("cs.sql", "SELECT 1; source other.sql\n"), "world", "source"),
            ("another dojo schema", self.sql("o.sql", "DELETE FROM dojo_auth.account;\n"), "world", "dojo_auth"),
            ("another quoted dojo schema",
             self.sql("o2.sql", "DELETE FROM `dojo_characters` . `characters`;\n"), "world", "dojo_characters"),
            ("an unterminated string", self.sql("u.sql", "INSERT INTO t VALUES ('a;\n"), "world", "unterminated"),
            ("an unterminated comment", self.sql("u2.sql", "SELECT 1; /* USE dojo_auth;\n"), "world", "unterminated"),
        )
        for name, path, schema, words in cases:
            with self.subTest(name):
                with self.assertRaisesRegex(mysql.MysqlError, words):
                    self.load(path, schema)
                self.assertEqual(self.calls, [], name)
            self.calls.clear()

    def test_use_and_semicolons_inside_strings_and_comments_load(self):
        texts = (
            "INSERT INTO `t` VALUES ('a; USE dojo_auth');\n",
            'INSERT INTO `t` VALUES ("b; use dojo_auth");\n',
            "INSERT INTO `t` VALUES ('it\\'s; USE dojo_auth', 'x''; use y');\n",
            "-- USE dojo_auth;\n# ; USE dojo_auth\n/* ; USE dojo_auth; */ SELECT 1;\n",
            "DELETE FROM dojo_world.creature WHERE `guid` = 1; SELECT 'dojo_auth.account';\n",
            "UPDATE `t` SET `use` = 1, `comment` = 'connect; source x'; SELECT 3--1;\n",
        )
        for text in texts:
            with self.subTest(text=text):
                self.calls.clear()
                self.load(self.sql("ok.sql", text))
                self.assertEqual(self.calls[0][1:], (text, "dojo_world"))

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
