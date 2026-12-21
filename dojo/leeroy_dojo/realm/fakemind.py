"""F8's fake mind (brc-dojo-gate 2b): one regear sent to mod-leeroy's bridge the way the mind sends it (a gear_up with
"regear": true, only to a hello that lists it), and the job's events as they came back, for found.judge. It dials only
127.0.0.1 on the layout's own ports.leeroy, never 7878 or another live port, and sends nothing else."""

from __future__ import annotations

import json
import os
import socket
import time
from dataclasses import dataclass, field

from .layout import Layout, live_endpoints

HOST = "127.0.0.1"
PROTOCOL_VERSION = 1  # mod-leeroy's kProtocolVersion
MAX_LINE_BYTES = 65536  # the mind's own limit (leeroy_mind.protocol)
ANOTHER_MIND = "another mind is connected"  # mod-leeroy's refusal of a second mind
REGEAR_ILVL = 245  # the synthetic guild's own gear level; the bridge takes 200-300 for a regear


class FakeMindError(Exception):
    pass


@dataclass
class Reply:
    hello: dict
    ack: dict
    events: list[dict] = field(default_factory=list)  # the job's events, its end last; none when the ack refused


def bridge_port(layout: Layout) -> int:
    port = layout.ports.get("leeroy")
    if not isinstance(port, int) or isinstance(port, bool) or port <= 0:
        raise FakeMindError("the layout has no ports.leeroy for the dojo's own bridge")
    live_ports, _ = live_endpoints(layout.production)
    if port == 7878 or port in live_ports:
        raise FakeMindError(f"ports.leeroy {port} is a live port")
    return port


def regear(layout: Layout, guid: int, *, ilvl: int = REGEAR_ILVL, timeout: float = 120.0) -> Reply:
    if not isinstance(guid, int) or isinstance(guid, bool) or guid <= 0:
        raise ValueError("guid must be a positive character guid")
    if not isinstance(ilvl, int) or isinstance(ilvl, bool) or not 200 <= ilvl <= 300:
        raise ValueError("a regear's ilvl is 200-300")
    port = bridge_port(layout)
    deadline = time.monotonic() + timeout
    cmd_id = f"dojo-found-{os.urandom(8).hex()}"
    with socket.create_connection((HOST, port), timeout=timeout) as sock:
        lines = sock.makefile("rb")

        def read(waiting: str) -> dict:
            left = deadline - time.monotonic()
            if left <= 0:
                raise FakeMindError(f"no end to the regear: still waiting for {waiting}")
            sock.settimeout(left)
            try:
                raw = lines.readline(MAX_LINE_BYTES + 1)
            except (TimeoutError, socket.timeout):
                raise FakeMindError(f"no end to the regear: still waiting for {waiting}") from None
            except OSError:
                raw = b""
            if not raw:
                raise FakeMindError(f"the bridge closed the connection while waiting for {waiting}")
            if len(raw) > MAX_LINE_BYTES or not raw.endswith(b"\n"):
                raise FakeMindError("the bridge sent a line past the mind's limit")
            try:
                msg = json.loads(raw)
            except ValueError:
                raise FakeMindError("the bridge sent a line that is not JSON") from None
            return msg if isinstance(msg, dict) else {}

        while True:
            msg = read("the hello")
            if msg.get("type") == "error" and msg.get("message") == ANOTHER_MIND:
                raise FakeMindError("another mind holds the dojo's bridge")
            if msg.get("type") == "hello":
                hello = msg
                break
        if "regear" not in (hello.get("features") or []):
            raise FakeMindError("the bridge's hello does not list regear; the mind would not send one")
        command = {"v": PROTOCOL_VERSION, "type": "gear_up", "ts": int(time.time() * 1000), "id": cmd_id,
                   "guids": [guid], "ilvl": ilvl, "regear": True}
        sock.sendall((json.dumps(command) + "\n").encode())
        while True:
            msg = read("the ack")
            if msg.get("type") in ("ack", "error") and msg.get("id") == cmd_id:
                ack = msg if msg.get("type") == "ack" else {"id": cmd_id, "ok": False, "error": msg.get("message")}
                break
        reply = Reply(hello, ack)
        if not ack.get("ok"):
            return reply
        while True:
            msg = read("the job's end")
            if msg.get("type") == "job" and msg.get("id") == cmd_id and msg.get("kind") == "gear_up":
                reply.events.append(msg)
                if msg.get("state") in ("done", "failed"):
                    return reply
