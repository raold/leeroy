// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The R8 capture's pure parts (`dojo tottdiag`, diagnostic only, no gate): what its start accepts, the six lines it
// writes beside the playerbots engine trace, which members the hold keeps whole, the Enslave windows, each hold's
// clock and damage tally, what becomes of a freed member, the damage hook's gate and the capture's end. Naz'jar's case
// adds its own (DojoTottNazjar.h).
// Training builds drive them from the world (src/Runtime/DojoTottDiag.cpp); the readings registered for them are
// dojo/leeroy_dojo/realm/tott_diag.py's.

#ifndef MOD_DOJO_TOTT_R8_H
#define MOD_DOJO_TOTT_R8_H

#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::TottR8
{
enum class Case : uint8_t
{
    Ghursha,
    Nazjar
};
char const* CaseName(Case kind);  // ghursha, nazjar

struct Start
{
    Case kind = Case::Ghursha;
    std::string token;
    bool held = false;  // Naz'jar's ruled re-run: the party kept whole until her second shield ends
};

// `dojo tottdiag start <case> <token>`, or `nazjar <token> held` for the re-run; the refusals unknown_case,
// invalid_token, invalid_arguments.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

inline constexpr uint64_t SampleMs = 200;   // the sampler's period from Ghur'sha's release
inline constexpr uint64_t WatchMs = 120000; // the watch from his release: his Enslave at about 10, 40 and 70 s
inline constexpr uint32_t WindowsWanted = 3;
inline constexpr uint64_t AfterMs = 15000;  // how long a freed member is left alone and read after its release
inline constexpr uint32_t EnslaveBuff = 76213;      // Ghur'sha's SPELL_ENSLAVE_BUFF, cast beside 76207
inline constexpr float TargetRangeYards = 60.0f;    // R8's TARGET_RANGE for the enslaved member (patch 0094)

// The lines, ids and codes only. A guid is its raw value: a player's is its counter, a creature's never collides.
struct Roster
{
    uint64_t bot;
    std::string name;  // the fixture's own synthetic name
    char role;         // t, h or d
};
struct PartySample
{
    uint64_t ms;        // since Ghur'sha's release
    uint64_t enslaved;  // the member under Enslave, or 0
    bool charmed;
    double enslavedPct;
    double ghurshaPct;
};
struct BotSample
{
    uint64_t ms;
    uint64_t bot;
    char role;
    bool alive;
    char engine;  // EngineOf: the bot's engine state
    uint64_t ctarget, victim, forced;  // its "current target", its melee victim, R8's TottForcedTarget (or 0)
    bool engaged, hostile;  // TottEngaged on Ghur'sha; the enslaved member a valid enemy for it
    bool range, los, sel;   // R8's own checks on the enslaved member: within 60 yd, in line of sight, selectable
};
// The end of a hold, read on the world tick the capture first sees the member free, before the hold heals anyone.
struct Release
{
    uint64_t ms;        // since Ghur'sha's release
    uint64_t enslaved;
    uint64_t heldMs;    // from the first tick the capture saw 76207 on it to the first tick without
    double hp;          // its health then
    uint64_t maxHealth; // its maximum health then: a break is R8's only if non-healer damage reached half of it
    bool alive;
    uint64_t by;        // the attacker whose hit last took it from above half to half or less, or 0
    char byRole;        // t, h or d for a party bot, x for anyone else, - for none
    bool cut;           // the capture ended while it was still held
};
struct DamageSource
{
    uint64_t ms, enslaved, by;
    char role;
    uint64_t amount;    // after absorbs, as the core deals it
    uint32_t hits;
};
std::string RosterLine(Roster const& roster);     // dojo_tott_r8_roster bot= name= role=
std::string PartyLine(PartySample const& sample); // dojo_tott_r8_party ms= enslaved= charmed= enslaved_hp= ghursha_hp=
std::string BotLine(BotSample const& sample);     // dojo_tott_r8 ms= bot= role= alive= engine= ctarget= victim= forced=
                                                  // engaged= hostile= range= los= sel=
std::string ReleaseLine(Release const& release);  // dojo_tott_r8_release ms= enslaved= held_ms= hp= max= alive= by=
                                                  // by_role= cut=
std::string DamageLine(DamageSource const& hit);  // dojo_tott_r8_damage ms= enslaved= by= role= amount= hits=
// What became of a member after its release: the party's swings and damage over time do not stop with the charm.
struct Aftermath
{
    uint64_t ms;       // since Ghur'sha's release, at the end of the reading
    uint64_t enslaved; // the member that was
    uint64_t afterMs;  // from its release to the end: the first tick at AfterMs, or less if it died, was taken again or
                       // the capture ended
    bool alive;
    double lowPct;     // its lowest health in that time
    uint64_t lost;     // the health damage took off it, never more than it had
    uint64_t party;    // the part of that its own party dealt
};
std::string AfterLine(Aftermath const& after);    // dojo_tott_r8_after ms= enslaved= after_ms= alive= low_hp= lost=
                                                  // party=

char RoleOf(bool tank, bool healer);  // h for a healer, t for a tank, d otherwise
char EngineOf(uint8_t state);         // playerbots' BotState: c combat, n non-combat, d dead, r reaction, ? other

// The hold keeps a member whole only while it is alive, not held by Ghur'sha (76207, or any charm) and not freed less
// than AfterMs ago: healed at once, a member the party would have killed would read as alive.
bool HoldsWhole(bool alive, bool enslaved, bool freed);

// The Enslave windows, from each sample's enslaved member: a window opens on a member and closes on a free sample or
// on another member.
class Windows
{
public:
    struct Window
    {
        uint64_t enslaved, fromMs, toMs;
    };
    void Sample(uint64_t enslaved, uint64_t ms);
    bool Open() const { return open.has_value(); }
    uint32_t Closed() const { return uint32_t(closed.size()); }
    std::vector<Window> const& All() const { return closed; }

private:
    std::optional<Window> open;
    std::vector<Window> closed;
};

// Each hold, timed per world tick: it starts on the first tick a member is under 76207 and ends on the first tick
// it is not (or another member is), or at the capture's end (Cut).
class EnslaveClock
{
public:
    struct Ended
    {
        uint64_t enslaved, fromMs, toMs;
    };
    std::optional<Ended> Tick(uint64_t enslaved, uint64_t ms);
    std::optional<Ended> Cut(uint64_t ms);
    bool Open() const { return held.has_value(); }

private:
    std::optional<Ended> held;
};

// The damage on the held member, by source in first-hit order, and who last took it from above half to half or
// less (Ghur'sha frees it at 50%).
class Tally
{
public:
    struct Source
    {
        uint64_t by;
        char role;
        uint64_t amount;
        uint32_t hits;
    };
    void Hit(uint64_t by, char role, uint64_t damage, uint64_t healthBefore, uint64_t maxHealth);
    uint64_t CrossedBy() const { return crossedBy; }
    char CrossedRole() const { return crossedRole; }
    std::vector<Source> const& Sources() const { return sources; }
    void Reset();

private:
    std::vector<Source> sources;
    uint64_t crossedBy = 0;
    char crossedRole = '-';
};

// Each freed member for AfterMs from its release, several at a time if need be. A hit counts from the moment 76207 is
// gone, which can be before the tick that reads the release.
class AfterWatch
{
public:
    std::optional<Aftermath> Held(uint64_t member, uint64_t ms);  // each tick it is held: its last reading ends here
    void Hit(uint64_t member, bool fromParty, uint64_t damage, uint64_t healthBefore, uint64_t maxHealth);
    void Freed(uint64_t member, uint64_t ms);
    std::optional<Aftermath> See(uint64_t member, uint64_t ms, bool alive, double pct);  // the line once it is over
    std::vector<Aftermath> Cut(uint64_t ms);  // the capture's end: every freed member's, short
    bool Watches(uint64_t member) const;      // freed, and its reading not over
    bool Open() const;                        // any such member

private:
    struct Watch
    {
        std::optional<uint64_t> freedMs;  // none while it is still held: only its hits count so far
        bool alive = true;
        double lowPct = 100.0;
        uint64_t lost = 0;
        uint64_t party = 0;
    };
    static Aftermath Read(uint64_t member, Watch const& watch, uint64_t ms);
    std::map<uint64_t, Watch> watches;
};

// The damage hook counts a hit only while the capture watches, in its own instance, on one of its party under 76207.
bool Counts(bool watching, bool sameInstance, bool partyMember, bool enslaved);

enum class Ending : uint8_t
{
    None,
    Killed,
    Reset,
    Windows,
    Deadline,
    Wipe  // Naz'jar's case: the party dead
};
char const* EndingName(Ending ending);  // none, killed, reset, windows, deadline, wipe
// The windows and the deadline wait for a freed member's reading (afterOpen), at most AfterMs past the deadline.
Ending EndOf(bool ghurshaDead, bool ghurshaInFight, uint32_t closedWindows, uint64_t sinceReleaseMs, bool afterOpen);
}  // namespace Dojo::TottR8

#endif
