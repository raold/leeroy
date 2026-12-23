// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The R8 capture's pure parts (`dojo tottdiag`, diagnostic only, no gate): what its start accepts, the three lines its
// sampler writes beside the playerbots engine trace, which members the hold keeps whole, the Enslave windows and the
// capture's end. Training builds drive them from the world (src/Runtime/DojoTottDiag.cpp); the readings registered
// for them are dojo/leeroy_dojo/realm/tott_diag.py's.

#ifndef MOD_DOJO_TOTT_R8_H
#define MOD_DOJO_TOTT_R8_H

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::TottR8
{
enum class Case : uint8_t
{
    Ghursha
};
char const* CaseName(Case kind);  // ghursha

struct Start
{
    Case kind = Case::Ghursha;
    std::string token;
};

// `dojo tottdiag start <case> <token>`; the refusals unknown_case, invalid_token, invalid_arguments.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

inline constexpr uint64_t SampleMs = 200;   // the sampler's period from Ghur'sha's release
inline constexpr uint64_t WatchMs = 120000; // the watch from his release: his Enslave at about 10, 40 and 70 s
inline constexpr uint32_t WindowsWanted = 3;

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
};
std::string RosterLine(Roster const& roster);     // dojo_tott_r8_roster bot= name= role=
std::string PartyLine(PartySample const& sample); // dojo_tott_r8_party ms= enslaved= charmed= enslaved_hp= ghursha_hp=
std::string BotLine(BotSample const& sample);     // dojo_tott_r8 ms= bot= role= alive= engine= ctarget= victim= forced=
                                                  // engaged= hostile=

char RoleOf(bool tank, bool healer);  // h for a healer, t for a tank, d otherwise
char EngineOf(uint8_t state);         // playerbots' BotState: c combat, n non-combat, d dead, r reaction, ? other

// The hold keeps a member whole only while it is alive and not held by Ghur'sha (76207, or any charm).
bool HoldsWhole(bool alive, bool enslaved);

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

enum class Ending : uint8_t
{
    None,
    Killed,
    Reset,
    Windows,
    Deadline
};
char const* EndingName(Ending ending);  // none, killed, reset, windows, deadline
Ending EndOf(bool ghurshaDead, bool ghurshaInFight, uint32_t closedWindows, uint64_t sinceReleaseMs);
}  // namespace Dojo::TottR8

#endif
