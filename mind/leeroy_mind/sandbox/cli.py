"""`python -m leeroy_mind sandbox` (start a sandbox mind), `python -m leeroy_mind sandbox replay`
(a recorded episode replayed in one) and `python -m leeroy_mind sandbox-talk` (a scripted
conversation against one). README.md says how to use them."""
import argparse
import asyncio
import json
import logging
import logging.handlers
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from pathlib import Path

from . import prepare
from .runtime import CHANNELS, MAX_EVENTS

log = logging.getLogger("leeroy_mind")
REPLAY_WAIT_S = 120  # how long a replay waits for an answer to his (last) line
NO_OLLAMA = "http://127.0.0.1:9"  # --fake-llm: the copy's Ollama, where nothing listens


def fake_llm(cfg):
    """--fake-llm: the test suite's FakeLLM as the model: every chat answers "ok", embeddings are
    its own fake; nothing reaches Ollama or the GPU (and the copy's [ollama] url is NO_OLLAMA, so
    nothing that would build its own client could reach the live one either)."""
    from leeroy_mind.testing.fake_llm import FakeLLM
    return FakeLLM(lambda model, messages: "ok", models={cfg.models.live, cfg.models.embedding})


# -- sandbox ---------------------------------------------------------------------------------------

def _logging(log_dir: Path, level: str):
    """The sandbox mind's log in DIR/mind-data/logs/mind.log (the mind's JSON lines); only
    errors reach the terminal, which shows the sandbox's own lines."""
    from leeroy_mind.logs import KEEP_DAYS, LOG_FILE, ConsoleFormatter, JsonFormatter
    log_dir.mkdir(parents=True, exist_ok=True)
    to_file = logging.handlers.TimedRotatingFileHandler(
        log_dir / LOG_FILE, when="midnight", backupCount=KEEP_DAYS, encoding="utf-8", delay=True)
    to_file.setLevel(level)
    to_file.setFormatter(JsonFormatter())
    console = logging.StreamHandler()
    console.setLevel(logging.ERROR)
    console.setFormatter(ConsoleFormatter())
    old = log.level
    log.addHandler(to_file)
    log.addHandler(console)
    log.setLevel(level)

    def teardown():
        for handler in (to_file, console):
            log.removeHandler(handler)
            handler.close()
        log.setLevel(old)
    return teardown


async def serve(layout: prepare.Layout, *, port: int = 0, make_llm=None, online: bool = False,
                seed: int | None = None, clock=None, ollama_conf: Path | None = None,
                fast: bool = False, ready=None, say=print, ollama_url: str | None = None) -> int:
    """Start the sandbox mind and its API, serve until POST /stop or a cancel (Ctrl+C), then
    stop both. `ready(sandbox, api)` is told once both run (tests)."""
    from .api import Api
    from .runtime import Sandbox
    sandbox = Sandbox(layout, make_llm=make_llm, online=online, seed=seed, clock=clock,
                      ollama_conf=ollama_conf, fast=fast, ollama_url=ollama_url)
    api = Api(sandbox)
    try:
        await sandbox.start()
        await api.start(port)
        layout.info.write_bytes(json.dumps(
            {"url": api.url, "pid": os.getpid(), "started": time.time()}).encode("utf-8"))
        status = sandbox.status()
        say(f"sandbox: {api.url}  (data {layout.data}; {status['cast']} cast members; "
            f"model ready: {status['model']['ready']}"
            + ("; the copy has the GPU paused (Free GPU): members stay silent"
               if status["gpu_paused"] else "") + ")")
        say("sandbox: POST /stop or Ctrl+C stops it")
        if ready is not None:
            ready(sandbox, api)
        await api.stop_requested.wait()
        return 0
    finally:
        await api.close()
        await sandbox.close()
        layout.info.unlink(missing_ok=True)


def _sandbox_parser():
    from leeroy_mind.config import default_data_dir
    p = argparse.ArgumentParser(
        prog="leeroy_mind sandbox",
        description="A sandbox mind on a private copy of the live data: a fake bridge, the real "
                    "Ollama's live model, nothing acting on its own; driven over HTTP as the owner.")
    p.add_argument("--data-dir", type=Path, default=None,
                   help=f"the live data dir to copy (read only; default {default_data_dir()})")
    p.add_argument("--out", type=Path, default=None,
                   help="the sandbox's own directory (outside the data dir and any git checkout)")
    p.add_argument("--lab", action="store_true",
                   help="the conversation lab's sandbox: <data dir>/scratch/lab, in place of --out")
    p.add_argument("--port", type=int, default=0, help="the API's port (default: a free one)")
    p.add_argument("--online", action="store_true", help="start with him in game")
    p.add_argument("--seed", type=int, default=None, help="the mind's random seed")
    p.add_argument("--fast", action="store_true",
                   help="no reading delay or typing time: each answer comes in model time")
    p.add_argument("--reuse", action="store_true",
                   help="run on DIR's existing snapshot instead of copying the live data again")
    p.add_argument("--fresh-library", action="store_true",
                   help="copy library.db again (it is otherwise copied once)")
    p.add_argument("--fake-llm", action="store_true",
                   help='a fake model in place of Ollama: every answer is "ok" (no GPU)')
    p.add_argument("--log-level", default="INFO", choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    return p


def sandbox_main(argv=None, *, make_llm=None) -> int:
    from leeroy_mind.app import AlreadyRunning, acquire_instance_lock
    from leeroy_mind.config import default_data_dir
    if argv and argv[0] == "replay":
        return replay_main(argv[1:])
    args = _sandbox_parser().parse_args(argv)
    if args.fake_llm:
        make_llm = fake_llm
    if (args.out is None) != args.lab:
        print("sandbox: --out DIR, or --lab", file=sys.stderr)
        return 1
    try:
        live = prepare.check_live(args.data_dir or default_data_dir())
        layout = prepare.lab_layout(live) if args.lab else prepare.check_out(args.out, live)
    except prepare.Refused as e:
        print(f"sandbox: {e}", file=sys.stderr)
        return 1
    if not 0 <= args.port <= 65535:
        print("sandbox: --port 0 to 65535", file=sys.stderr)
        return 1
    prepare.make_root(layout)
    try:
        lock = acquire_instance_lock(layout.data)
    except AlreadyRunning:
        print("sandbox: a sandbox runs in that directory", file=sys.stderr)
        return 1
    with lock:
        teardown = _logging(layout.data / "logs", args.log_level)
        try:
            if args.reuse:
                if prepare.snapshot_info(layout) is None:
                    raise prepare.Refused("no snapshot in that directory to reuse")
            else:
                print(f"sandbox: copying {live} (mind.db by online backup)", flush=True)
                prepare.take_snapshot(live, layout)
            if not (layout.data / prepare.LIBRARY).exists() or args.fresh_library:
                print("sandbox: copying library.db (once)", flush=True)
            prepare.copy_library(live, layout, fresh=args.fresh_library)
            return asyncio.run(serve(layout, port=args.port, make_llm=make_llm,
                                     online=args.online, seed=args.seed, fast=args.fast,
                                     say=lambda s: print(s, flush=True),
                                     ollama_url=NO_OLLAMA if args.fake_llm else None))
        except prepare.Refused as e:
            print(f"sandbox: {e}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 0
        finally:
            teardown()


# -- sandbox-talk ----------------------------------------------------------------------------------

class Client:
    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, method: str, path: str, body: dict | None = None, *, timeout: float = 60.0):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with self._opener.open(req, timeout=timeout) as reply:
                return json.loads(reply.read())
        except urllib.error.HTTPError as e:
            try:
                out = json.loads(e.read())
            except ValueError:
                out = {"ok": False, "error": f"HTTP {e.code}"}
            raise RuntimeError(out.get("error") or f"HTTP {e.code}") from None


def _guard(a: dict) -> str:
    g = a.get("guard") or {}
    codes = ",".join(g.get("codes") or ())
    verdict = g.get("verdict") or "-"
    return verdict + (f" [{codes}]" if codes else "") + (" rewritten" if g.get("rewritten") else "")


def _beat(a: dict) -> str:
    b = a.get("beat")
    if not b:
        return "-"
    if b.get("skipped"):
        return f"skipped ({b['skipped']})"
    if not b.get("asked"):
        return "-"
    return f"{b.get('want') or '?'}" + (", use" if b.get("use") else "")


def transcript(n: int, his: str, to_name: str, channel: str, res: dict, *,
               prompts: bool = False) -> list[str]:
    out = [f"[{n}] you -> {to_name or channel} ({channel}): {his}"]
    for a in res.get("answers", []):
        p = a.get("prompt") or {}
        size = (f"prompt {len(p['messages'])} msgs ~{p['tokens']} tok" if "messages" in p
                else "prompt: same generation" if p else "prompt: not captured")
        calls = (f"{a['attempts']} call(s), sent #{a['sent_attempt']}"
                 if a.get("attempts") is not None else "calls ?")
        out.append(f"    {a['name']} +{a.get('latency_s')}s | {calls} | {size} | guard "
                   f"{_guard(a)} | beat {_beat(a)}")
        out.extend(f"        {line}" for line in str(a["text"]).splitlines() or [""])
        if prompts and "messages" in p:
            for m in p["messages"]:
                out.append(f"        | {m.get('role')}:")
                out.extend(f"        |   {line}" for line in str(m.get("content", "")).splitlines())
    for o in res.get("others", []):
        out.append(f"    ({o['channel']}) {o['name']} +{o.get('latency_s')}s: {o['text']}")
    for d in res.get("dropped", []):
        codes = ",".join(d.get("codes") or ())
        out.append(f"    dropped: {d.get('name') or d['guid']} ({d.get('kind')}) {d['reason']}"
                   + (f" [{codes}]" if codes else ""))
    for r in res.get("reactions", []):
        out.append(f"    reaction: {r['guid']} {r['emoji']}")
    if not res.get("answers"):
        out.append("    (no answer)")
    if not res.get("settled"):
        out.append(f"    (still going after {res.get('waited_s')} s)")
    return out


def _talk_parser():
    p = argparse.ArgumentParser(
        prog="leeroy_mind sandbox-talk",
        description="A scripted conversation with a sandbox mind: one line of his per line of "
                    "the script (blank lines and lines starting with # are skipped).")
    p.add_argument("--url", required=True, help="the sandbox's URL, as `sandbox` printed it")
    p.add_argument("--guid", type=int, default=None, help="the member (dm and whisper)")
    p.add_argument("--channel", default="dm", choices=CHANNELS)
    p.add_argument("--script", type=Path, required=True)
    p.add_argument("--json", type=Path, default=None, help="save every result here")
    p.add_argument("--wait", type=float, default=120.0, help="seconds per line (1-600)")
    p.add_argument("--reset", action="store_true", help="reset the sandbox first")
    p.add_argument("--prompts", action="store_true", help="print each answer's prompt")
    return p


def sandbox_talk_main(argv=None, *, out=None) -> int:
    args = _talk_parser().parse_args(argv)
    write = out or (lambda s: print(s, flush=True))
    if out is None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.channel in ("dm", "whisper") and args.guid is None:
        print("sandbox-talk: --guid names the member for dm and whisper", file=sys.stderr)
        return 2
    try:
        lines = [line for line in args.script.read_text(encoding="utf-8-sig").splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
    except OSError as e:
        print(f"sandbox-talk: cannot read the script: {e.strerror or e}", file=sys.stderr)
        return 2
    client = Client(args.url)
    turns = []
    try:
        if args.reset:
            client.call("POST", "/reset", {}, timeout=300)
        if args.channel != "dm":
            client.call("POST", "/login", {})
        name = ""
        if args.guid is not None:
            members = client.call("GET", "/members")["members"]
            name = next((m["name"] for m in members if m["guid"] == args.guid), "")
        for n, text in enumerate(lines, 1):
            body = {"channel": args.channel, "text": text, "wait": args.wait}
            if args.guid is not None:
                body["to"] = args.guid
            res = client.call("POST", "/say", body, timeout=args.wait + 120)
            turns.append({"text": text, "result": res})
            for line in transcript(n, text, name, args.channel, res, prompts=args.prompts):
                write(line)
    except (RuntimeError, OSError) as e:
        print(f"sandbox-talk: {e}", file=sys.stderr)
        return 1
    finally:
        if args.json is not None:
            args.json.write_bytes(json.dumps(
                {"url": args.url, "channel": args.channel, "guid": args.guid, "turns": turns},
                ensure_ascii=False, indent=1).encode("utf-8"))
    return 0


# -- sandbox replay --------------------------------------------------------------------------------

def _replay_parser():
    from leeroy_mind.config import default_data_dir
    p = argparse.ArgumentParser(
        prog="leeroy_mind sandbox replay",
        description="Replay a recorded episode in a running sandbox, reset first: his group, the "
                    "game events in the 5 minutes before a captured reply prompt, then his line. "
                    "Prints, per category of what he saw that the speaker saw too, whether the "
                    "recorded prompt and the sandbox's carried it: (before, after).")
    p.add_argument("--url", required=True, help="the sandbox's URL, as `sandbox` printed it")
    p.add_argument("--data-dir", type=Path, default=None,
                   help="the data dir whose mind.db (read only) holds the turn "
                        f"(default {default_data_dir()})")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--turn", type=int, help="a captured turn (bakeoff_turn id)")
    which.add_argument("--line", type=int,
                       help="a member's line (chat_line id): the captured turn that holds it")
    which.add_argument("--from", dest="case", type=Path,
                       help="a case saved with --save (under <data dir>/turing/cases/ only)")
    p.add_argument("--save", type=Path, default=None,
                   help="save the case (the episode and the recorded prompt) to this private file; "
                        "refused anywhere but under <data dir>/turing/cases/")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    return p


LOOPBACK = ("127.0.0.1", "::1", "localhost")


def _loopback(url: str) -> str:
    """--url, refused unless it is plain http on this machine (a sandbox's API never is else)."""
    u = urllib.parse.urlsplit(url)
    if (u.scheme != "http" or u.hostname not in LOOPBACK or u.username or u.password
            or u.port is None):  # a malformed port raises ValueError too
        raise ValueError("--url: a sandbox on this machine (http://127.0.0.1:N, [::1], "
                         "localhost)")
    return url


def _sandbox_status(client: Client) -> dict:
    """GET /status, refused unless it is a sandbox's (its own fields, and the sandbox marker
    beside its data dir): checked before any reset or any line of his is sent."""
    status = client.call("GET", "/status")
    data = status.get("data_dir") if isinstance(status, dict) else None
    if not (isinstance(data, str) and {"snapshot_taken", "resets", "human"} <= status.keys()
            and (Path(data).parent / prepare.MARKER).is_file()):
        raise LookupError("that URL is not a sandbox; nothing was sent")
    return status


def _recorded(args, data_dir: Path):
    """(turn id or None, the episode, its recorded prompt), from the live mind.db or a case."""
    from . import replay
    if args.case is not None:
        return (None, *replay.load(replay.case_path(args.case, data_dir)))
    db = data_dir / "mind.db"
    if not db.is_file():
        raise LookupError(f"no mind.db in {db.parent}")
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key='human_guid'").fetchone()
        if not (row and str(row[0]).isdecimal() and int(row[0]) > 0):
            raise LookupError("the data dir names no owner (meta human_guid)")
        turn = args.turn if args.turn is not None else replay.turn_of_line(conn, args.line)
        return (turn, replay.episode(conn, turn, human=int(row[0])),
                replay.prompt_of(conn, turn))


def _batches(events: list[dict]):
    """POST /event bodies: at most MAX_EVENTS events, well under the API's body limit."""
    from .api import MAX_BODY
    batch, used = [], 0
    for e in events:
        n = len(json.dumps(e)) + 2
        if batch and (len(batch) == MAX_EVENTS or used + n > MAX_BODY - 4096):
            yield batch
            batch, used = [], 0
        batch.append(e)
        used += n
    if batch:
        yield batch


def _clock(client: Client) -> float:
    """The sandbox mind's clock now (GET /status), which /event's and /group's ts are on."""
    now = client.call("GET", "/status").get("now")
    if type(now) not in (int, float):
        raise LookupError("the sandbox gave no clock")
    return now


def _top(db: Path) -> dict[str, int]:
    """The newest game_event and chat_line ids in the sandbox's mind.db: what a replay adds lies
    above them."""
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        return {t: conn.execute(f"SELECT coalesce(max(id), 0) FROM {t}").fetchone()[0]
                for t in ("game_event", "chat_line")}


def _isolated(db: Path, top: dict[str, int], context: list[dict] = ()) -> sqlite3.Connection:
    """What the perception measure may read of a replay, in memory: the game events and lines the
    replay brought into the sandbox (above `top`), the episode's context (rebased zone events
    the mind was never sent, stored at their ts under ids below every replayed row's), the cast's
    names and the owner's meta; never the copy's own rows, whose recent events would count as
    part of the episode."""
    mem = sqlite3.connect("file::memory:", uri=True)
    mem.execute("ATTACH DATABASE ? AS copy", (f"{db.resolve().as_uri()}?mode=ro",))
    for table in ("game_event", "chat_line", "cast_member", "meta"):
        mem.execute(f"CREATE TABLE main.{table} AS SELECT * FROM copy.{table} WHERE 0")
        where = " WHERE id > ?" if table in top else ""
        mem.execute(f"INSERT INTO main.{table} SELECT * FROM copy.{table}{where}",
                    (top[table],) if table in top else ())
    for n, e in enumerate(context, 1):
        mem.execute("INSERT INTO main.game_event(id, ts, type, guid, payload) VALUES (?,?,?,?,?)",
                    (top["game_event"] - n, e["ts"] / 1000, e["type"], e.get("guid"),
                     json.dumps({k: v for k, v in e.items() if k != "type"})))
    mem.commit()
    mem.execute("DETACH DATABASE copy")
    return mem


def _measured(answers: list[dict], speaker: int):
    """(the answer the replay measures, its prompt): a reply to his line (kind reply_human, never
    a kill call, a cheer or any other turn on his channel) whose prompt was captured, the
    speaker's first, else the first member's; None without one."""
    made = []
    for a in answers:
        msgs = (a.get("prompt") or {}).get("messages")
        users = [m["content"] for m in (msgs if isinstance(msgs, list) else ())
                 if isinstance(m, dict) and m.get("role") == "user"
                 and isinstance(m.get("content"), str)]
        user = users[0] if users else None
        if a.get("kind") == "reply_human" and user is not None:
            made.append((a, user))
    return next((x for x in made if x[0].get("guid") == speaker), made[0] if made else None)


def _replay(client: Client, ep, before: str) -> dict:
    """Confirm the URL is a sandbox, reset it, then his presence, his group (the cast's members of
    it, with its recorded raid flag), the events in order (group events left out: /group sets his
    group) and his line; the group and the events rebased onto the sandbox's clock (replay.rebase:
    each keeps its age at the recorded prompt's cutoff, which falls on the sandbox's now as they
    are sent, so its answer composed seconds later sees them that much older, never younger);
    the speaker's reply's prompt against the recorded one, on what the speaker could see of what
    the replay brought into the sandbox and the episode's zone context (never the copy's own
    rows).
    When she does not answer (in a raid the mind draws who does), the first member who did
    stands in, and only what both saw alike (the same category with the same values) is
    compared. When nobody answers his line (a turn may be left on read),
    the recorded prompt is still measured and the after is None."""
    from leeroy_mind.perception.observed import PromptTurn, observed
    from . import replay
    his = ep.his_line
    channel, to = his["channel"], None
    if channel.startswith("dm:"):
        channel, to = "dm", int(channel[3:])
    elif channel == "whisper":
        to = his["to_guid"]
    if channel not in CHANNELS:
        raise LookupError(f"the sandbox cannot say his line on {channel}")
    status = _sandbox_status(client)
    client.call("POST", "/reset", {}, timeout=900)
    db = Path(status["data_dir"]) / "mind.db"
    top = _top(db)  # the copy as restored: the measure reads only what comes after
    if channel != "dm":
        client.call("POST", "/login", {})
    cast = {m["guid"] for m in client.call("GET", "/members")["members"]}
    group = [g for g in ep.group if g in cast]
    ep = replay.rebase(ep, _clock(client))
    if group and channel != "dm":
        client.call("POST", "/group", {"members": group, "raid": ep.raid}
                    | ({} if ep.group_ts is None else {"ts": ep.group_ts}))
    events = [e for e in ep.events if e.get("type") != "group"]
    for batch in _batches(events):
        client.call("POST", "/event", {"events": batch})
    rows = ep.burst or [his]
    answers: dict[int, dict] = {}
    for n, row in enumerate(rows, 1):  # a paste's rows at once, as his addon sends them
        say = {"channel": channel, "text": row["text"],
               "wait": REPLAY_WAIT_S if n == len(rows) else 0}
        if to:
            say["to"] = to
        if channel != "dm":
            say.update(map=row["map"], zone=row["zone"])
        res = client.call("POST", "/say", say, timeout=300)
        for a in res["answers"]:
            answers.setdefault(a["line"], a)
    answer, after = _measured([a for _, a in sorted(answers.items())], ep.speaker) or (None, None)
    with (closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as conn,
          closing(_isolated(db, top, ep.context)) as replayed):
        # the cutoff: when the sandbox composed the answer (bakeoff/capture.py), else his last
        # line, which everything the replay posted came before
        ts = conn.execute("SELECT ts FROM chat_line WHERE id=?",
                          (res["his"]["line"],)).fetchone()[0]
        composed = None
        if answer is not None:
            ts = conn.execute("SELECT ts FROM chat_line WHERE id=?",
                              (answer["line"],)).fetchone()[0]
            ref = (f"d:{answer['discord_message']}" if answer.get("discord_message")
                   else f"c:{answer['line']}")
            composed = conn.execute(
                "SELECT json_extract(shape, '$.composed') FROM bakeoff_turn WHERE "
                "json_valid(shape) AND EXISTS (SELECT 1 FROM json_each(refs) WHERE value=?)",
                (ref,)).fetchone()
            composed = composed[0] if composed else None
        if type(composed) not in (int, float):
            composed = conn.execute("SELECT ts FROM chat_line WHERE id=?",
                                    (res["his"]["line"],)).fetchone()[0]

        def seen(guid: int):
            turn = PromptTurn(0, ts, guid, channel, "reply_human", after or "", composed=composed)
            return observed(replayed, turn, human=status["human"]["guid"])
        obs = seen(ep.speaker)
        if answer is not None and answer["guid"] != ep.speaker:
            alike = {(o.category, o.values) for o in seen(answer["guid"])}
            obs = [o for o in obs if (o.category, o.values) in alike]
    compared = replay.compare(before, after or "", obs)
    return {"speaker": ep.speaker, "answered_by": None if answer is None else answer["guid"],
            "channel": his["channel"], "events": len(events), "context": len(ep.context),
            "group": group,
            "left_out": len(ep.group) - len(group),
            "categories": {c: (b, a if answer is not None else None)
                           for c, (b, a) in compared.items()}}


def replay_main(argv=None, *, out=None) -> int:
    """Exit 0: compared; 1: the sandbox refused or failed, or nobody answered his line (the
    before still printed); 2: refused before anything was sent (the URL, a case path outside
    <data dir>/turing/cases/, a malformed case, a turn that is not there)."""
    from leeroy_mind.config import default_data_dir
    from . import replay
    args = _replay_parser().parse_args(argv)
    write = out or (lambda s: print(s, flush=True))
    data_dir = args.data_dir or default_data_dir()
    try:
        url = _loopback(args.url)
        save_to = None if args.save is None else replay.case_path(args.save, data_dir)
        turn, ep, before = _recorded(args, data_dir)
        if save_to is not None:
            replay.save(ep, before, save_to)
    except (OSError, LookupError, TypeError, ValueError, sqlite3.Error) as e:
        print(f"sandbox replay: {e}", file=sys.stderr)
        return 2
    try:
        result = {"turn": turn, **_replay(Client(url), ep, before)}
    except (RuntimeError, OSError, LookupError, TypeError, ValueError, sqlite3.Error) as e:
        print(f"sandbox replay: {e}", file=sys.stderr)
        return 1
    code = 0 if result["answered_by"] is not None else 1
    if code:
        print("sandbox replay: nobody answered his line in the sandbox: the after is unknown",
              file=sys.stderr)
    if args.json:
        write(json.dumps(result, indent=1))
        return code
    write(f"replay: turn {turn or '-'}, speaker {result['speaker']} on {result['channel']}: "
          f"{result['events']} events, a group of {len(result['group'])}"
          + (f" ({result['left_out']} not in the cast)" if result["left_out"] else ""))
    if result["answered_by"] not in (None, result["speaker"]):
        write(f"(the speaker did not answer: {result['answered_by']} stands in, on what both saw)")
    for category, (b, a) in result["categories"].items():
        write(f"{category} ({b}, {a})")
    if not result["categories"]:
        write("(nothing he saw was seen by the speaker)")
    return code
