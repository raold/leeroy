"""Durable Realm ownership reducers. Every write owns one ``write_unit()``.

Call outside Store.transaction(): canonical connections use autocommit=False.
There is deliberately no generic release API. Typed correlated evidence alone
can end a dispatched reservation (RealmModule.cpp:595-665,906-1011,827-856),
apart from abandon(): the operator's release of one unknown body move, with
the mind stopped (`realm release`), and a proved later native process start.
Both releases keep a permanent meta receipt and never claim operation success.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import json
import logging
import math
import re
import sqlite3

from leeroy_mind.bodies import BodyEvidenceUnavailable, BodyHold, RANKS
from leeroy_mind.guild.protocol import Job, JobSkip
from leeroy_mind.protocol import Ack
from leeroy_mind.storage.db import TRANSIENT_CODES, error_code
from . import protocol as p
from .action_policy import Classified, classify, decode, document, identity, integer, members, text, token, U64

log = logging.getLogger(__name__)
TERMINAL = frozenset({"completed", "not_sent"})
STATES = frozenset({"prepared", "dispatched", "unknown", "conflict", *TERMINAL})
# A queued command's body fences (RealmModule::AcceptDomain): its executor's default admission,
# then MutationReason (RealmPorts.h NativeMutationReason) for each body, all before native
# reserves anyone. One fenced body refuses the whole command at its ack: nobody was moved.
BODY_FENCES = frozenset({"not_actor", "not_bot", "busy:realm_owner", "busy:raid_owner",
                         "busy:body_unavailable", "busy:training_owner", "busy:training_cleanup",
                         "busy:training_state", "busy:string"})  # busy:string: his come_to_me's stay
REFUSALS = frozenset({"realm_off", "realm_not_started", "unsupported", "busy:queue_full",
                      "busy:body_identity", "pin_rejected", "bad field: queued_operation", *BODY_FENCES})
# guild_grow's admission refusals (RealmGuild.cpp GrowAdmission, LeeroyRealmGuild.h): native
# refused the whole grow at its ack, before reserving or moving anyone. A guid's reason names it.
GROW_REFUSALS = frozenset({"refused_guild", "guild not found"})
GROW_GUID_REFUSALS = frozenset({"cast", "actor", "not_bot", "not_guildless", "level", "faction"})
LOCAL_CANCELED = frozenset({"stale_context", "stale_identity", "owner_dropped", "queue_closed",
                           "restart_not_sent", "held", "realm_off", "barrier_missing", "backoff",
                           "query_origin_unavailable", "cleanup_proof_unavailable"})
# A queued step's refusals that end a body move after its positive ack (RealmModule::Tick): the
# pre-step fence MutationReason (the body fences, ValidateOwnedBody's), the default admission,
# and Eligible's own (AdmissionReason's busy:<BusyReason>, busy:teleport, busy:duel, not_cast),
# which each such executor returns as Refuse before it changes anything. Tick's finish then
# releases every holder of the command. That holds only for a kind whose executor never goes
# pending, declares no scope, starts no continuation and joins no guild, and never reports one
# of these reasons as Unknown: the same reason from a pending walk or leave is a retained unknown.
STEP_REFUSALS = frozenset({*BODY_FENCES, "busy:operation_identity", "busy:body_identity_changed",
                           "busy:body_scope_changed", "not_cast", "busy:teleport", "busy:duel",
                           *(f"busy:{r}" for r in ("offline", "dead", "combat", "flight", "raid_group",
                                                   "human_group", "instance", "battleground", "arena", "lfg"))})
STEP_REFUSAL_KINDS = frozenset({"rearm", "rpg_status", "equip", "set_profession"})
# A refusal only one such executor makes, and only as a Refuse before it changes the body. Rearm
# (RealmBodies.cpp) has no weapon record for it, a record kept only in memory: a worldserver start
# empties them until the 60 s poll finds the body online and free. After a swap it says
# weapon_record_unproved instead, which stays unknown.
KIND_STEP_REFUSALS = {"rearm": frozenset({"weapon_record_unavailable"})}
# A leave_pvp with private Wintergrasp state, cleanup outside its manifest, or a member who cannot
# leave its battleground group alone (it leads it, or leaving would disband it: native's
# GroupDepartureReason) is refused whole at its ack (LeavePvpAckError), before any body is reserved
# or moved, and the error names them: "wg_private_state_unavailable:301,302", "shared_group_leader:1306".
# It is accepted only when every named guid is in the root's manifest. The same reason from its
# job, after earlier members may have changed, stays unknown.
WG_REFUSAL = "wg_private_state_unavailable"
GROUP_REFUSALS = frozenset({"shared_group_leader", "shared_group_cleanup", "shared_lfg_queue", "shared_lfg_cleanup"})
LEAVE_REFUSALS = frozenset({WG_REFUSAL, "cleanup_member_not_admitted", *GROUP_REFUSALS})
# A member whose group the leave's step finds it cannot leave alone, before anything in the job
# touched it, is skipped instead: native ends its lease alone, takes the others out, and the done
# job names it ("skipped"). It is backed off as a named refusal is, for this long after.
BACKOFF_S = 600
# The kinds whose terminal job may name skipped members (native SkipsMembers): an ordinary leave,
# and a rearm, which leaves out a member its step finds in combat, dead or without its weapons, or
# that its ack fences (in his group, say), and rearms the rest. A skipped rearm member needs no
# backoff: the next pass of the cast's defaults rearms it again.
SKIPPING_KINDS = frozenset({"leave_pvp", "rearm"})


def leave_refusal_guids(error, manifest=None):
    """The guids an ordinary leave ack refusal names, or None when it is not one (or names a guid
    outside the manifest, when one is given)."""
    reason, _, rest = error.partition(":")
    if reason not in LEAVE_REFUSALS or re.fullmatch(r"[0-9]{1,10}(,[0-9]{1,10}){0,127}", rest) is None: return None
    named = tuple(int(g) for g in rest.split(","))
    if len(set(named)) != len(named) or manifest is not None and not set(named) <= set(manifest): return None
    return named


def leave_skipped_guids(r):
    """The members a completed ordinary leave skipped: native left them as they were, no longer
    holds them, and took the others out. () for any other root."""
    if (r.role != "root" or r.policy != "ordinary" or r.kind != "leave_pvp"
            or r.state not in {"completed", "unknown"}):
        return ()
    return tuple(json.loads(r.evidence).get("job", {}).get("skipped", ()))


def released_members(role, policy, kind, state, evidence, manifest):
    """Native's release proof on a stored root's columns (evidence as its stored JSON text): the
    distinct manifest members a failed ordinary leave no longer holds. () for any other root, a
    conflict, a refused ack or malformed evidence, so a reader that cannot tell holds them all.
    The read-only views (health, Ops, awareness) use it on raw rows."""
    if role != "root" or policy != "ordinary" or kind != "leave_pvp" or state == "conflict":
        return ()
    try:
        ev = json.loads(evidence) if isinstance(evidence, str) else evidence
        job, ack = ev.get("job", {}), ev.get("ack", {})
        named = job.get("released", [])
        if (ev.get("conflict") or not isinstance(ack, dict) or ack.get("ok") is False
                or job.get("state") != "failed" or type(named) is not list or len(named) > 150
                or any(type(g) is not int or not 0 < g <= 0xFFFFFFFF or g not in manifest for g in named)
                or len(named) != len(set(named))):
            return ()
        return tuple(named)
    except (TypeError, ValueError, AttributeError):
        return ()


def leave_released_guids(r):
    """Correlated native release proof, never usable by another kind or a conflict."""
    return released_members(r.role, r.policy, r.kind, r.state, r.evidence, r.reserved_manifest)


def _day_fishing(r):
    return r.kind == "bot_do" and r.policy == "ordinary" and bool(json.loads(r.payload).get("day_permit"))


def held_manifest(r):
    return tuple(g for g in r.reserved_manifest if g not in leave_released_guids(r))


def failed_backoff(r):
    """The members a failed root backs off for 600 s: only those a named leave ack refusal names.
    A failed ordinary leave's manifest without the members native released and did not skip, when
    those are fewer than all: the recall sends them a new leave at once, as it does the rest of a
    named refusal. Otherwise (a whole-job refusal included) its whole manifest."""
    if r.result_reason == RESTART_RELEASED:
        return frozenset()  # the former native holder no longer exists
    named = leave_refusal_guids(r.result_reason or "", r.reserved_manifest)
    if named:
        return frozenset(named)
    free = set(leave_released_guids(r)) - set(leave_skipped_guids(r))
    if free and len(free) < len(r.reserved_manifest):
        return frozenset(r.reserved_manifest) - free
    return frozenset(r.reserved_manifest)


def skipped_backoff(r, now):
    """A terminal leave's skipped members while they are backed off: a leave naming one is
    rejected, so the recall leaves them out as it does a named refusal's."""
    at = json.loads(r.evidence).get("skipped_at")
    return leave_skipped_guids(r) if at is not None and now < at + BACKOFF_S else ()


def defaults_partial(r):
    """A defaults batch native ran member by member that skipped some (dead, busy): the others took
    the defaults and nobody is held. Not one native aborted (cancelled, timed out), nor an unknown."""
    if (r.role != "root" or r.policy != "defaults" or r.state != "completed" or r.result_ok is not False
            or r.result_reason != "defaults_failed"):
        return False
    bot = json.loads(r.evidence).get("bot", {})
    return bot.get("state") == "done" and bot.get("reason") == ""


STEP_REFUSED = "step_refused"
ABANDONED = "abandoned"
ABANDON_RECEIPT = "realm:action:abandoned:"
RESTART_RELEASED = "restart_released"
RESTART_RECEIPT = "realm:action:restart_released:"


def _restart_kind(r):
    # The payload has already passed classify/decode: defaults is only Recall's
    # exact nc -bg,-lfg command. These ordinary kinds declare no durable scope
    # or continuation; token-bearing leave is a cleanup child, never ordinary.
    return (r.role == "root" and r.parent_id is None
            and (r.policy == "ordinary" and r.kind in SKIPPING_KINDS
                 or r.policy == "defaults" and r.kind == "bot_do"))


def _restart_eligible(r, children):
    ev = json.loads(r.evidence)
    return (_restart_kind(r) and r.transport_state == "settled" and not children
            and bool(r.reserved_manifest) and not ev.get("conflict")
            and (r.state == "unknown" or r.state == "dispatched"
                 and ev.get("ack", {}).get("ok") is True
                 and not any(key in ev for key in ("job", "bot"))))


def _step_refused(r, job) -> bool:
    """Native refused one body of this command before it changed it, and released them all."""
    return (r.role == "root" and r.policy == "ordinary" and job.get("changed") is None
            and r.kind in STEP_REFUSAL_KINDS
            and job["state"] == "failed"
            and (job["reason"] in STEP_REFUSALS or job["reason"] in KIND_STEP_REFUSALS.get(r.kind, ()))
            and job["guid"] in r.reserved_manifest and job["value"] == 0 and job["pvp_owner"] == "")


def _durable(r) -> bool:
    """A settled root the prune keeps for good: a grow's row is rivals._grow's only memory of that
    attempt (a missing attempt id is sent again), and a release is the operator's own record."""
    return r.kind == "guild_grow" or r.result_reason in {ABANDONED, RESTART_RELEASED}


def release_reason(reason) -> bool:
    """The operator's reason for a release: 1 to 200 printable characters."""
    return (type(reason) is str and bool(reason.strip()) and len(reason) <= 200
            and all(ch.isprintable() for ch in reason))


def abandon_refusal(r, children) -> str:
    """Why the operator may not release this root, or "" when he may."""
    if r.role != "root" or r.parent_id is not None:
        return "only a root command can be released"
    if r.state != "unknown":
        return f"only an unknown root can be released; this one is {r.state}"
    if r.transport_state != "settled":
        return "its transport is not settled; start and stop the mind once so its recovery settles it"
    if r.policy not in {"ordinary", "defaults"}:
        return "only a body move (ordinary or defaults policy) can be released"
    if children:
        return "it has child commands"
    if json.loads(r.evidence).get("conflict"):
        return "its native evidence conflicts"
    if not r.reserved_manifest:
        return "it holds nobody"
    return ""


def _grow_refusal(error, manifest) -> bool:
    if error in GROW_REFUSALS:
        return True
    reason, _, guid = error.partition(":")
    return reason in GROW_GUID_REFUSALS and guid.isdigit() and int(guid) in manifest


class ActionUnavailable(BodyEvidenceUnavailable):
    """The durable action evidence cannot safely describe ownership."""


class ActionCapacity(ValueError):
    pass


def _now(value):
    if type(value) not in (int, float): raise ValueError("invalid action time")
    try: result = float(value)
    except (ValueError, OverflowError): raise ValueError("invalid action time") from None
    if not math.isfinite(result): raise ValueError("invalid action time")
    return result


def _rank(owner, rank):
    text(owner, 1, 256); integer(rank, 0, 4)
    if owner in RANKS and rank != RANKS[owner]: raise ValueError("inconsistent action rank")


def _evidence(ev):
    # A receipt without native's newer fields is stored as before, so older minds can read it.
    return {k: v for k, v in asdict(ev).items() if k not in {"id", "ts"}
            and not (type(ev) is p.RealmJob and (k == "changed" and v is None
                     or k in {"skipped", "released", "readback_guid", "check"} and not v))}


def _realm_job(value, command_id):
    if type(value) is not dict: raise ValueError("invalid action evidence")
    for key in ("skipped", "released"):
        if key in value:
            if type(value[key]) is not list or not value[key]: raise ValueError("invalid action evidence")
            value = {**value, key: tuple(value[key])}
    ev = p.RealmJob(ts=0, id=command_id, **value)
    text(ev.reason, 0, 256)
    if ev.state == "done" and ev.reason: raise ValueError("invalid success reason")
    return ev


def _status(value, command_id):
    if type(value) is not dict: raise ValueError("invalid action evidence")
    return p.RealmPvp(ts=0, id=command_id, **{**value, "members": tuple(value["members"])})


def _bot(value, command_id):
    if type(value) is not dict: raise ValueError("invalid action evidence")
    ev = Job(ts=0, id=command_id, **{**value, "guids": tuple(value["guids"]),
             "skipped": tuple(JobSkip(**v) for v in value["skipped"])})
    if ev.kind != "bot_do" or ev.state not in {"done", "failed"} or ev.training_run != "":
        raise ValueError("invalid defaults evidence")
    text(ev.reason, 0, 256); text(ev.stage, 0, 128)
    members(ev.guids, 0, 40); members(tuple(s.guid for s in ev.skipped), 0, 40)
    for skip in ev.skipped: text(skip.reason, 0, 256)
    for key in ("kills", "wipes", "instance_id", "guid", "level", "avg_ilvl"):
        integer(getattr(ev, key), 0)
    return ev


def _stored_announce_v1(payload):
    """Read the exact historical no-body schema, never a dispatchable command.

    This reader is used only after strict current-schema decoding fails while
    validating an existing journal record. No missing proof identity or native
    mode is inferred. Canonical serialization also rejects duplicate JSON keys.
    """
    raw = json.loads(payload)
    keys = {"type", "id", "map", "instance_id", "boss_id", "boss_name", "attempts", "fight_s", "first"}
    if type(raw) is not dict or set(raw) != keys or raw["type"] != "announce":
        raise ValueError("invalid historical announcement")
    command_id = identity(raw["id"])
    integer(raw["map"], 0); integer(raw["instance_id"]); integer(raw["boss_id"], 0)
    text(raw["boss_name"], 1, 48); integer(raw["attempts"], 0, 99); integer(raw["fight_s"], 0, 3600)
    if text(raw["first"], 1, 64) not in {"week", "ever"} or document(raw) != payload:
        raise ValueError("invalid historical announcement")
    return command_id, Classified("announce", "ack", payload, ())


@dataclass(frozen=True, slots=True)
class ActionSpec:
    command_id: str
    parent_id: str | None
    role: str
    policy: str
    owner: str
    rank: int
    kind: str
    payload: str
    reserved_manifest: tuple[int, ...]
    guild: int
    human: int


@dataclass(frozen=True, slots=True)
class ActionRecord(ActionSpec):
    seq: int
    native_manifest: tuple[int, ...] | None
    state: str
    transport_state: str
    process_id: str
    connection_epoch: int
    send_error: str
    evidence: str
    result_ok: bool | None
    result_reason: str
    created: float
    updated: float
    dispatched: float | None


@dataclass(frozen=True, slots=True)
class Transition:
    matched: bool
    changed: bool = False
    command_id: str = ""
    result_ready: bool = False
    result_ok: bool | None = None
    reason: str = ""
    value: int = 0


@dataclass(frozen=True, slots=True)
class _Journal:
    """One decoded journal and the exact stored rows it was decoded from."""
    names: tuple[str, ...]
    rows: tuple[tuple, ...]
    records: tuple[ActionRecord, ...]
    days: tuple[tuple[ActionRecord, dict], ...]  # day releases: their proof reads the day tables


class ActionStore:
    def __init__(self, conn):
        self.conn = conn
        self._journal_cache = None
        self._holds_cache = None  # (journal, holds) for the cached journal only
        self._waits = []  # busy_timeout (ms) before each open lock_wait bound, outermost first

    @contextmanager
    def write_unit(self):
        """One outermost write unit that takes the write lock before it reads anything.

        On the canonical connection (autocommit=False) a read leaves a WAL snapshot open, and a
        unit that reads before it writes asks SQLite to upgrade that snapshot at its first write.
        SQLite refuses an upgrade at once, without busy_timeout ("database is locked"), when
        another connection holds the write lock (SQLITE_BUSY) or has committed since the snapshot
        began (SQLITE_BUSY_SNAPSHOT); the signals' writer thread is such a connection. Ending any
        snapshot an earlier read left open, then writing first, makes the unit wait its turn
        (busy_timeout) on a snapshot no other commit can be newer than."""
        self.conn.commit()
        with self.conn:
            self.conn.execute("UPDATE realm_action SET seq = seq WHERE 0")  # changes nothing; takes the lock
            yield

    @contextmanager
    def lock_wait(self, seconds):
        """Bound this connection's wait for another connection's write lock to `seconds`, and put
        the wait it had back afterwards, also when the block raises. None inside a bound waits the
        connection's own busy_timeout again (what a replayed receipt's owner does next, such as
        Recall's next command, is not the receipt's write); outside any bound it changes nothing."""
        before = int(self.conn.execute("PRAGMA busy_timeout").fetchone()[0])
        if seconds is None and not self._waits:
            yield
            return
        ms = self._waits[0] if seconds is None else max(0, round(seconds * 1000))
        self._waits.append(before)
        self.conn.execute(f"PRAGMA busy_timeout={ms}")
        try:
            yield
        finally:
            self._waits.pop()
            self.conn.execute(f"PRAGMA busy_timeout={before}")

    def lock_free(self, seconds=None):
        """Whether this connection can take the write lock within `seconds` (busy_timeout when None).
        It is released at once: nothing is written."""
        try:
            if seconds is None:
                with self.write_unit():
                    pass
            else:
                with self.lock_wait(seconds), self.write_unit():
                    pass
        except sqlite3.Error as error:
            if error_code(error) in TRANSIENT_CODES:
                return False
            raise
        return True

    def _validate(self, r, *, stored=False):
        identity(r.command_id)
        if r.parent_id is not None: identity(r.parent_id)
        _rank(r.owner, r.rank); integer(r.guild); integer(r.human)
        legacy = False
        try:
            cmd, c = decode(r.payload)
            command_id = cmd.id
        except (ValueError, TypeError, KeyError):
            if not stored:
                raise
            command_id, c = _stored_announce_v1(r.payload)
            cmd = None
            legacy = True
            if (r.kind != "announce" or r.policy != "ack" or r.role != "root"
                    or r.parent_id is not None or r.reserved_manifest != () or r.native_manifest is not None):
                raise ValueError("invalid historical announcement binding")
        if (command_id != r.command_id or c.kind != r.kind or c.policy != r.policy
                or c.reserved_manifest != r.reserved_manifest
                or r.reserved_manifest != tuple(sorted(members(r.reserved_manifest, 0)))):
            raise ValueError("invalid action binding")
        if r.role not in {"root", "query", "cleanup"} or (r.role == "root") != (r.parent_id is None):
            raise ValueError("invalid action role")
        if r.role == "query" and r.policy != "query" or r.role == "cleanup" and r.policy != "cleanup": raise ValueError("invalid child policy")
        if r.role == "root" and r.policy in {"query", "cleanup"}: raise ValueError("invalid root policy")
        if r.native_manifest is not None:
            native = members(r.native_manifest)
            if native != tuple(sorted(native)) or not set(native) <= set(r.reserved_manifest): raise ValueError("invalid native membership")
        if r.state not in STATES or r.transport_state not in {"not_entered", "inflight", "settled"}: raise ValueError("invalid action state")
        if r.transport_state != "not_entered":
            text(r.process_id, 1, 256); integer(r.connection_epoch, 1, U64)
        elif r.process_id or r.connection_epoch: raise ValueError("invalid action transport")
        if r.state == "prepared" and r.transport_state != "not_entered": raise ValueError("invalid prepared transport")
        if r.state in {"dispatched", "unknown", "conflict", "completed"} and r.transport_state == "not_entered":
            raise ValueError("missing dispatch proof")
        if r.state == "completed" and r.transport_state != "settled": raise ValueError("unsettled completion")
        if r.result_ok is not None and type(r.result_ok) is not bool: raise ValueError("invalid action result")
        text(r.send_error, 0, 64); text(r.result_reason, 0, 256)
        _now(r.created); _now(r.updated)
        if r.dispatched is not None: _now(r.dispatched)
        ev = json.loads(r.evidence)
        if type(ev) is not dict or document(ev, limit=32768) != r.evidence: raise ValueError("invalid action evidence")
        allowed = {"ack", "job", "bot", "enrollment_job", "origin_failure", "status", "binding", "query_id",
                   "last_query", "cleanup_id", "cleanup_ids", "cleanup_admitted", "canceled", "dispatch_revision", "conflict", "failed_at",
                   "abandoned", "skipped_at", "restart_released", "restart_started_ms", "dispatch_started_ms", "day_release"}
        if not set(ev) <= allowed: raise ValueError("invalid action evidence keys")
        if legacy and not set(ev) <= {"ack", "conflict", "failed_at"}:
            raise ValueError("invalid historical announcement evidence")
        if "ack" in ev:
            ack = ev["ack"]
            if type(ack) is not dict or set(ack) != {"ok", "error"} or type(ack["ok"]) is not bool: raise ValueError("invalid action ack")
            text(ack["error"], 0, 256)
            if ack["ok"] and ack["error"]: raise ValueError("invalid action ack")
        for key in ("job", "enrollment_job", "origin_failure"):
            if key in ev and _realm_job(ev[key], r.command_id).kind != r.kind: raise ValueError("invalid action job kind")
            if key in ev and "skipped" in ev[key] and (key != "job" or r.policy != "ordinary" or r.kind not in SKIPPING_KINDS
                                                       or not set(ev[key]["skipped"]) <= set(r.reserved_manifest)):
                raise ValueError("invalid skip receipt")
            if key in ev and ("released" in ev[key] or "readback_guid" in ev[key] or "check" in ev[key]):
                job = ev[key]
                if (key != "job" or r.role != "root" or r.policy != "ordinary" or r.kind != "leave_pvp"
                        or not set(job.get("released", ())) <= set(r.reserved_manifest)
                        or job.get("readback_guid", r.reserved_manifest[0]) not in r.reserved_manifest):
                    raise ValueError("invalid leave readback receipt")
        if "bot" in ev: _bot(ev["bot"], r.command_id)
        if "status" in ev: _status(ev["status"], r.command_id)
        for key in ("query_id", "cleanup_id"):
            if key in ev and ev[key]: identity(ev[key])
        for key in ("cleanup_ids", "cleanup_admitted", "canceled"):
            if key in ev:
                if type(ev[key]) is not list or len(ev[key]) > 17 or len(set(ev[key])) != len(ev[key]): raise ValueError("invalid cleanup history")
                for command_id in ev[key]: identity(command_id)
        if "last_query" in ev: _now(ev["last_query"])
        if "failed_at" in ev: _now(ev["failed_at"])
        if "skipped_at" in ev:
            _now(ev["skipped_at"])
            if (r.role != "root" or r.policy != "ordinary" or r.kind != "leave_pvp"
                    or not ev.get("job", {}).get("skipped")): raise ValueError("invalid skip receipt")
        if "abandoned" in ev:
            _now(ev["abandoned"])
            if r.role != "root" or r.policy not in {"ordinary", "defaults"}: raise ValueError("invalid abandonment")
        if "dispatch_started_ms" in ev:
            integer(ev["dispatch_started_ms"], 1, 0x7FFFFFFFFFFFFFFF)
            if r.dispatched is None or r.transport_state == "not_entered":
                raise ValueError("invalid native dispatch identity")
        if "day_release" in ev and not self._day_proof(r, ev):
            raise ValueError("invalid day release proof")
        if "restart_released" in ev or "restart_started_ms" in ev:
            _now(ev.get("restart_released"))
            integer(ev.get("restart_started_ms"), 1, 0x7FFFFFFFFFFFFFFF)
            if (not _restart_kind(r) or r.dispatched is None
                    # Older completed releases predate dispatch identity. Keep
                    # reading their original proof; never create another one.
                    or ev["restart_started_ms"] <= ev.get("dispatch_started_ms", r.dispatched * 1000)
                    or r.transport_state != "settled"
                    or self.conn.execute("SELECT 1 FROM realm_action WHERE parent_id=?", (r.command_id,)).fetchone()):
                raise ValueError("invalid native restart release")
        if "dispatch_revision" in ev: integer(ev["dispatch_revision"], 0, U64)
        if "conflict" in ev and ev["conflict"] is not True: raise ValueError("invalid conflict")
        if "binding" in ev:
            b = ev["binding"]
            if (type(b) is not dict or set(b) != {"origin_id", "pvp_owner", "kind", "guild", "human", "origin_epoch", "members"}
                    or b["origin_id"] != r.command_id or b["kind"] != "wintergrasp"
                    or b["guild"] != r.guild or b["human"] != r.human
                    or tuple(b["members"]) != r.native_manifest): raise ValueError("invalid native binding")
            token(b["pvp_owner"]); integer(b["origin_epoch"], 1, U64)
        elif r.native_manifest is not None: raise ValueError("missing native binding")
        if r.policy == "wg" and "status" in ev:
            status_binding = {k: ev["status"][k] for k in ("origin_id", "pvp_owner", "kind", "guild", "human", "origin_epoch", "members")}
            if ev.get("binding") != status_binding: raise ValueError("invalid status binding")
        if "bot" in ev and r.policy != "defaults" and not _day_fishing(r): raise ValueError("wrong bot policy")
        if any(k in ev for k in ("enrollment_job", "origin_failure", "binding")) and r.policy != "wg":
            raise ValueError("wrong continuation policy")
        if "status" in ev and r.policy not in {"wg", "query"}: raise ValueError("wrong status policy")
        for key in ("job", "enrollment_job", "origin_failure"):
            if key not in ev: continue
            job = ev[key]
            if r.policy == "wg":
                token(job["pvp_owner"])
                if job["guid"] != 0 or key == "enrollment_job" and (job["state"] != "done" or not 1 <= job["value"] <= len(r.reserved_manifest)):
                    raise ValueError("invalid enrollment proof")
                if key == "origin_failure" and job["state"] != "failed": raise ValueError("invalid origin failure")
            else:
                if job["pvp_owner"] != json.loads(r.payload).get("pvp_owner", ""): raise ValueError("invalid job token")
                if job["state"] == "done":
                    expected = r.reserved_manifest[0] if len(r.reserved_manifest) == 1 else 0
                    if r.policy == "result": expected = getattr(cmd, "guid", getattr(cmd, "creator_guid", 0))
                    if r.policy == "cleanup": expected = 0
                    if job["guid"] != expected or r.kind == "calendar_post" and job["value"] == 0:
                        raise ValueError("invalid job proof")
                    if r.policy == "cleanup" and job["value"] != len(r.reserved_manifest): raise ValueError("invalid cleanup count")
        if r.state == "completed" and (r.policy != "wg" or r.result_ok is False):
            check = self._reduce(replace(r, state="dispatched", result_ok=None), ev, r.updated)
            if check.state != "completed" or check.result_ok != r.result_ok: raise ValueError("missing completion proof")
        if r.state == "completed" and r.policy == "wg" and r.result_ok is not False:
            cleanup = self.get(ev.get("cleanup_id", ""))
            status = ev.get("status")
            if cleanup is None or cleanup.role != "cleanup" or cleanup.parent_id != r.command_id or r.transport_state != "settled":
                raise ValueError("missing cleanup proof")
            cdata = json.loads(cleanup.evidence)
            job_clean = cleanup.state == "completed" and cleanup.result_ok is True
            query_clean = (status and status["stage"] == "clean" and status["application_fenced"]
                           and status["cleanup_id"] == cleanup.command_id and cleanup.transport_state == "settled")
            if (not (job_clean or query_clean) or r.result_ok is not True or ev.get("conflict")
                    or ev.get("ack", {}).get("ok") is False or cdata.get("ack", {}).get("ok") is False
                    or cdata.get("conflict")): raise ValueError("invalid cleanup proof")
        if r.state == "not_sent" and r.transport_state != "not_entered":
            if r.send_error not in {"NotConnected", "RealmDisabled"} or any(k in ev for k in ("ack", "job", "bot", "binding")):
                raise ValueError("invalid no-send proof")
        return r

    def _decode_row(self, names, row):
        d = dict(zip(names, tuple(row)))
        d["reserved_manifest"] = tuple(json.loads(d["reserved_manifest"]))
        d["native_manifest"] = None if d["native_manifest"] is None else tuple(json.loads(d["native_manifest"]))
        if type(d["connection_epoch"]) is not str or re.fullmatch(r"0|[1-9][0-9]{0,19}", d["connection_epoch"]) is None: raise ValueError("invalid stored epoch")
        d["connection_epoch"] = int(d["connection_epoch"])
        if d["result_ok"] is not None:
            if type(d["result_ok"]) is not int or d["result_ok"] not in (0, 1): raise ValueError("invalid action result")
            d["result_ok"] = bool(d["result_ok"])
        return self._validate(ActionRecord(**d), stored=True)

    def _read(self, command_id):
        cursor = self.conn.execute("SELECT * FROM realm_action WHERE command_id=?", (command_id,))
        row = cursor.fetchone()
        if row is None: return None
        return self._decode_row([c[0] for c in cursor.description], row)

    def get(self, command_id):
        try: return self._read(command_id)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError, sqlite3.Error):
            raise ActionUnavailable("realm action evidence unavailable") from None

    def _records(self, where="1", params=()):
        try:
            cursor = self.conn.execute("SELECT * FROM realm_action WHERE " + where + " ORDER BY seq", params)
            names = [c[0] for c in cursor.description]
            return tuple(self._decode_row(names, row) for row in cursor.fetchall())
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError, sqlite3.Error):
            raise ActionUnavailable("realm action evidence unavailable") from None

    def _journal(self):
        """The whole journal, validated, and decoded again only when a stored row changed.

        A row's validation reads only realm_action itself (its children, its WG cleanup, its
        completion proof), except a day release's proof, which reads day_step, day_permit and
        day_plan. The cache is keyed on every stored row, read again each time: whatever wrote
        the table (any store or connection, raw SQL, a rollback or savepoint rollback after a
        read inside its transaction), a changed row is decoded again, and day release proofs are
        proved again on every read. A cached read is what a fresh decode returns, and a bad row
        or proof still fails closed. Only a decode made inside one transaction (one snapshot of
        every table it read) is kept."""
        try:
            snapshot = self.conn.in_transaction
            cursor = self.conn.execute("SELECT * FROM realm_action ORDER BY seq")
            names = tuple(c[0] for c in cursor.description)
            rows = tuple(map(tuple, cursor.fetchall()))
            cached = self._journal_cache
            if cached is not None and cached.names == names and cached.rows == rows:
                for r, ev in cached.days:
                    if not self._day_proof(r, ev): raise ValueError("invalid day release proof")
                return cached
            records = tuple(self._decode_row(names, row) for row in rows)
            days = []
            for r in records:
                ev = json.loads(r.evidence)
                if "day_release" in ev: days.append((r, ev))
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError, sqlite3.Error):
            raise ActionUnavailable("realm action evidence unavailable") from None
        journal = _Journal(names, rows, records, tuple(days))
        if snapshot and self.conn.in_transaction:
            self._journal_cache = journal
        return journal

    def records(self):
        """Validated history, also used for durable 600s backoff; bounded but for grows and releases."""
        return self._journal().records

    def unresolved(self, *, limit=128):
        integer(limit, 1, 128)
        rows = self._records("role='root' AND state NOT IN ('completed','not_sent')")
        if len(rows) > 128: raise ActionUnavailable("realm action evidence unavailable")
        return rows[:limit]

    def holds(self):
        journal = self._journal()
        cached = self._holds_cache
        if cached is not None and cached[0] is journal:
            return cached[1]
        holds = self._holds(journal.records)
        if journal is self._journal_cache:
            self._holds_cache = (journal, holds)
        return holds

    def _holds(self, rows):
        by_id = {r.command_id: r for r in rows}
        for r in rows:
            data = json.loads(r.evidence)
            if r.parent_id is not None:
                parent = by_id.get(r.parent_id)
                if (parent is None or parent.role != "root" or parent.policy != "wg"
                        or (r.owner, r.rank, r.guild, r.human) != (parent.owner, parent.rank, parent.guild, parent.human)):
                    raise ActionUnavailable("realm action evidence unavailable")
                parent_data = json.loads(parent.evidence)
                if r.role == "query":
                    payload = json.loads(r.payload)
                    if parent_data.get("query_id") != r.command_id or payload["origin_id"] != parent.command_id or payload["pvp_owner"]:
                        raise ActionUnavailable("realm action evidence unavailable")
                elif (r.command_id not in parent_data.get("cleanup_ids", []) or r.reserved_manifest != parent.native_manifest
                      or json.loads(r.payload)["pvp_owner"] != parent_data.get("binding", {}).get("pvp_owner")):
                    raise ActionUnavailable("realm action evidence unavailable")
            if r.policy == "wg":
                history = data.get("cleanup_ids", [])
                if (not set(data.get("canceled", [])) <= set(history)
                        or not set(data.get("cleanup_admitted", [])) <= set(history)):
                    raise ActionUnavailable("realm action evidence unavailable")
                for child_id, role in [(data.get("query_id"), "query"), *[(i, "cleanup") for i in history]]:
                    child = by_id.get(child_id) if child_id else None
                    if child_id and (child is None or child.parent_id != r.command_id or child.role != role):
                        raise ActionUnavailable("realm action evidence unavailable")
                if data.get("cleanup_id") and data["cleanup_id"] not in history:
                    raise ActionUnavailable("realm action evidence unavailable")
        return tuple(BodyHold(r.command_id, r.owner, r.rank, frozenset(held_manifest(r)), True)
                     for r in rows if r.role == "root" and r.state not in TERMINAL
                     and r.transport_state != "not_entered" and held_manifest(r))

    def _save(self, r):
        if r.result_ok is False and r.result_reason not in LOCAL_CANCELED:
            evidence = json.loads(r.evidence)
            evidence.setdefault("failed_at", r.updated)
            r = replace(r, evidence=document(evidence, limit=32768))
        skipped = leave_skipped_guids(r)
        if skipped and "skipped_at" not in json.loads(r.evidence):
            # When native skipped them: the start of their backoff, kept by a later contradiction too.
            r = replace(r, evidence=document({**json.loads(r.evidence), "skipped_at": r.updated}, limit=32768))
            log.info("realm_leave_skipped id=%s kind=%s skipped=%d members=%d",
                     r.command_id, r.kind, len(skipped), len(r.reserved_manifest))
        self._validate(r, stored=True)
        if r.role == "root" and r.state in {"unknown", "conflict"}:
            before = self.conn.execute("SELECT state FROM realm_action WHERE seq=?", (r.seq,)).fetchone()
            if before is not None and before[0] != r.state:
                # It now holds its manifest until typed evidence or `realm release` ends it.
                ev = json.loads(r.evidence)
                native = ev.get("job", {}).get("reason") or ev.get("ack", {}).get("error") or "none"
                job = ev.get("job", {})
                detail = f" readback_guid={job['readback_guid']} check={job['check']}" if job.get("readback_guid") else ""
                log.warning("realm_action_%s id=%s kind=%s reason=%s native=%s members=%d%s", r.state, r.command_id,
                            r.kind, r.result_reason or r.send_error or "none", native, len(held_manifest(r)), detail)
        if r.role == "root" and r.kind == "leave_pvp" and leave_refusal_guids(r.result_reason, r.reserved_manifest):
            before = self.conn.execute("SELECT state FROM realm_action WHERE seq=?", (r.seq,)).fetchone()
            if before is not None and before[0] != r.state:
                log.warning("realm_leave_refused id=%s kind=%s reason=%s named=%d members=%d", r.command_id, r.kind,
                            r.result_reason.partition(":")[0], len(leave_refusal_guids(r.result_reason)), len(r.reserved_manifest))
        if r.role == "root" and r.kind == "rearm" and r.state == "completed" and r.result_ok is True:
            skipped = json.loads(r.evidence).get("job", {}).get("skipped", ())
            before = self.conn.execute("SELECT state FROM realm_action WHERE seq=?", (r.seq,)).fetchone()
            if skipped and before is not None and before[0] != r.state:
                log.info("realm_rearm_skipped id=%s kind=%s skipped=%d members=%d",
                         r.command_id, r.kind, len(skipped), len(r.reserved_manifest))
        if r.role == "root" and r.state == "completed" and r.result_reason == STEP_REFUSED:
            before = self.conn.execute("SELECT state FROM realm_action WHERE seq=?", (r.seq,)).fetchone()
            if before is not None and before[0] != r.state:
                native = json.loads(r.evidence).get("job", {}).get("reason", "")
                # A wire reason is untrusted text, even when it looks like a code.
                code = native if (native in LEAVE_REFUSALS or native in STEP_REFUSALS
                                  or native in KIND_STEP_REFUSALS.get(r.kind, ())) else "native_refusal"
                log.info("realm_action_step_refused id=%s kind=%s reason=%s members=%d",
                         r.command_id, r.kind, code, len(r.reserved_manifest))
        values = asdict(r)
        values["reserved_manifest"] = document(list(r.reserved_manifest))
        values["native_manifest"] = None if r.native_manifest is None else document(list(r.native_manifest))
        values["connection_epoch"] = str(r.connection_epoch)
        values["result_ok"] = None if r.result_ok is None else int(r.result_ok)
        self.conn.execute("UPDATE realm_action SET " + ",".join(k + "=?" for k in values if k != "seq") + " WHERE seq=?",
                          tuple(v for k, v in values.items() if k != "seq") + (r.seq,))
        return r

    def _insert(self, spec, now):
        values = asdict(spec); values["reserved_manifest"] = document(list(spec.reserved_manifest))
        values.update(state="prepared", transport_state="not_entered", created=now, updated=now)
        self.conn.execute("INSERT INTO realm_action(" + ",".join(values) + ") VALUES(" + ",".join("?" for _ in values) + ")", tuple(values.values()))
        return self.get(spec.command_id)

    def prepare(self, spec, *, now):
        now = _now(now)
        if type(spec) is not ActionSpec or spec.role != "root" or spec.parent_id is not None: raise ValueError("invalid root action")
        self._validate(ActionRecord(**asdict(spec), seq=0, native_manifest=None, state="prepared", transport_state="not_entered",
             process_id="", connection_epoch=0, send_error="", evidence="{}", result_ok=None, result_reason="", created=now, updated=now, dispatched=None))
        with self.write_unit():
            self._prune(now=now)
            if len(self.unresolved()) >= 128: raise ActionCapacity("realm action capacity")
            roots = tuple(r for r in self.records() if r.role == "root")
            reserved_history = sum(r.state not in TERMINAL or r.result_ok is False and "failed_at" in json.loads(r.evidence)
                and now < json.loads(r.evidence)["failed_at"] + 600 or bool(skipped_backoff(r, now)) for r in roots)
            if reserved_history >= 256: raise ActionCapacity("realm backoff history capacity")
            if self.get(spec.command_id) is not None: raise ValueError("action identity already enrolled")
            return self._insert(spec, now)

    def begin_dispatch(self, command_id, *, payload, process_id, connection_epoch, now, started_ms=0):
        now = _now(now); text(process_id, 1, 256); integer(connection_epoch, 1, U64)
        integer(started_ms, 0, 0x7FFFFFFFFFFFFFFF)
        with self.write_unit():
            r = self.get(command_id)
            if r is None or r.state != "prepared" or r.payload != payload: raise ValueError("invalid action dispatch")
            # Historical v1 Announce can be read/recovered but never replayed.
            # Admission and transport both require the complete current schema.
            decode(r.payload)
            if r.role == "query":
                parent = self.get(r.parent_id)
                data = json.loads(parent.evidence)
                if parent.state in TERMINAL or parent.state == "conflict" or data.get("query_id") != r.command_id:
                    raise ValueError("invalid query dispatch")
                data["last_query"] = now
                self._save(replace(parent, evidence=document(data, limit=32768), updated=now))
            elif r.role == "cleanup":
                parent = self.get(r.parent_id)
                data = json.loads(parent.evidence)
                if parent.state in TERMINAL or parent.state == "conflict" or data.get("cleanup_id") != r.command_id:
                    raise ValueError("invalid cleanup dispatch")
                child_data = json.loads(r.evidence)
                child_data["dispatch_revision"] = data["status"]["revision"]
                r = replace(r, evidence=document(child_data, limit=32768))
            if r.owner.startswith("day:") and (token := json.loads(r.payload).get("day_permit")):
                marked = self.conn.execute("UPDATE day_step SET dispatched=1 WHERE id=? AND dispatched=0 AND plan IN "
                    "(SELECT plan FROM day_permit WHERE token=? AND 'day:'||plan=? AND state='open')",
                    (command_id, token, r.owner))
                if marked.rowcount != 1:
                    raise ValueError("day step not enrolled")
            if started_ms:
                r = replace(r, evidence=document({**json.loads(r.evidence), "dispatch_started_ms": started_ms}, limit=32768))
            return self._save(replace(r, state="dispatched", transport_state="inflight", process_id=process_id,
                                      connection_epoch=connection_epoch, updated=now, dispatched=now))

    def _transition(self, old, new):
        ev = json.loads(new.evidence)
        value = next((ev[key]["value"] for key in ("job", "enrollment_job") if key in ev), 0)
        # A native terminal failure may retain unknown ownership. Its actual
        # result still replaces the transport notice, exactly once.
        native_terminal = any(ev.get(key, {}).get("state") in {"done", "failed"}
                              for key in ("job", "bot", "origin_failure"))
        ready = (old.result_ok is None and new.result_ok is not None
                 or old.result_reason == "transport_unknown" and new.result_reason != "transport_unknown"
                 and (new.state in TERMINAL or native_terminal))
        return Transition(True, old != new, new.command_id, ready,
                          new.result_ok, new.result_reason, value)

    def predispatch_failed(self, command_id, *, reason, now):
        now = _now(now); text(reason, 1, 64)
        with self.write_unit():
            old = self.get(command_id)
            if old is None or old.state != "prepared": return Transition(False)
            new = self._save(replace(old, state="not_sent", result_ok=False, result_reason=reason, updated=now))
            self._prune(now=now)
            return self._transition(old, new)

    def _conflict(self, r, ev, now):
        ev["conflict"] = True
        return replace(r, state="conflict", evidence=document(ev, limit=32768), result_ok=False, result_reason="conflict", updated=now)

    def _reduce(self, r, ev, now):
        seal = ev.get("day_release")
        if seal and not seal["admitted"] and (ev.get("ack", {}).get("ok") or "job" in ev or "bot" in ev):
            return self._conflict(r, ev, now)
        reduced = self._settle(r, ev, now)
        # The operator's release stands against later native evidence, unless it contradicts itself.
        if "abandoned" in ev and reduced.state != "conflict":
            return replace(reduced, state="completed", result_ok=False, result_reason=ABANDONED)
        if "restart_released" in ev and reduced.state != "conflict":
            return replace(reduced, state="completed", result_ok=False, result_reason=RESTART_RELEASED)
        if ("day_release" in ev and reduced.state not in {"conflict", "completed"}
                and r.transport_state == "settled"):
            return replace(reduced, state="completed", result_ok=False, result_reason="day_released")
        return reduced

    def _day_proof(self, record, evidence):
        """Match a sealed native permit to this exact journal row and original process."""
        if record.role != "root" or record.policy != "ordinary":
            return False
        command = json.loads(record.payload)
        permit = self.conn.execute(
            "SELECT p.plan,p.begin_id,p.boot,p.serial,p.token,p.guild,p.human,p.release_ids,s.kind,s.member,p.process,p.epoch "
            "FROM day_step s JOIN day_permit p ON p.plan=s.plan WHERE s.id=?",
            (record.command_id,)).fetchone()
        if not permit:
            return False
        plan, origin, boot, serial, token, guild, human, released, step, member, process, epoch = permit
        participants = {g for (g,) in self.conn.execute("SELECT member FROM day_plan WHERE action_ref=?",
                                                        (f"day:{plan}",))}
        kind = {"move": "realm_move", "fishing": "bot_do", "duel": "duel", "status": "rpg_status"}.get(step)
        return (released is not None and command.get("day_permit") == token and bool(token)
                and record.owner == f"day:{plan}" and kind == record.kind
                and member in record.reserved_manifest and set(record.reserved_manifest) <= participants
                and (record.process_id, str(record.connection_epoch)) == (process, epoch)
                and record.guild == guild and record.human == human and boot and evidence.get("dispatch_started_ms") == boot
                and evidence.get("day_release") == {"origin": origin, "serial": serial,
                    "admitted": record.command_id in json.loads(released)})

    def day_previous_boot_resolved(self, permit, *, never_dispatched=False):
        """Resolve the journal's exact old steps; an intent alone never crossed the writer barrier."""
        plan = permit["plan"]
        owner = f"day:{plan}"
        steps = dict(self.conn.execute("SELECT id,dispatched FROM day_step WHERE plan=?", (plan,)))
        records = self._records("owner=? OR command_id IN (SELECT id FROM day_step WHERE plan=?)", (owner, plan))
        ids = {r.command_id for r in records}
        if not ids <= steps.keys() or any(entered and (never_dispatched or ident not in ids)
                                         for ident, entered in steps.items()):
            return False
        for r in records:
            if (r.owner != owner or r.role != "root" or r.policy != "ordinary" or r.state not in TERMINAL
                    or r.transport_state == "inflight" or r.guild != permit["guild"] or r.human != permit["human"]
                    or json.loads(r.payload).get("day_permit") != permit["token"]):
                return False
            if r.result_reason == ABANDONED:
                row = self.conn.execute("SELECT value FROM meta WHERE key=?", (ABANDON_RECEIPT + r.command_id,)).fetchone()
                if not row:
                    return False
                receipt = json.loads(row[0])
                if (receipt.get("seq") != r.seq or receipt.get("kind") != r.kind
                        or receipt.get("members") != list(r.reserved_manifest)
                        or receipt.get("at") != json.loads(r.evidence).get("abandoned")):
                    return False
        return True

    def day_released(self, plan, now):
        """Caller has atomically stored the closed seal. Preserve conflicts and in-flight writers."""
        rows = self.conn.execute("SELECT s.id,p.begin_id,p.serial,p.release_ids FROM day_step s JOIN day_permit p "
                                 "ON p.plan=s.plan WHERE p.plan=?", (plan,)).fetchall()
        complete = True
        for ident, origin, serial, released in rows:
            record = self.get(ident)
            if record is None or record.state == 'not_sent':
                continue
            evidence = json.loads(record.evidence)
            if 'abandoned' in evidence:
                continue
            evidence["day_release"] = {"origin": origin, "serial": serial, "admitted": ident in json.loads(released)}
            if not self._day_proof(record, evidence):
                complete = False
                continue
            updated = self._save(self._reduce(record, evidence, now))
            complete &= updated.state in TERMINAL
        return complete

    def _settle(self, r, ev, now):
        r = replace(r, evidence=document(ev, limit=32768), updated=now)
        if r.state == "not_sent": return self._conflict(r, ev, now)
        if ev.get("conflict") or r.state == "conflict": return self._conflict(r, ev, now)
        ack = ev.get("ack"); job = ev.get("job")
        def result(ok, reason="", state="completed"):
            return replace(r, state=state, result_ok=ok, result_reason=reason)
        if r.policy == "query":
            return result(bool(ack["ok"]), "" if ack["ok"] else "query_refused") if ack else r
        if ack and not ack["ok"]:
            positive = (job and job["state"] == "done") or "enrollment_job" in ev or "binding" in ev
            if positive: return self._conflict(r, ev, now)
            error = ack["error"]
            refused = (r.policy in {"ordinary", "wg"} and error in REFUSALS
                       or json.loads(r.payload).get("day_permit") and error in {
                           "day_off", "day_revoked", "day_scope"}
                       or r.policy == "ordinary" and r.kind == "leave_pvp" and leave_refusal_guids(error, r.reserved_manifest)
                       or r.kind == "guild_grow" and _grow_refusal(error, r.reserved_manifest)
                       or r.policy == "wg" and error in {"no_wintergrasp", "no_online_members"}
                       or r.policy == "defaults" and (error in {"disabled", "busy", "busy:realm_owner"}
                           or error in {f"not_cast:{g}" for g in r.reserved_manifest})
                       or r.policy in {"ack", "result"} and error == "realm_off")
            if "bot" in ev or job or "origin_failure" in ev: refused = False
            if refused and r.kind == "leave_pvp" and leave_refusal_guids(error, r.reserved_manifest):
                return result(False, error, "completed")  # the named members, for the recall to leave out
            return result(False, "refused" if refused else "unknown", "completed" if refused else "unknown")
        if r.policy == "ack" and ack: return result(True)
        if _day_fishing(r) and "bot" in ev:
            bot = ev["bot"]
            succeeded = tuple(bot["guids"])
            skipped = tuple(s["guid"] for s in bot["skipped"])
            if (bot["state"] != "done" or bot["reason"] or set(succeeded) & set(skipped)
                    or set(succeeded + skipped) != set(r.reserved_manifest)):
                return result(False, "fishing_unproved", "unknown")
            if ack or r.transport_state == "settled":
                return result(bool(succeeded), "" if succeeded else "fishing_skipped")
            return r
        if r.policy == "wg":
            if "origin_failure" in ev: return result(False, "origin_failed", "unknown")
            return r
        if r.policy == "defaults" and "bot" in ev:
            bot = ev["bot"]; succeeded = tuple(bot["guids"]); skipped = tuple(s["guid"] for s in bot["skipped"])
            full = not set(succeeded) & set(skipped) and set(succeeded) | set(skipped) == set(r.reserved_manifest)
            ok = bot["state"] == "done" and bot["reason"] == "" and not skipped
            if not full: return result(False, "incomplete_defaults", "unknown")
            return result(ok, "" if ok else "defaults_failed") if ack or r.transport_state == "settled" else r
        if job:
            unchanged = (r.role == "root" and r.policy == "ordinary" and job.get("changed") is False
                         and job["guid"] in r.reserved_manifest and job["value"] == 0 and job["pvp_owner"] == ""
                         and not self.conn.execute("SELECT 1 FROM realm_action WHERE parent_id=? LIMIT 1",
                                                   (r.command_id,)).fetchone())
            if job["state"] == "failed" and (unchanged or _step_refused(r, job)):
                return result(False, STEP_REFUSED) if ack or r.transport_state == "settled" else r
            if job["state"] == "failed": return result(False, "job_failed", "unknown")
            if ack or r.transport_state == "settled": return result(True)
        return r

    def _finish(self, old, new, now):
        # Snapshot a valid parent before saving child evidence: a newly arriving
        # contradiction can invalidate a formerly clean proof. Reconcile it to
        # retained conflict atomically instead of refusing to read the parent.
        root = new if new.role == "root" else self.get(new.parent_id)
        self._save(new)
        if root.policy == "wg":
            root_old = root
            root = self._reconcile(root, now); self._save(root)
            if new.role != "root":
                self._prune(now=now)
                return self._transition(root_old, root)
            new = root
        self._prune(now=now)
        return self._transition(old, new)

    def observe_ack(self, ack, *, now):
        if type(ack) is not Ack: return Transition(False)
        identity(ack.id); integer(ack.ts, 0, 0x7FFFFFFFFFFFFFFF)
        if type(ack.ok) is not bool: raise ValueError("invalid action ack")
        text(ack.error, 0, 256)
        if ack.ok and ack.error: raise ValueError("invalid positive action ack")
        now = _now(now)
        with self.write_unit():
            old = self.get(ack.id)
            if old is None or old.transport_state == "not_entered": return Transition(False)
            ev = json.loads(old.evidence); incoming = {"ok": ack.ok, "error": ack.error}
            if "ack" in ev and ev["ack"] != incoming: ev["conflict"] = True
            else: ev["ack"] = incoming
            return self._finish(old, self._reduce(replace(old, transport_state="settled"), ev, now), now)

    def observe_send_error(self, command_id, safe_type, *, now):
        if type(safe_type) is not str or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", safe_type) is None: raise ValueError("invalid safe transport error")
        now = _now(now)
        with self.write_unit():
            old = self.get(command_id)
            if old is None or old.transport_state == "not_entered": return Transition(False)
            ev = json.loads(old.evidence)
            before_write = safe_type in {"NotConnected", "RealmDisabled"} and not any(k in ev for k in ("ack", "job", "bot", "enrollment_job", "origin_failure", "binding"))
            new = replace(old, transport_state="settled", send_error=safe_type, updated=now)
            if before_write and old.role == "root": new = replace(new, state="not_sent", result_ok=False, result_reason="not_sent")
            elif old.state not in TERMINAL and old.state != "conflict": new = replace(new, state="unknown", result_ok=False, result_reason="transport_unknown")
            if "job" in ev or "bot" in ev or "day_release" in ev and new.state != 'not_sent':
                new = self._reduce(new, ev, now)
            return self._finish(old, new, now)

    def observe_realm_job(self, ev, *, now):
        if type(ev) is not p.RealmJob: return Transition(False)
        integer(ev.ts, 0, 0x7FFFFFFFFFFFFFFF)
        now = _now(now); incoming = json.loads(document(_evidence(ev), limit=32768)); _realm_job(incoming, ev.id)
        if self.get(ev.id) is None: return Transition(False)  # another part's job takes no journal lock
        with self.write_unit():
            old = self.get(ev.id)
            if old is None or old.transport_state == "not_entered" or old.kind != ev.kind or old.policy in {"ack", "query", "defaults"} or _day_fishing(old): return Transition(False)
            # Only an ordinary leave or a rearm skips members, and only members of its own manifest.
            if ev.skipped and (old.policy != "ordinary" or old.kind not in SKIPPING_KINDS
                               or not set(ev.skipped) <= set(old.reserved_manifest)): return Transition(False)
            if (ev.released or ev.readback_guid) and (old.role != "root" or old.policy != "ordinary"
                    or old.kind != "leave_pvp" or not set(ev.released) <= set(old.reserved_manifest)
                    or ev.readback_guid and ev.readback_guid not in old.reserved_manifest): return Transition(False)
            data = json.loads(old.evidence)
            if old.policy == "wg":
                if not ev.pvp_owner or ev.guid != 0 or ev.state == "done" and not 1 <= ev.value <= len(old.reserved_manifest): return Transition(False)
                key = "enrollment_job" if ev.state == "done" else "origin_failure"
                others = [data[k]["pvp_owner"] for k in ("enrollment_job", "origin_failure") if k in data]
                if "binding" in data: others.append(data["binding"]["pvp_owner"])
                if any(t != ev.pvp_owner for t in others): data["conflict"] = True
            else:
                expected_token = json.loads(old.payload).get("pvp_owner", "")
                if ev.pvp_owner != expected_token: return Transition(False)
                if ev.state == "done":
                    expected_guid = old.reserved_manifest[0] if len(old.reserved_manifest) == 1 else 0
                    if old.policy == "result": expected_guid = json.loads(old.payload).get("guid", json.loads(old.payload).get("creator_guid"))
                    if old.policy == "cleanup": expected_guid = 0
                    if ev.guid != expected_guid or old.kind == "calendar_post" and ev.value == 0: return Transition(False)
                    if old.policy == "cleanup" and ev.value != len(old.reserved_manifest): return Transition(False)
                key = "job"
            if key in data and data[key] != incoming: data["conflict"] = True
            else: data[key] = incoming
            return self._finish(old, self._reduce(old, data, now), now)

    def observe_bot_job(self, ev, *, now):
        if type(ev) is not Job: return Transition(False)
        # Job is shared with Guild progress and scoped Training mutations.
        # Establish our dispatched command and exact receipt namespace before
        # applying the narrower terminal/default-accounting validator.
        if type(ev.id) is not str or self.get(ev.id) is None: return Transition(False)
        with self.write_unit():
            old = self.get(ev.id)
            if (old is None or old.role != "root" or (old.policy != "defaults" and not _day_fishing(old))
                    or old.transport_state == "not_entered" or ev.kind != old.kind
                    or ev.training_run != json.loads(old.payload)["training_run"]):
                return Transition(False)
            identity(ev.id); integer(ev.ts, 0, 0x7FFFFFFFFFFFFFFF)
            now = _now(now)
            incoming = json.loads(document(_evidence(ev), limit=32768)); _bot(incoming, ev.id)
            data = json.loads(old.evidence)
            if "bot" in data and data["bot"] != incoming: data["conflict"] = True
            else: data["bot"] = incoming
            return self._finish(old, self._reduce(old, data, now), now)

    def prepare_query(self, origin_id, query, *, now):
        now = _now(now); c = classify(query, child=True)
        if type(query) is not p.GetRealmPvp or query.origin_id != origin_id or query.pvp_owner: raise ValueError("invalid recovery query")
        with self.write_unit():
            root = self.get(origin_id)
            if root is None or root.policy != "wg" or root.state in TERMINAL or root.transport_state == "not_entered": raise ValueError("invalid query origin")
            if self.get(query.id) is not None: raise ValueError("query identity already enrolled")
            data = json.loads(root.evidence)
            if now < data.get("last_query", -1e30) + 10: raise ValueError("recovery query too soon")
            previous = self.get(data["query_id"]) if data.get("query_id") else None
            if previous is not None:
                if previous.transport_state != "settled" and previous.state != "not_sent": raise ValueError("query still outstanding")
                self.conn.execute("DELETE FROM realm_action WHERE command_id=?", (previous.command_id,))
            child = self._insert(ActionSpec(query.id, origin_id, "query", c.policy, root.owner, root.rank, c.kind, c.payload, (), root.guild, root.human), now)
            data.update(query_id=query.id, last_query=now)
            self._save(replace(root, evidence=document(data, limit=32768), updated=now))
            return child

    def observe_pvp(self, ev, *, now):
        if type(ev) is not p.RealmPvp: return Transition(False)
        integer(ev.ts, 0, 0x7FFFFFFFFFFFFFFF)
        now = _now(now); incoming = json.loads(document(_evidence(ev), limit=32768)); _status(incoming, ev.id)
        if self.get(ev.id) is None: return Transition(False)
        with self.write_unit():
            query = self.get(ev.id)
            if query is None or query.policy != "query" or query.transport_state == "not_entered": return Transition(False)
            root = self.get(query.parent_id); data = json.loads(root.evidence)
            if data.get("query_id") != query.command_id or ev.origin_id != root.command_id: return Transition(False)
            qdata = json.loads(query.evidence)
            if "status" in qdata and qdata["status"] != incoming: qdata["conflict"] = True
            else: qdata["status"] = incoming
            return self._finish(query, self._reduce(query, qdata, now), now)

    def _reconcile(self, root, now):
        data = json.loads(root.evidence)
        if root.state == "not_sent": return root
        query = self.get(data["query_id"]) if data.get("query_id") else None
        if query:
            qdata = json.loads(query.evidence)
            if qdata.get("conflict"): data["conflict"] = True
            ack = qdata.get("ack")
            candidate = qdata.get("status") if ack and ack["ok"] else None
            if candidate:
                binding = {k: candidate[k] for k in ("origin_id", "pvp_owner", "kind", "guild", "human", "origin_epoch", "members")}
                if (candidate["kind"] != "wintergrasp" or candidate["guild"] != root.guild or candidate["human"] != root.human
                        or not set(candidate["members"]) <= set(root.reserved_manifest)):
                    data["conflict"] = True
                elif "binding" in data and data["binding"] != binding: data["conflict"] = True
                else:
                    data["binding"] = binding; root = replace(root, native_manifest=tuple(candidate["members"]))
                    for key in ("enrollment_job", "origin_failure"):
                        if key in data and data[key]["pvp_owner"] != candidate["pvp_owner"]: data["conflict"] = True
                    previous = data.get("status")
                    if previous is None or candidate["revision"] > previous["revision"]:
                        if previous:
                            stages = {name: i for i, name in enumerate(("acquiring", "queued", "invited", "entering", "active", "ending", "cleaning", "clean", "unknown"))}
                            legal_cancel = (previous["stage"] == "cleaning" and candidate["stage"] == "ending"
                                            and candidate["application_fenced"] and not candidate["cleanup_id"])
                            if (previous["application_fenced"] and not candidate["application_fenced"]
                                    or previous["stage"] == "unknown" and candidate["stage"] != "unknown"
                                    or previous["stage"] == "clean" and candidate["stage"] != "clean"
                                    or stages[candidate["stage"]] < stages[previous["stage"]] and not legal_cancel): data["conflict"] = True
                        data["status"] = candidate
                    elif candidate["revision"] == previous["revision"] and candidate != previous: data["conflict"] = True
        ack = data.get("ack")
        if ack and not ack["ok"] and "binding" in data: data["conflict"] = True
        cleanup = self.get(data["cleanup_id"]) if data.get("cleanup_id") else None
        status = data.get("status")
        if status and status["stage"] in {"cleaning", "clean"} and status["cleanup_id"] in data.get("cleanup_ids", []):
            admitted = data.setdefault("cleanup_admitted", [])
            if status["cleanup_id"] not in admitted: admitted.append(status["cleanup_id"])
        for controller_id in data.get("cleanup_ids", []):
            controller = self.get(controller_id)
            if controller is None: raise ActionUnavailable("realm action evidence unavailable")
            controller_data = json.loads(controller.evidence)
            if controller_data.get("conflict") or controller.state == "conflict": data["conflict"] = True
            if controller_id in data.get("cleanup_admitted", []) and controller_data.get("ack", {}).get("ok") is False:
                data["conflict"] = True
        if cleanup:
            cdata = json.loads(cleanup.evidence)
            if cdata.get("conflict") or cleanup.state == "conflict": data["conflict"] = True
            cack = cdata.get("ack")
            if status and status["cleanup_id"] == cleanup.command_id and status["stage"] in {"cleaning", "clean"} and cack and not cack["ok"]: data["conflict"] = True
            if cleanup.state == "not_sent" and cleanup.transport_state == "not_entered":
                data["cleanup_id"] = ""; cleanup = None
            elif (status and status["stage"] == "ending" and status["application_fenced"] and not status["cleanup_id"]
                    and status["revision"] > cdata.get("dispatch_revision", U64)):
                canceled = data.setdefault("canceled", [])
                if cleanup.command_id not in canceled: canceled.append(cleanup.command_id)
                data["cleanup_id"] = ""; cleanup = None
        if data.get("conflict") or root.state == "conflict": return self._conflict(root, data, now)
        if status and status["stage"] == "unknown":
            return replace(root, state="unknown", evidence=document(data, limit=32768), result_ok=False, result_reason="native_unknown", updated=now)
        complete = False
        if cleanup:
            cdata = json.loads(cleanup.evidence)
            complete = cleanup.state == "completed" and cleanup.result_ok is True
            if (status and status["stage"] == "clean" and status["application_fenced"]
                    and status["cleanup_id"] == cleanup.command_id
                    and cleanup.transport_state == "settled" and root.transport_state == "settled"
                    and not (data.get("ack") and not data["ack"]["ok"])
                    and not (cdata.get("ack") and not cdata["ack"]["ok"])): complete = True
        if complete and root.transport_state == "settled":
            return replace(root, state="completed", evidence=document(data, limit=32768), result_ok=True, result_reason="", updated=now)
        return replace(root, evidence=document(data, limit=32768), updated=now)

    def prepare_cleanup(self, origin_id, command, *, now):
        now = _now(now); c = classify(command, child=True)
        if type(command) is not p.LeavePvp or c.policy != "cleanup": raise ValueError("invalid cleanup command")
        with self.write_unit():
            root = self.get(origin_id)
            if root is None or root.policy != "wg" or root.state in TERMINAL or root.state == "conflict": raise ValueError("invalid cleanup origin")
            data = json.loads(root.evidence); binding = data.get("binding"); status = data.get("status")
            if (binding is None or status is None or status["stage"] in {"unknown", "clean"} or data.get("cleanup_id")
                    or command.pvp_owner != binding["pvp_owner"] or tuple(command.guids) != root.native_manifest): raise ValueError("cleanup requires complete proved manifest")
            history = data.setdefault("cleanup_ids", [])
            if len(history) >= 17: raise ActionCapacity("cleanup replacement capacity")
            child = self._insert(ActionSpec(command.id, origin_id, "cleanup", c.policy, root.owner, root.rank,
                               c.kind, c.payload, c.reserved_manifest, root.guild, root.human), now)
            child = self._save(replace(child, evidence=document({"dispatch_revision": status["revision"]})))
            history.append(command.id); data["cleanup_id"] = command.id
            self._save(replace(root, evidence=document(data, limit=32768), updated=now))
            return child

    def recover(self, *, process_id, now):
        text(process_id, 1, 256); now = _now(now)
        with self.write_unit():
            self.holds()
            for old in self.records():
                if old.state == "prepared": self._save(replace(old, state="not_sent", result_ok=False, result_reason="restart_not_sent", updated=now))
                elif old.transport_state == "inflight":
                    new = replace(old, transport_state="settled", send_error="ProcessRestart",
                         state=old.state if old.state in TERMINAL or old.state == "conflict" else "unknown", updated=now)
                    ev = json.loads(new.evidence)
                    self._save(self._reduce(new, ev, now) if "job" in ev or "bot" in ev else new)
            for root in self.unresolved():
                # Older builds let a missing ACK override an already stored job.
                # Re-read that terminal, or the older ACK-only refusal shape.
                ev = json.loads(root.evidence)
                ack = ev.get("ack", {}).get("ok")
                legacy_refusal = (not root.send_error and root.result_reason == "unknown"
                                  and set(ev) <= {"ack", "failed_at"} and ack is False)
                if (root.state == "unknown" and root.transport_state == "settled"
                        and ("job" in ev or "bot" in ev or legacy_refusal)):
                    settled = self._reduce(replace(root, state="dispatched", result_ok=None, result_reason=""), ev, now)
                    if settled.state == "completed": self._save(settled)
            for root in self.unresolved():
                if root.policy == "wg": self._save(self._reconcile(root, now))
            return self.unresolved()

    def restart_release(self, *, started_ms, guild, human, now):
        """A later native process cannot retain an ordinary Recall reservation.

        Keep a completed row with a distinct result, like operator abandonment;
        this proves release, never that the interrupted operation succeeded.
        """
        integer(started_ms, 0, 0x7FFFFFFFFFFFFFFF)
        integer(guild); integer(human); now = _now(now)
        if not started_ms:
            return ()
        freed = []
        with self.write_unit():
            self.holds()  # unreadable or inconsistent history fails closed
            for old in self.unresolved():
                ev = json.loads(old.evidence)
                dispatched_start = ev.get("dispatch_started_ms")
                if ((old.guild, old.human) != (guild, human)
                        or not dispatched_start or started_ms <= dispatched_start
                        or not _restart_eligible(old, self._records("parent_id=?", (old.command_id,)))):
                    continue
                receipt = {"started_ms": started_ms, "at": now, "before": asdict(old)}
                self.conn.execute("INSERT INTO meta(key,value) VALUES (?,?)",
                                  (RESTART_RECEIPT + old.command_id, document(receipt)))
                self._save(replace(old, state="completed", result_ok=False, result_reason=RESTART_RELEASED,
                    evidence=document({**ev, "restart_released": now, "restart_started_ms": started_ms}, limit=32768),
                    updated=now))
                freed.append((old.command_id, old.kind, len(old.reserved_manifest)))
        for ident, kind, count in freed:
            log.info("realm_action_restart_released id=%s kind=%s members=%d", ident, kind, count)
        return tuple(ident for ident, _, _ in freed)

    def abandon(self, command_id, *, reason, now):
        """The operator's release of one unknown body move: completed, result abandoned, holding
        nobody. Only with the mind stopped, under its lock (realm release). The meta receipt keeps
        the time, his reason and the row as it was; the prune never deletes the row."""
        identity(command_id); now = _now(now)
        if not release_reason(reason): raise ValueError("a release needs a reason of 1 to 200 printable characters")
        with self.write_unit():
            self.holds()  # the whole journal reads before one row of it changes
            old = self.get(command_id)
            if old is None: raise ValueError("no such root")
            refusal = abandon_refusal(old, self._records("parent_id=?", (command_id,)))
            if refusal: raise ValueError(refusal)
            key = ABANDON_RECEIPT + command_id
            if self.conn.execute("SELECT 1 FROM meta WHERE key=?", (key,)).fetchone() is not None:
                raise ValueError("this root was already released once")
            ev = json.loads(old.evidence)
            receipt = {"at": now, "reason": reason, "seq": old.seq, "kind": old.kind, "policy": old.policy,
                       "owner": old.owner, "state": old.state, "result_reason": old.result_reason,
                       "created": old.created, "dispatched": old.dispatched,
                       "members": list(old.reserved_manifest), "evidence": ev}
            new = self._save(replace(old, state="completed", evidence=document({**ev, "abandoned": now}, limit=32768),
                                     result_ok=False, result_reason=ABANDONED, updated=now))
            self.conn.execute("INSERT INTO meta(key, value) VALUES (?, ?)", (key, document(receipt)))
            return new

    def _prunable(self, keep, now):
        """The settled roots the prune deletes now, children and all; none of them in flight."""
        roots = tuple(r for r in self._records("role='root' AND state IN ('completed','not_sent')") if not _durable(r))
        if any(r.owner.startswith("day:") and json.loads(r.payload).get("day_permit") for r in roots):
            pending_days = {r[0] for r in self.conn.execute("SELECT s.id FROM day_step s JOIN day_permit p "
                                                            "ON p.plan=s.plan WHERE p.state!='closed'")}
            roots = tuple(r for r in roots if r.command_id not in pending_days)
        protected = {r.command_id for r in roots if r.result_ok is False and "failed_at" in json.loads(r.evidence)
                     and (now is None or now < json.loads(r.evidence)["failed_at"] + 600)
                     or leave_skipped_guids(r) and (now is None or skipped_backoff(r, now))}
        newest = sorted((r for r in roots if r.command_id not in protected), key=lambda r: (r.updated, r.seq), reverse=True)
        retain = protected | {r.command_id for r in newest[:max(0, keep-len(protected))]}
        return tuple(r for r in roots if r.command_id not in retain and r.transport_state != "inflight"
                     and not any(c.transport_state == "inflight"
                                 for c in self._records("parent_id=?", (r.command_id,))))

    def _prune(self, keep=256, now=None):
        count = 0
        for root in self._prunable(keep, now):
            count += self.conn.execute("DELETE FROM realm_action WHERE parent_id=?", (root.command_id,)).rowcount
            count += self.conn.execute("DELETE FROM realm_action WHERE command_id=?", (root.command_id,)).rowcount
        return count

    def prune(self, *, keep=256, now=None):
        integer(keep, 0, 256)
        if now is not None: now = _now(now)
        if not self._prunable(keep, now): return 0  # read only: the queue's tick takes no lock for nothing
        with self.write_unit(): return self._prune(keep, now)
