// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// What Ozumat's fight does to the party, for a person to read, above all when the pull is lost: who took how much from
// what in each phase and dealt how much to what, how long each moved or did nothing in phase 2, the Faceless Sappers'
// health and deaths, whom each Blight Beast is after, and who stood in the Blight. No judge reads any of it. Apart from
// Run (DojoTott.h), so that nothing here can change a line the judge reads. The runtime feeds it from the world
// (src/Runtime/DojoTottWatch.cpp).

#ifndef MOD_DOJO_TOTT_OZUMAT_H
#define MOD_DOJO_TOTT_OZUMAT_H

#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <vector>

namespace Dojo::Tott
{
namespace Id
{
inline constexpr uint32_t BlightBeast = 44841;
inline constexpr uint32_t BlightPuddle = 83561;  // on whoever stands in a phase 2 Blight of Ozumat, and 6 s longer
inline constexpr uint32_t Fireball = 133;        // of the category every class's global cooldown is kept under
}

// Two from Ozumat's arrival, three once he can be attacked.
enum class OzumatPhase : uint8_t
{
    One = 1,
    Two,
    Three
};

// What one member took from one source in one phase, written as the pull ends.
struct HurtLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    OzumatPhase phase = OzumatPhase::One;
    uint64_t player = 0;
    uint32_t from = 0;              // the attacker's creature entry; 0: a player, or nobody
    std::optional<uint32_t> spell;  // 0: melee; none: the core named none
    uint32_t hits = 0;
    uint64_t damage = 0;            // the health it cost
    uint32_t hitMax = 0;            // the hardest single hit, with what it had over the health left
};
std::string FormatHurt(HurtLine const& line);

// What one member, pets and totems included, dealt to one kind of creature in one phase, written as the pull ends.
struct DealtLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    OzumatPhase phase = OzumatPhase::One;
    uint64_t player = 0;
    uint32_t to = 0;      // the creature's entry
    uint32_t hits = 0;
    uint64_t damage = 0;  // the health it cost
    uint32_t hitMax = 0;  // the hardest single hit, with what it had over the health left
};
std::string FormatDealt(DealtLine const& line);

// How one member spent phase 2, a reading a second while they lived, written as the pull ends.
struct PaceLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    uint64_t player = 0;
    uint32_t seconds = 0;
    uint32_t moving = 0;  // of them, those that found them on the move
    uint32_t idle = 0;    // and those after a second with nothing done and nothing waited for
};
std::string FormatPace(PaceLine const& line);

// A Sapper's death as it comes; or a living one's health, every 10 s and as the pull ends: when the killing stops, and
// how far the group was from phase 3.
struct SapperLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    uint32_t sapper = 0;  // its number in the pull, from 1
    bool died = false;
    double pct = 0.0;
    uint64_t ms = 0;      // into the pull
};
std::string FormatSapper(SapperLine const& line);

// Whom a Beast is after: a player by GUID; a member's pet, totem or guardian; any other creature; or nobody.
enum class AfterKind : uint8_t
{
    Nobody,
    Player,
    Pet,
    Npc
};
struct After
{
    AfterKind kind = AfterKind::Nobody;
    uint64_t player = 0;
    friend bool operator==(After const&, After const&) = default;
};

enum class BeastEvent : uint8_t
{
    Comes,
    Turns,  // after somebody else, or nobody any more
    Died,
    Gone    // despawned alive
};
struct BeastLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    uint32_t beast = 0;             // its number in the pull, from 1
    BeastEvent event = BeastEvent::Comes;
    After after;
    uint32_t alive = 0;             // the Beasts alive with this event
    uint64_t ms = 0;                // into the pull
};
std::string FormatBeast(BeastLine const& line);

std::string FormatPuddle(uint32_t instance, uint32_t pull, uint64_t player, uint32_t seconds);

// A member's death in the pull, as it comes.
struct DeathLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    OzumatPhase phase = OzumatPhase::One;
    uint64_t player = 0;
    uint64_t ms = 0;  // into the pull
};
std::string FormatDeath(DeathLine const& line);

// Whether a Blight has only just hit. Each hits whoever stands in it every half second, and what that leaves lasts 6 s,
// so the aura alone may be that of a member who has long walked out.
bool FreshFromBlight(int32_t maxMs, int32_t leftMs);

struct MemberNow
{
    bool moving = false;
    bool casting = false;     // a cast or a channel is on
    bool recovering = false;  // the global cooldown is on, or a target in reach awaits the next swing
};

// What the runtime reads of the fight each second.
struct OzumatNow
{
    bool there = false;       // Ozumat has come
    bool attackable = false;  // and can be attacked
    std::map<uint64_t, double> sappers;                       // the living ones' health
    std::map<uint64_t, After> beasts;                         // the living ones: whom each is after
    std::set<uint64_t> inBlight;                              // the living members in a phase 2 Blight
    std::map<uint64_t, MemberNow> members;                    // the living members
};

class OzumatWatch
{
public:
    explicit OzumatWatch(uint32_t instance) : instance(instance) { }
    // Each second. A pull begins with the first reading that finds the fight on, and ends with the first that does not.
    std::vector<std::string> Read(bool fighting, OzumatNow const& now, uint64_t nowMs);
    // A hit on a member as it is reckoned: its source, kept until the damage comes, in the same tick.
    void Struck(uint64_t player, uint64_t attacker, uint32_t spell, uint64_t nowMs);
    // The damage after armor and absorb, 0 too, with the health it finds.
    void Hurt(uint64_t player, uint64_t attacker, uint32_t from, uint32_t damage, uint32_t health, uint64_t nowMs);
    // A member's damage to a creature, pets' and totems' included, with the health it finds.
    void Dealt(uint64_t player, uint32_t to, uint32_t damage, uint32_t health);
    // A member's own swing or cast. Damage says nothing here: what they cast long ago may still tick.
    void Acted(uint64_t player);
    std::vector<std::string> Died(uint64_t guid, uint32_t entry, uint64_t nowMs);
    std::vector<std::string> MemberDied(uint64_t player, uint64_t nowMs);
    // The party has gone: the open pull's last lines. The next one's pulls are counted afresh.
    std::vector<std::string> Close(uint64_t nowMs);

private:
    struct Sapper
    {
        uint32_t number = 0;
        double pct = 0.0;
        bool died = false;
    };
    struct Beast
    {
        uint32_t number = 0;
        After after;
    };
    struct Tally
    {
        uint32_t hits = 0;
        uint64_t damage = 0;
        uint32_t hitMax = 0;
    };
    struct Pace
    {
        uint32_t seconds = 0;
        uint32_t moving = 0;
        uint32_t idle = 0;
    };
    struct Pull
    {
        uint64_t since = 0;
        OzumatPhase phase = OzumatPhase::One;
        std::map<std::tuple<OzumatPhase, uint64_t, uint32_t, std::optional<uint32_t>>, Tally> hurt;
        std::map<uint64_t, Sapper> sappers;
        std::map<uint64_t, Beast> beasts;  // the living
        uint32_t beastsSeen = 0;
        std::map<uint64_t, uint32_t> blightS;
        std::map<std::tuple<OzumatPhase, uint64_t, uint32_t>, Tally> dealt;
        std::map<uint64_t, Pace> pace;
        std::set<uint64_t> acted;            // since the last reading
        std::set<uint64_t> busy;             // with a cast or the global cooldown, at the last reading
        std::optional<uint64_t> sappersMs;   // when the living ones' health was last written, or first read
    };
    struct Note
    {
        uint64_t attacker = 0;
        uint32_t spell = 0;
        uint64_t atMs = 0;
    };
    static void Count(Tally& tally, uint32_t damage, uint32_t health);
    std::vector<std::string> End(uint64_t nowMs);

    uint32_t instance;
    uint32_t pulls = 0;
    std::optional<Pull> open;
    std::map<uint64_t, Note> notes;  // each member's last hit, until its damage comes
};
}  // namespace Dojo::Tott

#endif
