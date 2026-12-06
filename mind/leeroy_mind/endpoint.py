"""The mind's control endpoint: a loopback socket through which the guild console stops the mind
cleanly and runs the raid actions guild life already performs.

Where: 127.0.0.1 only, on [control] port in mind.toml (0, the default: a free port the system
picks), with a socket no other process can share. It is on by default; `[control] enabled =
false` turns it off, and the console then stops the mind by force, as before, and offers no
raid actions.

The key: every start makes a new one (secrets.token_urlsafe(32)) and writes it, with the port
and the mind's pid, to control.json in the data dir, readable by the mind's own user only (a
protected DACL that names only that user on Windows, mode 0600 elsewhere), replacing any file
a crash left behind; the endpoint removes it when it closes. The console reads it and sends the
key only to a listener that the TCP table shows is the running mind's own process.

A request: one connection, one line. A JSON object of at most MAX_LINE bytes ending in a
newline, sent within READ_S (2 s), with exactly the keys v (1), key, op and, for a raid, tune,
selfie, say, board, discord or library action only, args; a gpu_run request may also carry by
("console", the default, or "cli": who said go). Anything else (an unknown or missing key, a
wrong type, an HTTP request) is refused and the connection closed; nothing after the first line
is read. One answer line comes back, {"ok": true, ...} or {"ok": false, "error": ...}, and the
connection closes.

    status          the raid night's state and which raid actions can run now, or why not,
                    and `world`: the game server's last hello and who is online (null before one,
                    {"connected": false} while the bridge is down after one)
    stop            the mind's own clean shutdown, the one Ctrl+C runs: answered, then begun
    raid {action}   call | form {raid, size, heroic, lead} | summon | start | stop | end:
                    guild life's own transitions, on the mind's event loop, with its guards
    tune {action}   status | set {scope, target, dial, value, previewed} | undo {change} |
                    revert {to} | group {id, name, where} | retire {id} |
                    preview {scope, target, dial, value}: the owner's persona dials
                    (leeroy_mind.tuning), written by this mind only, one change at a time,
                    and in force from the next read; a preview's text goes only to the caller;
                    edit {verb: set|preview {kind, args} | retire {id} | list}: godmode edits
                    (leeroy_mind.tuning.edits), set and preview only with [godmode] enabled
    selfie {action} status | pick {guid, set, index} | undo {pick} | more {guid} |
                    vary {go[, guids]} | render | render_stop:
                    profile photos (leeroy_mind.selfies), written by this mind only, one change
                    at a time until its files are written; status at any time. render starts his
                    Render selfies run of the whole backlog (selfies.manual), render_stop ends it
                    (answered once its worker tree is gone, or pending after 60 s); the run's
                    progress, backlog and refusal ride `status` as selfie_render
    say {channel, text[, to]}
                    guild | officer | group | whisper (to: a cast member's guid): the owner's
                    own line, said in game as his through native owner_say
                    (leeroy_mind.owner_say), one at a time and answered within SAY_S; group is
                    his raid when his group is one, else his party. say_args refuses a line the
                    game would (empty, over 255 bytes, a command), and every refusal comes back
                    as the sentence the console shows
    bank            the guild bank (leeroy_mind.guild.bankread): money, the six tabs' slots and the
                    money log, read by four read-only SELECTs through guild life's armory (the
                    database credentials never leave this process), one read at a time, within
                    BANK_READ_S, and an answer younger than BANK_CACHE_S given again as it is
    board {action}  reply {kind, to, text} | withdraw {id}: his reply on the Board to a Realm
                    forum post or a letter in his mailbox (leeroy_mind.board), stored in
                    mind.db waiting for the Realm night, or a waiting one taken back; one at a
                    time. board_args refuses a text the store would (empty, too long for its
                    kind, not UTF-8), in the words the console shows
    discord {action}  post {channel, text[, reply_to][, thread]} | react | unreact {message, emoji}
                    | edit {message, text} | delete | pin | unpin {message} | thread {message, name}:
                    his actions in the guild's Discord (leeroy_mind.discord.desk), written as him
                    and needing no game session; one at a time. discord_args checks the shape, the
                    channel (a layout id or dm:<guid>), the text and the emoji, in the console's
                    words
    library {query[, k]}
                    the mind's own semantic search over library.db (read-only): one embedding call
                    on the embedding model Ollama already holds (never a chat model, never a
                    load), refused in words while the mind is stopping, the embedder is not
                    loaded or the library has no vectors, or another library call is running;
                    answers up to k (1-12) hits in the console's hit shape. The query is never
                    logged
    string {action} create {member, kind, args} | cancel {id} | list [{member}]: his strings,
                    intents a member carries out in her own way (leeroy_mind.godmode), only with
                    [godmode] enabled; one change at a time. A game kind (come_to_me,
                    join_group, follow, duel_me, emote, sit) goes to native at once and answers
                    {state: taken|not_taken, reason} with its words
    ops {action}    opt-in operator actions: inspect, status, offline_stop {id}, render,
                    snapshot {label}. Realm release is inspected here but is executed only
                    through the console's clean stop/CLI/restart procedure. New work needs
                    control.ops_actions=true, a known offline owner and the subsystem fences.
                    Replies return promptly; status distinguishes running from terminal work.
    gpu_run {action} plans | status | abort | show {id} | go {id, digest} | veto {guid, on} |
                    clear {marker}: GPU runs (leeroy_mind.gputrain.control), like gpu only while
                    control is on and the mind is not stopping. go records his go against the
                    plan's digest (a plan changed since is plan_changed), by the request's `by`
                    (the console's, unless the GPU run CLI says "cli"), starts the run as a task
                    and answers once its preflight passes or refuses (25-30 s: a caller waits that
                    long); only status carries the names of a foreign GPU program, for the
                    console to show

Logs carry the op, the action (for say, the channel) and the outcome, never the key, a name, a
preview's text, a line's or a reply's."""
import asyncio
import json
import logging
import os
import secrets
import socket
import stat
import time
import tomllib
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from leeroy_mind.config import ConfigError, log
from . import features
from leeroy_mind.logs import log as log_event
from leeroy_mind.control_json import decode_body

VERSION = 1
KEY_FILE = "control.json"
MAX_LINE = 32768  # a 2000-character Discord message escaped (12 bytes an astral character) fits
MAX_REPLY = 65536
READ_S = 2.0  # the console sends its line at once: a slot is not held longer
RAID_S = 30.0  # how long one raid action may take before the console is answered anyway
PREVIEW_S = 40.0  # a preview's two lines, before and after, at background priority
SAY_S = 10.0  # one line of his, past the bridge's own 5 s ack wait
BANK_READ_S = 15.0  # the four bank queries, before the console is answered anyway
LIBRARY_READ_S = 15.0  # the query embedding and the ranking, before the console is answered anyway
BANK_CACHE_S = 30.0  # a bank snapshot younger than this is answered as it is
KIT_FRESH_S = 30.0  # refresh an older kit while returning its retained successful read
KIT_CACHE_S = 120.0  # a late read must survive the Tonight tab's next minute poll
MAX_CONNECTIONS = 8
BY = ("console", "cli")  # who may ask for a gpu_run (its go records it)
REFUSAL_LOG_S = 30.0
REPLACE_TRIES = 40  # 2 s of 50 ms tries to move control.json over a file being read
OPS = ("status", "stop", "raid", "tune", "selfie", "say", "bank", "board", "discord", "library",
       "ops", "claim_check", "feedback", "kit", "learn", "gpu", "decision", "string", "raidlead",
       "looks", "gpu_run")
RAID_ACTIONS = ("call", "form", "summon", "start", "stop", "end")
TUNE_ACTIONS = ("status", "set", "undo", "revert", "group", "retire", "preview", "nudge", "edit",
                "heat")
HEAT_SESSIONS = ("clean", "open", "clear")
TUNE_SHAPES = {
    "status": {"action"},
    "set": {"action", "scope", "target", "dial", "value", "previewed"},
    "undo": {"action", "change"},
    "revert": {"action", "to"},
    "group": {"action", "id", "name", "where"},
    "retire": {"action", "id"},
    "preview": {"action", "scope", "target", "dial", "value"},
}
TUNE_SCOPES = ("world", "group", "member")
SELFIE_ACTIONS = ("status", "pick", "more", "undo", "vary", "render", "render_stop")
SELFIE_SHAPES = {
    "status": {"action"},
    "pick": {"action", "guid", "set", "index"},
    "more": {"action", "guid"},
    "undo": {"action", "pick"},
    "vary": {"action", "go"},
    "render": {"action"},
    "render_stop": {"action"},
}
SAY_CHANNELS = ("guild", "officer", "group", "whisper")
MAX_SAY_CHARS = 1024  # what the console's box may hold; a line the game takes is 255 bytes
DISCORD_SHAPES = {
    "post": {"action", "channel", "text"}, "react": {"action", "message", "emoji"},
    "unreact": {"action", "message", "emoji"}, "edit": {"action", "message", "text"},
    "delete": {"action", "message"}, "pin": {"action", "message"},
    "unpin": {"action", "message"}, "thread": {"action", "message", "name"},
    "group_create": {"action","members"}, "group_add": {"action","channel","guid"},
    "group_remove": {"action","channel","guid"}, "group_leave": {"action","channel"},
    "group_rename": {"action","channel","name"}}
BOARD_ACTIONS = ("reply", "withdraw")
BOARD_SHAPES = {"reply": {"action", "kind", "to", "text"}, "withdraw": {"action", "id"}}
_DIAL_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz_")
KEY_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


class BadRequest(ValueError):
    """A request that is not in the strict format; its text is the short answer."""


class Forbidden(BadRequest):
    pass


# -- [control] in mind.toml ----------------------------------------------------------------------

@dataclass(frozen=True)
class ControlCfg:
    enabled: bool = True
    port: int = 0  # 0: a free port the system picks (control.json names it)
    ops_actions: bool = True


_RULES = {
    "ops_actions": (lambda v: type(v) is bool, "true or false"),
    "enabled": (lambda v: type(v) is bool, "true or false"),
    "port": (lambda v: type(v) is int and 0 <= v <= 65535, "an integer 0-65535 (0: any free port)"),
}


def load_control_config(path: Path) -> ControlCfg:
    """The [control] table of the mind.toml at `path`; a missing file or table means the
    defaults (on, any free port). ConfigError for a file it cannot read or a bad value."""
    path = Path(path)
    if not path.exists():
        return ControlCfg()
    try:
        data = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: cannot read [control]: {e.__class__.__name__}") from e
    table = data.get("control")
    if table is None:
        return ControlCfg()
    if not isinstance(table, dict):
        raise ConfigError("control: expected a table")
    values = {}
    for key, v in table.items():
        rule = _RULES.get(key)
        if rule is None:
            log.warning("%s: unknown key control.%s", path, key)
            continue
        if not rule[0](v):
            raise ConfigError(f"control.{key}: expected {rule[1]}")
        values[key] = v
    return ControlCfg(**values)


# -- the key file --------------------------------------------------------------------------------

def _user_sid() -> str:
    """This process's user, as a string SID (Windows)."""
    import ctypes
    from ctypes import wintypes as w
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    advapi.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    advapi.OpenProcessToken.restype = w.BOOL
    advapi.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD,
                                           ctypes.POINTER(w.DWORD)]
    advapi.GetTokenInformation.restype = w.BOOL
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)]
    advapi.ConvertSidToStringSidW.restype = w.BOOL
    TOKEN_QUERY, TOKEN_USER = 0x0008, 1
    token = w.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        raise OSError(f"cannot open this process's token (Windows error {ctypes.get_last_error()})")
    try:
        size = w.DWORD()
        advapi.GetTokenInformation(token, TOKEN_USER, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(max(size.value, 1))
        if not advapi.GetTokenInformation(token, TOKEN_USER, buf, size, ctypes.byref(size)):
            raise OSError(f"cannot read this process's user (Windows error {ctypes.get_last_error()})")
        sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER.User.Sid
        text = w.LPWSTR()
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise OSError(f"cannot name this process's user (Windows error {ctypes.get_last_error()})")
        try:
            return text.value
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.CloseHandle(token)


def private_sddl() -> str:
    """The security descriptor control.json is created with on Windows: a protected DACL (no
    inherited entry) whose one entry gives this process's user full access."""
    return f"D:P(A;;FA;;;{_user_sid()})"


def create_private(path: Path) -> int:
    """A new file only this process's user can open (it must not exist), as a writable fd. The
    permissions are set as it is created: there is no moment it is readable by anyone else."""
    if os.name != "nt":
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.fchmod(fd, 0o600)  # whatever the umask
        return fd
    import ctypes
    import msvcrt
    from ctypes import wintypes as w
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", w.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                    ("bInheritHandle", w.BOOL)]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.ULONG)]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = w.BOOL
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD,
                                   ctypes.POINTER(SecurityAttributes), w.DWORD, w.DWORD, w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [w.HANDLE]
    descriptor = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            private_sddl(), 1, ctypes.byref(descriptor), None):
        raise OSError(f"cannot build a private descriptor (Windows error {ctypes.get_last_error()})")
    try:
        attrs = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
        GENERIC_WRITE, CREATE_NEW, NORMAL = 0x40000000, 1, 0x80
        handle = kernel.CreateFileW(str(path), GENERIC_WRITE, 0, ctypes.byref(attrs), CREATE_NEW,
                                    NORMAL, None)
        if handle in (None, w.HANDLE(-1).value):
            err = ctypes.get_last_error()
            if err == 80:  # ERROR_FILE_EXISTS
                raise FileExistsError(str(path))
            raise OSError(f"cannot create {path.name} (Windows error {err})")
    finally:
        kernel.LocalFree(descriptor)
    try:
        return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
    except OSError:
        kernel.CloseHandle(handle)
        raise


def write_key_file(path: Path, record: dict) -> None:
    """record as JSON at path, readable by this user only (write_private)."""
    write_private(path, json.dumps(record, separators=(",", ":"), ensure_ascii=True)
                  .encode("ascii"))


def write_private(path: Path, data: bytes) -> None:
    """data at path, readable by this user only: written to a private file beside it, then
    moved over whatever is there (a crash's leftover), so the key is never readable by anyone
    else, nor half written."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with suppress(FileNotFoundError):
        tmp.unlink()
    fd = create_private(tmp)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                # Windows refuses to replace a file another process has open (the console
                # reads the old one every few seconds): that read lasts a moment
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(.05)
    except BaseException:
        with suppress(OSError):
            tmp.unlink()
        raise


def private_problem(fd: int) -> str | None:
    """Why someone other than this process's user may read the open file `fd`, or None when no
    one can. It is read from the open file, so it is the file that will be read: on Windows an
    owner that is not this user (an owner may change the DACL), a missing DACL (everyone may
    open it) or an entry in it that allows anyone else (deny entries take nothing away from
    him); elsewhere, another owner or a group or other bit in its mode. OSError when it cannot
    be read."""
    if os.name != "nt":
        st = os.fstat(fd)
        if st.st_uid != os.getuid():
            return "it belongs to another user"
        if st.st_mode & 0o077:
            return f"its mode is {oct(st.st_mode & 0o777)}"
        return None
    import ctypes
    import msvcrt
    from ctypes import wintypes as w
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class AclSize(ctypes.Structure):
        _fields_ = [("AceCount", w.DWORD), ("AclBytesInUse", w.DWORD),
                    ("AclBytesFree", w.DWORD)]

    class AceHeader(ctypes.Structure):
        _fields_ = [("AceType", ctypes.c_ubyte), ("AceFlags", ctypes.c_ubyte),
                    ("AceSize", w.WORD)]
    advapi.GetSecurityInfo.argtypes = [w.HANDLE, ctypes.c_int, w.DWORD,
                                       *([ctypes.POINTER(ctypes.c_void_p)] * 5)]
    advapi.GetSecurityInfo.restype = w.DWORD
    advapi.GetAclInformation.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_int]
    advapi.GetAclInformation.restype = w.BOOL
    advapi.GetAce.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetAce.restype = w.BOOL
    advapi.ConvertStringSidToSidW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    advapi.ConvertStringSidToSidW.restype = w.BOOL
    advapi.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    advapi.EqualSid.restype = w.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    SE_FILE_OBJECT, OWNER, DACL, ACL_SIZE_INFORMATION = 1, 1, 4, 2
    ALLOWED, DENIED, INHERIT_ONLY = 0, 1, 0x08
    handle = msvcrt.get_osfhandle(fd)
    me = ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW(_user_sid(), ctypes.byref(me)):
        raise OSError(f"cannot read this process's user (Windows error {ctypes.get_last_error()})")
    owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        err = advapi.GetSecurityInfo(handle, SE_FILE_OBJECT, OWNER | DACL, ctypes.byref(owner),
                                     None, ctypes.byref(dacl), None, ctypes.byref(descriptor))
        if err:
            raise OSError(f"cannot read the file's owner and access list (Windows error {err})")
        if not owner.value or not advapi.EqualSid(owner, me):
            return "it belongs to another user"
        if not dacl.value:
            return "it has no access list, so everyone may open it"
        size = AclSize()
        if not advapi.GetAclInformation(dacl, ctypes.byref(size), ctypes.sizeof(size),
                                        ACL_SIZE_INFORMATION):
            raise OSError(f"cannot read the access list (Windows error {ctypes.get_last_error()})")
        for i in range(size.AceCount):
            ace = ctypes.c_void_p()
            if not advapi.GetAce(dacl, i, ctypes.byref(ace)):
                raise OSError(f"cannot read an access entry (Windows error "
                              f"{ctypes.get_last_error()})")
            header = AceHeader.from_address(ace.value)
            if header.AceFlags & INHERIT_ONLY or header.AceType == DENIED:
                continue  # for what is made inside it, or a refusal
            if header.AceType != ALLOWED:
                return "its access list has an entry of a kind this check does not read"
            if not advapi.EqualSid(ace.value + 8, me):  # after the header and the access mask
                return "its access list lets others open it"
        return None
    finally:
        if descriptor.value:
            kernel.LocalFree(descriptor)
        kernel.LocalFree(me)


def _key_ok(value) -> bool:
    return isinstance(value, str) and 32 <= len(value) <= 128 and set(value) <= KEY_CHARS


def read_key_file(path: Path) -> dict | None:
    """{"pid", "port", "key"} from control.json, or None when it is missing or not exactly
    the shape the endpoint writes. Read at most 1025 bytes from a checked regular file."""
    try:
        path = Path(path)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            return None
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                return None
            raw = stream.read(1025)
    except OSError:
        return None
    if len(raw) > 1024:
        return None
    try:
        value = json.loads(raw.decode("ascii"), parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(value, dict) or set(value) != {"v", "pid", "port", "key"}:
        return None
    pid, port = value["pid"], value["port"]
    if (value["v"] != VERSION or type(value["v"]) is not int or type(pid) is not int
            or not 0 < pid < 1 << 32 or type(port) is not int or not 0 < port < 65536
            or not _key_ok(value["key"])):
        return None
    return {"pid": pid, "port": port, "key": value["key"]}


# -- the request ---------------------------------------------------------------------------------

def _no_constant(name):
    raise ValueError(f"{name} is not JSON")


def raid_args(args) -> dict:
    """A raid action's arguments, exactly: {"action"} for every action but form, and
    {"action", "raid", "size", "heroic", "lead"} for form, where raid is a raid key, size is
    null (as guild life picks), 10 or 25, heroic is a boolean and lead is null (as guild life
    picks), "me", "rotate" or an officer's guid. BadRequest otherwise."""
    from leeroy_mind.guild.raids import CATALOG
    if not isinstance(args, dict) or args.get("action") not in RAID_ACTIONS:
        raise BadRequest("raid: an action, one of " + ", ".join(RAID_ACTIONS))
    action = args["action"]
    if action != "form":
        if set(args) != {"action"}:
            raise BadRequest(f"raid {action}: takes no arguments")
        return {"action": action}
    if set(args) != {"action", "raid", "size", "heroic", "lead"}:
        raise BadRequest("raid form: exactly raid, size, heroic and lead")
    raid, size, heroic, lead = args["raid"], args["size"], args["heroic"], args["lead"]
    if not isinstance(raid, str) or raid not in CATALOG:
        raise BadRequest("raid form: raid is one of " + ", ".join(CATALOG))
    if size is not None and (type(size) is not int or size not in CATALOG[raid].sizes):
        raise BadRequest("raid form: size is null, 10 or 25")
    if type(heroic) is not bool or (heroic and not CATALOG[raid].heroic):
        raise BadRequest(f"raid form: {CATALOG[raid].name} has no heroic mode"
                         if type(heroic) is bool else "raid form: heroic is true or false")
    if not (lead is None or lead in ("me", "rotate")
            or (type(lead) is int and 0 < lead < 1 << 32)):
        raise BadRequest('raid form: lead is null, "me", "rotate" or an officer\'s guid')
    return {"action": "form", "raid": raid, "size": size, "heroic": heroic, "lead": lead}


def _count(v, lo: int) -> bool:
    return type(v) is int and lo <= v < 1 << 32


def _plain(v, most: int) -> bool:
    return isinstance(v, str) and len(v) <= most and v.isprintable()


def _where(where) -> bool:
    """A group predicate's shape (tuning.groups checks what it means): up to 20 fields, each a
    list of up to 12 short words, whole numbers or booleans."""
    if not isinstance(where, dict) or len(where) > 20:
        return False
    for k, values in where.items():
        if not (isinstance(k, str) and 1 <= len(k) <= 32 and set(k) <= _DIAL_CHARS):
            return False
        if not isinstance(values, list) or len(values) > 12:
            return False
        if not all((isinstance(x, str) and _plain(x, 40)) or type(x) in (int, bool)
                   for x in values):
            return False
    return True


def tune_args(args) -> dict:
    """A tune action's arguments, exactly (TUNE_SHAPES), in raid_args' style: the shape here,
    what it means (the dial, the member, the range) in the mind's tuning service, with the live
    cast. BadRequest otherwise."""
    if not isinstance(args, dict) or args.get("action") not in TUNE_ACTIONS:
        raise BadRequest("tune: an action, one of " + ", ".join(TUNE_ACTIONS))
    action = args["action"]
    if action == "nudge":
        from leeroy_mind.tuning.nudges import parse_args
        try:
            return parse_args(args)
        except ValueError as exc:
            raise BadRequest(str(exc)) from None
    if action == "edit":
        from leeroy_mind.tuning.edits import parse_args as edit_args
        try:
            return edit_args(args)
        except ValueError as exc:
            raise BadRequest(str(exc)) from None
    if action == "heat":  # the session override: {session: clean|open|clear[, guid]}
        if set(args) - {"action", "session", "guid"} or args.get("session") not in HEAT_SESSIONS:
            raise BadRequest("tune heat: session is clean, open or clear, with an optional guid")
        guid = args.get("guid")
        if guid is not None and not _count(guid, 1):
            raise BadRequest("tune heat: guid is a member's guid")
        return {"action": "heat", "session": args["session"], "guid": guid}
    shape = TUNE_SHAPES[action]
    if set(args) != shape:
        if action == "status":
            raise BadRequest("tune status: takes no arguments")
        raise BadRequest(f"tune {action}: exactly " + ", ".join(sorted(shape - {"action"})))
    if "scope" in shape:
        if args["scope"] not in TUNE_SCOPES:
            raise BadRequest(f"tune {action}: scope is world, group or member")
        if not _plain(args["target"], 10):
            raise BadRequest(f"tune {action}: target is text: '' for the world, everyone or a "
                             "group id, or a member's guid")
        dial = args["dial"]
        if not (isinstance(dial, str) and 1 <= len(dial) <= 32 and set(dial) <= _DIAL_CHARS):
            raise BadRequest(f"tune {action}: dial is a dial's name")
        v = args["value"]
        if v is not None and not (type(v) is int and -10 <= v <= 10):
            raise BadRequest(f"tune {action}: value is a whole number from -10 to 10, or null")
    if action == "set" and type(args["previewed"]) is not bool:
        raise BadRequest("tune set: previewed is true or false")
    if action == "undo" and not _count(args["change"], 1):
        raise BadRequest("tune undo: change is a change's number")
    if action == "revert" and not _count(args["to"], 0):
        raise BadRequest("tune revert: to is a change's number (0: before any)")
    if action in ("group", "retire"):
        gid = args["id"]
        if not (_count(gid, 1) or (action == "group" and gid is None)):
            raise BadRequest(f"tune {action}: id is a group's number"
                             + (", or null for a new one" if action == "group" else ""))
    if action == "group":
        if not _plain(args["name"], 40):
            raise BadRequest("tune group: name is at most 40 printable characters")
        if not _where(args["where"]):
            raise BadRequest("tune group: where is fields mapped to lists of values")
    return {k: args[k] for k in sorted(shape, key=["action", "scope", "target", "dial", "value",
                                                     "previewed", "change", "to", "id", "name",
                                                     "where"].index)}


def selfie_args(args) -> dict:
    """A photo action's arguments, exactly (SELFIE_SHAPES), in tune_args' style: guid a
    member's guid (1 below 2**32), set a set's number (1 below 2**31), index a photo of the set
    (0-3), pick a change's number (from 1); whether they name a cast member's ready set is the
    mind's selfie service's to say. BadRequest otherwise."""
    if not isinstance(args, dict) or args.get("action") not in SELFIE_ACTIONS:
        raise BadRequest("selfie: an action, one of " + ", ".join(SELFIE_ACTIONS))
    action = args["action"]
    shape = SELFIE_SHAPES[action]
    if action == "vary" and set(args) == shape | {"guids"}:
        shape = shape | {"guids"}
    if set(args) != shape:
        if shape == {"action"}:
            raise BadRequest(f"selfie {action}: takes no arguments")
        raise BadRequest(f"selfie {action}: exactly " + ", ".join(sorted(shape - {"action"})))
    if "guid" in shape and not _count(args["guid"], 1):
        raise BadRequest(f"selfie {action}: guid is a member's guid")
    if action == "pick":
        if not (type(args["set"]) is int and 1 <= args["set"] < 1 << 31):
            raise BadRequest("selfie pick: set is a set's number")
        if not (type(args["index"]) is int and 0 <= args["index"] <= 3):
            raise BadRequest("selfie pick: index is a photo's place in its set, 0-3")
    if action == "undo" and not (type(args["pick"]) is int and 1 <= args["pick"] < 1 << 63):
        raise BadRequest("selfie undo: pick is a change's number")
    if action == "vary" and type(args["go"]) is not bool:
        raise BadRequest("selfie vary: go is true or false")
    if "guids" in shape and not (isinstance(args["guids"], list) and 1 <= len(args["guids"]) <= 256
                                 and all(_count(g, 1) for g in args["guids"])):
        raise BadRequest("selfie vary: guids is a list of 1-256 members' guids")
    return {k: args[k] for k in ("action", "guid", "set", "index", "pick", "go", "guids")
            if k in shape}


def say_args(args) -> dict:
    """A say action's arguments, exactly: {"channel", "text"}, plus "to" (a member's guid) for a
    whisper only; text is at most MAX_SAY_CHARS characters that clean to a line the game takes
    (owner_say.text_verdict). The cleaned arguments, or BadRequest with the sentence the console
    shows."""
    from leeroy_mind.owner_say import WORDS, text_verdict
    if not isinstance(args, dict) or args.get("channel") not in SAY_CHANNELS:
        raise BadRequest("A line goes to guild, officer, group or whisper.")
    channel = args["channel"]
    whisper = channel == "whisper"
    if set(args) != ({"channel", "text", "to"} if whisper else {"channel", "text"}):
        raise BadRequest("A whisper takes exactly channel, text and to." if whisper
                         else f"A {channel} line takes exactly channel and text.")
    text = args["text"]
    if not isinstance(text, str):
        raise BadRequest("A line is text.")
    if len(text) > MAX_SAY_CHARS:
        raise BadRequest(WORDS["too_long"])
    verdict, cleaned = text_verdict(text)
    if verdict != "ok":
        raise BadRequest(WORDS[verdict])
    if not whisper:
        return {"channel": channel, "text": cleaned}
    if not _count(args["to"], 1):
        raise BadRequest("A whisper goes to a member's guid.")
    return {"channel": channel, "text": cleaned, "to": args["to"]}


def _row_id(v) -> bool:
    return type(v) is int and 1 <= v < 1 << 63


def board_args(args) -> dict:
    """A board action's arguments, exactly (BOARD_SHAPES): kind "post" or "letter", to (the post
    or letter he answers) and id (a reply) row numbers from 1 below 2**63, never a boolean; text
    a string of at most board.RAW_MAX characters that encodes as UTF-8 and cleans to a reply its
    kind may hold (board.text_problem). The arguments with the cleaned text, or BadRequest with
    the sentence the console shows."""
    from leeroy_mind.board import KINDS, text_problem
    if not isinstance(args, dict) or args.get("action") not in BOARD_ACTIONS:
        raise BadRequest("board: an action, one of " + ", ".join(BOARD_ACTIONS))
    action = args["action"]
    shape = BOARD_SHAPES[action]
    if set(args) != shape:
        raise BadRequest(f"board {action}: exactly " + ", ".join(sorted(shape - {"action"})))
    if action == "withdraw":
        if not _row_id(args["id"]):
            raise BadRequest("board withdraw: id is a reply's number")
        return {"action": "withdraw", "id": args["id"]}
    kind, to, text = args["kind"], args["to"], args["text"]
    if not isinstance(kind, str) or kind not in KINDS:
        raise BadRequest("board reply: kind is post or letter")
    if not _row_id(to):
        raise BadRequest(f"board reply: to is the {kind}'s number")
    if not isinstance(text, str):
        raise BadRequest("board reply: text is text")
    problem, cleaned = text_problem(kind, text)
    if problem is not None:
        raise BadRequest(problem)
    return {"action": "reply", "kind": kind, "to": to, "text": cleaned}


def discord_args(args) -> dict:
    """A discord action's arguments, exactly (DISCORD_SHAPES; a post may add reply_to and
    thread): channel a layout id or dm:<guid>, message, reply_to and thread row numbers, text a
    string that cleans to a message (discord.text.clean_text), emoji one emoji, name a string
    that cleans (discord.text.clean_name) to a thread name of 1 to 60 characters. The arguments
    with the cleaned text and name, or BadRequest with the sentence the console shows."""
    from leeroy_mind.discord import layout
    from leeroy_mind.discord.desk import WORDS
    from leeroy_mind.discord.text import (MAX_THREAD_NAME, TextRefused, clean_name, clean_text,
                                          is_one_emoji)
    if not isinstance(args, dict) or args.get("action") not in DISCORD_SHAPES:
        raise BadRequest("discord: an action, one of " + ", ".join(DISCORD_SHAPES))
    action = args["action"]
    if action.startswith('group_'):
        from leeroy_mind.groups.service import arguments
        try:
            return arguments(args)
        except ValueError as error:
            raise BadRequest(str(error)) from None
    shape = DISCORD_SHAPES[action]
    if action=='post' and 'voice' in args:
        shape=shape-{'text'}
    extra = {"reply_to", "thread", "image", "video", "voice", "text"} if action == "post" else set()
    if not shape <= set(args) <= shape | extra:
        raise BadRequest(f"discord {action}: exactly " + ", ".join(sorted(shape - {"action"})))
    out = {"action": action}
    if 'image' in args:
        from leeroy_mind.photos.images import TOKEN_RE
        token = args['image']
        if not isinstance(token, str) or TOKEN_RE.fullmatch(token) is None:
            raise BadRequest('Choose the photo again: its upload token is invalid.')
        out['image'] = token
    if 'video' in args:
        from leeroy_mind.photos.images import TOKEN_RE
        token = args['video']
        if 'image' in args or not isinstance(token, str) or TOKEN_RE.fullmatch(token) is None:
            raise BadRequest('Choose the video again: its upload token is invalid.')
        out['video'] = token
    if "channel" in shape:
        ch = args["channel"]
        from leeroy_mind.groups.store import ident
        if not isinstance(ch, str) or (layout.channel(ch) is None and layout.dm_peer(ch) is None and ident(ch) is None):
            raise BadRequest(WORDS["bad_channel"])
        out["channel"] = ch
    if 'voice' in args:
        from leeroy_mind.photos.images import TOKEN_RE
        if 'image' in args or 'video' in args or layout.dm_peer(out.get('channel','')) is None or type(args['voice']) is not str or not TOKEN_RE.fullmatch(args['voice']):
            raise BadRequest('Choose one voice recording in a direct message.')
        out['voice']=args['voice']
        out['text']='(voice message)'
    for key in ("message", "reply_to", "thread"):
        if key in args:
            if not _row_id(args[key]):
                raise BadRequest(f"discord {action}: {key} is a number")
            out[key] = args[key]
    if "text" in shape:
        if not isinstance(args["text"], str):
            raise BadRequest(f"discord {action}: text is text")
        try:
            out["text"] = clean_text(args["text"])
        except TextRefused as e:
            if e.code == 'empty' and ('image' in out or 'video' in out):
                out['text'] = ''
            else:
                raise BadRequest(WORDS[e.code]) from None
    if "emoji" in shape:
        emoji = args["emoji"]
        # A registered custom shortcode passes the shape; whether the guild's own emoji are on
        # ([culture] emoji) is the console's and the mind's own check.
        if not isinstance(emoji, str) or not is_one_emoji(emoji, custom=True) or len(emoji) > 16:
            raise BadRequest(WORDS["not_emoji"])
        out["emoji"] = emoji
    if "name" in shape:
        name = args["name"]
        name = clean_name(name) if isinstance(name, str) else ""
        if not 1 <= len(name) <= MAX_THREAD_NAME:
            raise BadRequest(WORDS["bad_name"])
        out["name"] = name
    return out


def claim_check_args(args) -> dict:
    from leeroy_mind.insight_check import arguments
    try:
        return arguments(args)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None


def library_args(args) -> dict:
    """A library call's arguments: {"query"} or {"query", "k"}; the query 1-200 characters once
    its whitespace is collapsed, k 1-12 (12 when absent). The cleaned arguments."""
    from leeroy_mind.console.libraryview import K, QUERY_MAX, clean_query
    if not isinstance(args, dict) or "query" not in args or not set(args) <= {"query", "k"}:
        raise BadRequest("A library search takes query, and optionally k.")
    query = clean_query(args["query"])
    if query is None:
        raise BadRequest(f"A library question is 1 to {QUERY_MAX} characters.")
    k = args.get("k", K)
    if type(k) is not int or not 1 <= k <= K:
        raise BadRequest(f"k is 1 to {K}.")
    return {"query": query, "k": k}


def feedback_args(args):
    from leeroy_mind.signals.store import feedback_args as parse
    try:
        return parse(args)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None


def gpu_args(args):
    from .gpucontrol import arguments
    try:
        return arguments(args)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None


def gpu_run_args(args):
    """A GPU run action's arguments (gputrain.control.arguments), in its words."""
    from .gputrain.control import arguments
    try:
        return arguments(args)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None


def string_args(args):
    """A string action's arguments (godmode.intents.parse): create {member, kind, args},
    cancel {id} or list [{member}], in the console's words."""
    from leeroy_mind.godmode.intents import parse
    try:
        return parse(args)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None


def raidlead_args(args) -> dict:
    """The raid lead's arguments, exactly: {"action": "set", "guid": a member's guid} names who
    calls his group's raid (his own guid: he does); {"action": "clear"} hands it back to the
    guild's pick. BadRequest otherwise."""
    if not isinstance(args, dict) or args.get("action") not in ("set", "clear"):
        raise BadRequest("raidlead: an action, set or clear")
    if args["action"] == "clear":
        if set(args) != {"action"}:
            raise BadRequest("raidlead clear: takes no arguments")
        return {"action": "clear"}
    if set(args) != {"action", "guid"} or type(args["guid"]) is not int or not 0 < args["guid"] < 1 << 32:
        raise BadRequest("raidlead set: exactly a guid")
    return {"action": "set", "guid": args["guid"]}


LOOKS_SHAPES = {"set": {"action", "guid", "weight_kg", "bust"}, "undo": {"action", "ledger"}}
# set's own extras: one left out stays as stored (her shapes, then his hair, wardrobe, makeup
# and accessories: personas.schema.OWNER_STYLE)
LOOKS_OPTIONAL = ("glutes", "waist", "hips", "owner_hair_colour", "owner_hair_length",
                  "owner_hair_style", "wardrobe", "palette", "makeup", "glasses", "jewellery",
                  "tattoos", "piercings")


def looks_args(args) -> dict:
    """His weight and figure edit (personas.looks_edit), exactly: {"action": "set", "guid", a
    member's guid, "weight_kg", a whole number of kg in the schema's range, "bust", one of
    schema.BUSTS or null, and any of "glutes", "waist", "hips", each one of its schema values or
    null} or {"action": "undo", "ledger": a persona ledger row's id}; whether they name a cast
    member with looks is the mind's to say. BadRequest otherwise."""
    from leeroy_mind.personas.looks_edit import LooksError, check
    if not isinstance(args, dict) or args.get("action") not in LOOKS_SHAPES:
        raise BadRequest("looks: an action, set or undo")
    action = args["action"]
    shape = LOOKS_SHAPES[action]
    extras = set(args) - shape
    if not shape <= set(args) or (action == "undo" and extras) \
            or not extras <= set(LOOKS_OPTIONAL):
        raise BadRequest(f"looks {action}: exactly " + ", ".join(sorted(shape - {"action"}))
                         + (" (and any of " + ", ".join(LOOKS_OPTIONAL) + ")"
                            if action == "set" else ""))
    if action == "undo":
        if not (type(args["ledger"]) is int and 1 <= args["ledger"] < 1 << 63):
            raise BadRequest("looks undo: ledger is a ledger row's number")
        return {"action": "undo", "ledger": args["ledger"]}
    if not _count(args["guid"], 1):
        raise BadRequest("looks set: guid is a member's guid")
    try:
        check(args["weight_kg"], args["bust"], **{k: args[k] for k in extras})
    except LooksError as e:
        raise BadRequest(str(e)) from None
    return {"action": "set", "guid": args["guid"], "weight_kg": args["weight_kg"],
            "bust": args["bust"], **{k: args[k] for k in LOOKS_OPTIONAL if k in extras}}


def learn_args(args):
    from leeroy_mind.learn.control import arguments
    try:
        return arguments(args)
    except ValueError as exc:
        raise BadRequest(str(exc)) from None


DECISION_SHAPES = {"vote": {"action", "poll", "option"}, "overrule": {"action", "id"}}


def decision_args(args) -> dict:
    """His decision action: {"action": "vote", "poll", "option"} (a poll id and one of its option
    codes) or {"action": "overrule", "id"} (a decision id)."""
    from leeroy_mind.decisions.ledger import CODE
    if (not isinstance(args, dict) or args.get("action") not in DECISION_SHAPES
            or set(args) != DECISION_SHAPES[args["action"]]):
        raise BadRequest("A decision action is vote {poll, option} or overrule {id}.")
    for key in ("poll", "id"):
        if key in args and (type(args[key]) is not int or not 1 <= args[key] < 2**63):
            raise BadRequest(f"{key} is a positive whole number.")
    if "option" in args and (not isinstance(args["option"], str) or not CODE.fullmatch(args["option"])):
        raise BadRequest("option is one of the poll's option codes.")
    return dict(args)


def parse_request(line: bytes, key: str) -> tuple[str, dict | None]:
    """(op, args) from one request line; Forbidden for a wrong key, BadRequest otherwise."""
    op, args, _ = parse_call(line, key)
    return op, args


def parse_call(line: bytes, key: str) -> tuple[str, dict | None, str | None]:
    """(op, args, by) from one request line: `by` names who asked, only on a gpu_run request
    ("console" or "cli": a go records it), else None. Forbidden for a wrong key, BadRequest
    otherwise."""
    if not line.endswith(b"\n") or len(line) > MAX_LINE:
        raise BadRequest("bad request")
    try:
        value = decode_body(line)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise BadRequest("bad request: not a JSON line") from None
    if not isinstance(value, dict) or not {"v", "key", "op"} <= set(value) <= {
            "v", "key", "op", "args", "by"}:
        raise BadRequest("bad request: exactly v, key, op (and args for a raid, tune, selfie, "
                         "say, board, discord, library, ops, claim_check, feedback, learn, gpu, "
                         "gpu_run, decision, string, raidlead or looks action; by for gpu_run)")
    given = value["key"]
    if not isinstance(given, str) or not secrets.compare_digest(
            given.encode("utf-8", "surrogatepass"), key.encode("ascii")):
        raise Forbidden("forbidden")
    if type(value["v"]) is not int or value["v"] != VERSION:
        raise BadRequest(f"bad request: v is {VERSION}")
    op = value["op"]
    if op not in OPS:
        raise BadRequest("bad request: op is one of " + ", ".join(OPS))
    by = value.get("by")
    if "by" in value and (op != "gpu_run" or by not in BY):
        raise BadRequest("bad request: by is console or cli, and only on gpu_run")
    from .opscontrol import arguments as ops_args
    parse_args = {"ops": ops_args, "raid": raid_args, "tune": tune_args, "selfie": selfie_args,
                  "say": say_args, "board": board_args, "discord": discord_args,
                  "library": library_args, "claim_check": claim_check_args,
                  "feedback": feedback_args, "learn": learn_args, "gpu": gpu_args,
                  "gpu_run": gpu_run_args, "decision": decision_args, "string": string_args,
                  "raidlead": raidlead_args, "looks": looks_args}.get(op)
    if parse_args is None:
        if "args" in value:
            raise BadRequest(f"bad request: {op} takes no args")
        return op, None, by
    if "args" not in value:
        raise BadRequest(f"bad request: {op} needs args")
    return op, parse_args(value["args"]), by


def refusal(error: BadRequest) -> dict:
    """The endpoint's answer to a request parse_request refused."""
    return {"ok": False, "error": "forbidden" if isinstance(error, Forbidden) else str(error)}


def world_status(app) -> dict | None:
    """The game server as the last hello and the world view tell it; None before a hello, and
    {"connected": False} while the bridge is down after one (the world view is then stale: his
    game state is unknown)."""
    hello = getattr(app, "hello", None)
    if hello is None:
        return None
    if not app.bridge.connected:
        return {"connected": False}
    world = app.world
    return {"connected": True, "server": hello.server,
            "version": hello.version, "hello_at": hello.ts / 1000,
            "cast": len(world.cast_guids()), "cast_online": len(world.online),
            "human_online": bool(world.human_online)}


def encode(value) -> bytes:
    return (json.dumps(value, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
            + "\n").encode("ascii")


def request_line(key: str, op: str, args: dict | None = None, *, by: str | None = None) -> bytes:
    """The line request() sends; `by` (gpu_run only) names who asks."""
    body = {"v": VERSION, "key": key, "op": op}
    if args is not None:
        body["args"] = args
    if by is not None:
        body["by"] = by
    return encode(body)


def request(port: int, key: str, op: str, args: dict | None = None, *,
            timeout: float = 5.0, by: str | None = None) -> dict:
    """One request to the endpoint on 127.0.0.1:port and its answer (a dict with a boolean ok).
    OSError when it cannot be reached, ValueError when the answer is not one."""
    line = request_line(key, op, args, by=by)
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as conn:
        conn.sendall(line)
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(8192)
            if not chunk:
                break
            data += chunk
            if len(data) > MAX_REPLY:
                raise ValueError("the endpoint's answer is too long")
    return decode_reply(data)


def decode_reply(data: bytes) -> dict:
    """The answer line request() read, as a dict with a boolean ok; ValueError when it is not
    one (too long, not JSON, no ok)."""
    if len(data) > MAX_REPLY:
        raise ValueError("the endpoint's answer is too long")
    try:
        reply = json.loads(data.decode("ascii"), parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError):
        raise ValueError("the endpoint's answer is not JSON") from None
    if not isinstance(reply, dict) or type(reply.get("ok")) is not bool:
        raise ValueError("the endpoint's answer has no ok")
    return reply


# -- the server ----------------------------------------------------------------------------------

class ControlEndpoint:
    """Served as one of the app's background tasks (attach_control): the mind's shutdown
    cancels it first, which closes the socket and removes control.json."""

    def __init__(self, app, cfg: ControlCfg, *, key: str | None = None,
                 read_s: float = READ_S, raid_s: float = RAID_S, say_s: float = SAY_S,
                 bank_s: float = BANK_READ_S, library_s: float = LIBRARY_READ_S, clock=time.monotonic):
        self.app, self.cfg = app, cfg
        self.key = key or secrets.token_urlsafe(32)
        self.path = Path(app.data_dir) / KEY_FILE
        self.read_s, self.raid_s, self.say_s = read_s, raid_s, say_s
        self.port: int | None = None
        self.listening = asyncio.Event()
        self._connections = 0
        self._raid = asyncio.Lock()
        self._tune = asyncio.Lock()  # one tuning change at a time
        self._preview = asyncio.Lock()  # one preview at a time
        self._selfie = asyncio.Lock()  # one photo change at a time, until its files are written
        self._say = asyncio.Lock()  # one line of his in flight
        self._board = asyncio.Lock()  # one Board reply or withdrawal at a time
        self._discord = asyncio.Lock()  # one Discord action of his at a time
        self._decision = asyncio.Lock()  # one vote or overrule of his at a time
        self._library = asyncio.Lock()  # one library search in flight
        self._claim_check = asyncio.Lock()  # one ephemeral read in flight
        self._string = asyncio.Lock()  # one string (godmode intent) change at a time
        self.bank_s, self._clock = bank_s, clock
        self.library_s = library_s
        from .opscontrol import OpsControl
        self.ops = OpsControl(self)
        self._bank_task: asyncio.Future | None = None  # the read in flight, shared by askers
        self._bank_cache: tuple[float, dict] | None = None
        self._kit_tasks: dict[int, asyncio.Future] = {}
        self._kit_cache: dict[int, tuple[float, dict]] = {}
        self._refusal_logs = {}  # fixed reason codes only, never request text or keys

    async def serve(self) -> None:
        from leeroy_mind.console.httpd import listen_socket
        sock = listen_socket("127.0.0.1", self.cfg.port)
        try:
            server = await asyncio.start_server(self._connection, sock=sock, limit=MAX_LINE)
        except BaseException:
            sock.close()
            raise
        try:
            self.port = sock.getsockname()[1]
            await asyncio.to_thread(write_key_file, self.path, {
                "v": VERSION, "pid": os.getpid(), "port": self.port, "key": self.key})
            log_event("control_listening", port=self.port)
            self.listening.set()
            await asyncio.Event().wait()  # until the shutdown cancels it
        finally:
            server.close()
            await self.ops.close()
            self._remove_key_file()
            with suppress(Exception):
                await asyncio.wait_for(server.wait_closed(), 2)

    def _remove_key_file(self) -> None:
        for _ in range(10):  # a console reading it at that moment holds it open briefly
            if (read_key_file(self.path) or {}).get("key") != self.key:
                return
            try:
                self.path.unlink()
                return
            except PermissionError:
                time.sleep(.02)
            except OSError:
                return

    async def _connection(self, reader: asyncio.StreamReader,
                          writer: asyncio.StreamWriter) -> None:
        if self._connections >= MAX_CONNECTIONS:
            writer.close()
            return
        self._connections += 1
        after = None
        try:
            try:
                line = await asyncio.wait_for(reader.readuntil(b"\n"), self.read_s)
            except (asyncio.LimitOverrunError, asyncio.IncompleteReadError, TimeoutError,
                    ConnectionError, OSError):
                reply = {"ok": False, "error": "bad request"}
            else:
                try:
                    reply, after = await self._answer(line)
                except Exception as e:  # its text can carry game data: the class only
                    log_event("control_failed", level=logging.WARNING, error=type(e).__name__)
                    reply = {"ok": False, "error": f"internal error ({type(e).__name__})"}
            writer.write(encode(reply))
            await asyncio.wait_for(writer.drain(), self.read_s)
        except (ConnectionError, OSError, TimeoutError):
            pass
        finally:
            self._connections -= 1
            writer.close()
            with suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), 2)
        if after is not None:
            after()

    async def _answer(self, line: bytes):
        try:
            op, args, by = parse_call(line, self.key)
        except BadRequest as e:
            self._refused("key" if isinstance(e, Forbidden) else "format")
            return refusal(e), None
        if op == "status":
            gpu = getattr(self.app, 'gpu', None)
            if gpu is not None and gpu.paused:
                gpu.refresh_status()
            return self.status(), None
        if op == 'gpu':
            if not self.cfg.enabled or self.app.stopping:
                return {'ok': False, 'error': 'mind_unavailable',
                        'message': 'GPU control is unavailable while the mind is stopping or control is disabled.'}, None
            return await self.app.gpu.action(args), None
        if op == 'gpu_run':
            runs = getattr(self.app, 'gpu_runs', None)
            if not self.cfg.enabled or self.app.stopping or runs is None:
                return {'ok': False, 'error': 'mind_unavailable',
                        'message': 'GPU runs are unavailable while the mind is stopping or control is disabled.'}, None
            reply = await runs.action(args, by=by or 'console')
            log_event("control_request", op=op, action=args["action"],
                      outcome="ok" if reply["ok"] else "refused")
            return reply, None
        if op == "ops":
            return await self.ops.answer(args), None
        if self.ops.busy and op not in {"stop", "bank", "library", "kit"}:
            return {"ok": False, "error": "An Ops action is still running."}, None
        if op == "stop":
            already = self.app.stopping
            log_event("control_stop_requested", already=already)
            return {"ok": True, "stopping": True}, (None if already else self.app.request_stop)
        if op == "say":
            reply = await self.say(args)
            log_event("control_request", op=op, channel=args["channel"],
                      outcome="ok" if reply["ok"] else "refused")
            return reply, None
        if op in {"bank", "kit"}:
            reply = await (self.bank() if op == "bank" else self.kit())
            log_event("control_request", op=op, outcome="ok" if reply["ok"] else "refused")
            return reply, None
        if op in ("library", "claim_check"):
            reply = await (self.library(args) if op == "library" else self.claim_check(args))
            log_event("control_request", op=op, outcome="ok" if reply["ok"] else "refused")
            return reply, None
        if op == "feedback":
            reply = await self.feedback(args)
            log_event("control_request", op=op, line=args["line_id"],
                      outcome="ok" if reply["ok"] else "refused")
            return reply, None
        if op == "learn":
            reply = await self.learn(args)
            log_event("control_request", op=op, action=args["action"],
                      outcome="ok" if reply["ok"] else "refused")
            return reply, None
        reply = await {"raid": self.raid, "tune": self.tune, "selfie": self.selfie,
                       "board": self.board, "discord": self.discord, "decision": self.decision,
                       "string": self.string, "raidlead": self.raidlead,
                       "looks": self.looks}[op](args)
        log_event("control_request", op=op, action=args["action"],
                  outcome="ok" if reply["ok"] else "refused")
        return reply, None

    def _refused(self, reason):
        now = self._clock()
        since, suppressed = self._refusal_logs.get(reason, (float("-inf"), 0))
        if now < since + REFUSAL_LOG_S:
            self._refusal_logs[reason] = (since, min(suppressed + 1, 2**31 - 1))
            return
        log_event("control_refused", level=logging.WARNING if reason == "key" else logging.INFO,
                  reason=reason, **({"suppressed": suppressed} if suppressed else {}))
        self._refusal_logs[reason] = (now, 0)

    def status(self) -> dict:
        guild = getattr(self.app, "guild", None)
        raid = None
        if guild is not None and not self.app.stopping:
            try:
                raid = guild.console_status()
            except Exception as e:
                log_event("control_status_failed", level=logging.WARNING, error=type(e).__name__)
        try:
            world = world_status(self.app)
        except Exception as e:
            log_event("control_status_failed", level=logging.WARNING, error=type(e).__name__)
            world = None
        return {"ok": True, "v": VERSION, "pid": os.getpid(), "stopping": self.app.stopping,
                "raid": raid, **self._health(), "world": world, "typing": self._typing(),
                **({"raid_lead": self._raid_lead()} if getattr(self.app, "raidlead", None) is not None else {}),
                "gpu": self.app.gpu.snapshot() if getattr(self.app, "gpu", None) is not None else None,
                **({"selfie_render": self._selfie_render()}
                   if getattr(self.app, "selfie_manual", None) is not None else {}),
                # features a bad optional mind.toml table (or a failed attach) turned off at the start
                "disabled_features": features.report(getattr(self.app, "disabled_features", {}))}

    def _selfie_render(self) -> dict | None:
        """His Render selfies run (selfies.manual.ManualRender.snapshot), or None while selfies
        are off in this mind."""
        manual = getattr(self.app, "selfie_manual", None)
        if manual is None or self.app.stopping:
            return None
        try:
            return manual.snapshot()
        except Exception as e:
            log_event("control_status_failed", level=logging.WARNING, error=type(e).__name__)
            return None

    def _raid_lead(self) -> dict | None:
        """The raid lead's state for the console's picker (raidlead.service.console_status), or
        None while it is off."""
        raidlead = getattr(self.app, "raidlead", None)
        if raidlead is None or self.app.stopping:
            return None
        try:
            return raidlead.console_status()
        except Exception as e:
            log_event("control_status_failed", level=logging.WARNING, error=type(e).__name__)
            return None

    async def raidlead(self, args: dict) -> dict:
        raidlead = getattr(self.app, "raidlead", None)
        if not self.cfg.enabled or self.app.stopping:
            return {"ok": False, "error": "Control is off or the mind is stopping."}
        if raidlead is None:
            return {"ok": False, "error": "The raid lead is off ([raidlead] enabled in mind.toml)."}
        if self._raid.locked():
            return {"ok": False, "error": "another raid action is still running"}
        async with self._raid:
            try:
                return await asyncio.wait_for(raidlead.console_action(args), self.raid_s)
            except TimeoutError:
                return {"ok": False, "error": "the raid lead is still waiting on the game; check "
                                              "the raid tab before trying again"}

    def _typing(self) -> list:
        """Who is typing, for Comms' dots: the talk engine's turns being composed or typed
        (Pipeline.typing_now: ids, names, the place and when, never text); [] without one."""
        engine = getattr(self.app, "engine", None)
        if engine is None or self.app.stopping:
            return []
        try:
            return engine.typing_now()
        except Exception as e:
            log_event("control_status_failed", level=logging.WARNING, error=type(e).__name__)
            return []

    def _health(self) -> dict:
        """For the health check: bridge_connected (the bridge connection is open and has had
        its hello), cast (the cast members in the bridge's last snapshot) and schema_version
        (mind.db's user_version). Each is None when this app cannot tell."""
        def read(get):
            try:
                return get()
            except Exception:
                return None
        app = self.app
        return {"bridge_connected": read(lambda: bool(app.bridge.greeted)),
                "cast": read(lambda: len(app.world.cast_guids())),
                "schema_version": read(lambda: int(app.store.conn.execute(
                    "PRAGMA user_version").fetchone()[0]))}

    async def raid(self, args: dict) -> dict:
        from leeroy_mind.guild.raid_night import ConsoleRefused
        guild = getattr(self.app, "guild", None)
        if self.app.stopping:
            return {"ok": False, "error": "the mind is stopping"}
        if guild is None:
            return {"ok": False, "error": "guild life is not running in this mind"}
        if self._raid.locked():
            return {"ok": False, "error": "another raid action is still running"}
        await self._raid.acquire()
        # Never cancelled from here: an action waiting on the game's answer runs to its end
        # (and holds the next one off) even when the console has been answered meanwhile
        task = asyncio.ensure_future(guild.console_action(args))

        def finished(t):
            self._raid.release()
            if not t.cancelled():
                t.exception()  # retrieved: an answered caller may no longer be waiting
        task.add_done_callback(finished)
        done, _ = await asyncio.wait({task}, timeout=self.raid_s)
        if task not in done:
            return {"ok": False, "error": "the raid action is still waiting on the game; check "
                                          "the raid's state before trying again"}
        try:
            return {"ok": True, "message": task.result()}
        except ConsoleRefused as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # its text can carry game data
            log_event("control_raid_failed", level=logging.WARNING, action=args["action"],
                      error=type(e).__name__)
            return {"ok": False, "error": f"the raid action failed ({type(e).__name__})"}


    async def feedback(self, args: dict) -> dict:
        signals = getattr(self.app, "signals", None)
        if not self.cfg.enabled or self.app.stopping:
            return {"ok": False, "error": "Control is off or the mind is stopping."}
        if signals is None:
            return {"ok": False, "error": "Signal capture is disabled."}
        return await signals.feedback(args)

    async def learn(self, args: dict) -> dict:
        from leeroy_mind.learn.control import change
        if not self.cfg.enabled or self.app.stopping:
            return {"ok": False, "error": "Control is off or the mind is stopping."}
        try:
            return change(self.app.store, args, now=self.app.clock.now())
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log_event("control_learn_failed", error=type(exc).__name__)
            return {"ok": False, "error": "This database could not save the learning change."}

    async def tune(self, args: dict) -> dict:
        """The owner's dials (leeroy_mind.tuning.service): writes one at a time, previews one
        at a time and bounded by PREVIEW_S; status at any time."""
        service = getattr(self.app, "tuning", None)
        if self.app.stopping:
            return {"ok": False, "error": "the mind is stopping"}
        if service is None:
            return {"ok": False, "error": "tuning is not running in this mind"}
        action = args["action"]
        if action == "status" or (action in ("nudge", "edit") and args["verb"] == "list"):
            return await service.handle(args)
        if action == "edit" and args["verb"] == "preview":
            return await service.handle(args)  # a dry run: the checks only, no model
        if action == "preview" or (action == "nudge" and args["verb"] == "preview"):
            if self._preview.locked():
                return {"ok": False, "error": "another preview is still running"}
            async with self._preview:
                try:
                    return await asyncio.wait_for(service.handle(args), PREVIEW_S)
                except TimeoutError:
                    return {"ok": False, "error": "The guild is talking a lot right now and the "
                                                  "preview timed out. Try again in a moment."}
        if self._tune.locked():
            return {"ok": False, "error": "another tuning change is still being written"}
        async with self._tune:
            return await service.handle(args)

    async def selfie(self, args: dict) -> dict:
        """Profile photos (leeroy_mind.selfies.service): status at any time; a pick, undo or
        "4 more" one at a time, the lock held through the whole change, its files written off
        the loop included, with no timeout (a cancelled wait would free the lock while those
        files are still being written). Pick, undo and more answers carry the member's guid."""
        service = getattr(self.app, "selfies", None)
        if self.app.stopping:
            return {"ok": False, "error": "the mind is stopping"}
        if service is None:
            return {"ok": False, "error": "photos are not running in this mind"}
        if args["action"] == "status":
            return await service.handle(args)
        manual = getattr(self.app, "selfie_manual", None)
        if args["action"] in ("render", "render_stop"):
            if manual is None:
                return {"ok": False, "error": "off",
                        "message": "Selfies are off ([selfies] enabled in mind.toml)."}
            if args["action"] == "render" and self._selfie.locked():
                return {"ok": False, "error": "busy",
                        "message": "Another photo change is still being written."}
            return await manual.action(args["action"])
        if self._selfie.locked():
            return {"ok": False, "error": "another photo change is still being written"}
        async with self._selfie:
            try:
                return await service.handle(args)
            finally:
                if manual is not None:
                    manual.invalidate()  # the Render selfies count reads the change

    async def looks(self, args: dict) -> dict:
        """His weight and bust edits (personas.looks_edit.LooksService): a set or undo one at a
        time, under the photo changes' lock (each queues a fresh profile set). Logs carry the
        action, ids and outcome."""
        if self.app.stopping:
            return {"ok": False, "error": "the mind is stopping"}
        if getattr(self.app, "selfies", None) is None:
            return {"ok": False, "error": "photos are not running in this mind"}
        if self._selfie.locked():
            return {"ok": False, "error": "another photo change is still being written"}
        async with self._selfie:
            from leeroy_mind.personas.looks_edit import LooksService
            manual = getattr(self.app, "selfie_manual", None)
            if manual is not None:
                manual.invalidate()  # a looks edit queues a set: the count reads it
            try:
                return await LooksService(self.app).handle(args)
            except Exception as e:
                log_event("control_looks_failed", level=logging.WARNING, action=args["action"],
                          error=type(e).__name__)
                return {"ok": False, "error": f"The looks could not be saved ({type(e).__name__})."}

    async def bank(self) -> dict:
        """The guild bank, read through guild life's armory in a worker thread. Askers share
        the read in flight; one that runs past bank_s is answered, and the read goes on and
        fills the cache. Errors are words, never the database's text (it can hold a secret)."""
        guild = getattr(self.app, "guild", None)
        if self.app.stopping:
            return {"ok": False, "error": "the mind is stopping"}
        if guild is None:
            return {"ok": False, "error": "Guild life is not running in this mind."}
        cached = self._bank_cache
        if cached is not None and self._clock() - cached[0] < BANK_CACHE_S:
            return cached[1]
        task = self._bank_task
        if task is None or task.done():
            try:
                guild_id = int(self.app.store.get_meta("guild_id") or 0)
            except (TypeError, ValueError):
                guild_id = 0
            if not 0 < guild_id <= 0xFFFFFFFF:
                return {"ok": False, "error": "The mind doesn't know the guild yet "
                                              "(no game hello since it started)."}
            armory = getattr(guild, "armory", None)
            if armory is None or not getattr(armory, "available", True):
                return {"ok": False, "error": "The mind can't read the game database "
                                              "(worldserver.conf or mysql.exe not found)."}
            task = self._bank_task = asyncio.ensure_future(self._read_bank(armory, guild_id))
        done, _ = await asyncio.wait({task}, timeout=self.bank_s)
        if task not in done:
            return {"ok": False, "error": "The game database is slow to answer. "
                                          "Try again in a moment."}
        return task.result()

    async def _read_bank(self, armory, guild_id: int) -> dict:
        try:
            bank = await asyncio.to_thread(armory.bank, guild_id)
        except Exception as e:  # its text can carry credentials or game data: the class only
            log_event("control_bank_failed", level=logging.WARNING, error=type(e).__name__)
            if not getattr(armory, "available", True) or (
                    type(e).__name__ == "RosterError"
                    and str(e).startswith(("mysql did not run", "guild armory unavailable"))):
                return {"ok": False, "error": "The mind can't read the game database "
                                              "(worldserver.conf or mysql.exe not found)."}
            return {"ok": False, "error": f"The game database didn't answer ({type(e).__name__})."}
        reply = {"ok": True, "read_at": round(time.time(), 3), "guild": guild_id, **bank}
        self._bank_cache = (self._clock(), reply)
        return reply

    async def claim_check(self, args: dict) -> dict:
        from leeroy_mind.insight_check import run
        return await run(self.app, args, self._claim_check, timeout=self.library_s)

    async def kit(self) -> dict:
        if self.app.stopping:
            return {'ok':False,'why':'mind_stopping','error':'The mind is stopping.'}
        guid = getattr(self.app,'human_guid',0)
        if type(guid) is not int or not 0 < guid <= 0xFFFFFFFF:
            return {'ok':False,'why':'no_character','error':'Your character could not be found.'}
        now = self._clock()
        self._kit_cache = {g:reply for g,reply in self._kit_cache.items() if 0 <= now-reply[0] < KIT_CACHE_S}
        self._kit_tasks = {g:task for g,task in self._kit_tasks.items() if not task.done()}
        cached = self._kit_cache.get(guid)
        if cached is not None and now-cached[0] < KIT_FRESH_S:
            return cached[1]
        task = self._kit_tasks.get(guid)
        if task is None:
            armory = getattr(getattr(self.app,'guild',None),'armory',None)
            if armory is None or not getattr(armory,'available',True):
                return cached[1] if cached else {'ok':False,'why':'no_armory','error':'The mind cannot read the game database.'}
            task = self._kit_tasks[guid] = asyncio.ensure_future(self._read_kit(armory,guid))
        if cached is not None:
            return cached[1]
        done,_ = await asyncio.wait({task},timeout=self.bank_s)
        current = getattr(self.app,'human_guid',0)
        if type(current) is not int or current != guid:
            return {'ok':False,'why':'read_failed','error':'Your character changed during this read. Try again.'}
        return task.result() if task in done else {'ok':False,'why':'slow','error':'The game database is slow to answer.'}

    async def _read_kit(self, armory, guid) -> dict:
        from .guild.kitread import kit_view
        try:
            counts = await asyncio.to_thread(armory.kit,guid)
            if counts is None:
                return {'ok':False,'why':'no_character','error':'Your character could not be found.'}
            view = await asyncio.to_thread(kit_view,counts,library=self.app.data_dir/'library.db')
        except Exception:
            log_event('control_kit_failed',level=logging.WARNING,error='read_failed')
            return {'ok':False,'why':'read_failed','error':'The game database could not be read.'}
        reply = {'ok':True,'read_at':round(time.time(),3),**view}
        self._kit_cache[guid] = (self._clock(),reply)
        return reply

    async def library(self, args: dict) -> dict:
        """The mind's semantic search over library.db. Read-only and cheap, but it uses the
        embedding model, so it only asks for one Ollama already holds (GET /api/ps): it never
        loads a model, and uses no chat model. Errors are words; the query is never logged."""
        from leeroy_mind.console.libraryview import hit
        from leeroy_mind.library.search_worker import EmbedFailed, SearchBusy, SearchClosed
        from leeroy_mind.llm.client import LLMError
        from leeroy_mind.nightly.gpu import norm
        if self.app.stopping:
            return {"ok": False, "error": "the mind is stopping"}
        worker = getattr(self.app, "library_search", None)
        library = getattr(self.app, "library", None)
        if worker is None or library is None:
            return {"ok": False, "error": "The mind has no library open (library.db is missing "
                                          "or unreadable)."}
        if self._library.locked():
            return {"ok": False, "error": "Another library search is running."}
        async with self._library:
            model = self.app.cfg.models.embedding
            arbiter = getattr(self.app, "arbiter", None)
            if arbiter is None:
                return {"ok": False, "error": "The mind can't tell whether the embedding model "
                                              "is loaded."}
            try:
                loaded = {norm(n) for n in await arbiter.admin.loaded_models()}
            except (LLMError, OSError):
                return {"ok": False, "error": "Ollama didn't say which models are loaded."}
            if norm(model) not in loaded:
                return {"ok": False, "error": "The embedding model is not loaded right now, so "
                                              "the mind can't search deeper."}
            if not library._has_vectors() or library.get_meta("embed_model") not in (None, model):
                return {"ok": False, "error": "The library has no embeddings for this model "
                                              "yet, so there is no deeper search."}
            try:
                chunks = await worker.search(args["query"], args["k"], llm=self.app.scheduler,
                                             timeout=self.library_s, require_vector=True)
            except TimeoutError:
                return {"ok": False, "error": "The embedding model is slow to answer. Try again "
                                              "in a moment."}
            except SearchBusy:
                return {"ok": False, "error": "Another library search is running."}
            except EmbedFailed:  # no vector was used: these would be text hits, not a deeper search
                return {"ok": False, "error": "The mind couldn't run a deeper search just now."}
            except SearchClosed:
                return {"ok": False, "error": "The library is closing."}
            except Exception as e:  # never its text: it could carry the question
                log_event("control_library_failed", level=logging.WARNING, error=type(e).__name__)
                return {"ok": False, "error": f"The library search failed ({type(e).__name__})."}
        hits = [hit(c) for c in chunks]
        reply = {"ok": True, "hits": hits}
        while hits and len(encode(reply)) > MAX_REPLY - 1024:  # ascii escapes can swell a reply
            hits.pop()
        return reply

    async def say(self, args: dict) -> dict:
        """His line (leeroy_mind.owner_say): one at a time, answered within say_s. Never
        cancelled from here: a line still waiting on the game holds the next off until the
        game (or the bridge's own ack wait) answers, so two are never in flight."""
        from leeroy_mind.owner_say import NO_ANSWER, STOPPING
        speech = getattr(self.app, "speech", None)
        if self.app.stopping:
            return {"ok": False, "error": STOPPING}
        if speech is None:
            return {"ok": False, "error": "Replies are not running in this mind."}
        if self._say.locked():
            return {"ok": False, "error": "Another line is still being sent."}
        await self._say.acquire()
        task = asyncio.ensure_future(speech.handle(args))

        def finished(t):
            self._say.release()
            if not t.cancelled():
                t.exception()  # retrieved: an answered caller may no longer be waiting
        task.add_done_callback(finished)
        done, _ = await asyncio.wait({task}, timeout=self.say_s)
        if task not in done:
            return {"ok": False, "error": NO_ANSWER}
        try:
            return task.result()
        except Exception as e:  # its text can carry the line or a name
            log_event("control_say_failed", level=logging.WARNING, error=type(e).__name__)
            return {"ok": False, "error": f"The line could not be sent ({type(e).__name__})."}

    async def string(self, args: dict) -> dict:
        """His strings (godmode.service): list at any time, a create or cancel one at a time;
        refused in words with [godmode] off. Logs carry the action and outcome, never text."""
        service = getattr(self.app, "godmode", None)
        if self.app.stopping:
            return {"ok": False, "error": "The mind is stopping."}
        if service is None:
            return {"ok": False, "code": "off", "error": "Godmode is off: set [godmode] enabled = "
                    "true in mind.toml and restart the mind."}
        if args["action"] == "list":
            return await service.handle(args)
        if self._string.locked():
            return {"ok": False, "error": "Another string is still being saved."}
        async with self._string:
            try:
                return await service.handle(args)
            except Exception as e:  # its text can carry his words
                log_event("control_string_failed", level=logging.WARNING, error=type(e).__name__)
                return {"ok": False, "error": f"The string could not be saved ({type(e).__name__})."}

    async def board(self, args: dict) -> dict:
        """His Board reply or withdrawal (leeroy_mind.board.BoardDesk), one at a time: a second
        while one is being saved is refused, never queued."""
        desk = getattr(self.app, "board", None)
        if self.app.stopping:
            return {"ok": False, "error": "The mind is stopping."}
        if desk is None:
            return {"ok": False, "error": "Board replies are not running in this mind."}
        if self._board.locked():
            return {"ok": False, "error": "Another reply is still being saved."}
        async with self._board:
            try:
                return await desk.handle(args)
            except Exception as e:  # its text can carry the reply or a name
                log_event("control_board_failed", level=logging.WARNING, error=type(e).__name__)
                return {"ok": False,
                        "error": f"The reply could not be saved ({type(e).__name__})."}

    async def discord(self, args: dict) -> dict:
        """His Discord action (leeroy_mind.discord.desk.DiscordDesk), one at a time: a second
        while one is being written is refused, never queued."""
        desk = getattr(self.app, "discord", None)
        if self.app.stopping:
            return {"ok": False, "error": "The mind is stopping."}
        if desk is None:
            return {"ok": False, "error": "Discord is not running in this mind."}
        if self._discord.locked():
            return {"ok": False, "error": "Another Discord action is still being saved."}
        async with self._discord:
            try:
                return await desk.handle(args)
            except Exception as e:  # its text can carry a message or a name
                log_event("control_discord_failed", level=logging.WARNING, error=type(e).__name__)
                return {"ok": False, "error": f"That could not be saved ({type(e).__name__})."}

    async def decision(self, args: dict) -> dict:
        """His vote in a poll or his overrule of a decision (leeroy_mind.decisions.service), one at
        a time: a second while one is being saved is refused, never queued."""
        service = getattr(self.app, "decisions", None)
        if self.app.stopping:
            return {"ok": False, "error": "The mind is stopping."}
        if service is None:
            return {"ok": False, "error": "Decisions are off in this mind."}
        if self._decision.locked():
            return {"ok": False, "error": "Another decision action is still being saved."}
        async with self._decision:
            try:
                return await service.handle(args)
            except Exception as e:
                log_event("control_decision_failed", level=logging.WARNING, error=type(e).__name__)
                return {"ok": False, "error": f"That could not be saved ({type(e).__name__})."}


def attach_control(app) -> ControlEndpoint | None:
    """The endpoint as a background task of the app, unless [control] turns it off."""
    try:
        cfg = load_control_config(app.data_dir / "mind.toml")
    except ConfigError as e:
        log_event("control_config_invalid", level=logging.WARNING, reason=str(e))
        cfg = ControlCfg(ops_actions=False)  # the endpoint on, as by default; its ops actions off
    if not cfg.enabled:
        log_event("control_off")
        return None
    endpoint = ControlEndpoint(app, cfg)
    app.register_background(endpoint.serve)
    return endpoint
