"""F8's fake mind: one regear sent to mod-leeroy's bridge on the dojo's own port, the way the mind sends it, and the
job's events as they came back (brc-dojo-gate 2b, F8 through the real gear_up path)."""

import json
import socket
import threading
import unittest
from unittest import mock

from leeroy_dojo.realm import fakemind, found
from test_realm import Synthetic

GUID = 1207
HANG_UP = object()


class FakeBridge:
    """mod-leeroy's side of one connection: a hello, then whatever `answer` writes for each line the client sends."""

    def __init__(self, answer, hello=None, first=None):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.got = []
        self.answer = answer
        self.first = first if first is not None else [
            {"v": 1, "type": "cast", "ts": 1, "members": []},
            hello or {"v": 1, "type": "hello", "ts": 2, "human_guid": 0, "features": ["item_links", "regear"]}]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        conn, _ = self.sock.accept()
        with conn:
            out = conn.makefile("wb")
            for line in self.first:
                out.write((json.dumps(line) + "\n").encode())
            out.flush()
            for raw in conn.makefile("rb"):
                msg = json.loads(raw)
                self.got.append(msg)
                for line in self.answer(msg):
                    if line is HANG_UP:
                        conn.shutdown(socket.SHUT_RDWR)
                        return
                    out.write((json.dumps(line) + "\n").encode())
                out.flush()

    def close(self):
        self.sock.close()


def regear_answer(msg):
    yield {"v": 1, "type": "ack", "ts": 3, "id": "someone-else", "ok": False, "error": "busy"}
    yield {"v": 1, "type": "ack", "ts": 3, "id": msg["id"], "ok": True, "error": ""}
    yield {"v": 1, "type": "job", "id": "someone-else", "kind": "gear_up", "state": "done", "guids": [], "skipped": []}
    yield {"v": 1, "type": "cast", "ts": 4, "members": []}
    yield {"type": "job", "id": msg["id"], "kind": "gear_up", "state": "done", "reason": "", "guids": [],
           "skipped": [{"guid": GUID, "reason": "above_80"}]}


class FakeMindTest(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        self.bridges = []

    def tearDown(self):
        for b in self.bridges:
            b.close()
        self.s.close()

    def bridge(self, answer=regear_answer, **kw):
        b = FakeBridge(answer, **kw)
        self.bridges.append(b)
        return b, self.s.load(ports__leeroy=b.port)

    def test_sends_one_regear_as_the_mind_does_and_returns_its_job(self):
        b, lay = self.bridge()
        reply = fakemind.regear(lay, GUID, timeout=10)
        self.assertEqual(len(b.got), 1)
        sent = b.got[0]
        self.assertEqual({k: sent[k] for k in ("v", "type", "guids", "ilvl", "regear")},
                         {"v": 1, "type": "gear_up", "guids": [GUID], "ilvl": 245, "regear": True})
        self.assertRegex(sent["id"], r"^dojo-found-[0-9a-f]{16}$")
        self.assertIsInstance(sent["ts"], int)
        self.assertEqual(set(sent), {"v", "type", "ts", "id", "guids", "ilvl", "regear"})
        self.assertTrue(reply.ack["ok"])
        self.assertEqual([e["state"] for e in reply.events], ["done"])
        self.assertEqual(reply.events[0]["skipped"], [{"guid": GUID, "reason": "above_80"}])
        self.assertIn("regear", reply.hello["features"])

    def test_its_events_are_what_the_judge_reads_for_f8(self):
        b, lay = self.bridge()
        reply = fakemind.regear(lay, GUID, timeout=10)
        line = f"dojo_found_regear guid={GUID} level=81 items_same=1 mail_same=1"
        gate = dict((g.name, g) for g in found.judge([line], reply.events))["F8"]
        self.assertEqual(gate.verdict, "pass", gate.detail)

    def test_progress_events_are_kept_until_the_job_ends(self):
        def answer(msg):
            yield {"v": 1, "type": "ack", "ts": 3, "id": msg["id"], "ok": True, "error": ""}
            yield {"type": "job", "id": msg["id"], "kind": "gear_up", "state": "progress", "guid": GUID}
            yield {"type": "job", "id": msg["id"], "kind": "gear_up", "state": "failed", "reason": "owner_online",
                   "guids": [], "skipped": [{"guid": GUID, "reason": "owner_online"}]}
        _, lay = self.bridge(answer)
        self.assertEqual([e["state"] for e in fakemind.regear(lay, GUID, timeout=10).events], ["progress", "failed"])

    def test_a_refused_command_ends_with_its_ack_and_no_events(self):
        def answer(msg):
            yield {"v": 1, "type": "ack", "ts": 3, "id": msg["id"], "ok": False, "error": "owner_online"}
        _, lay = self.bridge(answer)
        reply = fakemind.regear(lay, GUID, timeout=10)
        self.assertEqual((reply.ack["ok"], reply.ack["error"], reply.events), (False, "owner_online", []))

    def test_a_hello_without_regear_gets_no_command(self):
        b, lay = self.bridge(hello={"v": 1, "type": "hello", "ts": 2, "human_guid": 0, "features": ["item_links"]})
        with self.assertRaisesRegex(fakemind.FakeMindError, "regear"):
            fakemind.regear(lay, GUID, timeout=10)
        self.assertEqual(b.got, [])

    def test_another_mind_on_the_bridge_is_reported(self):
        _, lay = self.bridge(first=[{"v": 1, "type": "error", "ts": 1, "message": "another mind is connected"}])
        with self.assertRaisesRegex(fakemind.FakeMindError, "another mind"):
            fakemind.regear(lay, GUID, timeout=10)

    def test_a_job_that_never_ends_times_out(self):
        def answer(msg):
            yield {"v": 1, "type": "ack", "ts": 3, "id": msg["id"], "ok": True, "error": ""}
        _, lay = self.bridge(answer)
        with self.assertRaisesRegex(fakemind.FakeMindError, "no end"):
            fakemind.regear(lay, GUID, timeout=0.5)

    def test_a_bridge_that_hangs_up_is_reported(self):
        def answer(msg):
            yield HANG_UP
        _, lay = self.bridge(answer)
        with self.assertRaisesRegex(fakemind.FakeMindError, "closed"):
            fakemind.regear(lay, GUID, timeout=10)

    def test_never_dials_anything_but_the_dojo_s_own_bridge(self):
        lay = self.s.load(ports__leeroy=13444)
        no_leeroy = self.s.load()
        with mock.patch.object(fakemind.socket, "create_connection", side_effect=AssertionError("dialled")):
            for port in (7878, 7879, 7880, 7881, 3306, 8085):
                with self.subTest(port=port):
                    lay.ports["leeroy"] = port
                    with self.assertRaisesRegex(fakemind.FakeMindError, "live port"):
                        fakemind.regear(lay, GUID, timeout=1)
            with self.assertRaisesRegex(fakemind.FakeMindError, "ports.leeroy"):
                fakemind.regear(no_leeroy, GUID, timeout=1)

    def test_only_a_regear_the_bridge_accepts(self):
        lay = self.s.load(ports__leeroy=13444)
        with mock.patch.object(fakemind.socket, "create_connection", side_effect=AssertionError("dialled")):
            for kw in ({"ilvl": 199}, {"ilvl": 301}, {"guid": 0}, {"guid": -1}, {"guid": True}):
                with self.subTest(kw=kw):
                    args = {"guid": GUID, "ilvl": 245, **kw}
                    with self.assertRaises(ValueError):
                        fakemind.regear(lay, args["guid"], ilvl=args["ilvl"], timeout=1)

    def test_it_dials_loopback(self):
        b, lay = self.bridge()
        real = socket.create_connection
        seen = []
        with mock.patch.object(fakemind.socket, "create_connection",
                               side_effect=lambda addr, *a, **k: seen.append(addr) or real(addr, *a, **k)):
            fakemind.regear(lay, GUID, timeout=10)
        self.assertEqual(seen, [("127.0.0.1", b.port)])


if __name__ == "__main__":
    unittest.main()
