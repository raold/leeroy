#!/usr/bin/env python3
"""scripts/verify/packet_listeners.py against small made-up modules, and mod-leeroy's own list as it is."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "scripts" / "verify" / "packet_listeners.py"
LEEROY = REPO / "modules" / "mod-leeroy"

KNOWN = 'class A : public ServerScript { A() : ServerScript("PlayerbotsServerScript", {SERVERHOOK_ON_PACKET_SENT}) { } };'


class ListenersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def module(self, name: str, text: str, path: str = "src/Script.cpp") -> Path:
        file = self.root / name / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")
        return self.root / name

    def run_tool(self, *modules: Path, leeroy: Path = LEEROY):
        got = subprocess.run([sys.executable, str(TOOL), "--leeroy", str(leeroy), *map(str, modules)],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(got.stderr, "")
        return got.returncode, got.stdout

    def refused(self, text: str, *says: str) -> None:
        code, out = self.run_tool(self.module("mod-made-up", text))
        self.assertEqual(code, 1, out)
        for part in says:
            self.assertIn(part, out)

    def test_our_own_scripts_and_a_known_one_pass(self):
        code, out = self.run_tool(LEEROY, self.module("mod-playerbots", KNOWN))
        self.assertEqual((code, out), (0, "4 scripts listen to sent packets, all in the calendar's list\n"))

    def test_an_unknown_listener_is_named_with_its_module_and_place(self):
        self.refused('\nclass B : public ServerScript\n{\n    B() : ServerScript("NewScript", {\n'
                     "        SERVERHOOK_CAN_PACKET_RECEIVE,\n        SERVERHOOK_ON_PACKET_SENT\n    }) { }\n};\n",
                     "mod-made-up/src/Script.cpp:4: NewScript listens to sent packets and is not in the calendar's list")

    def test_a_script_without_a_hook_list_listens_to_everything(self):
        # The core enables every hook for an empty list (ServerScript::ServerScript).
        for hooks in ("", ", {}", ", std::vector<uint16>()"):
            with self.subTest(hooks):
                self.refused(f'class B : public ServerScript {{ B() : ServerScript("NewScript"{hooks}) {{ }} }};',
                             "NewScript listens to sent packets", "NewScript can hold packets back")

    def test_a_script_that_can_hold_packets_back_is_refused_even_when_known(self):
        self.refused(KNOWN.replace("ON_PACKET_SENT", "CAN_PACKET_SEND"),
                     "PlayerbotsServerScript can hold packets back")

    def test_scripts_for_received_packets_and_other_script_types_do_not_count(self):
        code, out = self.run_tool(self.module("mod-made-up", """
            class B : public ServerScript { B() : ServerScript("In", {SERVERHOOK_CAN_PACKET_RECEIVE}) { } };
            class C : public WorldScript { C() : WorldScript("World") { } };
            class D { void Foo(MyServerScript("Nope")); };"""))
        self.assertEqual((code, out), (0, "0 scripts listen to sent packets, all in the calendar's list\n"))

    def test_comments_do_not_count_and_strings_do_not_hide_code(self):
        code, out = self.run_tool(self.module("mod-made-up", """
            // class B : public ServerScript { B() : ServerScript("Old") { } };
            /* ServerScript("Older") */"""))
        self.assertEqual(code, 0, out)
        for before in ('auto url = "http://x";', 'auto raw = R"(/* " // )";', "char quote = '\"';"):
            with self.subTest(before):
                self.refused(before + ' class B : public ServerScript { B() : ServerScript("NewScript") { } };', "NewScript")

    def test_a_hook_or_a_name_that_is_commented_out_is_not_there(self):
        code, out = self.run_tool(self.module("mod-made-up", """
            class B : public ServerScript { B() : ServerScript("In", {
                // SERVERHOOK_ON_PACKET_SENT,
                SERVERHOOK_CAN_PACKET_RECEIVE}) { } };"""))
        self.assertEqual((code, out), (0, "0 scripts listen to sent packets, all in the calendar's list\n"))
        leeroy = self.leeroy(lambda text: text.replace('"PlayerbotsServerScript",', '// "PlayerbotsServerScript",\n'))
        code, out = self.run_tool(self.module("mod-a", KNOWN), leeroy=leeroy)
        self.assertEqual(code, 1, out)
        self.assertIn("PlayerbotsServerScript listens to sent packets and is not in the calendar's list", out)

    def test_a_script_it_cannot_read_is_refused(self):
        for text in ('class B : public ServerScript { B(char const* n) : ServerScript(n, {SERVERHOOK_ON_PACKET_SENT}) { } };',
                     'class B : public ServerScript { B() : ServerScript("NewScript", kHooks) { } };',
                     "class B final : public Other, public ServerScript { using ServerScript::ServerScript; };"):
            with self.subTest(text):
                self.refused(text, "mod-made-up/src/Script.cpp:1: cannot tell")

    def test_a_class_and_its_constructor_may_stand_in_two_files(self):
        self.module("mod-made-up", "class B : public ServerScript\n{\npublic:\n    B();\n};\n", "src/B.h")
        module = self.module("mod-made-up", 'B::B()\n    : ServerScript("PlayerbotsServerScript", '
                                            "{ SERVERHOOK_ON_PACKET_SENT })\n{\n}\n", "src/sub/B.cpp")
        code, out = self.run_tool(module)
        self.assertEqual((code, out), (0, "1 scripts listen to sent packets, all in the calendar's list\n"))
        # Two constructors of one class do not vouch for another class.
        self.module("mod-made-up", 'B::B(int) : ServerScript("In", {SERVERHOOK_CAN_PACKET_RECEIVE}) { }\n', "src/B2.cpp")
        self.module("mod-made-up", "\nclass C : public ServerScript { using ServerScript::ServerScript; };\n", "src/C.h")
        code, out = self.run_tool(module)
        self.assertEqual((code, out), (1, "mod-made-up/src/C.h:2: cannot tell this ServerScript's name or hooks\n"))

    def test_only_what_the_server_compiles_is_read(self):
        code, out = self.run_tool(self.module("mod-made-up", 'ServerScript("Test") {}', "tests/Test.cpp"))
        self.assertEqual(code, 0, out)

    def test_the_same_name_twice_is_refused_as_the_server_does(self):
        code, out = self.run_tool(self.module("mod-a", KNOWN), self.module("mod-b", KNOWN))
        self.assertEqual(code, 1, out)
        self.assertIn("PlayerbotsServerScript is registered 2 times", out)

    def leeroy(self, edit) -> Path:
        for name in ("LeeroyRealmCalendar.cpp", "LeeroyRealmCalendar.h"):
            text = (LEEROY / "src" / "Lib" / name).read_text(encoding="utf-8")
            self.module("mod-leeroy", edit(text), f"src/Lib/{name}")
        return self.root / "mod-leeroy"

    def test_more_listeners_than_the_limit_are_refused(self):
        leeroy = self.leeroy(lambda text: text.replace("kCalendarPacketProviders = 8", "kCalendarPacketProviders = 1"))
        other = KNOWN.replace("PlayerbotsServerScript", "LeeroyRealmPvpPackets")
        code, out = self.run_tool(self.module("mod-a", KNOWN + other), leeroy=leeroy)
        self.assertEqual(code, 1, out)
        self.assertIn("2 scripts listen to sent packets, the limit is 1", out)

    def test_a_list_it_no_longer_finds_is_a_failure(self):
        for old, new in (("supported = {", "names = {"), ("kCalendarPacketProviders = 8", "kProviders = 8")):
            with self.subTest(old):
                code, out = self.run_tool(leeroy=self.leeroy(lambda text: text.replace(old, new)))
                self.assertEqual(code, 1, out)
                self.assertIn("cannot read the calendar's list", out)


if __name__ == "__main__":
    unittest.main()
