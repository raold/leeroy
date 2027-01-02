// Patch 0125: Karsh's armour cools down from 9 stacks on. The tank's plan and both of its readers, compiled from the
// applied module with fake game boundaries, and the rule played through the 14 fights recorded at item level 245.
// Every failing check prints.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <string>
#include <vector>

#include "BRCKarshWay.h"
#include "BRCRules.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failures = 0;

void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc karsh wiring regression: " << what << "\n";
    ++failures;
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_KARSH_STEELBENDER = 39698,
    SPELL_SUPERHEATED_QUICKSILVER_ARMOR = 75846
};
float const BOSS_RANGE = 100.0f;
float const KARSH_HEATS = 5.0f;
float const KARSH_SPOT_REACHED = 1.5f;
float const KARSH_HOLD_MIN = 13.0f;

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    Position() = default;
    Position(float atX, float atY, float atZ) : x(atX), y(atY), z(atZ) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};
Position const KARSH_LAVA = Position(237.2951f, 784.7761f, 95.99241f);
// A one-liner in the module, so it is faked rather than extracted.
BrcRules::Point PointOf(Position const& at) { return { at.x, at.y }; }
uint32 getMSTime() { return 1000; }

struct ObjectGuid
{
    uint64 GetRawValue() const { return 7; }
};

struct Aura
{
    int stacks = 0;
    int msLeft = 0;
    int GetStackAmount() const { return stacks; }
    int GetDuration() const { return msLeft; }
};

struct Creature;
struct Map
{
    bool heroic = false;
    Creature* karsh = nullptr;
    bool IsHeroic() const { return heroic; }
    template <typename Who>
    bool CheckCollisionAndGetValidCoords(Who const*, float, float, float, float&, float&, float&) const
    {
        return true;
    }
};

struct Unit
{
    Position at;
    Map* map = nullptr;
    Map* GetMap() const { return map; }
    uint32 GetMapId() const { return BRC_MAP_ID; }
    uint32 GetInstanceId() const { return 1; }
    ObjectGuid GetGUID() const { return {}; }
    Position const& GetPosition() const { return at; }
    float GetPositionX() const { return at.x; }
    float GetPositionY() const { return at.y; }
    float GetPositionZ() const { return at.z; }
    float GetExactDist2d(Position const& other) const { return std::hypot(at.x - other.x, at.y - other.y); }
    Creature* FindNearestCreature(uint32 entry, float /*range*/) const
    {
        return entry == NPC_KARSH_STEELBENDER ? map->karsh : nullptr;
    }
};
struct Creature : Unit
{
    Unit* victim = nullptr;
    Aura armor;
    bool armored = false;
    bool IsInCombat() const { return true; }
    Unit* GetVictim() const { return victim; }
    Aura* GetAura(uint32 id) { return armored && id == SPELL_SUPERHEATED_QUICKSILVER_ARMOR ? &armor : nullptr; }
};
struct Player : Unit
{
    bool tank = true;
};
struct PlayerbotAI
{
    static bool IsTank(Player* player) { return player->tank; }
};

// The dojo's patch series, which CI applies before these tests, wraps the plan in Noted (BRCPlanHook.h), which hands
// back the plan it is given. It is inert here.
#if __has_include("BRCPlanHook.h")
#include "BRCPlanHook.h"
BrcRules::MovePlan Noted(Player* /*bot*/, BrcPlanHook::Kind /*kind*/, BrcRules::MovePlan plan) { return plan; }
#endif

// Patch 0128's way round a corner is compiled in BrcKarshPath.cpp. Here every straight line is free.
bool KarshWayRound(Player* /*bot*/, std::vector<BrcRules::Point> const& /*spots*/, float /*z*/, Position& /*to*/)
{
    check(false, "no way is searched where a straight line is free");
    return false;
}

#include "BrcEngagedBoss.inc"
#include "BrcBeamFreeSpot.inc"
#include "BrcBeamFirstFreeSpot.inc"
#include "BrcKarshTankedBy.inc"
#include "BrcKarshTankPlan.inc"
#include "BrcHoldsKarsh.inc"
#include "BrcKarshTankMove.inc"

namespace
{
enum class Does
{
    In,     // walks him into the lava
    Out,    // walks him out of it
    Stays,  // where it is, its stock moves held
    Free    // stock tanking
};

// Karsh and the bot he attacks, both `yards` from the lava's middle on the same side.
struct Scene
{
    Map map;
    Creature karsh;
    Player bot;
    Player other;
    Scene(float yards, int stacks, int msLeft)
    {
        map.karsh = &karsh;
        for (Unit* one : { static_cast<Unit*>(&karsh), static_cast<Unit*>(&bot), static_cast<Unit*>(&other) })
        {
            one->map = &map;
            one->at = Position(KARSH_LAVA.x + yards, KARSH_LAVA.y, KARSH_LAVA.z);
        }
        karsh.victim = &bot;
        karsh.armored = true;
        karsh.armor = { stacks, msLeft };
    }
    Does Ask()
    {
        Position to;
        bool const moves = BrcKarshTankMove(&bot, to);
        bool const held = BrcHoldsKarsh(&bot);
        check(!moves || held, "a tank on its way has its stock moves held");
        if (!moves)
            return held ? Does::Stays : Does::Free;
        float const from = std::hypot(to.x - KARSH_LAVA.x, to.y - KARSH_LAVA.y);
        check(from <= BrcRules::KARSH_SPOT_BEYOND + 0.1f || from >= KARSH_HOLD_MIN,
              "it walks into the lava or clear of it");
        return from < KARSH_HEATS ? Does::In : Does::Out;
    }
};

float const CLEAR = 15.0f;  // held out of the lava
float const IN_IT = 1.0f;

void TheTankLetsTheArmorRunOut()
{
    check(Scene(CLEAR, 8, 4999).Ask() == Does::In, "8 stacks with 4,999 ms left: back into the lava");
    for (int stacks : { 9, 10, 16 })
        for (int msLeft : { 5000, 4999, 1 })
            check(Scene(CLEAR, stacks, msLeft).Ask() == Does::Stays,
                  std::to_string(stacks) + " stacks with " + std::to_string(msLeft) + " ms left: it stays out");
    for (int stacks : { 9, 10 })
        for (int msLeft : { 17000, 4999 })
            check(Scene(IN_IT, stacks, msLeft).Ask() == Does::Out,
                  std::to_string(stacks) + " stacks in the lava, " + std::to_string(msLeft) + " ms left: out of it");
}

// Once it has run out the rule is the old one: back in, and there until 5 stacks.
void ThenItHeatsHimAgain()
{
    Scene cold(CLEAR, 0, 0);
    cold.karsh.armored = false;
    check(cold.Ask() == Does::In, "the armour has run out: back into the lava");
    for (int stacks = 1; stacks < 5; ++stacks)
        check(Scene(IN_IT, stacks, 17000).Ask() == Does::Stays, "it stays in while the armour heats again");
    check(Scene(IN_IT, 5, 17000).Ask() == Does::Out, "and leaves at 5 stacks");
}

void StacksNobodyCanReadChangeNothing()
{
    for (int stacks : { 0, -1 })
        for (int msLeft : { 17000, 4000, -1 })
            check(Scene(CLEAR, stacks, msLeft).Ask() == Does::In,
                  "an armour without readable stacks: into the lava, as before");
}

void OnlyTheTankHeFights()
{
    for (int stacks : { 4, 8, 9, 10 })
    {
        Scene elsewhere(CLEAR, stacks, 4000);
        elsewhere.karsh.victim = &elsewhere.other;
        check(elsewhere.Ask() == Does::Free, "a tank he isn't attacking neither walks nor is held");
        elsewhere.karsh.victim = nullptr;
        check(elsewhere.Ask() == Does::Free, "nor when he attacks nobody");
        Scene damage(CLEAR, stacks, 4000);
        damage.bot.tank = false;
        check(damage.Ask() == Does::Free, "nor does a bot that is no tank, though he attacks it");
    }
}

void HeroicStaysAsItWas()
{
    for (int stacks : { 5, 8, 9, 10, 16 })
    {
        Scene late(CLEAR, stacks, 4999), early(CLEAR, stacks, 5000);
        late.map.heroic = early.map.heroic = true;
        check(late.Ask() == Does::In, "heroic: back into the lava with under 5 s left, at any stacks");
        check(early.Ask() == Does::Stays, "heroic: out of it until then");
    }
}

// The rule played through a fight, 0.1 s at a time. Karsh reaches the lava 5 s into the fight and 2.4 s after the tank
// sets off again, takes a stack each second there, and is out 1.1 s after the tank turns round. So each trip ends when
// the recorded ones did (10, 25.5, 41, 56, 71.5 and 87 s), and always brings two stacks, where some of them had one.
struct Played
{
    int most = 0;
    int ranOut = 0;
    int coldMs = 0;  // the longest time without armour after it ran out
};
Played Play(int lengthMs, bool heroic)
{
    Played played;
    bool inside = false, enters = true;
    int stacks = 0, msLeft = 0, changeAt = 5000, nextStack = 0, coldSince = -1;
    for (int ms = 0; ms <= lengthMs; ms += 100)
    {
        if (stacks && (msLeft -= 100) <= 0)
        {
            stacks = msLeft = 0;
            coldSince = ms;
            ++played.ranOut;
        }
        bool const wants = BrcRules::KarshStep(stacks, msLeft, heroic) == BrcRules::LavaStep::Enter;
        if (wants != enters)
            changeAt = ms + (wants ? 2400 : 1100);
        enters = wants;
        if (ms >= changeAt)
            inside = enters;
        if (inside && ms >= nextStack)
        {
            played.most = std::max(played.most, ++stacks);
            msLeft = 17000;
            nextStack = ms + 1000;
            coldSince = -1;
        }
        if (coldSince >= 0)
            played.coldMs = std::max(played.coldMs, ms - coldSince);
    }
    return played;
}

void TheRecordedFights()
{
    struct Fight
    {
        int ms;
        int most;
    };
    for (Fight const& fight : std::vector<Fight>{ { 84660, 13 }, { 78824, 12 }, { 85799, 13 }, { 79725, 13 },
                                                  { 72294, 12 }, { 61213, 10 }, { 69221, 12 }, { 99807, 12 },
                                                  { 78382, 11 }, { 107219, 13 }, { 110283, 11 }, { 92160, 16 },
                                                  { 99309, 16 }, { 99030, 14 } })
    {
        std::string const which = "the fight of " + std::to_string(fight.ms) + " ms";
        Played const before = Play(fight.ms, true);
        check(before.most >= fight.most && !before.ranOut,
              which + ": the old rule brings at least the stacks it read, and never lets the armour run out");
        Played const now = Play(fight.ms, false);
        check(now.most == 10 && now.ranOut == 1, which + ": 10 stacks at most, and it runs out once");
        check(now.coldMs <= 2400, which + ": cold for no longer than the way back in");
        check(Play(fight.ms + 9000, false).most == 10, which + ": nor more when it lasts 9 s longer");
    }
    check(Play(400000, false).most == 10, "however long the fight lasts");
}
}  // namespace

int main()
{
    TheTankLetsTheArmorRunOut();
    ThenItHeatsHimAgain();
    StacksNobodyCanReadChangeNothing();
    OnlyTheTankHeFights();
    HeroicStaysAsItWas();
    TheRecordedFights();
    if (failures)
        return 1;
    std::cout << "brc karsh wiring ok\n";
    return 0;
}
