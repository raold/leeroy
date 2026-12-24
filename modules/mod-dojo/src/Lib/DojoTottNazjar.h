// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The capture's Naz'jar case's pure parts (`dojo tottdiag start nazjar`, diagnostic only, no gate): the line each
// case opens with, the sampler's three lines and the fight's events, each shield timed from its aura hooks, her adds
// tracked by guid (each death or despawn named once, with its own wave), the party's deaths, a kick paired with its
// kicker, the hooks' gate, the ruled re-run's hold and the case's end. Training builds drive them from the world
// (src/Runtime/DojoTottDiag.cpp); the readings registered for them (.superpowers nazjar-capture-design.md, corrected
// before any data) are dojo/leeroy_dojo/realm/tott_diag.py's.

#ifndef MOD_DOJO_TOTT_NAZJAR_H
#define MOD_DOJO_TOTT_NAZJAR_H

#include "DojoTottR8.h"

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace Dojo::TottR8
{
inline constexpr uint64_t NazjarWatchMs = 420000;  // the watch from her pull: both shields at a level-80 pace

// The line each case writes before its roster, so both cases can share one boot and one log.
std::string CaseLine(Case kind, bool held);  // dojo_tott_diag_case case= held=

// The sampler's lines, every SampleMs from her pull, ids and codes only (a guid is its raw value).
struct BossSample
{
    uint64_t ms;
    double hp;
    bool shield;       // 75683 on her
    uint32_t casting;  // the spell on her cast bar (her generic slot, else her channel: the shield's), or 0
};
struct MemberSample
{
    uint64_t ms, bot;
    char role;
    double hp, power;  // percentages; power is the member's own (the healer's mana)
    bool alive;
};
struct AddSample
{
    uint64_t ms, add;
    uint32_t entry;
    double hp;
    uint64_t victim;  // its melee victim, or 0
    uint32_t on;      // living members whose victim it is
};
std::string BossLine(BossSample const& sample);      // dojo_tott_nz_boss ms= hp= shield= casting=
std::string MemberLine(MemberSample const& sample);  // dojo_tott_nz_party ms= bot= role= hp= power= alive=
std::string AddLine(AddSample const& sample);        // dojo_tott_nz_add ms= add= entry= hp= victim= on=

// The events, each `dojo_tott_nz_event ms= event=<name>` and its fields.
// pull early= yd=: the nearest living bot's distance from her, na with none alive.
std::string PullLine(uint64_t ms, bool early, std::optional<double> yards);
// shield_raise wave=: RaiseShield (her shield cast begun, where her add counter restarts), the wave it summons.
std::string ShieldRaiseLine(uint64_t ms, uint32_t wave);
std::string ShieldUpLine(uint64_t ms, uint32_t shield);  // shield_up shield=
// shield_down shield= adds_alive= wave_alive= held_ms= mode=: every living add, then those of the shield's own wave
// (report-only); the mode is the core's AuraRemoveMode, by name.
std::string ShieldDownLine(uint64_t ms, uint32_t shield, uint32_t addsAlive, uint32_t waveAlive, uint64_t heldMs,
    std::string const& mode);
// add_died add= entry= wave= since_shield_ms=: its own wave, and the time since that wave's shield came up (0 before).
std::string AddDiedLine(uint64_t ms, uint64_t add, uint32_t entry, uint32_t wave, uint64_t sinceShieldMs);
// add_despawned add= entry= wave=: gone while alive (her evade despawns them), never a death.
std::string AddDespawnedLine(uint64_t ms, uint64_t add, uint32_t entry, uint32_t wave);
enum class Shock : uint8_t
{
    Cast,    // her Shock Blast begun: its victim
    Kicked,  // interrupted: the party member who kicked it, or 0 when no landed interrupt named one
    Done,    // completed: its victim
    Failed   // her cast bar emptied with neither its cast nor its cancel hook: its check failed at completion
};
// shock_cast victim=, shock_kicked by=, shock_done victim=, shock_failed victim=
std::string ShockLine(Shock shock, uint64_t ms, uint64_t unit);
std::string ShockCutLine(uint64_t ms, bool kick);  // shock_cut kick=: every cancel of it, a kick or not
std::string DeathLine(uint64_t ms, uint64_t bot, double nazjarHp);  // death bot= nazjar_hp=
std::string EndLine(uint64_t ms, Ending ending);                    // end ending=

// Each shield, from the aura hooks: the apply hook names it (a refresh of the aura up is not a new one), the remove
// hook ends it.
class ShieldClock
{
public:
    struct Drop
    {
        uint32_t shield;
        uint64_t heldMs;
    };
    std::optional<uint32_t> Applied(uint64_t ms);
    std::optional<Drop> Removed(uint64_t ms);
    bool Up() const { return up; }
    uint32_t Raised() const { return raised; }
    uint32_t Done() const { return done; }
    uint64_t LastUpMs() const { return upMs; }
    std::optional<uint64_t> UpMs(uint32_t shield) const;  // when shield `shield` (1, 2, ...) came up, if it did

private:
    bool up = false;
    uint32_t raised = 0, done = 0;
    uint64_t upMs = 0;
    std::vector<uint64_t> ups;
};

// Her adds, tracked by guid once seen: each death named once (an add first seen dead too), and an add gone while alive
// (her evade's despawn) named despawned, never dead. Each keeps the wave it was first seen in.
class AddWatch
{
public:
    struct Seen
    {
        uint64_t add;
        uint32_t entry;
        bool alive;
    };
    enum class Change : uint8_t
    {
        Died,
        Despawned
    };
    struct Event
    {
        Change change;
        uint64_t add;
        uint32_t entry, wave;
    };
    // `seen`: every add of hers found this tick (the tracked ones looked up by guid, new ones found around her; one
    // seen twice counts once); `wave`: her raises so far, a new add's own.
    std::vector<Event> Tick(std::vector<Seen> const& seen, uint32_t wave);
    std::vector<uint64_t> Living() const;  // the tracked living adds, to look up by guid
    uint32_t Alive() const { return uint32_t(living.size()); }
    uint32_t AliveIn(uint32_t wave) const;

private:
    struct Add
    {
        uint64_t add;
        uint32_t entry, wave;
    };
    std::vector<Add> living;
    std::vector<uint64_t> gone;  // dead or despawned: never tracked again
};

// The party's deaths: true once on each fall from alive to dead (first seen dead counts).
class Deaths
{
public:
    bool Tick(uint64_t bot, bool alive);

private:
    std::vector<uint64_t> down;
};

// A kick: her Shock Blast cut with its school locked, and the party member whose interrupt landed on her in the same
// tick, in either order. A cut nobody named by the next tick is a kick by 0; an interrupt that cut nothing names none.
class KickPairing
{
public:
    struct Kick
    {
        uint64_t ms, by;
    };
    std::optional<Kick> Cancelled(uint64_t ms);
    std::optional<Kick> Interrupter(uint64_t by, uint64_t ms);
    std::optional<Kick> Flush(uint64_t nowMs);

private:
    std::optional<uint64_t> cut;
    std::optional<Kick> landed;
};

// A kick: one of her cancelled cast's own schools locked at the cancel (masks as SpellSchoolMask). A lock lasts
// seconds and outlasts its kick, so a lock on any other school never counts.
bool CutByKick(uint32_t lockedSchools, uint32_t castSchools);
// The hooks listen only to an active capture, in Naz'jar's case, while it watches her fight (the map and instance
// checks follow in the runtime).
bool Listens(bool active, bool nazjar, bool watching);
// The hold runs only in the ruled re-run, and only until her second shield ends.
bool NazjarHolds(bool held, uint32_t shieldsDone);
// The wipe first (her evade follows it); her kill only with her boss state DONE; her reset when she is gone (her evade
// despawns her), a corpse without DONE or out of her fight; else the watch's end.
Ending NazjarEndOf(bool bossDone, bool inFight, bool wiped, uint64_t sincePullMs);
}  // namespace Dojo::TottR8

#endif
