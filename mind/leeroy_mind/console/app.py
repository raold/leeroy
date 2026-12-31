"""The console's server: the page, its event stream and the endpoints behind its tabs.

Every request must carry exactly one Host header, 127.0.0.1:<port> (against DNS rebinding), an
Origin that is the console's own when it carries one, and a Sec-Fetch-Site of same-origin or none
when it carries one. A tailnet name the console was given (--allow-host, [console] allow_hosts)
is a second address for it, behind `tailscale serve` on this machine (which keeps the browser's
Host): a Host of NAME or NAME:443, whose own Origin is https://NAME. The two addresses' Origins
never cross, and X-Forwarded-Host is ignored, as it always was. Every request but the page's
own load and its static files must also carry the session key (made at each start, or the
stable one in --key-file: keyfile.py), once, in an X-Console-Key header. The printed URL holds
the key in its fragment (/#key=...), which a browser never sends: the page takes it into
memory, drops it from the address bar and sends it with each fetch, the event stream included.
There is no cookie, so no other program on another 127.0.0.1 port is ever handed the key.
Anything else is 403. A mutating request (POST) must also carry the console's Origin and a JSON
body; there is no CORS, so another origin's script cannot read an answer or send a preflighted
request (the key header needs one).
The static files need no key because a browser sends no header with a stylesheet or a module
script; they are the package's own files and carry no data, and the page's policy (CSP) lets it
run nothing else.

    GET  /             the page (static; it carries no key)
    GET  /static/<path> the page's stylesheet and modules (static_files: the package's static/
                       folder, the path looked up exactly as packaged; anything else is 404)
    GET  /api/state    the strip, the voice mirror, the text feed (null when mind.db could not be
                       read for it), the 32 rooms, the guild mood and the control rules; the
                       strip's `typing` is who is typing, from the mind's status (Comms' dots);
                       every strip carries `epoch` (this console process) and `seq` (its latest
                       push's number), so a page can drop a reply older than a push it holds
    GET  /api/events   the same as a first `snapshot` event, then `status`, `voice`, `chat`
                       (a repeated id replaces the line), `chat_gone` and `control` events (server-sent events, a comment every 15 s)
    GET  /api/health   the Mind tab: processes, lock, links, Ollama's resident models, GPU,
                       the night, the latest errors and a content-free log tail
    GET  /api/feed/history  ?view=guild|officer|group|voice|w:<guid>&before=<id>[&limit=1-200]:
                       that view's lines older than line `before`, the newest `limit` (100)
                       first, as {"lines", "more"}; every view reads back to its first line
    GET  /api/raid     the Raid tab: mind.db's raids, loot and DKP (raidview.raid_view), and
                       the raid night's live state from the mind's control endpoint
    GET  /api/guild    the Guild tab: roster, DKP ladder, loot history, awards, chronicle
    GET  /api/personas the Personas tab: the cast with each member's mood, stance, ties, memory
                       counts, persona version and drift (personaview.roster_view)
    GET  /api/persona  ?guid=<guid>: one member in detail, its persona card summary, ties,
                       memories by kind and persona ledger (personaview.member_view)
    POST /api/voice    {"type": "join", "channel"} | {"type": "volume", "guid", "db"} |
                       {"type": "mute", "guid", "on"} | {"type": "self", "mute", "deafen"}: on to the
                       voice service
    POST /api/control  {"service": "mind"|"voice", "action": "start"|"restart"|"stop",
                       "confirm": bool}: a stop or restart while the owner is in game, or while
                       nobody can tell, is answered 409 with a question until it is confirmed
    POST /api/raid     {"action": "call"|"summon"|"start"|"stop"|"end"} or {"action": "form",
                       "raid", "size", "heroic", "lead"}: checked as the endpoint checks it,
                       then on to the mind's control endpoint (mindlink); refused with
                       --no-control, while a start or stop runs, or while the mind is not up
    POST /api/raidlead {"action": "set", "guid"} or {"action": "clear"}: who calls his group's raid
                       (the mind's raidlead op, the raid actions' gates); 409 while it is off
    GET  /api/face     ?guid=<guid>&size=sm|md|lg: the member's chosen photo (mind-data/selfies/
                       <guid>/chosen.jpg) as it is, or 404; the browser scales it
    GET  /api/tuning   the Personas tab's dials: world, groups and each member's values, and
                       the change log, from mind.db (tuneview.tuning_view), mind.toml's own
                       world values, and the running mind's tune status
    POST /api/tune     a tune action ({"action": "set"|"undo"|"revert"|"group"|"retire"|
                       "preview", ...}), checked as the endpoint checks it, then on to the
                       mind's tune op, refused as raid actions are; a change is announced as a
                       `tuning` event; a preview's answer goes only to the page that asked
    GET  /api/selfies  the Personas tab's photo queue: the sets waiting for his choice, counts
                       and recent changes from mind.db (selfieview.queue_view), and the
                       running mind's selfie status (its recent changes with their undoability)
    GET  /api/realm    the Realm tab: rival guilds, the race for first kills, poaching, Trade lines, canon
    GET  /api/social   the Social tab: feuds, jealousy, romances, feelings toward him, live
                       rumours and the guild mood, from mind.db (a missing table is listed in
                       `missing`, not an error)
    GET  /api/calendar the Calendar tab: upcoming events with their signups and the raid nights
                       he missed, from mind.db (a missing table is listed in `missing`)
    GET  /api/board    the Board tab: realm forum threads, delivered letters and write-ups from
                       mind.db with his replies under them (a missing table is listed in
                       `missing`; `realm_on` from mind.toml, `replies_on` from mind.db)
    GET  /api/bank     the Bank tab: the mind's bank snapshot (control op `bank`, read-only
                       SELECTs made by the mind) with names, item names from library.db and
                       the realm_bank ledger from mind.db; `why` says when there is no snapshot
    GET  /api/library  the Library tab: ?q=&kind= a BM25 search of library.db read-only (no q:
                       its stats), or with deeper=1 the mind's own semantic search (control
                       op `library`, a read: it works with --no-control); the query is never logged
    GET  /api/training the Training tab: what `training status`, `gate`, `trials` and `cards`
                       print, from mind.db (`setup` false when it has no training tables)
    GET  /api/training/playbooks  the raid playbooks per boss (leeroy_mind.raidplay), read-only
    GET  /api/ops/badge  the Ops tab badge's two counts (health FAILs, held members), polled while any tab is open
    GET  /api/ops      eight independently budgeted read-only operations panels (opsview)
    GET  /api/dojo     the Dojo tab: the dojo's own files (its layout's data and runtime roots,
                       read-only) and whether its worldserver listens, from the console's TCP table
    GET  /api/selfies/images  ?guid=&set=: a ready set's four thumbnails as data URLs (404
                       unless that set is ready and the member's)
    GET  /api/selfies/member  ?guid=: one member's photo in force, sets and change history
    GET  /api/selfies/gallery ?guid=[&all=1]: retained candidates and rendered situations,
                       newest first, with cover flags and keyed thumbnail/full-image URLs; only
                       photos of her current looks (galleryview: her cover's set, sets from a
                       persona at least as new, situations of her looks now), and with all=1
                       her earlier looks' too, each marked `earlier`
    GET  /api/selfies/photo ?guid=&kind=candidate&set=&index= (or kind=snap&id=), optional
                       thumb=1 and all=1: one rendered photo belonging to the member and listed
                       by the gallery's rule, JPEG or 404
    POST /api/selfie   a selfie action ({"action": "status"|"pick"|"more"|"undo", ...}),
                       checked as the endpoint checks it, then on to the mind's selfie op,
                       refused as raid actions are; a pick, undo or "4 more" is announced as a
                       `selfie` event {"action", "guid"}
    POST /api/looks    {"action": "set", "guid", "weight_kg", "bust"} or {"action": "undo",
                       "ledger"}: his weight and bust edit (personas.looks_edit), checked as the
                       endpoint checks it, then on to the mind's looks op, refused as selfie
                       actions are; a done one is announced as a `looks` event {"action", "guid"}
    POST /api/say      {"channel": "guild"|"officer"|"group"|"whisper", "text"[, "to"]}: his
                       line, said in game as his: checked and cleaned as the mind checks it (400
                       with its words; a slash command too, which WoW would post as words),
                       refused 403 with --no-control and 409 while nothing can be sent (the mind
                       or its bridge down, a start or stop of the mind under way, not in game,
                       nobody can tell), then on to the mind's say op; nothing is
                       broadcast, the line comes back through the feed when the game reports it
    POST /api/board    {"action": "reply", "kind": "post"|"letter", "to", "text"} or {"action":
                       "withdraw", "id"}: his reply on the Board, checked and cleaned as the mind
                       checks it (400 with its words), refused 403 with --no-control and 409 while
                       nothing can be saved (the mind not running, a start or stop of it under
                       way, no link), then on to the mind's board op, which stores it for the
                       Realm night; a saved or withdrawn reply is announced as a `board` event
                       {"action", "id"}
    GET  /api/decisions the Guild tab's Decisions: the decision ledger newest first with what each
                       changed and whether the game can undo it, and the polls with counts and his
                       vote (decisionsview.decisions_view; `enabled` from mind.toml's [decisions])
    POST /api/decision {"action": "vote", "poll", "option"} or {"action": "overrule", "id"}: checked as
                       the endpoint checks it (400 with its words), refused 403 with --no-control and
                       409 while nothing can be saved, then on to the mind's decision op; a done one
                       is announced as a `decision` event {"action", "id"}
    POST /api/string   {"action": "create", "member", "kind", "args"} | {"action": "cancel",
                       "id"} | {"action": "list"}: his strings (godmode intents), gated as Board
                       replies are, then on to the mind's string op ([godmode] enabled); a change
                       is announced as a `string` event {"action", "id"}, never its text
    GET  /api/discord  the Discord tab: ?channel=<id>&after=<id>&thread=<id>, all optional. The
                       server (categories with their channels and last ids, DMs, members with
                       class, role and presence as the mind computes it, his guid and name) and,
                       with a channel, its latest 100 messages with reactions, its threads and
                       pins; every channel is his, an officers' one carries `officers_only` as a
                       display flag (discordview.discord_view; `missing` lists absent tables)
    POST /api/discord  a discord action ({"action": "post"|"react"|"unreact"|"edit"|"delete"|
                       "pin"|"unpin"|"thread", ...}), checked as the endpoint checks it (400
                       with its words), refused 403 with --no-control and 409 while the mind is
                       not running or there is no link, then on to the mind's discord op; the
                       mind's refusal is a 409 with its words; a done one is announced as a
                       `discord` event {"channel", "id"}. The feed pass also sends `discord`
                       {"channels": [ids]} when a channel got a message or a loaded window
                       changed (an edit, delete, pin, unpin, reaction or unreaction); the page
                       then fetches those channels again. While a page has asked for Discord
                       (60 s), the strip's `typing` is asked of the mind in game or not

The Raid, Guild and Personas tabs read mind.db read-only. Raid actions, dial changes and his
lines and Board replies are the mind's to take: the console forwards them and shows the mind's
answer, which says why when it refuses. A preview's text, a line's and a reply's are never
logged, stored or broadcast by the console."""
import asyncio
import gzip
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import sqlite3
import time
from contextlib import suppress
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable

from .. import clock as mind_clock, endpoint
from ..discord import layout as discord_layout, store as discord_store
from ..realm.config import ConfigError, RealmConfig, load_realm_config
from .guide import checkout_commit, running_guide
from . import opsview
from . import gpurunview
from . import playbookview
from . import unreadview
from . import (bankview, boardview, calendarview, discordview, dojoview, faces, feed, libraryview, mindlog,
               galleryview, netinfo, personaview, raidview, realmview, selfieview, socialview, status, trainview,
               tuneview, views, insightview)
from . import decisionsview
from .control import Controls, Refused
from .httpd import Request, Response, Stream, digits, encode_json, json_response, text
from .mindlink import BANK_S, BOARD_S, DISCORD_S, LIBRARY_S, RAID_S, SAY_S, LinkError
from .voicelink import VoiceRelay
from ..owner_say import BRIDGE_DOWN, NOT_IN_GAME
from ..voice.rooms import ROOMS

HOST = "127.0.0.1"
STATUS_S = 2.0
TYPING_S = 1.0  # the mind's status, asked for who is typing on each strip pass, answers in this
TYPING_MAX = 40  # entries kept from it
TYPING_STALE_S = 30.0  # an entry older than this (its `age`) is dropped; the page's own STALE_S
TYPING_PHASES = frozenset({"composing", "typing", "recording"})  # Pipeline.typing_now's phases
SNAPSHOT_S = 15.0  # a settled mind's process list is taken this often (an unclear one's at most)
VOICE_LOCK_S = 15.0  # how long the Mind tab reuses its reading of voice.lock
FEED_S = 1.5
PENDING_S = 120.0  # how long a spoken line may stay "on its way" before the page is told it is gone
PENDING_MAX = 200  # how many such lines are watched at once
PING_S = 15.0
QUEUE = 500  # events a page may fall behind before it is cut off (it reconnects)
MAX_STREAMS = 8  # leave HTTP slots available for ordinary requests
DISCORD_LISTEN_S = 60.0  # a Discord request keeps the typing question going this long
DISCORD_WINDOWS = 60  # loaded channel windows kept for the feed pass to diff
DISCORD_OLD_MIND = "The running mind predates the Discord: restart it after the update."
FEED_DAYS = 3.0  # how far back a page's first feed goes
KEY_HEADER = "x-console-key"
TUNE_S = 10.0  # a dial change's answer
SELFIE_S = 10.0  # a photo change's answer; the call waits this plus SELFIE_MARGIN_S
VIDEO_READ_S = 300.0  # a video upload's body may take this long: a phone's upload over the tailnet
# Each upload path's body types and the words for any other (every other POST takes JSON)
UPLOAD_KINDS = {'/api/discord/upload': (('image/jpeg',), 'Send a JPEG photo.'),
                '/api/discord/voice': (('audio/wav',), 'Send a WAV recording.'),
                '/api/discord/video': (('video/mp4', 'video/webm', 'video/quicktime'),
                                       'Send an mp4, webm or mov video.')}
SELFIE_MARGIN_S = 5.0  # a held chosen.jpg retries for about 2 s inside the op
RENDER_S = 90.0  # Render selfies: a stop waits up to 60 s for the worker tree inside the op
RENDER_DOWN = "Start the mind to render selfies."
RENDER_FRESH_S = 3 * STATUS_S  # an older read of the mind's selfie_render is shown as checking
RENDER_OFF = "Selfies are off ([selfies] enabled in mind.toml)."
PREVIEW_S = endpoint.PREVIEW_S + 5.0  # a preview's two lines per member, at background priority
MIND_DOWN = ("The mind isn't running, so it can't preview or change dials. Start it from the "
             "Mind tab.")
# The reply box's words (the page's comms/reply.mjs says the same before a line is sent)
SAY_OFF = "Replies are off: this console runs with --no-control."
SAY_OLD_MIND = "The mind needs the update to send replies."
SAY_NO_LINK = "Nothing was sent: the console has no link to the mind's control endpoint."
SAY_SLASH = "Slash commands aren't sent from here."  # the box's words (comms/reply.mjs)
BANK_OLD_MIND = "The running mind predates the Bank tab: restart it after the update."
BOARD_OLD_MIND = "The running mind predates Board replies: restart it after the update."
LIBRARY_OLD_MIND = "The running mind predates the deeper search: restart it after the update."


def _number(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x)


def typing_entries(value) -> list[dict]:
    """The mind's status `typing` (Pipeline.typing_now) as the strip carries it: the well-formed
    entries no older than TYPING_STALE_S, each with only its own keys, {"guid", "name",
    "channel", "to", "since", "age"}, plus "phase" when it is one of TYPING_PHASES (an older
    mind sends none). `age` (seconds, read by the mind as it answered) is what staleness goes
    by; `since` is the mind's clock, for matching the line when it lands."""
    if not isinstance(value, list):
        return []
    out = []
    for e in value[:TYPING_MAX]:
        if not isinstance(e, dict):
            continue
        guid, channel, to, since, age, name = (e.get(k) for k in ("guid", "channel", "to",
                                                                  "since", "age", "name"))
        if (type(guid) is not int or guid <= 0 or not isinstance(channel, str)
                or not _number(since) or not _number(age) or not 0 <= age <= TYPING_STALE_S
                or (to is not None and (type(to) is not int or to <= 0))):
            continue
        entry = {"guid": guid, "name": name if isinstance(name, str) else "",
                 "channel": channel, "to": to, "since": since, "age": age}
        phase = e.get("phase")
        if isinstance(phase, str) and phase in TYPING_PHASES:
            entry["phase"] = phase
        out.append(entry)
    return out


def mind_words(state: str) -> str:
    """The mind's state as a clause that follows "the mind"."""
    if state in ("stopped", "crashed"):
        return "which isn't running"
    if state == "unknown":
        return "whose state is unknown"
    return f"which is {state}"


OLD_OPS = "bad request: op is one of "  # a mind from before the say op names the ops it has

# The page runs only the console's own files: no inline script or style, nothing from elsewhere
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
       "img-src blob: data:; media-src 'self' blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".mjs": "text/javascript; charset=utf-8", ".woff2": "font/woff2",
                ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml"}

SELFIE_DOWN = "The mind isn't running, so it can't set photos. Start it from the Mind tab."
SELFIE_OLD_MIND = ("The running mind is older than this console and cannot set photos: restart "
                   "it from the Mind tab.")
LOOKS_DOWN = "The mind isn't running, so it can't change looks. Start it from the Mind tab."
LOOKS_OLD_MIND = ("The running mind is older than this console and cannot change looks: restart "
                  "it from the Mind tab.")
SELFIE_WORDS = {
    "photos are not running in this mind": "Photos are off in this mind.",
    "another photo change is still being written":
        "Another change is still being saved; try again in a moment."}

log = logging.getLogger("leeroy_mind.console")


BUILD_MARK = b"__CONSOLE_BUILD__"  # page.html's meta, replaced with this console's build id


COMPRESS_MIN = 1024  # a text answer longer than this goes out gzipped to a browser that takes it
COMPRESS_THREAD = 64 * 1024  # a longer one is gzipped on a worker thread, off the event loop
_COMPRESSIBLE = ("text/", "application/json", "image/svg+xml")


def accepts_gzip(req: Request) -> bool:
    for part in ",".join(req.all("accept-encoding")).split(","):
        name, _, params = part.strip().partition(";")
        if name.strip().lower() == "gzip":
            q = params.strip().lower().replace(" ", "")
            return q not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


def gzipped(body: bytes) -> bytes:
    return gzip.compress(body, compresslevel=5, mtime=0)


def compress(req: Request, response):
    """The response gzipped when it is text over COMPRESS_MIN and the client takes gzip; anything
    else (a stream, a photo, a font, a short answer, one already encoded) as it is."""
    if (not isinstance(response, Response) or len(response.body) <= COMPRESS_MIN
            or not response.content_type.startswith(_COMPRESSIBLE)
            or any(k.lower() == "content-encoding" for k, _ in response.headers)
            or not accepts_gzip(req)):
        return response
    return Response(response.status, gzipped(response.body), response.content_type,
                    [*response.headers, ("Content-Encoding", "gzip"), ("Vary", "Accept-Encoding")])


def console_build(page: bytes, files: dict[str, tuple[bytes, str]]) -> str:
    """The page and its static files as one short id. A tab left open across a console update
    keeps running the page it loaded; the event stream's snapshot carries this id, and a page
    whose own id differs reloads into the new one (static/js/update.mjs)."""
    h = hashlib.sha256(page)
    for name in sorted(files):
        h.update(b"\0" + name.encode("utf-8") + b"\0" + files[name][0])
    return h.hexdigest()[:16]


def static_files() -> dict[str, tuple[bytes, str]]:
    """The page's own files: each path under /static/ (js/main.mjs) with its bytes and content
    type, read from the package's static/ folder. A file of a kind not in STATIC_TYPES is left
    out, so it is never served."""
    files: dict[str, tuple[bytes, str]] = {}

    def walk(folder, prefix: str) -> None:
        for entry in folder.iterdir():
            if isinstance(entry, Path) and (entry.is_symlink() or entry.is_junction()):
                continue
            if entry.is_dir():
                walk(entry, f"{prefix}{entry.name}/")
            elif (kind := STATIC_TYPES.get(os.path.splitext(entry.name)[1])) is not None:
                files[prefix + entry.name] = (entry.read_bytes(), kind)
    walk(resources.files(__package__).joinpath("static"), "")
    return files


@dataclass
class Settings:
    data_dir: Path
    root: Path
    port: int
    key: str
    bridge_host: str = "127.0.0.1"
    bridge_port: int = 7878
    ollama_url: str = "http://127.0.0.1:11434"
    roles: dict = field(default_factory=dict)  # live, embedding, reflection -> model name
    voice_enabled: bool = False
    voice_ui_port: int | None = 7880
    voice_mind_port: int = 7879
    voice_data_dir: Path | None = None
    config_problem: str | None = None
    allow_hosts: tuple[str, ...] = ()  # tailnet names (lower case) served at https://NAME too
    stable_key: bool = False  # the key is --key-file's, not this start's
    dojo_layout: Path | None = None  # the dojo's layout.json (the Dojo tab reads its files only)
    ops_actions: bool = False


class _Subscriber:
    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue(QUEUE)
        self.dead = False


def sse(kind: str, data) -> bytes:
    return f"event: {kind}\ndata: {encode_json(data)}\n\n".encode("ascii")


class ConsoleApp:
    """`mind`: a control.MindHandle (probe() and launch_exit() are used even with control off);
    `voice`: a lifecycle.VoiceControl or None; the callables are the real probes by default."""

    def __init__(self, settings: Settings, *, mind, controls: Controls, voice=None,
                 connect: Callable | None = None, tcp: Callable = netinfo.tcp_table,
                 ollama: Callable = status.ollama_models, gpu: Callable = status.gpu_headroom,
                 follower: mindlog.LogFollower | None = None, clock: Callable = time.time,
                 monotonic: Callable = time.monotonic, link=None):
        self.s = settings
        from ..server.config import load_server_config
        self.server_enabled = load_server_config(settings.data_dir / 'mind.toml').enabled
        from ..photos.config import load_photos_config
        self.photos = load_photos_config(settings.data_dir / 'mind.toml')
        from ..videos import files as video_files
        from ..videos.config import load_videos_config
        self.videos = load_videos_config(settings.data_dir / 'mind.toml')
        # ffmpeg and ffprobe, looked for once at start (videos/README.md)
        self._video_tools = video_files.tools() if self.videos.enabled else None
        if self.videos.enabled and self._video_tools is None:
            log.warning('videos_need_tools code=ffmpeg_not_on_path')
        from ..voice_notes.config import load_config as load_voice_notes
        self.voice_notes = load_voice_notes(settings.data_dir / 'mind.toml')
        from ..groups.config import load_groups_config
        self.groups = load_groups_config(settings.data_dir / 'mind.toml')
        from ..outreach.config import load_outreach_config
        self.outreach_enabled = load_outreach_config(settings.data_dir / 'mind.toml').enabled
        from ..decisions.config import load_decisions_config
        self.decisions_enabled = load_decisions_config(settings.data_dir / 'mind.toml').enabled
        from ..godmode.config import load_godmode_config
        self.godmode_enabled = load_godmode_config(settings.data_dir / 'mind.toml').enabled
        from ..culture.config import load_culture_config
        culture = load_culture_config(settings.data_dir / 'mind.toml')
        self.item_tooltips = culture.enabled and culture.loot
        self.custom_emoji = culture.enabled and culture.emoji  # [culture] emoji: the guild's own
        self._voice_uploads = []
        self._voice_day = None
        self._voice_day_total = 0
        self._voice_upload_lock = asyncio.Lock()
        self._photo_uploads: list[float] = []
        self._photo_day = None
        self._photo_day_total = 0
        self._photo_upload_lock = asyncio.Lock()
        self._video_uploads: list[float] = []
        self._video_day = None
        self._video_day_total = 0
        self._video_upload_lock = asyncio.Lock()
        self.mind = mind
        self.controls = controls
        self.voice = voice
        self.link = link  # a mindlink.MindLink: the mind's control endpoint; None: none here
        self.relay = VoiceRelay(lambda: self.s.voice_ui_port, self._voice_event,
                                **({"connect": connect} if connect is not None else {}))
        self._tcp, self._ollama, self._gpu = tcp, ollama, gpu
        self.follower = follower or mindlog.LogFollower(self.s.data_dir / "logs" / "mind.log")
        self._clock, self._monotonic = clock, monotonic
        self.origin = f"http://{HOST}:{settings.port}"
        page = resources.files(__package__).joinpath("page.html").read_bytes()
        self._guide = running_guide()
        self._static = static_files()
        self.build = console_build(page, self._static)
        self._page = page.replace(BUILD_MARK, self.build.encode("ascii"))
        # The page and its files are revalidated on every load (no-cache) against an ETag made
        # of this console's build and the file's own bytes: an unchanged file is a 304, and a
        # release (another build) is always fetched afresh. Their gzip is made once, when asked.
        self._etags = {name: f'"{self.build}-{hashlib.sha256(body).hexdigest()[:12]}"'
                       for name, (body, _) in self._static.items()}
        self._etags[""] = f'"{self.build}"'  # the page
        self._gz: dict[str, bytes] = {}
        self._subs: set[_Subscriber] = set()
        self._found = None  # the mind's family at the latest process list (None: none taken)
        self._ambiguous: str | None = None
        self._held = False
        self._list_at = float("-inf")  # when the next process list is due
        self._list_every = SNAPSHOT_S
        self._settled = True
        self._voice_lock: tuple | None = None  # (voice.lock's pid or None, when it was read)
        self._conns = None
        self.view = status.MindView("unknown", detail="not checked yet")
        self.bridge: bool | None = None
        self.game = status.GameView(status.UNKNOWN, "not checked yet")
        self._strip: dict = {}
        # The strip's order: a reply's strip (the Mind tab's health; /api/state) is taken when its read begins and
        # can land after a newer push. One epoch per console process, since a restart starts the sequence again.
        self._strip_epoch = secrets.token_hex(8)
        self._strip_seq = 0
        self._typing: list[dict] = []  # who is typing, from the mind's status (_read_typing)
        self._mind_snapshot, self._mind_snapshot_at = None, float('-inf')
        self._gpu_state = {'paused': False, 'since': None, 'loaded': [], 'holders': [],
                           'refusal': None, 'enabled': controls.enabled, 'mind_down': True}
        # His Render selfies run as the mind's status last said it (selfie_render), and when;
        # None: not read yet, or the mind is not running. Until a fresh read the strip says
        # what mind.toml says ([selfies] off) or that it is checking, never an old read.
        self._render_state: dict | None = None
        self._render_at = float("-inf")
        try:
            from ..selfies.config import load_selfie_config
            self.selfies_enabled = load_selfie_config(settings.data_dir / "mind.toml").enabled
        except Exception:  # an invalid table: the mind turns selfies off too
            self.selfies_enabled = False
        self._tonight_seen = float('-inf')
        self._feed_last = 0
        self._discord_last: int | None = None  # newest Discord message id the pass has seen
        self._discord_ts = 0.0  # when the pass last looked, for changed_since's hint
        self._discord_windows: dict[tuple[str, int | None], str] = {}  # channel/thread -> window
        self._discord_seen = float("-inf")  # when a page last asked for Discord (monotonic)
        self._pending: dict[int, float] = {}  # sent to a page as heard False: id -> first seen
        self._waiting: dict[int, float] = {}  # spoken, voice row not written yet: id -> first seen
        self._tasks: list[asyncio.Task] = []
        self._server = None
        self._ops = opsview.OpsView(settings.root, settings.data_dir)
        from .tonightview import TonightView
        self._tonight = TonightView(settings.data_dir,clock=self._clock,
                                   outreach_enabled=self.outreach_enabled)
        from .opsactions import OpsActions
        self._ops_actions = OpsActions(self)

    # -- the strip ---------------------------------------------------------------------------

    def strip(self) -> dict:
        voice_up = self.relay.connected
        link = self.relay.mirror.state.get("mind") is True if voice_up else None
        return {"mind": self.view.as_dict(), "bridge": self.bridge,
                "game": {"state": self.game.state, "reason": self.game.reason,
                         "since": self.game.since},
                "voice": {"enabled": self.s.voice_enabled, "service": voice_up, "link": link},
                "control": self.controls.describe(), "typing": self._typing, "gpu": self._gpu_view(),
                "render": self._render_view(), "epoch": self._strip_epoch, "seq": self._strip_seq}

    def _probe(self, force: bool) -> None:
        """Worker thread. A probe of a free mind.lock takes it for a moment, and a mind starting
        just then would exit "already running", so the lock is probed each pass only while it is
        held (a held lock cannot be taken), to see a stop at once. Otherwise it is probed only
        with the process list (about a second of CIM), which is taken every SNAPSHOT_S while the
        state is settled, at once when mind.log grows under a free lock (a mind logs only once it
        holds its lock), and while the state is unclear (starting, or a lock or family that is
        not plainly this checkout's mind) after STATUS_S, then twice as long each time up to
        SNAPSHOT_S. While the console starts or stops the mind, the action's own checks are left
        to probe the lock (a starting mind must find it free)."""
        grew = self.follower.poll()
        busy = self.controls.busy is not None and self.controls.busy[0] == "mind"
        if not busy:
            held = self.mind.held() if self._held else False
            now = self._monotonic()
            if (force or now >= self._list_at or held != self._held
                    or (grew and not self._held)):
                found, held, error = self.mind.probe()
                self._found, self._ambiguous = found, error
                settled = error is None and (found is None or bool(found) == bool(held))
                self._list_every = (SNAPSHOT_S if settled else STATUS_S if self._settled
                                    else min(SNAPSHOT_S, self._list_every * 2))
                self._settled = settled
                self._list_at = self._monotonic() + self._list_every
            self._held = held
        self._conns = self._tcp()

    def _derive(self) -> None:
        logview = self.follower.view()
        self.view = status.mind_view(
            self._found, self._held, error=self._ambiguous, run_failed=logview.run_failed,
            failure=logview.failure, launch_exit=self.mind.launch_exit(),
            stopping=bool(self.controls.busy and self.controls.busy[1] in ("stop", "restart")
                          and self.controls.busy[0] == "mind") or self.mind.stopping)
        bridge = None
        if self.view.state == "running":
            tcp = None
            if self.s.bridge_host == "127.0.0.1":
                tcp = netinfo.linked(self._conns, self.s.bridge_port, self.view.pids)
            bridge = tcp if tcp is not None else logview.bridge
        self.bridge = bridge

    def _session(self) -> tuple[dict | None, str | None]:
        """(the session the mind has open or None, why it could not be read or None)."""
        try:
            return feed.read(self.s.data_dir / "mind.db", feed.open_session), None
        except Exception as e:
            log.warning("console_session_unread: error=%s", type(e).__name__)
            return None, type(e).__name__

    async def refresh(self, *, force: bool = False) -> None:
        await asyncio.to_thread(self._probe, force)
        self._derive()
        session, unread = await asyncio.to_thread(self._session) if (
            self.view.state == "running" and self.bridge is True) else (None, None)
        self.game = status.game_view(self.view.state, self.bridge, session, unread=unread)
        self._typing = await self._read_typing()
        if self.view.state != 'running':
            self._render_state = None
            from .gpuview import stored
            try:
                value = await asyncio.to_thread(feed.read, self.s.data_dir / 'mind.db', stored)
                self._gpu_state = {**self._gpu_state, **value, 'holders': [], 'loaded': [], 'refusal': None}
            except Exception:
                pass
        self._publish_status()

    async def _read_typing(self) -> list[dict]:
        """One shared status snapshot for GPU state on every listening page, within TYPING_S.
        Typing remains visible only in game or while Discord/Tonight is being read.
        A stopped/unreachable mind has no dots and never delays the status strip."""
        discord = (self._monotonic() - self._discord_seen < DISCORD_LISTEN_S
                   or self._monotonic() - self._tonight_seen < 90)
        if not self._subs or self.link is None or self.view.state != 'running':
            return []
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "status",
                                            timeout=TYPING_S)
        except LinkError:
            return []
        if not isinstance(reply, dict) or reply.get("ok") is not True:
            return []
        self._mind_snapshot, self._mind_snapshot_at = reply, self._monotonic()
        if isinstance(reply.get('gpu'), dict):
            self._gpu_state = reply['gpu']
        # No selfie_render: selfies are off in this mind (it attaches no Render selfies); null:
        # the mind is stopping or could not read it
        render = reply.get('selfie_render', {'selfies': False})
        self._render_state = render if isinstance(render, dict) else None
        self._render_at = self._monotonic()
        return typing_entries(reply.get("typing")) if self.game.state == status.IN_GAME or discord else []

    def _publish_status(self) -> None:
        """A changed strip goes out with the next sequence number; an age that moved alone is no news
        (the page counts on from the age it was given)."""
        strip = self.strip()
        news = {**strip, "seq": None, "typing": [{k: v for k, v in e.items() if k != "age"}
                                                 for e in strip["typing"]]}
        if news != self._strip:
            self._strip = news
            self._strip_seq += 1
            self.broadcast("status", {**strip, "seq": self._strip_seq})

    async def _status_loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception as e:
                log.error("console_status_failed: error=%s", type(e).__name__)
            await asyncio.sleep(STATUS_S)

    # -- the text feed -----------------------------------------------------------------------

    def _feed_since(self, after: int, *, days: float | None = None,
                    limit: int = feed.FEED_LIMIT) -> tuple[list, int]:
        db = self.s.data_dir / "mind.db"

        def question(conn):
            upto = feed.last_id(conn)
            now = self._clock()
            since = now - days * 86400 if days else None
            return feed.feed(conn, after=after, upto=upto, since=since, now=now,
                             limit=limit), upto
        return feed.read(db, question)

    def _poll(self, after: int, ids: list[int], days: float | None = None,
              limit: int = feed.FEED_LIMIT):
        """Worker thread. Feed, waiting set and recheck of `ids` (what is on its way, listed on
        the loop: _pending and _waiting are the loop's), from one read snapshot."""
        now = self._clock()
        since = now - days * 86400 if days else None
        return feed.read(self.s.data_dir / "mind.db", feed.poll, after=after, since=since,
                         now=now, ids=ids, limit=limit)

    def _on_way(self) -> list[int]:
        return list(self._pending) + list(self._waiting)

    def _track(self, lines: list[dict]) -> None:
        """Lines a page was given as still on their way are rechecked until they settle."""
        now = self._monotonic()
        for line in lines:
            if line["heard"] is False:
                self._pending.setdefault(line["id"], now)
                self._waiting.pop(line["id"], None)

    def _settle(self, late: list[int], seen: list[dict], lines: list[dict],
                out: dict[int, dict]) -> list[int]:
        """Apply a recheck: lines now heard go into `out`; the ids returned are gone, aged out
        or pushed past the limit."""
        now = self._monotonic()
        for i in late:
            if i not in self._pending:
                self._waiting.setdefault(i, now)
        by_id = {line["id"]: line for line in seen + lines}
        gone = []
        for i in list(self._pending) + list(self._waiting):
            line = by_id.get(i)
            if line is None:
                if i in self._pending:
                    del self._pending[i]
                    gone.append(i)
            elif line["heard"] is not False:
                out[i] = line
                self._pending.pop(i, None)
                self._waiting.pop(i, None)
            elif i in self._waiting:
                out[i] = line
                del self._waiting[i]
                self._pending[i] = now
        for table in (self._pending, self._waiting):
            for i, since in list(table.items()):
                if now - since >= PENDING_S:
                    del table[i]
                    if table is self._pending:
                        gone.append(i)
        while len(self._pending) > PENDING_MAX:
            gone.append(next(iter(self._pending)))
            del self._pending[gone[-1]]
        while len(self._waiting) > PENDING_MAX:
            del self._waiting[next(iter(self._waiting))]
        return [i for i in dict.fromkeys(gone) if i not in out]

    def _discord_read(self, last: int | None, since: float, channels: list[tuple[str, int | None]]):
        """Worker thread. (the newest message id, the channels that moved, the loaded windows as
        they are now) from one read snapshot: channels with a message past `last`, channels of
        what changed_since hints at, and each loaded window re-read for the caller to compare."""
        def question(conn):
            if not set(discordview.DISCORD_TABLES) <= views.tables(conn):
                return (0 if last is None else last), set(), {}
            upto = discord_store.last_id(conn)
            if last is None:  # the baseline: where the store stands now
                return upto, set(), {}
            moved = {r[0] for r in conn.execute(
                "SELECT DISTINCT channel FROM discord_message WHERE id > ? AND id <= ?",
                (last, upto))}
            hint = discord_store.changed_since(conn, since)
            if hint:
                moved |= {r[0] for r in conn.execute(
                    "SELECT DISTINCT channel FROM discord_message WHERE id IN "
                    "(SELECT value FROM json_each(?))", (json.dumps(hint),))}
            prints = {key: discordview.watched(conn, *key) for key in channels}
            return upto, moved, prints
        return feed.read(self.s.data_dir / "mind.db", question)

    async def _discord_baseline(self) -> None:
        """Where the Discord pass starts: the newest message now, so only later ones are news."""
        try:
            self._discord_ts = self._clock()
            self._discord_last, _, _ = await asyncio.to_thread(self._discord_read, None,
                                                               1e18, [])
        except Exception:
            # a transient failure must not announce the whole history: start from where the
            # store stands if that can be read, else from 0
            try:
                self._discord_last = await asyncio.to_thread(
                    feed.read, self.s.data_dir / "mind.db", discord_store.last_id)
            except Exception:
                self._discord_last = 0

    async def _discord_pass(self) -> None:
        if self._discord_last is None:
            await self._discord_baseline()
            return
        started = self._clock()
        try:
            upto, moved, prints = await asyncio.to_thread(
                self._discord_read, self._discord_last, self._discord_ts,
                list(self._discord_windows))
        except sqlite3.Error as e:
            log.warning("console_discord_unread: error=%s", type(e).__name__)
            return
        self._discord_last, self._discord_ts = max(self._discord_last, upto), started
        for ch, fp in prints.items():
            if ch in self._discord_windows and self._discord_windows[ch] != fp:
                moved.add(ch[0])
                self._discord_windows[ch] = fp
        if moved:
            self.broadcast("discord", {"channels": sorted(moved)})

    async def _feed_loop(self) -> None:
        try:
            _, self._feed_last = await asyncio.to_thread(self._feed_since, 1 << 62)
        except Exception:
            self._feed_last = 0
        await self._discord_baseline()
        while True:
            await asyncio.sleep(FEED_S)
            if not self._subs:
                continue
            await self._feed_pass()

    async def _feed_pass(self) -> None:
        try:
            lines, upto, late, seen = await asyncio.to_thread(self._poll, self._feed_last,
                                                              self._on_way())
            out = {line["id"]: line for line in lines}
            self._track(lines)
            gone = self._settle(late, seen, lines, out)
        except Exception as e:
            log.warning("console_feed_unread: error=%s", type(e).__name__)
            return
        self._feed_last = max(self._feed_last, upto)
        if out:
            self.broadcast("chat", {"lines": sorted(out.values(), key=lambda x: x["id"])})
        if gone:
            self.broadcast("chat_gone", {"ids": gone})
        try:
            await self._discord_pass()
        except Exception as e:
            log.warning("console_discord_failed: error=%s", type(e).__name__)

    # -- voice -------------------------------------------------------------------------------

    def _voice_event(self, msg: dict) -> None:
        if msg.get("type") == "link":
            self._voice_lock = None  # a stop or start the console did not run: the next health read probes the lock
            self._publish_status()
            if not msg.get("up"):
                self.broadcast("voice", {"type": "down"})
            return
        if msg.get("type") == "mind":
            self._publish_status()
        self.broadcast("voice", msg)

    # -- events ------------------------------------------------------------------------------

    def broadcast(self, kind: str, data) -> None:
        if not self._subs:
            return
        chunk = sse(kind, data)
        for sub in tuple(self._subs):
            if sub.dead:
                continue
            try:
                sub.queue.put_nowait(chunk)
            except asyncio.QueueFull:
                sub.dead = True  # too far behind: its stream ends and the page reconnects

    async def snapshot(self) -> dict:
        voice = self.relay.snapshot()
        strip = self.strip()
        partial = None
        try:
            lines, _ = await asyncio.to_thread(self._feed_since, 0, days=FEED_DAYS,
                                               limit=feed.FEED_LIMIT + 1)
            lines, partial = feed.snapshot_lines(lines)
        except Exception as e:
            log.warning("console_feed_unread: error=%s", type(e).__name__)
            lines = None  # not [], which would tell the page the feed is empty
        return {"status": strip, "voice": voice, "chat": lines, "chat_since": self._chat_since(),
                "chat_partial": partial, "threads": await self._threads(), "rooms": self._rooms(),
                "mood": await self._mood()}

    def _chat_since(self) -> float:
        """Where a snapshot's feed starts (FEED_DAYS back): the page keeps the older lines it
        read through /api/feed/history across a new snapshot."""
        return self._clock() - FEED_DAYS * 86400

    async def _threads(self) -> list | None:
        try:
            return await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db", feed.threads,
                                           now=self._clock())
        except Exception as e:
            log.warning("console_feed_unread: error=%s", type(e).__name__)
            return None  # not [], which would tell the page he never whispered with anyone

    @staticmethod
    def _rooms() -> list[dict]:
        return [{"id": r.id, "name": r.name, "parent": r.parent, "capacity": r.capacity}
                for r in ROOMS]

    async def _mood(self) -> dict | None:
        try:
            return await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db", feed.guild_mood)
        except Exception as e:
            log.warning("console_mood_unread: error=%s", type(e).__name__)
            return None

    async def _events(self, sub: _Subscriber, voice, strip):
        """`voice` and `strip` were taken as the page registered, with no await between: every
        later voice event is in its queue and none before it is."""
        partial = None
        try:
            lines, _, late, _ = await asyncio.to_thread(self._poll, 0, self._on_way(), FEED_DAYS,
                                                        feed.FEED_LIMIT + 1)
            lines, partial = feed.snapshot_lines(lines)
            self._track(lines)
            now = self._monotonic()
            for i in late:
                if i not in self._pending:
                    self._waiting.setdefault(i, now)
        except Exception as e:
            log.warning("console_feed_unread: error=%s", type(e).__name__)
            lines = None
        yield sse("snapshot", {"status": strip, "voice": voice, "chat": lines,
                               "chat_since": self._chat_since(), "chat_partial": partial,
                               "threads": await self._threads(),
                               "rooms": self._rooms(), "mood": await self._mood(),
                               "build": self.build})
        while not sub.dead:
            try:
                chunk = await asyncio.wait_for(sub.queue.get(), PING_S)
            except asyncio.TimeoutError:
                yield b": ping\n\n"
                continue
            if sub.dead:
                return
            yield chunk

    # -- health ------------------------------------------------------------------------------

    def _health(self, tail: list, errors: list) -> dict:
        # The status loop's latest reading: the Mind tab polls, and each process list costs
        # about a second of CIM and each probe of a free lock takes it for a moment
        found, held, error = self._found, self._held, self._ambiguous
        voice = {"enabled": self.s.voice_enabled, "service": self.relay.connected,
                 "ui_port": self.s.voice_ui_port, "mind_port": self.s.voice_mind_port,
                 "pid": None, "detail": ""}
        if self.controls.busy is not None:
            voice["detail"] = "not read while a start, restart or stop runs"
        elif self.voice is not None and self.voice.missing() is None:
            # One read of the cached reading: the loop clears it on a link change. A "held" reading is not reused
            # while the link is down (the service closes its socket before it releases the lock, and a probe can be
            # out when the link drops), so a service on its way out is probed again at each read.
            now, read = self._monotonic(), self._voice_lock
            if read is None or now - read[1] >= VOICE_LOCK_S or (read[0] is not None and not voice["service"]):
                try:
                    read = self._voice_lock = (self.voice.held(), now)
                except Exception as e:
                    voice["detail"] = f"lock not read ({type(e).__name__})"
            if read is not None and not voice["detail"]:
                pid = read[0]
                voice["pid"] = pid or None
                voice["lock"] = pid is not None
        else:
            voice["detail"] = "no voice venv in this checkout"
        try:
            night = feed.read(self.s.data_dir / "mind.db", feed.night)
        except Exception:
            night = None
        return {"mind": {"pids": [p.pid for p in found or []], "lock": held,
                         "ambiguous": error, "data_dir": str(self.s.data_dir),
                         "root": str(self.s.root)},
                "voice": voice,
                "ollama": self._ollama(self.s.ollama_url, self.s.roles),
                "gpu": self._gpu(),
                "night": night,
                "config": self.s.config_problem,
                "errors": errors, "log": tail}

    # -- the gate ----------------------------------------------------------------------------

    def _key_ok(self, value: str | None) -> bool:
        return isinstance(value, str) and hmac.compare_digest(value.encode(), self.s.key.encode())

    def _site(self, req: Request) -> str | None:
        """The origin the request was sent to: the console's own, https://NAME for an allowed
        tailnet name (a Host of NAME or NAME:443), or None for any other Host."""
        hosts = req.all("host")
        if len(hosts) != 1:
            return None
        if hosts[0] == f"{HOST}:{self.s.port}":
            return self.origin
        name = hosts[0].lower()
        if name.endswith(":443"):
            name = name[:-4]
        return f"https://{name}" if name in self.s.allow_hosts else None

    def gate(self, req: Request) -> Response | None:
        """None when the request may go on; the refusal otherwise."""
        site = self._site(req)
        if site is None:
            # never where it IS served: a request for another Host learns nothing from the refusal
            return text(403, "Forbidden: this is not the console's address.")
        origins = req.all("origin")
        if len(origins) > 1 or (origins and origins[0] != site):
            return text(403, "Forbidden: another origin.")
        sites = req.all("sec-fetch-site")
        if len(sites) > 1 or (sites and sites[0] not in ("same-origin", "none")):
            return text(403, "Forbidden: not from the console's own page.")
        if req.method == "POST":
            if origins != [site]:
                return text(403, "Forbidden: a change needs the console's own Origin.")
            kind = (req.one("content-type") or "").split(";")[0].strip().lower()
            upload = req.path in UPLOAD_KINDS
            if upload and sites != ['same-origin']:
                return text(403, "Forbidden: upload from the console's own page.")
            kinds, refusal = UPLOAD_KINDS.get(req.path, (('application/json',), 'Send JSON.'))
            if kind not in kinds:
                return text(415, refusal)
        elif req.method != "GET":
            return text(405, "Method not allowed.", [("Allow", "GET, POST")])
        if req.method == "GET" and (req.path == "/" or req.path.startswith("/static/")):
            return None  # the page and its files: static, and its key stays in the browser
        if self._key_ok(req.one(KEY_HEADER)):
            return None
        if self.s.stable_key:
            return text(403, "Forbidden: no console key. Open the console's URL with its key "
                             "(your bookmark, or the URL it printed when it started).")
        return text(403, "Forbidden: no console key. Open the URL the console printed when "
                         "it started (the key changes each time it starts).")

    async def handle(self, req: Request):
        response = await self._handle(req)
        if isinstance(response, Response) and len(response.body) > COMPRESS_THREAD:
            return await asyncio.to_thread(compress, req, response)
        return compress(req, response)

    def _cached(self, req: Request, name: str, body: bytes, kind: str, headers: list) -> Response:
        """The page ("") or one static file: 304 when the browser already holds this build's
        copy, else the bytes (gzipped once for a browser that takes it)."""
        etag = self._etags[name]
        headers = [*headers, ("Cache-Control", "no-cache"), ("ETag", etag)]
        if kind.startswith(_COMPRESSIBLE):
            headers.append(("Vary", "Accept-Encoding"))
        known = [t.strip() for t in ",".join(req.all("if-none-match")).split(",")]
        if etag in known or "W/" + etag in known:
            return Response(304, b"", kind, headers)
        if len(body) > COMPRESS_MIN and kind.startswith(_COMPRESSIBLE) and accepts_gzip(req):
            if name not in self._gz:
                self._gz[name] = gzipped(body)
            return Response(200, self._gz[name], kind, [*headers, ("Content-Encoding", "gzip")])
        return Response(200, body, kind, headers)

    async def _handle(self, req: Request):
        refused = self.gate(req)
        if refused is not None:
            return refused
        if req.method == "POST" and req.path != "/api/ops/action" and self._ops_actions.busy:
            return json_response(409, {"ok": False, "error": "An Ops action is still running."})
        if req.path == "/":
            if req.method != "GET":
                return text(405, "Method not allowed.", [("Allow", "GET")])
            return self._page_response(req)
        if req.path.startswith("/static/"):
            if req.method != "GET":
                return text(405, "Method not allowed.", [("Allow", "GET")])
            return self._static_response(req, req.path[len("/static/"):])
        routes = {("GET", "/api/state"): self._api_state,
                  ("GET", "/api/events"): self._api_events,
                  ("GET", "/api/guide"): self._api_guide,
                  ("GET", "/api/health"): self._api_health,
                  ("GET", "/api/feed/history"): self._api_feed_history,
                  ("GET", "/api/raid"): self._api_raid,
                  ("GET", "/api/guild"): self._api_guild,
                  ("GET", "/api/social"): self._api_social,
                  ("GET", "/api/realm"): self._api_realm,
                  ("GET", "/api/world/personas"): self._api_world_personas,
                  ("GET", "/api/calendar"): self._api_calendar,
                  ("GET", "/api/board"): self._api_board,
                  ("GET", "/api/discord"): self._api_discord,
                  ("POST", "/api/discord"): self._api_discord_action,
                  ("POST", "/api/discord/upload"): self._api_discord_upload,
                  ("GET", "/api/discord/image"): self._api_discord_image,
                  ("POST", "/api/discord/voice"): self._api_voice_upload,
                  ("POST", "/api/discord/video"): self._api_video_upload,
                  ("GET", "/api/discord/video"): self._api_video_file,
                  ("GET", "/api/discord/voice"): self._api_voice_audio,
                  ("GET", "/api/bank"): self._api_bank,
                  ("GET", "/api/tonight"): self._api_tonight,
                  ("GET", "/api/gpu"): self._api_gpu,
                  ("POST", "/api/gpu"): self._api_gpu,
                  **gpurunview.routes(self),
                  ("POST", "/api/selfies/render"): self._api_render,
                  ("GET", "/api/lab"): self._api_lab,
                  ("GET", "/api/lab/line"): self._api_lab_line,
                  ("POST", "/api/learn"): self._api_learning_action,
                  ("POST", "/api/feedback"): self._api_learning_action,
                  ("GET", "/api/training"): self._api_training,
                  ("GET", "/api/training/playbooks"): self._api_playbooks,
                  ("GET", "/api/ops"): self._api_ops,
                  ("GET", "/api/ops/badge"): self._api_ops_badge,
                  ("GET", "/api/unread"): self._api_unread,
                  ("GET", "/api/ops/action"): self._api_ops_action_status,
                  ("POST", "/api/ops/action"): self._ops_actions.post,
                  ("GET", "/api/dojo"): self._api_dojo,
                  ("GET", "/api/library"): self._api_library,
                  ("GET", "/api/personas"): self._api_personas,
                  ("GET", "/api/persona"): self._api_persona,
                  ("GET", "/api/persona/insight"): self._api_insight,
                  ("POST", "/api/persona/check"): self._api_claim_check,
                  ("GET", "/api/face"): self._api_face,
                  ("GET", "/api/tuning"): self._api_tuning,
                  ("POST", "/api/tune"): self._api_tune,
                  ("GET", "/api/selfies"): self._api_selfies,
                  ("GET", "/api/selfies/images"): self._api_selfie_images,
                  ("GET", "/api/selfies/member"): self._api_selfie_member,
                  ("GET", "/api/selfies/gallery"): self._api_selfie_gallery,
                  ("GET", "/api/selfies/photo"): self._api_selfie_photo,
                  ("POST", "/api/selfie"): self._api_selfie,
                  ("POST", "/api/looks"): self._api_looks,
                  ("POST", "/api/voice"): self._api_voice,
                  ("POST", "/api/control"): self._api_control,
                  ("POST", "/api/raid"): self._api_raid_action,
                  ("POST", "/api/raidlead"): self._api_raidlead_action,
                  ("POST", "/api/say"): self._api_say,
                  ("POST", "/api/board"): self._api_board_reply,
                  ("GET", "/api/decisions"): self._api_decisions,
                  ("POST", "/api/decision"): self._api_decision,
                  ("POST", "/api/string"): self._api_string}
        route = routes.get((req.method, req.path))
        if route is None:
            known = {path for _, path in routes}
            return text(405 if req.path in known else 404,
                        "Method not allowed." if req.path in known else "Not found.")
        return await route(req)

    def _page_response(self, req: Request) -> Response:
        return self._cached(req, "", self._page, "text/html; charset=utf-8", [
            ("Content-Security-Policy", CSP), ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "same-origin"), ("Cross-Origin-Opener-Policy", "same-origin"),
            ("Cross-Origin-Resource-Policy", "same-origin")])

    def _static_response(self, req: Request, name: str) -> Response:
        found = self._static.get(name)  # exactly as packaged: nothing is normalised or joined
        if found is None:
            return text(404, "Not found.")
        body, kind = found
        headers = [("Cross-Origin-Resource-Policy", "same-origin")]
        if kind == "image/svg+xml":  # the guild's emoji: pictures only, never a document that runs
            headers.append(("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'"))
        return self._cached(req, name, body, kind, headers)

    # -- the endpoints -----------------------------------------------------------------------

    async def _api_state(self, req: Request):
        return json_response(200, await self.snapshot())

    async def _api_guide(self, req: Request):
        if self._guide["guide"] is None:
            return text(503, "The packaged console guide could not be read.")
        commit = await asyncio.to_thread(checkout_commit, self.s.root)
        return json_response(200, {**self._guide, "checkout_commit": commit})

    async def _api_ops_action_status(self, req: Request):
        return json_response(200, self._ops_actions.view())

    async def _api_events(self, req: Request):
        if len(self._subs) >= MAX_STREAMS:
            return text(503, "Too many event streams; close another console tab.")
        sub = _Subscriber()
        self._subs.add(sub)
        events = self._events(sub, self.relay.snapshot(), self.strip())
        return Stream(events, content_type="text/event-stream",
                      headers=[("X-Accel-Buffering", "no")],
                      closed=lambda: self._subs.discard(sub))

    async def _api_health(self, req: Request):
        tail = self.follower.tail()
        errors = self.follower.view().errors
        health = await asyncio.to_thread(self._health, tail, errors)
        health["endpoint"] = await asyncio.to_thread(self._endpoint_found)
        self._publish_status()  # a change not yet pushed gets its number, so an equal seq means the same strip
        health["strip"] = self.strip()
        mind = await self._mind_status()
        game = mind.get("world") if mind["ok"] else None
        why = None if mind["ok"] else (
            f"The cast count is read through the mind, {mind_words(self.view.state)}."
            if self.view.state != "running" else mind["error"])
        health["server"] = {**status.server_view(self._conns, bridge_port=self.s.bridge_port),
                            "game": game, "why": why,
                            "ports": {"world": status.WORLD_PORT, "auth": status.AUTH_PORT,
                                      "bridge": self.s.bridge_port}}
        return json_response(200, health)

    # -- the mind's control endpoint ---------------------------------------------------------

    def _mind_pids(self) -> list[int]:
        return [p.pid for p in self._found or []] if self.view.state == "running" else []

    def _endpoint_found(self) -> dict:
        """Worker thread. Whether a stop can be clean: the endpoint is located and checked,
        and nothing is sent to it."""
        if self.link is None:
            return {"ok": False, "detail": "no control endpoint here"}
        if self.view.state != "running":
            return {"ok": False, "detail": f"the mind is {self.view.state}"}
        try:
            self.link.locate(self._mind_pids())
        except LinkError as e:
            return {"ok": False, "detail": str(e)}
        return {"ok": True, "detail": ""}

    async def _mind_status(self) -> dict:
        """The raid night's state as the mind tells it (a read: it changes nothing)."""
        if self.view.state != "running":
            return {"ok": False, "error": f"the mind is {self.view.state}"}
        if self.link is None:
            return {"ok": False, "error": "no control endpoint here"}
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "status")
        except LinkError as e:
            return {"ok": False, "error": str(e)}
        if reply.get("ok") is not True:
            return {"ok": False, "error": str(reply.get("error") or "refused")[:200]}
        raid = reply.get("raid")
        world = reply.get("world")
        status = {"ok": True, "stopping": reply.get("stopping") is True,
                  "raid": raid if isinstance(raid, dict) else None,
                  "world": world if isinstance(world, dict) else None}
        if isinstance(reply.get("raid_lead"), dict):  # only while the mind's raid lead is on
            status["raid_lead"] = reply["raid_lead"]
        return status

    # -- the raid and guild tabs ---------------------------------------------------------------

    async def _api_raid(self, req: Request):
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                                           raidview.raid_view, now=self._clock())
        except Exception as e:
            log.warning("console_raid_unread: error=%s", type(e).__name__)
            view = None
        return json_response(200, {"view": view, "mind": await self._mind_status(),
                                   "control": self.controls.describe()})

    async def _api_guild(self, req: Request):
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                                           raidview.guild_view)
        except Exception as e:
            log.warning("console_guild_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                             f"({type(e).__name__})"})
        return json_response(200, view)

    async def _db_view(self, label: str, question, *args, **kw) -> Response:
        """question(conn, ...) on mind.db read-only as a 200; any read failure is a 503 that
        names the exception class only, which is also all that is logged."""
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db", question,
                                           *args, **kw)
        except Exception as e:
            log.warning("console_%s_unread: error=%s", label, type(e).__name__)
            return json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                             f"({type(e).__name__})"})
        return json_response(200, view)

    async def _api_social(self, req: Request):
        return await self._db_view("social", socialview.social_view, now=self._clock())

    async def _api_lab(self, req: Request):
        if set(req.query)-{'member','offset'} or any(len(v)!=1 for v in req.query.values()):
            return json_response(400, {'ok':False,'error':'Choose a member and a lesson page.'})
        member = digits(req.query['member'][0],10) if 'member' in req.query else None
        offset = digits(req.query.get('offset',['0'])[0],8)
        if ('member' in req.query and (member is None or member<=0)) or offset is None:
            return json_response(400, {'ok':False,'error':'Choose a member and a lesson page.'})
        return await self._lab_read(member=member,offset=offset)

    async def _api_lab_line(self, req: Request):
        if set(req.query) != {'id'} or len(req.query['id']) != 1:
            return json_response(400, {'ok': False, 'error': 'Choose one stored line.'})
        ident = digits(req.query['id'][0], 19)
        if ident is None or not 0 < ident < 2**63:
            return json_response(400, {'ok': False, 'error': 'Choose one stored line.'})
        return await self._lab_read(ident)

    async def _lab_read(self, line=None, **options):
        from . import labview
        try:
            value = await asyncio.to_thread(labview.read, self.s.data_dir, now=self._clock(), line=line, **options)
        except Exception as exc:
            log.warning('console_lab_unread error=%s', type(exc).__name__)
            return json_response(503, {'ok': False, 'error': 'The Lab could not read mind.db just now.'})
        return json_response(200, value)

    def _gpu_view(self):
        value = {**self._gpu_state, 'enabled': self.controls.enabled,
                 'mind_down': self.view.state in ('stopped', 'crashed')}
        if not self.controls.enabled:
            value['refusal'] = self.controls.reason or 'Control is off. GPU pause and resume are disabled.'
        return value

    def _render_view(self):
        """The top bar's Render selfies (console/RENDER.md): the mind's own selfie_render while it
        runs, else why nothing can render; `enabled` is control's, as the GPU control's."""
        fresh = self._monotonic() - self._render_at <= RENDER_FRESH_S
        value = dict(self._render_state or {}) if fresh else {}
        out = {'selfies': value.get('selfies') is True, 'snaps': value.get('snaps') is True,
               'running': value.get('running') is True, 'stopping': value.get('stopping') is True,
               'progress': value.get('progress') if isinstance(value.get('progress'), dict) else None,
               'backlog': value.get('backlog') if isinstance(value.get('backlog'), dict) else None,
               'last': value.get('last') if isinstance(value.get('last'), dict) else None,
               'code': value.get('code') if isinstance(value.get('code'), str) else None,
               'refusal': value.get('refusal') if isinstance(value.get('refusal'), str) else None,
               'enabled': self.controls.enabled,
               'mind_down': self.view.state in ('stopped', 'crashed')}
        if self.view.state != 'running':
            out.update(running=False, stopping=False, progress=None, backlog=None, code='mind',
                       refusal=RENDER_DOWN if out['mind_down'] else
                       'The mind state is unknown; nothing can render now.')
        elif not value and self.selfies_enabled:
            out.update(code='checking', refusal='Checking what can render…')
        elif not out['selfies']:
            out.update(code='off', refusal=RENDER_OFF)
        if not self.controls.enabled:
            out['refusal'] = self.controls.reason or 'Control is off. Render selfies is disabled.'
        return out

    async def _api_render(self, req: Request):
        """POST /api/selfies/render {action: render | render_stop}: his Render selfies button,
        relayed to the mind's selfie op behind the usual key, Host, Origin and fetch-site gates;
        403 with --no-control."""
        try:
            args = endpoint.selfie_args(req.json())  # exactly as the mind will check it
        except endpoint.BadRequest as exc:
            return json_response(400, {'ok': False, 'error': 'invalid_action', 'message': str(exc)})
        if args['action'] not in ('render', 'render_stop'):
            return json_response(400, {'ok': False, 'error': 'invalid_action',
                                       'message': 'Render selfies takes render or render_stop.'})
        if not self.controls.enabled:
            return json_response(403, {'ok': False, 'error': 'control_disabled',
                                       'message': self._render_view()['refusal'],
                                       'render': self._render_view()})
        if self.controls.busy is not None:
            return json_response(409, {'ok': False, 'error': 'mind_unavailable',
                                       'message': 'Wait for the current mind action to finish.',
                                       'render': self._render_view()})
        if self.view.state != 'running' or self.link is None:
            return json_response(409, {'ok': False, 'error': 'mind_unavailable',
                                       'message': self._render_view()['refusal'],
                                       'render': self._render_view()})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), 'selfie', args,
                                            timeout=RENDER_S)
        except LinkError:
            reply = {'ok': False, 'error': 'mind_unavailable',
                     'message': 'The mind did not confirm this render action. Check its state before trying again.'}
        if isinstance(reply.get('render'), dict):
            self._render_state, self._render_at = reply['render'], self._monotonic()
        self._publish_status()
        said = reply.get('message') if isinstance(reply.get('message'), str) else None
        if reply.get('ok') is not True and said is None:
            said = str(reply.get('error') or 'refused')[:300]
        return json_response(200 if reply.get('ok') is True else 409,
                             {'ok': reply.get('ok') is True, 'error': reply.get('error'),
                              'message': said, 'pending': reply.get('pending') is True,
                              'render': self._render_view()})

    async def _api_gpu(self, req: Request):
        from .gpuview import stopped
        try:
            args = endpoint.gpu_args(req.json() if req.method == 'POST' else {'action': 'status'})
        except endpoint.BadRequest as exc:
            return json_response(400, {'ok': False, 'error': 'invalid_action', 'message': str(exc)})
        if args['action'] != 'status' and not self.controls.enabled:
            return json_response(403, {'ok': False, **self._gpu_view(), 'error': 'control_disabled',
                                      'message': self._gpu_view()['refusal']})
        if self.controls.busy is not None:
            return json_response(409, {'ok': False, **self._gpu_view(), 'error': 'mind_unavailable',
                                      'message': 'Wait for the current mind action to finish.'})
        if self.view.state in ('stopped', 'crashed'):
            reply = await self._gpu_stopped(args['action'])
        elif self.view.state != 'running' or self.link is None:
            reply = {'ok': False, **self._gpu_view(), 'error': 'mind_unavailable',
                     'message': 'The mind state is unknown; GPU use was not changed.'}
        else:
            try:
                reply = await asyncio.to_thread(self.link.call, self._mind_pids(), 'gpu', args, timeout=180)
            except LinkError:
                reply = {'ok': False, **self._gpu_view(), 'error': 'mind_unavailable',
                         'message': 'The mind did not confirm this GPU action. Check its state before trying again.'}
        self._gpu_state = {k: reply.get(k, self._gpu_state.get(k)) for k in
                           ('paused', 'since', 'loaded', 'holders', 'refusal', 'enabled', 'mind_down', 'unload_failed')}
        self._publish_status()
        return json_response(200 if reply.get('ok') else 409, {**reply, **self._gpu_view()})

    async def _gpu_stopped(self, action):
        from .gpuview import stopped
        from ..app import acquire_instance_lock, AlreadyRunning
        if action != 'pause':
            return {**self._gpu_view(), **await stopped(self.s.ollama_url, action)}
        if self.controls._lock.locked():
            return {'ok': False, **self._gpu_view(), 'error': 'mind_unavailable',
                    'message': 'Wait for the current mind action to finish.'}
        async with self.controls._lock:
            # Reserve console actions before the ownership check; the OS lock then
            # excludes a start from another console, CLI or scheduled task too.
            await self.refresh(force=True)
            if (not self.controls.enabled or self.controls.busy is not None
                    or self.view.state not in ('stopped', 'crashed') or self._held):
                return {'ok': False, **self._gpu_view(), 'error': 'mind_unavailable',
                        'message': 'The mind may be starting. Try again when its state is known.'}
            try:
                lock = acquire_instance_lock(self.s.data_dir)
            except (AlreadyRunning, OSError):
                return {'ok': False, **self._gpu_view(), 'error': 'mind_unavailable',
                        'message': 'The mind may be starting. GPU use was not changed.'}
            self.controls.busy = ('mind', 'gpu')
            try:
                return {**self._gpu_view(), **await stopped(self.s.ollama_url, action)}
            finally:
                lock.release()
                self.controls.busy = None

    async def _api_learning_action(self, req: Request):
        op = 'feedback' if req.path == '/api/feedback' else 'learn'
        try:
            args = (endpoint.feedback_args if op == 'feedback' else endpoint.learn_args)(req.json())
        except endpoint.BadRequest as exc:
            return json_response(400, {'ok': False, 'error': str(exc)})
        if not self.controls.enabled:
            return json_response(403, {'ok': False, 'error': 'Control is off. Learning changes and feedback are read-only.'})
        if self.controls.busy is not None or self.view.state != 'running' or self.link is None:
            return json_response(409, {'ok': False, 'error': 'The mind must be running and available to save this change.'})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), op, args)
        except LinkError:
            return json_response(409, {'ok': False, 'error': 'The mind did not confirm this change. Check its state before trying again.'})
        if reply.get('ok') is not True:
            return json_response(409, {'ok': False, 'error': str(reply.get('error') or 'The mind refused this change.')[:300]})
        if op == 'feedback':
            reply = {**reply, 'message': 'Feedback saved.', 'value': args['value'], 'reasons': args['reasons']}
            self.broadcast('feedback', {k:reply.get(k) for k in ('line_id','value','reasons','revision')})
        return json_response(200, reply)

    async def _api_realm(self, req: Request):
        return await self._db_view("realm", realmview.realm_view, now=self._clock())

    async def _api_calendar(self, req: Request):
        return await self._db_view("calendar", calendarview.calendar_view, now=self._clock())

    async def _api_board(self, req: Request):
        return await self._db_view("board", boardview.board_view, now=self._clock(),
                                   data_dir=self.s.data_dir)

    async def _bank_snapshot(self) -> tuple[dict | None, str | None]:
        """(the mind's bank, None) or (None, why): the bank is read through the mind."""
        if self.view.state != "running":
            return None, f"The bank is read through the mind, {mind_words(self.view.state)}."
        if self.link is None:
            return None, "The bank is read through the mind, and the console has no link to its control endpoint."
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "bank",
                                            timeout=BANK_S)
        except LinkError as e:
            words = str(e)
            return None, words[:1].upper() + words[1:] + ("" if words.endswith(".") else ".")
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            if error.startswith(OLD_OPS):
                return None, BANK_OLD_MIND
            return None, error[:300] or "The mind refused it."
        snapshot = bankview.clean_snapshot(reply)
        if snapshot is None:
            return None, "The mind's bank answer could not be read."
        return snapshot, None

    async def _api_bank(self, req: Request):
        snapshot, why = await self._bank_snapshot()
        return await self._db_view("bank", bankview.bank_view, snapshot=snapshot, why=why,
                                   data_dir=self.s.data_dir)

    async def _api_tonight(self, req: Request):
        from .tonightview import result, clean_kit
        self._tonight_seen = self._monotonic()
        running = self.view.state == 'running'
        link, pids = self.link, tuple(self._mind_pids())
        def kit_read():
            if not running:
                return None,'mind_down'
            if link is None:
                return None,'no_link'
            try:
                reply = link.call(pids,'kit',timeout=2.7)
                if not isinstance(reply,dict):
                    return None,'no_reply'
                if reply.get('ok') is not True:
                    why = reply.get('why')
                    return None,why if why in {'slow','no_character','no_armory','mind_stopping'} else 'read_failed'
                cleaned = clean_kit(reply)
                if cleaned is None:
                    return None,'no_reply'
                return cleaned,None
            except Exception:
                return None,'read_failed'
        cached = self._mind_snapshot if running and self._monotonic()-self._mind_snapshot_at<10 else None
        payload = await self._tonight.snapshot({'now':self._clock(),'status':{**(cached or {}),'gpu':self._gpu_view()},'kit_read':kit_read})
        if not running:
            payload['sections']['kit'] = result('unavailable','mind_down')
        return json_response(200,payload)

    async def _library_deeper(self, query: str, kind: str | None) -> dict:
        """The mind's semantic search as a library answer: hits, or deeper_why in words."""
        out = {"setup": True, "why": None, "stats": None, "hits": [], "deeper": True,
               "deeper_why": None}
        if self.view.state != "running":
            out["deeper_why"] = f"Deeper search is done by the mind, {mind_words(self.view.state)}."
            return out
        if self.link is None:
            out["deeper_why"] = "Deeper search is done by the mind, and the console has no link to its control endpoint."
            return out
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "library",
                                            {"query": query, "k": libraryview.K}, timeout=LIBRARY_S)
        except LinkError as e:
            words = str(e)
            out["deeper_why"] = words[:1].upper() + words[1:] + ("" if words.endswith(".") else ".")
            return out
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            out["deeper_why"] = (LIBRARY_OLD_MIND if error.startswith(OLD_OPS)
                                 else error[:300] or "The mind refused it.")
            return out
        out["hits"] = libraryview.clean_hits(reply.get("hits"), kind)
        return out

    async def _api_library(self, req: Request):
        qs, kinds, deeper = (req.query.get(k, []) for k in ("q", "kind", "deeper"))
        query = libraryview.clean_query(qs[0]) if len(qs) == 1 else None
        bad = None
        if len(qs) > 1 or (qs and query is None):
            bad = "q: one question of 1 to %d characters" % libraryview.QUERY_MAX
        elif len(kinds) > 1 or (kinds and kinds[0] not in libraryview.KINDS):
            bad = "kind: one of " + ", ".join(libraryview.KINDS)
        elif len(deeper) > 1 or (deeper and deeper[0] != "1"):
            bad = "deeper: 1"
        elif (kinds or deeper) and query is None:
            bad = "q: the question to ask"
        if bad:
            return json_response(400, {"ok": False, "error": bad})
        kind = kinds[0] if kinds else None
        if deeper:
            return json_response(200, await self._library_deeper(query, kind))
        try:
            view = await asyncio.to_thread(libraryview.library_view,
                                           self.s.data_dir / "library.db", query, kind,
                                           clock=self._clock)
        except Exception as e:
            log.warning("console_library_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"library.db could not be read "
                                                             f"({type(e).__name__})"})
        return json_response(200, view)

    async def _api_training(self, req: Request):
        return await self._db_view("training", trainview.training_view, now=self._clock())

    async def _api_ops(self, req: Request):
        # Process creation timestamps are Windows FILETIME, captured by the existing probe.
        created = [p.created/10_000_000-11644473600 for p in (self._found or ())
                   if p.pid in self.view.pids and type(getattr(p,'created',None)) is int and p.created>0]
        return json_response(200, await self._ops.snapshot({"mind": self.view.state,
                            "mind_started":min(created) if created else None, "gpu":self._gpu_view()}))

    async def _api_ops_badge(self, req: Request):
        """The tab badges' one light read: the Ops counts, and how many Lab proposals wait for
        his decision (`lab`; null when mind.db cannot say)."""
        from . import labview
        counts, waiting = await asyncio.gather(
            self._ops.badge({"mind": self.view.state}),
            asyncio.to_thread(labview.badge, self.s.data_dir, now=self._clock()))
        return json_response(200, {**counts, "lab": waiting})

    async def _api_unread(self, req: Request):
        """What reached him since the ids the page holds: counts and the newest sender's name
        for the tab title while the page is hidden (unreadview.py). Never a message's text."""
        marks = {}
        for name in ("chat", "discord"):
            raw = req.query.get(name, [None])[0]
            marks[name] = None if raw is None else digits(raw, 18)
            if raw is not None and marks[name] is None:
                return text(400, f"{name}: a row id")
        return await self._db_view("unread", unreadview.unread_view, chat=marks["chat"],
                                   discord=marks["discord"], now=self._clock())

    async def _api_playbooks(self, req: Request):
        try:
            view = await asyncio.to_thread(playbookview.playbook_view)
        except Exception as e:
            log.warning("console_playbooks_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"the playbooks could not be read ({type(e).__name__})"})
        return json_response(200, view)

    async def _api_dojo(self, req: Request):
        view = await asyncio.to_thread(dojoview.dojo_view, self.s.dojo_layout, conns=self._conns)
        return json_response(200, view)

    # -- the personas tab (read-only) ----------------------------------------------------------

    async def _api_personas(self, req: Request):
        offsets = req.query.get("offset", [])
        offset = digits(offsets[0], 6) if len(offsets) == 1 else (0 if not offsets else None)
        if offset is None:
            return json_response(400, {"ok": False, "error": "offset: one nonnegative roster offset"})
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                                           insightview.roster_view, data_dir=self.s.data_dir, now=self._clock())
        except Exception as e:
            log.warning("console_personas_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                             f"({type(e).__name__})"})
        return json_response(200, personaview.roster_page(view, offset))

    async def _api_world_personas(self, req: Request):
        from ..world.view import cards
        if set(req.query)-{"offset","guild"}:
            return json_response(400,{"ok":False,"error":"Unknown world filter."})
        values = {}
        for key in ("offset","guild"):
            raw = req.query.get(key,["0"])
            value = digits(raw[0],10) if len(raw)==1 else None
            if value is None or value < 0 or value > (8192 if key=="offset" else 0xFFFFFFFF):
                return json_response(400,{"ok":False,"error":"Invalid world filter."})
            values[key] = value
        return await self._db_view("world_personas",cards,**values)

    async def _api_persona(self, req: Request):
        values = req.query.get("guid", [])
        guid = digits(values[0], 10) if len(values) == 1 else None
        if guid is None:
            return json_response(400, {"ok": False, "error": "guid: one member's guid"})
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                                           personaview.member_view, guid, now=self._clock(),
                                           outreach_enabled=self.outreach_enabled,
                                           godmode_enabled=self.godmode_enabled)
        except Exception as e:
            log.warning("console_persona_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                             f"({type(e).__name__})"})
        if view is None:
            return json_response(404, {"ok": False, "error": f"mind.db has no member {guid}"})
        return json_response(200, view)

    async def _api_insight(self, req: Request):
        values = req.query.get("guid", [])
        guid = digits(values[0], 10) if len(values) == 1 else None
        if guid is None or not 0 < guid <= 0xFFFFFFFF or set(req.query) != {"guid"}:
            return json_response(400, {"ok": False, "error": "guid: one member's guid"})
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                insightview.insight_view, guid, data_dir=self.s.data_dir, now=self._clock())
        except Exception:
            return json_response(503, {"ok": False, "error": "Insight could not read mind.db."})
        return json_response(200, view)

    async def _api_claim_check(self, req: Request):
        # POST keeps the typed line out of URL/history/access logs. It is still a read,
        # available with --no-control, under the same key/Host/Origin gate as other POSTs.
        try:
            args = endpoint.claim_check_args(req.json())
        except endpoint.BadRequest as exc:
            return json_response(400, {"ok": False, "error": str(exc)})
        if self.view.state != "running" or self.link is None:
            return json_response(409, {"ok": False, "error": "The mind is not available for a claim check."})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "claim_check", args,
                                           timeout=LIBRARY_S)
        except LinkError:
            return json_response(409, {"ok": False, "error": "The mind's claim-check endpoint could not be reached."})
        if reply.get("ok") is not True and str(reply.get("error", "")).startswith(OLD_OPS):
            reply = {"ok": False, "error": "This mind does not support claim checks yet."}
        return json_response(200 if reply.get("ok") is True else 409, reply)

    async def _api_face(self, req: Request):
        guids, sizes = req.query.get("guid", []), req.query.get("size", [])
        guid = digits(guids[0], 10) if len(guids) == 1 else None
        if guid is None or not 0 < guid < 1 << 32 or len(sizes) != 1 or sizes[0] not in faces.SIZES:
            return json_response(400, {"ok": False, "error": "guid: one member's guid; size: sm, md or lg"})
        data = await asyncio.to_thread(faces.read_face, self.s.data_dir, guid)
        if data is None:
            from ..world.view import face as world_face
            try:
                data = await asyncio.to_thread(feed.read,self.s.data_dir/"mind.db",world_face,self.s.data_dir,guid)
            except Exception:
                data = None
        if data is None:
            return text(404, "no photo")
        return Response(200, data, "image/jpeg", [("Cache-Control", "private, max-age=60"),
                                                  ("Cross-Origin-Resource-Policy", "same-origin")])

    # -- the personas tab's dials ---------------------------------------------------------------

    def _file_values(self) -> dict | None:
        """mind.toml's own world values (read-only), or None when it cannot be read."""
        from ..config import ConfigError, load_config
        from ..tuning.world import file_values
        try:
            return file_values(load_config(self.s.data_dir / "mind.toml"))
        except ConfigError:
            return None

    async def _tune_status(self) -> dict:
        if self.view.state != "running":
            return {"ok": False, "error": MIND_DOWN}
        if self.link is None:
            return {"ok": False, "error": "no control endpoint here"}
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "tune",
                                            {"action": "status"})
        except LinkError as e:
            return {"ok": False, "error": str(e)}
        if reply.get("ok") is not True:
            return {"ok": False, "error": str(reply.get("error") or "refused")[:200]}
        return {"ok": True, "version": reply.get("version"),
                "pinned_members": reply.get("pinned_members")}

    async def _api_tuning(self, req: Request):
        files = await asyncio.to_thread(self._file_values)
        try:
            view = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                                           tuneview.tuning_view, file_values=files,
                                           now=self._clock())
        except Exception as e:
            log.warning("console_tuning_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                             f"({type(e).__name__})"})
        heat = await asyncio.to_thread(self._heat_view, files)
        return json_response(200, {"view": view, "mind": await self._tune_status(),
                                   "control": self.controls.describe(),
                                   "godmode": self.godmode_enabled, "heat": heat})

    def _heat_view(self, files: dict | None) -> dict | None:
        """The Heat panel (heatview.heat_view), or None when mind.db cannot be read for it: the
        rest of the Tuning page still shows."""
        from . import heatview
        from ..heat.config import load_heat_config
        try:
            return feed.read(self.s.data_dir / "mind.db", heatview.heat_view,
                             config=load_heat_config(self.s.data_dir / "mind.toml"),
                             data_dir=self.s.data_dir,
                             romance_file=(files or {}).get("romance"), now=self._clock())
        except Exception as e:
            log.warning("console_heat_unread: error=%s", type(e).__name__)
            return None

    async def _api_tune(self, req: Request):
        try:
            args = endpoint.tune_args(req.json())  # exactly as the mind will check it
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._raid_problem()
        if problem is not None:
            status_code, words = problem
            if self.view.state != "running" and status_code == 409 and self.controls.busy is None:
                words = MIND_DOWN
            return json_response(status_code, {"ok": False, "error": words})
        preview = (args["action"] == "preview" or
                   args["action"] == "nudge" and args["verb"] == "preview")
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "tune", args,
                                            timeout=PREVIEW_S if preview else TUNE_S)
        except LinkError as e:
            return json_response(409, {"ok": False, "error": str(e)})
        if reply.get("ok") is not True:
            return json_response(409, {"ok": False,
                                       "error": str(reply.get("error") or "refused")[:300]})
        if not preview and args["action"] != "status" and reply.get("change"):
            self.broadcast("tuning", {"change": reply.get("change"),
                                      "version": reply.get("version")})
        return json_response(200, reply)  # a preview's text: to this page only, never logged

    # -- the personas tab's profile photos ---------------------------------------------------

    @staticmethod
    def _selfie_words(reply: dict) -> str:
        said = str(reply.get("error") or "refused")[:300]
        if said.startswith(OLD_OPS):  # a mind from before the selfie op names the ops it has
            return SELFIE_OLD_MIND
        return SELFIE_WORDS.get(said, said)

    async def _selfie_status(self) -> dict:
        if self.view.state != "running":
            return {"ok": False, "error": SELFIE_DOWN}
        if self.link is None:
            return {"ok": False, "error": "no control endpoint here"}
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "selfie",
                                            {"action": "status"})
        except LinkError as e:
            return {"ok": False, "error": str(e)}
        if reply.get("ok") is not True:
            return {"ok": False, "error": self._selfie_words(reply)}
        recent = reply.get("recent")
        return {"ok": True, "enabled": reply.get("enabled") is True,
                "recent": recent if isinstance(recent, list) else []}

    async def _read_selfies(self, name: str, question, *args, **kw):
        """question on mind.db read-only; (view, None), or (None, a 503 response)."""
        try:
            return await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db", question,
                                           self.s.data_dir, *args, **kw), None
        except Exception as e:
            log.warning("console_%s_unread: error=%s", name, type(e).__name__)
            return None, json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                                    f"({type(e).__name__})"})

    async def _api_selfies(self, req: Request):
        view, failed = await self._read_selfies("selfies", selfieview.queue_view,
                                                now=self._clock())
        if failed is not None:
            return failed
        return json_response(200, {"view": view, "mind": await self._selfie_status(),
                                   "control": self.controls.describe()})

    async def _api_selfie_images(self, req: Request):
        g, n = req.query.get("guid", []), req.query.get("set", [])
        guid = digits(g[0], 10) if len(g) == 1 else None
        set_no = digits(n[0], 10) if len(n) == 1 else None
        if guid is None or set_no is None:
            return json_response(400, {"ok": False, "error": "guid and set: whole numbers"})
        view, failed = await self._read_selfies("selfie_images", selfieview.set_images, guid,
                                                set_no)
        if failed is not None:
            return failed
        if view is None:
            return json_response(404, {"ok": False, "error": "no such ready set for that member"})
        return json_response(200, view)

    async def _api_selfie_member(self, req: Request):
        values = req.query.get("guid", [])
        guid = digits(values[0], 10) if len(values) == 1 else None
        if guid is None:
            return json_response(400, {"ok": False, "error": "guid: one member's guid"})
        view, failed = await self._read_selfies("selfie_member", selfieview.member_photos, guid)
        if failed is not None:
            return failed
        if view is None:
            return json_response(404, {"ok": False, "error": f"no photos for member {guid}"})
        return json_response(200, view)

    async def _api_selfie_gallery(self, req: Request):
        values = req.query.get("guid", [])
        guid = digits(values[0], 10) if len(values) == 1 else None
        every = req.query.get("all", [])
        if guid is None or not 0 < guid < 1 << 32:
            return json_response(400, {"ok": False, "error": "guid: one member's guid"})
        if every not in ([], ["1"]):
            return json_response(400, {"ok": False, "error": "all: 1 or nothing"})
        view, failed = await self._read_selfies("gallery", galleryview.gallery, guid,
                                                all_sets=bool(every))
        if failed is not None:
            return failed
        return json_response(200, {"view": view, "mind": await self._selfie_status(),
                                   "control": self.controls.describe()})

    async def _api_selfie_photo(self, req: Request):
        def one(key):
            values = req.query.get(key, [])
            return values[0] if len(values) == 1 else ""

        guid, kind = digits(one("guid"), 10), one("kind")
        number = digits(one("set") if kind == "candidate" else one("id"), 19)
        index = digits(one("index"), 1) if kind == "candidate" else None
        thumb, every = req.query.get("thumb", []), req.query.get("all", [])
        if (guid is None or not 0 < guid < 1 << 32 or kind not in ("candidate", "snap")
                or number is None or not 0 < number < 1 << 63
                or (kind == "candidate" and (number >= 1 << 31 or index not in range(4)))
                or thumb not in ([], ["1"]) or every not in ([], ["1"])):
            return json_response(400, {"ok": False, "error": "invalid photo id"})
        data, failed = await self._read_selfies("gallery_photo", galleryview.photo, guid,
                                               kind, number, index, thumb=bool(thumb),
                                               all_sets=bool(every))
        if failed is not None:
            return failed
        if data is None:
            return text(404, "no photo")
        return Response(200, data, "image/jpeg", [("Cache-Control", "private, max-age=60"),
                                                  ("Cross-Origin-Resource-Policy", "same-origin")])

    async def _api_selfie(self, req: Request):
        try:
            args = endpoint.selfie_args(req.json())  # exactly as the mind will check it
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        if args["action"] in ("render", "render_stop"):  # the top bar's own route (_api_render)
            return json_response(400, {"ok": False, "error": "Render selfies has its own route."})
        problem = self._raid_problem()
        if problem is not None:
            status_code, words = problem
            if self.view.state != "running" and status_code == 409 and self.controls.busy is None:
                words = SELFIE_DOWN
            return json_response(status_code, {"ok": False, "error": words})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "selfie", args,
                                            timeout=SELFIE_S + SELFIE_MARGIN_S)
        except LinkError as e:
            return json_response(409, {"ok": False, "error": str(e)})
        if reply.get("ok") is not True:
            return json_response(409, {"ok": False, "error": self._selfie_words(reply)})
        if args["action"] != "status":
            self.broadcast("selfie", {"action": args["action"], "guid": reply.get("guid")})
        return json_response(200, reply)

    async def _api_looks(self, req: Request):
        """POST /api/looks: his weight and bust edit or its undo, gated as a photo change and
        relayed to the mind's looks op; a done one is announced as a `looks` event."""
        try:
            args = endpoint.looks_args(req.json())  # exactly as the mind will check it
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._raid_problem()
        if problem is not None:
            status_code, words = problem
            if self.view.state != "running" and status_code == 409 and self.controls.busy is None:
                words = LOOKS_DOWN
            return json_response(status_code, {"ok": False, "error": words})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "looks", args,
                                            timeout=SELFIE_S + SELFIE_MARGIN_S)
        except LinkError as e:
            return json_response(409, {"ok": False, "error": str(e)})
        if reply.get("ok") is not True:
            said = str(reply.get("error") or "refused")[:300]
            said = LOOKS_OLD_MIND if said.startswith(OLD_OPS) else SELFIE_WORDS.get(said, said)
            return json_response(409, {"ok": False, "error": said})
        if reply.get("ledger") is not None:
            self.broadcast("looks", {"action": args["action"], "guid": reply.get("guid")})
        return json_response(200, reply)

    def _raid_problem(self) -> tuple[int, str] | None:
        if not self.controls.enabled:
            return 403, self.controls.reason or "control is off"
        if self.controls.busy is not None:
            service, action = self.controls.busy
            return 409, f"a {action} of the {service} is still running"
        if self.view.state != "running":
            return 409, f"the mind is {self.view.state}: raid actions need it running"
        if self.link is None:
            return 409, "no control endpoint here"
        return None

    async def _api_raid_action(self, req: Request):
        try:
            args = endpoint.raid_args(req.json())  # exactly as the mind will check it
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._raid_problem()
        if problem is not None:
            return json_response(problem[0], {"ok": False, "error": problem[1]})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "raid", args,
                                            timeout=RAID_S)
        except LinkError as e:
            return json_response(409, {"ok": False, "error": str(e)})
        if reply.get("ok") is not True:
            return json_response(409, {"ok": False,
                                       "error": str(reply.get("error") or "refused")[:300]})
        message = str(reply.get("message") or "done")[:300]
        self.broadcast("raid", {"action": args["action"], "message": message})
        return json_response(200, {"ok": True, "message": message})

    async def _api_raidlead_action(self, req: Request):
        """Who calls his group's raid ({"action": "set", "guid"} or {"action": "clear"}), through
        the mind's raidlead op behind the raid actions' gates."""
        try:
            args = endpoint.raidlead_args(req.json())
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._raid_problem()
        if problem is not None:
            return json_response(problem[0], {"ok": False, "error": problem[1]})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "raidlead", args,
                                            timeout=RAID_S)
        except LinkError as e:
            return json_response(409, {"ok": False, "error": str(e)})
        if reply.get("ok") is not True:
            return json_response(409, {"ok": False,
                                       "error": str(reply.get("error") or "refused")[:300]})
        message = str(reply.get("message") or "done")[:300]
        self.broadcast("raid", {"action": "lead", "message": message})
        return json_response(200, {"ok": True, "message": message})

    # -- the reply box -------------------------------------------------------------------------

    def _say_problem(self) -> tuple[int, str] | None:
        """Why his line cannot be sent now, in the reply box's words; None: on to the mind. The
        raid actions' checks (but a start or stop of the voice service, which a typed line
        never goes near, holds nothing), then the game as the console reads it: a mind or bridge
        that is down, or a game state nobody can read, is named as what it is, never as his
        absence."""
        if not self.controls.enabled:
            return 403, SAY_OFF
        if self.controls.busy is not None and self.controls.busy[0] == "mind":
            action = self.controls.busy[1]
            return 409, f"A {action} of the mind is under way, so nothing can be sent."
        if self.view.state != "running":
            return 409, ("The mind's state is unclear, so nothing can be sent."
                         if self.view.state == "unknown"
                         else f"The mind is {self.view.state}, so nothing can be sent.")
        if self.link is None:
            return 409, SAY_NO_LINK
        if self.bridge is False:
            return 409, BRIDGE_DOWN
        if self.game.state == status.NOT_IN_GAME:
            return 409, NOT_IN_GAME
        if self.game.state != status.IN_GAME:
            return 409, f"The console can't tell whether you're in game ({self.game.reason})."
        return None

    async def _api_say(self, req: Request):
        try:
            args = endpoint.say_args(req.json())  # checked and cleaned exactly as the mind will
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        if args["text"].startswith("/"):  # cleaned: no space, "|" or control character before it
            return json_response(400, {"ok": False, "error": SAY_SLASH})
        problem = self._say_problem()
        if problem is not None:
            return json_response(problem[0], {"ok": False, "error": problem[1]})
        try:
            # The cleaned text is at most 255 bytes, so the request stays under the endpoint's
            # MAX_LINE however much of it is escaped
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "say", args,
                                            timeout=SAY_S)
        except LinkError as e:
            words = str(e)
            if e.unanswered:  # it may have reached the mind, and the game
                return json_response(409, {"ok": False, "error": words[:1].upper() + words[1:]
                                           + ". Check WoW before sending it again."})
            return json_response(409, {"ok": False, "error": f"Nothing was sent: {words}."})
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            if error.startswith(OLD_OPS):
                error = SAY_OLD_MIND
            return json_response(409, {"ok": False,
                                       "error": error[:300] or "The mind refused it."})
        # Nothing is broadcast: the line comes back through the feed when the game reports it
        return json_response(200, {"ok": True,
                                   "message": str(reply.get("message") or "sent")[:300]})

    # -- his Board replies ----------------------------------------------------------------------

    def _board_problem(self) -> tuple[int, str] | None:
        """Why his reply cannot be saved now; None: on to the mind. As for his lines, a start or
        stop of the voice service holds nothing; the game's state is the mind's, not needed."""
        if not self.controls.enabled:
            return 403, SAY_OFF
        if self.controls.busy is not None and self.controls.busy[0] == "mind":
            return 409, f"A {self.controls.busy[1]} of the mind is under way, so nothing can be saved."
        if self.view.state != "running":
            return 409, ("The mind's state is unclear, so nothing can be saved."
                         if self.view.state == "unknown"
                         else f"The mind is {self.view.state}, so nothing can be saved.")
        if self.link is None:
            return 409, "Nothing was saved: the console has no link to the mind's control endpoint."
        return None

    async def _api_board_reply(self, req: Request):
        try:
            args = endpoint.board_args(req.json())  # checked and cleaned exactly as the mind will
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._board_problem()
        if problem is not None:
            return json_response(problem[0], {"ok": False, "error": problem[1]})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "board", args,
                                            timeout=BOARD_S)
        except LinkError as e:
            words = str(e)
            if e.unanswered:  # it may have reached the mind and been saved
                return json_response(409, {"ok": False, "error": words[:1].upper() + words[1:]
                                           + ". Look at the Board before sending it again."})
            return json_response(409, {"ok": False, "error": f"Nothing was saved: {words}."})
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            if error.startswith(OLD_OPS):
                error = BOARD_OLD_MIND
            return json_response(409, {"ok": False, "error": error[:300] or "The mind refused it."})
        reply_id = reply.get("id") if type(reply.get("id")) is int else None
        self.broadcast("board", {"action": args["action"], "id": reply_id})
        return json_response(200, {"ok": True, "message": str(reply.get("message") or "Saved.")[:300],
                                   "id": reply_id})

    async def _api_decisions(self, req: Request):
        return await self._db_view("decisions", decisionsview.decisions_view, now=self._clock(),
                                   enabled=self.decisions_enabled)

    async def _api_decision(self, req: Request):
        try:
            args = endpoint.decision_args(req.json())  # checked exactly as the mind will
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._board_problem()
        if problem is not None:
            words = problem[1] if problem[0] != 403 else "Decisions are read-only: this console runs with --no-control."
            return json_response(problem[0], {"ok": False, "error": words})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "decision", args, timeout=BOARD_S)
        except LinkError as e:
            words = str(e)
            if e.unanswered:  # it may have reached the mind and been saved
                return json_response(409, {"ok": False, "error": words[:1].upper() + words[1:]
                                           + ". Look at the decisions before trying again."})
            return json_response(409, {"ok": False, "error": f"Nothing was saved: {words}."})
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            if error.startswith(OLD_OPS):
                error = "The running mind predates decisions: restart it after the update."
            return json_response(409, {"ok": False, "error": error[:300] or "The mind refused it."})
        ident = args["poll"] if args["action"] == "vote" else args["id"]
        self.broadcast("decision", {"action": args["action"], "id": ident})
        return json_response(200, {"ok": True, "message": str(reply.get("message") or "Saved.")[:300],
                                   "undone": reply.get("undone") is True})

    # -- his strings (godmode intents) ---------------------------------------------------------

    async def _api_string(self, req: Request):
        """POST /api/string: create {member, kind, args}, cancel {id} or list, relayed to the
        mind's string op after the same shape check; the mind screens and stores it. Never logs
        or broadcasts its text."""
        try:
            args = endpoint.string_args(req.json())
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        problem = self._board_problem()
        if problem is not None:
            return json_response(problem[0], {"ok": False, "error": problem[1]})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "string", args,
                                            timeout=BOARD_S)
        except LinkError as e:
            words = str(e)
            if e.unanswered:
                return json_response(409, {"ok": False, "error": words[:1].upper() + words[1:]
                                           + ". Look at her strings before sending it again."})
            return json_response(409, {"ok": False, "error": f"Nothing was saved: {words}."})
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            return json_response(409, {"ok": False, "error": error[:300] or "The mind refused it.",
                                       **({"code": str(reply["code"])[:40]}
                                          if isinstance(reply.get("code"), str) else {})})
        if args["action"] != "list":
            self.broadcast("string", {"action": args["action"],
                                      "id": reply.get("id") if type(reply.get("id")) is int else None})
        return json_response(200, reply)

    # -- the guild's Discord --------------------------------------------------------------------

    def _trial_rank(self) -> int:
        """[realm] trial_rank from mind.toml (read only), the Realm's default when unreadable."""
        try:
            return load_realm_config(self.s.data_dir / "mind.toml").trial_rank
        except (ConfigError, OSError):
            return RealmConfig().trial_rank

    def _discord_question(self, conn, channel, after, thread, read_marks=None):
        """Presence at the mind's local time for this instant (clock.local_at, this PC's zone,
        as SystemClock.local), so the console and the mind agree on who is online."""
        view = discordview.discord_view(
            conn, owner_now=mind_clock.local_at(self._clock()),
            trial_rank=self._trial_rank(), channel=channel, after=after, thread=thread,
            read_marks=read_marks, server=self.server_enabled, groups=self.groups.enabled,
            items=self.s.data_dir / 'library.db' if self.item_tooltips else None)
        view['photos'] = self.photos.enabled and self.controls.enabled
        # his videos: offered only when an upload could be read (videos/README.md)
        view['videos'] = view['photos'] and self.videos.enabled and self._video_tools is not None
        if view['photos'] and self.videos.enabled and self._video_tools is None:
            from ..videos.files import WORDS as VIDEO_WORDS
            view['videos_off'] = VIDEO_WORDS['tools']
        view['voice_notes'] = self.voice_notes.enabled and self.controls.enabled
        if self.custom_emoji:
            view['custom_emoji'] = True
        fp = None
        if channel is not None and not view["missing"]:
            fp = discordview.watched(conn, channel, thread)
        return view, fp

    async def _api_discord(self, req: Request):
        self._discord_seen = self._monotonic()
        channel = req.query.get("channel", [None])[0]
        from ..groups.store import ident as group_id
        if channel is not None and (discord_layout.channel(channel) is None
                                    and discord_layout.dm_peer(channel) is None and group_id(channel) is None):
            return text(400, "channel: a Discord channel")
        after = digits(req.query.get("after", ["0"])[0], 18)
        thread = req.query.get("thread", [None])[0]
        if thread is not None:
            thread = digits(thread, 18)
        if after is None or (req.query.get("thread", [None])[0] is not None and thread is None):
            return text(400, "after and thread: row ids")
        try:
            raw_marks = req.query.get("read", ["{}"]) [0]
            read_marks = json.loads(raw_marks)
        except (ValueError, TypeError):
            return text(400, "read: channel read marks")
        if (not isinstance(read_marks, dict) or len(read_marks) > 512
                or any((discord_layout.channel(k) is None and discord_layout.dm_peer(k) is None and group_id(k) is None)
                       or type(v) is not int or not 0 <= v < 2**53
                       for k, v in read_marks.items())):
            return text(400, "read: channel read marks")
        try:
            view, fp = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db",
                                               self._discord_question, channel, after, thread, read_marks)
        except Exception as e:
            log.warning("console_discord_unread: error=%s", type(e).__name__)
            return json_response(503, {"ok": False, "error": f"mind.db could not be read "
                                                             f"({type(e).__name__})"})
        if fp is not None:  # latest 100 in this feed/thread, independent of an `after` cursor
            key = (channel, thread)
            self._discord_windows.pop(key, None)
            self._discord_windows[key] = fp
            while len(self._discord_windows) > DISCORD_WINDOWS:
                del self._discord_windows[next(iter(self._discord_windows))]
        return json_response(200, view)

    def _discord_problem(self) -> tuple[int, str] | None:
        """Why his Discord action cannot be saved now; None: on to the mind (as for a Board reply)."""
        if not self.controls.enabled:
            return 403, "Discord is read-only: this console runs with --no-control."
        if self.controls.busy is not None and self.controls.busy[0] == "mind":
            return 409, f"A {self.controls.busy[1]} of the mind is under way, so nothing can be saved."
        if self.view.state != "running":
            return 409, ("The mind's state is unclear, so nothing can be saved."
                         if self.view.state == "unknown"
                         else f"The mind is {self.view.state}, so nothing can be saved.")
        if self.link is None:
            return 409, "Nothing was saved: the console has no link to the mind's control endpoint."
        return None

    async def _api_voice_upload(self, req: Request):
        from ..voice_notes import files
        if not self.voice_notes.enabled or not self.controls.enabled:
            return json_response(403, {'ok':False,'error':'Voice notes are off or this console is read-only.'})
        problem=self._discord_problem()
        if problem is not None:
            return json_response(problem[0],{'ok':False,'error':problem[1]})
        try:
            files.check_wav(req.body)
            async with self._voice_upload_lock:
                now=self._monotonic()
                self._voice_uploads=[t for t in self._voice_uploads if now-t<60]
                if len(self._voice_uploads)>=4:
                    return json_response(429,{'ok':False,'error':'Wait a minute before another voice note (four per minute).'})
                day=mind_clock.local_at(self._clock()).date().isoformat()
                if self._voice_day!=day:
                    self._voice_day_total=await asyncio.to_thread(files.staged_count,self.s.data_dir,day)
                    self._voice_day=day
                if self._voice_day_total>=100:
                    return json_response(429,{'ok':False,'error':"Today's 100-recording allowance is used up."})
                token,ms,size=await asyncio.to_thread(files.stage,self.s.data_dir,req.body)
                self._voice_uploads.append(now)
                self._voice_day_total+=1
        except files.AudioRefused as error:
            return json_response(413 if error.code=='too_big' else 400,
                {'ok':False,'error':files.WORDS.get(error.code,'The recording could not be saved.')})
        except Exception as error:
            log.warning('voice_note_upload_failed reason=%s',type(error).__name__)
            return json_response(503,{'ok':False,'error':'The recording could not be saved.'})
        return json_response(201,{'ok':True,'token':token,'ms':ms,'bytes':size})

    async def _api_voice_audio(self, req: Request):
        from ..voice_notes import files
        from ..voice_notes.service import rows
        if set(req.query)!={'id'} or len(req.query['id'])!=1:
            return text(400,'Choose one voice message.')
        mid=digits(req.query['id'][0],19)
        if mid is None or not 0<mid<2**63:
            return text(400,'Choose one voice message.')
        def read(conn):
            row=rows(conn,[mid]).get(mid)
            if row is None:
                return None
            message=conn.execute('SELECT channel FROM discord_message WHERE id=?',(mid,)).fetchone()
            from ..discord.layout import dm_peer
            if message is None or dm_peer(message[0]) is None:
                return None
            relative=Path(row['path'])
            if relative.parent!=files.VOICE or relative.suffix not in ('.wav','.ogg'):
                return None
            return files.read_audio(self.s.data_dir/relative,self.s.data_dir)
        try:
            data=await asyncio.to_thread(feed.read,self.s.data_dir/'mind.db',read)
        except Exception:
            data=None
        if data is None:
            return text(404,'No voice note.')
        return Response(200,data,'audio/ogg' if data.startswith(b'OggS') else 'audio/wav',
            [('Cache-Control','private, max-age=60'),('Cross-Origin-Resource-Policy','same-origin')])

    async def _api_discord_upload(self, req: Request):
        from ..photos import images, uploads
        if not self.photos.enabled or not self.controls.enabled:
            return json_response(403, {'ok': False, 'error': 'Photo uploads are off or this console is read-only.'})
        problem = self._discord_problem()
        if problem is not None:
            return json_response(problem[0], {'ok': False, 'error': problem[1]})
        now = self._monotonic()
        self._photo_uploads = [t for t in self._photo_uploads if now - t < 60]
        if len(self._photo_uploads) >= uploads.MINUTE_MAX:
            return json_response(429, {'ok': False, 'error': uploads.WORDS['minute']})
        # Reserve before worker I/O so concurrent requests cannot overbook.
        self._photo_uploads.append(now)
        try:
            async with self._photo_upload_lock:
                day = mind_clock.local_at(self._clock()).date().isoformat()
                if self._photo_day != day:
                    count = await asyncio.to_thread(images.staged_count, self.s.data_dir, day)
                    self._photo_day, self._photo_day_total = day, count
                if self._photo_day_total >= uploads.DAY_MAX:
                    return json_response(429, {'ok': False, 'error': uploads.WORDS['day']})
                self._photo_day_total += 1
                try:
                    token = await asyncio.to_thread(images.stage, self.s.data_dir, req.body)
                except images.ImageRefused:
                    self._photo_day_total -= 1
                    raise
        except images.ImageRefused as error:
            return json_response(413 if error.code == 'too_big' else 400,
                                 {'ok': False, 'error': uploads.WORDS[error.code]})
        except Exception as error:
            log.warning('discord_upload_failed code=%s', type(error).__name__)
            return json_response(503, {'ok': False, 'error': 'The photo could not be saved.'})
        return json_response(201, {'image': token})

    async def _api_discord_image(self, req: Request):
        from ..imagefiles import read_image
        if set(req.query) != {'id', 'size'} or any(len(v) != 1 for v in req.query.values()):
            return text(400, 'A photo needs one message id and size sm or lg.')
        mid = digits(req.query['id'][0], 19)
        size = req.query['size'][0]
        if mid is None or not 1 <= mid <= 2**63-1 or size not in ('sm', 'lg'):
            return text(400, 'A photo needs one message id and size sm or lg.')
        def read(conn):
            if 'discord_attachment' not in views.tables(conn):
                return None
            row = discord_store.attachments(conn, [mid]).get(mid)
            if row is None:
                return None
            path = self.s.data_dir / row['path']
            if row['kind'] == 'snap' and size == 'sm':
                path = path.with_suffix('.thumb.jpg')
            return read_image(path, self.s.data_dir)
        try:
            data = await asyncio.to_thread(feed.read, self.s.data_dir / 'mind.db', read)
        except Exception:
            data = None
        if data is None:
            return text(404, 'No photo.')
        return Response(200, data, 'image/jpeg', [('Cache-Control', 'private, max-age=3600'),
                        ('Cross-Origin-Resource-Policy', 'same-origin')])

    async def _api_video_upload(self, req: Request):
        """POST /api/discord/video: his video, staged and read once with ffmpeg (videos/files.py);
        201 {video: token, ms, w, h, frames}. The post that names the token adopts it."""
        from ..videos import files as vfiles
        if not (self.photos.enabled and self.videos.enabled) or not self.controls.enabled:
            return json_response(403, {'ok': False, 'error': 'Video uploads are off or this console is read-only.'})
        if self._video_tools is None:
            return json_response(503, {'ok': False, 'error': vfiles.WORDS['tools']})
        problem = self._discord_problem()
        if problem is not None:
            return json_response(problem[0], {'ok': False, 'error': problem[1]})
        mime = (req.one('content-type') or '').split(';')[0].strip().lower()
        now = self._monotonic()
        self._video_uploads = [t for t in self._video_uploads if now - t < 60]
        if len(self._video_uploads) >= vfiles.MINUTE_MAX:
            return json_response(429, {'ok': False, 'error': vfiles.WORDS['minute']})
        self._video_uploads.append(now)  # reserved before worker I/O, as photos are
        try:
            async with self._video_upload_lock:
                day = mind_clock.local_at(self._clock()).date().isoformat()
                if self._video_day != day:
                    count = await asyncio.to_thread(vfiles.staged_count, self.s.data_dir, day)
                    self._video_day, self._video_day_total = day, count
                if self._video_day_total >= vfiles.DAY_MAX:
                    return json_response(429, {'ok': False, 'error': vfiles.WORDS['day']})
                token, facts = await asyncio.to_thread(vfiles.stage, self.s.data_dir, req.body,
                                                       mime, self._video_tools)
                self._video_day_total += 1
        except vfiles.VideoRefused as error:
            log.info('discord_video_upload outcome=%s bytes=%d', error.code, len(req.body))
            return json_response(413 if error.code == 'too_big' else 400,
                                 {'ok': False, 'error': vfiles.WORDS.get(error.code, vfiles.WORDS['busy'])})
        except Exception as error:
            log.warning('discord_video_upload_failed code=%s', type(error).__name__)
            return json_response(503, {'ok': False, 'error': 'The video could not be saved.'})
        log.info('discord_video_upload outcome=ok bytes=%d ms=%s frames=%d', facts.bytes,
                 facts.ms if facts.ms is not None else 'unknown', facts.frames)
        return json_response(201, {'video': token, 'ms': facts.ms, 'w': facts.w, 'h': facts.h,
                                   'frames': facts.frames})

    async def _api_video_file(self, req: Request):
        """GET /api/discord/video?id=: a message's video, bounded and identity-checked, for the
        page to play from a blob (a <video src> cannot carry the key)."""
        from ..videos import files as vfiles
        if set(req.query) != {'id'} or len(req.query['id']) != 1:
            return text(400, 'Choose one video message.')
        mid = digits(req.query['id'][0], 19)
        if mid is None or not 1 <= mid <= 2**63 - 1:
            return text(400, 'Choose one video message.')
        def read(conn):
            if 'discord_attachment' not in views.tables(conn):
                return None
            if discord_store.attachments(conn, [mid]).get(mid) is None:  # gone with a delete
                return None
            clip = vfiles.by_messages(conn, [mid]).get(mid)
            if clip is None:
                return None
            data = vfiles.read_video(self.s.data_dir / clip['path'], self.s.data_dir, clip['mime'])
            return (data, clip['mime']) if data is not None else None
        try:
            found = await asyncio.to_thread(feed.read, self.s.data_dir / 'mind.db', read)
        except Exception:
            found = None
        if found is None:
            return text(404, 'No video.')
        return Response(200, found[0], found[1], [('Cache-Control', 'private, max-age=3600'),
                        ('Cross-Origin-Resource-Policy', 'same-origin')])

    async def _api_discord_action(self, req: Request):
        self._discord_seen = self._monotonic()
        try:
            args = endpoint.discord_args(req.json())  # checked and cleaned exactly as the mind will
        except endpoint.BadRequest as e:
            return json_response(400, {"ok": False, "error": str(e)})
        from ..discord.custom_emoji import is_custom
        if is_custom(args.get("emoji")) and not self.custom_emoji:
            from ..discord.desk import WORDS as DISCORD_WORDS
            return json_response(400, {"ok": False, "error": DISCORD_WORDS["not_emoji"]})
        from ..discord.channels import is_group
        if (args['action'].startswith('group_') or is_group(args.get('channel',''))) and not self.groups.enabled:
            return json_response(409,{'ok':False,'error':'Group chats are turned off. Enable groups and restart the mind and console.'})
        problem = self._discord_problem()
        if problem is not None:
            return json_response(problem[0], {"ok": False, "error": problem[1]})
        try:
            reply = await asyncio.to_thread(self.link.call, self._mind_pids(), "discord", args,
                                            timeout=DISCORD_S)
        except LinkError as e:
            words = str(e)
            if e.unanswered:  # it may have reached the mind and been saved
                return json_response(409, {"ok": False, "error": words[:1].upper() + words[1:]
                                           + ". Look at the Discord before sending it again."})
            return json_response(409, {"ok": False, "error": f"Nothing was saved: {words}."})
        if reply.get("ok") is not True:
            error = str(reply.get("error") or "")
            if error.startswith(OLD_OPS):
                error = DISCORD_OLD_MIND
            return json_response(409, {"ok": False, "error": error[:300] or "The mind refused it."})
        reply_id = reply.get("id") if type(reply.get("id")) is int else None
        self.broadcast("discord", {"channel": args.get("channel"), "id": reply_id})
        result = {"ok": True, "id": reply_id}
        if args['action'].startswith('group_'):
            result['channel'] = reply.get('channel')
        return json_response(200,result)

    async def _api_feed_history(self, req: Request):
        view = req.query.get("view", [""])[0]
        before = digits(req.query.get("before", [""])[0], 18)  # an SQLite integer
        limit = digits(req.query.get("limit", [str(feed.HISTORY_LIMIT)])[0], 3)
        if feed.VIEW_RE.match(view) is None:
            return text(400, "view: guild, officer, group, voice or w:<guid>")
        if before is None:
            return text(400, "before: a line id")
        if limit is None or not 1 <= limit <= feed.HISTORY_MAX:
            return text(400, f"limit: 1 to {feed.HISTORY_MAX}")
        try:
            page = await asyncio.to_thread(feed.read, self.s.data_dir / "mind.db", feed.history,
                                           view, before, limit, now=self._clock())
        except Exception as e:
            log.warning("console_feed_unread: error=%s", type(e).__name__)
            return text(503, "The history could not be read from mind.db.")
        return json_response(200, page)

    async def _api_voice(self, req: Request):
        if not self.controls.enabled:  # --no-control: rooms, volumes and mutes are changes too
            return json_response(403, {"ok": False, "error": "Voice controls are off: this console "
                                                             "runs with --no-control."})
        msg = req.json()
        if msg.get("type") == "join":
            problem = self._join_problem()
            if problem is not None:
                return json_response(409, {"ok": False, "error": problem})
        error = await self.relay.send(msg)
        if error is not None:
            return json_response(400 if error.startswith("not a") else 409,
                                 {"ok": False, "error": error})
        return json_response(200, {"ok": True})

    def _join_problem(self) -> str | None:
        """Why a room cannot be joined right now, in true words; None to ask the mind."""
        if not self.relay.connected:
            return "The voice service is not running."
        if self.view.state != "running":
            return f"The mind is {self.view.state}, so it cannot seat you in a room."
        if self.relay.mirror.state.get("mind") is not True:
            return "The mind is running but not connected to the voice service yet."
        return None

    async def _api_control(self, req: Request):
        msg = req.json()
        service, action = msg.get("service"), msg.get("action")
        if not isinstance(service, str) or not isinstance(action, str):
            return json_response(400, {"ok": False, "error": "service and action"})
        try:
            self.controls.check(service, action)
        except Refused as e:
            return json_response(e.status, {"ok": False, "error": str(e)})
        if (action in ("stop", "restart") and self.game.state in (status.IN_GAME, status.UNKNOWN)
                and msg.get("confirm") is not True):
            what = ("the guild goes quiet until it is back" if service == "mind" else
                    self._voice_stop_words() if action == "stop" else
                    "comms go silent until it is back")
            if self.game.state == status.IN_GAME:
                ask = f"You're in game. If you {action} the {service}, {what}. "
            else:
                ask = (f"The console cannot tell whether you're in game ({self.game.reason}). "
                       f"If you are and you {action} the {service}, {what}. ")
            return json_response(409, {"ok": False,
                                       "confirm": ask + f"{action.capitalize()} it anyway?"})
        self.broadcast("control", {"service": service, "action": action, "phase": "running"})
        self._publish_status()
        try:
            outcome = await self.controls.act(service, action)
        except Refused as e:
            self.broadcast("control", {"service": service, "action": action, "phase": "failed",
                                       "message": str(e)})
            await self._after_control()
            return json_response(e.status, {"ok": False, "error": str(e)})
        self.broadcast("control", {"service": service, "action": action, "phase": "done",
                                   "message": outcome.message})
        await self._after_control()
        if service == "voice" and (action == "restart" or action == "start" and not self.relay.connected):
            await self.relay.reconnect()
        return json_response(200, {"ok": True, "message": outcome.message,
                                   "state": outcome.state})

    def _voice_stop_words(self) -> str:
        """How long a stop lasts: with [voice] autostart the mind starts it at his next login
        (the stop leaves a hold that keeps it down until then); without, until a start."""
        from ..voice.config import load_voice_config
        try:
            autostart = load_voice_config(self.s.data_dir / "mind.toml").autostart
        except Exception:  # ConfigError or an unreadable file: say the least it promises
            autostart = False
        if autostart:
            return ("comms go silent until your next login, when the mind starts it again, or "
                    "until you start it here")
        return "comms go silent until you start it again"

    async def _after_control(self) -> None:
        self._voice_lock = None
        with suppress(Exception):
            await self.refresh(force=True)

    # -- running -----------------------------------------------------------------------------

    async def start(self) -> None:
        from .httpd import Route, serve
        from ..photos.images import MAX_IMAGE_BYTES
        from ..videos.files import MAX_VIDEO_BYTES
        # An upload's head passes the gate before its body is read (httpd.read_request)
        self._server = await serve(self.handle, HOST, self.s.port, precheck=self.gate, routes={
            ('POST', '/api/discord/upload'): Route(MAX_IMAGE_BYTES, 60., True),
            ('POST', '/api/discord/voice'): Route(2097152, 60., True),
            ('POST', '/api/discord/video'): Route(MAX_VIDEO_BYTES, VIDEO_READ_S, True)})
        self.s.port = self._server.sockets[0].getsockname()[1]
        self.origin = f"http://{HOST}:{self.s.port}"
        await self.refresh(force=True)
        self._tasks = [asyncio.create_task(self._status_loop(), name="console-status"),
                       asyncio.create_task(self._feed_loop(), name="console-feed"),
                       asyncio.create_task(self.relay.run(), name="console-voice")]

    @property
    def url(self) -> str:
        return f"{self.origin}/#key={self.s.key}"

    @property
    def tailnet_urls(self) -> list[str]:
        return [f"https://{name}/#key={self.s.key}" for name in self.s.allow_hosts]

    async def close(self) -> None:
        await self._ops_actions.close()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with suppress(BaseException):
                await task
        self._tasks = []
        await self.relay.close()
        for sub in tuple(self._subs):
            sub.dead = True
            with suppress(asyncio.QueueFull):
                sub.queue.put_nowait(b"")
        if self._server is not None:
            self._server.close()
            with suppress(Exception):
                await asyncio.wait_for(self._server.wait_closed(), 2)
            self._server = None
