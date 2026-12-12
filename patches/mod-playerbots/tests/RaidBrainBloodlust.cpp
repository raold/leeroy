// Patch 0081: Bloodlust and Heroism never go into a Sated raid, and one shaman per raid casts. RaidBrainPolicy.h and
// RaidBrainClaims.cpp are compiled as the module ships them; LustNow is cut from RaidBrain.cpp and run against fake
// game types. CMakeLists.txt checks the Sated and Exhaustion ids and that both shaman triggers ask LustNow.
#include "RaidBrainClaims.h"
#include "RaidBrainPolicy.h"

#include <cstdint>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, std::string const& what)
{
    if (!pass)
        throw std::runtime_error("raid brain bloodlust regression: " + what);
}
}  // namespace

// ---- Fake game boundary: only what LustNow touches.
constexpr uint32 SPELL_SATED = 57724;       // the module's ids, checked by CMakeLists.txt
constexpr uint32 SPELL_EXHAUSTION = 57723;
constexpr float LUST_FALLBACK_REACH = 40.0f;
enum : std::uint8_t
{
    EFFECT_0 = 0
};

struct ObjectGuid
{
    std::uint64_t raw = 0;
    std::uint64_t GetRawValue() const { return raw; }
};

class Map
{
};

class Player;

struct SpellEffectInfo
{
    float radius = 0.0f;
    float CalcRadius(Player* /*caster*/) const { return radius; }
};

class SpellInfo
{
public:
    SpellEffectInfo Effects[3];
};

class GroupReference
{
public:
    Player* source = nullptr;
    GroupReference* following = nullptr;
    GroupReference* next() { return following; }
    Player* GetSource() { return source; }
};

class Group
{
public:
    ObjectGuid guid;
    std::vector<GroupReference> refs;
    ObjectGuid GetGUID() const { return guid; }
    GroupReference* GetFirstMember() { return refs.empty() ? nullptr : &refs.front(); }
};

class Player
{
public:
    ObjectGuid guid;
    Group* group = nullptr;
    Map* map = nullptr;
    bool alive = true;
    bool inWorld = true;
    float distance = 10.0f;  // from the shaman in this test
    std::set<uint32> auras;

    Group* GetGroup() const { return group; }
    ObjectGuid GetGUID() const { return guid; }
    Map* GetMap() const { return map; }
    bool IsAlive() const { return alive; }
    bool IsInWorld() const { return inWorld; }
    bool HasAura(uint32 spellId) const { return auras.count(spellId) > 0; }
    bool IsWithinDistInMap(Player const* other, float reach) const { return other->distance <= reach; }
};

struct FakeValue
{
    uint32 value = 0;
    uint32 Get() const { return value; }
};

class FakeContext
{
public:
    std::map<std::string, FakeValue> ids;

    template <class T>
    FakeValue* GetValue(std::string const& name, std::string const& qualifier)
    {
        check(name == "spell id", "LustNow reads only spell ids");
        return &ids[qualifier];
    }
};

class PlayerbotAI
{
public:
    Player* bot = nullptr;
    FakeContext context;
    bool ready = true;  // what CanCastSpell answers: the spell off cooldown, enough mana
    int canCastAsked = 0;

    Player* GetBot() { return bot; }
    FakeContext* GetAiObjectContext() { return &context; }
    bool CanCastSpell(std::string const& /*name*/, Player* /*target*/)
    {
        ++canCastAsked;
        return ready;
    }
};

SpellInfo bloodlustInfo;
struct FakeSpellMgr
{
    SpellInfo const* GetSpellInfo(uint32 id) const { return id == 2825 ? &bloodlustInfo : nullptr; }
} fakeSpellMgr;
#define sSpellMgr (&fakeSpellMgr)

uint32 fakeNow = 0;
uint32 getMSTime() { return fakeNow; }

namespace RaidBrain
{
#include "RaidBrainLustNow.inc"
}  // namespace RaidBrain

namespace
{
struct Raid
{
    Map map;
    Group group;
    std::vector<Player> members;

    explicit Raid(std::size_t size, std::uint64_t id) : members(size)
    {
        group.guid.raw = id;
        group.refs.resize(size);
        for (std::size_t i = 0; i < size; ++i)
        {
            members[i].guid.raw = 0x1000 + i;
            members[i].group = &group;
            members[i].map = &map;
            group.refs[i].source = &members[i];
            group.refs[i].following = i + 1 < size ? &group.refs[i + 1] : nullptr;
        }
    }

    // The lust lands on everyone in its 100 yd; each of them is Sated for 10 minutes.
    void Lust()
    {
        for (Player& member : members)
            if (member.alive && member.distance <= 100.0f)
                member.auras.insert(SPELL_SATED);
    }
};
}  // namespace

int main()
{
    using namespace RaidBrain;
    bloodlustInfo.Effects[0].radius = 100.0f;

    // ---- The rule: under half of the members in reach Sated or Exhausted.
    {
        check(LustPays(25, 0) && LustPays(25, 12), "12 of 25 Sated still pays");
        check(!LustPays(25, 13) && !LustPays(25, 25), "13 of 25 Sated does not");
        check(!LustPays(2, 1), "half Sated does not pay");
        check(!LustPays(0, 0), "nobody in reach does not pay");
        LustClaim claim;
        check(TakeLust(claim, 7, 1000), "the first shaman takes the lust");
        check(!TakeLust(claim, 8, 2000), "another shaman holds");
        check(TakeLust(claim, 7, 2000) && claim.untilMs == 1000 + LUST_CLAIM_MS, "the holder keeps its deadline");
        check(TakeLust(claim, 8, 1000 + LUST_CLAIM_MS) && claim.claimer == 8, "after the deadline another may take it");
        check(ClaimLust(41, 7, 1000) && !ClaimLust(41, 8, 1000) && ClaimLust(42, 8, 1000),
              "the shared table keeps a claim per group");
    }

    // ---- The ICC log: three shamans in a 25-player raid. Stock lusted three times into a Sated raid.
    {
        Raid raid(25, 0x1F1000000000AAull);
        std::vector<PlayerbotAI> shamans(3);
        std::vector<LustMemo> memos(3);
        for (std::size_t i = 0; i < shamans.size(); ++i)
        {
            shamans[i].bot = &raid.members[i];
            shamans[i].context.ids["bloodlust"].value = 2825;
        }

        // Shamans 1 and 2 read the raid half a second before the pull (not Sated), then wait on their global cooldown.
        fakeNow = 99500;
        for (std::size_t i = 1; i < shamans.size(); ++i)
        {
            shamans[i].ready = false;
            check(!LustNow(&shamans[i], "bloodlust", memos[i]) && memos[i].pays, "a fresh raid pays");
            shamans[i].ready = true;
        }

        // Pull: all three can cast in the same tick. The first takes the raid's lust and casts; the others still hold
        // the reading from before the lust, so only the claim stops them.
        fakeNow = 100000;
        int lusts = 0;
        for (std::size_t i = 0; i < shamans.size(); ++i)
            if (LustNow(&shamans[i], "bloodlust", memos[i]))
            {
                check(i == 0, "the first shaman lusts");
                ++lusts;
                raid.Lust();
            }
        check(lusts == 1, "one lust at the pull");
        check(memos[1].pays && memos[2].pays, "the others were stopped by the claim, not by a fresh reading");

        // 43 s and 113 s later (the log's two Sated lusts) the others are ready again; the raid is still Sated.
        for (uint32 later : {43000u, 113000u})
        {
            fakeNow = 100000 + later;
            for (std::size_t i = 1; i < shamans.size(); ++i)
            {
                shamans[i].canCastAsked = 0;
                check(!LustNow(&shamans[i], "bloodlust", memos[i]), "no lust into a Sated raid");
                check(shamans[i].canCastAsked == 0, "a Sated raid is refused before CanCastSpell");
            }
        }

        // Sated wears off after 10 minutes: one shaman lusts again.
        fakeNow = 100000 + 600000;
        for (Player& member : raid.members)
            member.auras.clear();
        shamans[0].ready = false;  // its own lust is on cooldown
        lusts = 0;
        for (std::size_t i = 0; i < shamans.size(); ++i)
            if (LustNow(&shamans[i], "bloodlust", memos[i]))
            {
                check(i == 1, "the next ready shaman lusts");
                ++lusts;
                raid.Lust();
            }
        check(lusts == 1, "one lust once Sated is gone");
    }

    // ---- The reading: once a second, only living members in reach on the shaman's map, Exhaustion counts.
    {
        Raid raid(10, 0x1F1000000000BBull);
        PlayerbotAI shaman;
        shaman.bot = &raid.members[0];
        shaman.context.ids["heroism"].value = 2825;
        LustMemo memo;
        Map elsewhere;
        for (std::size_t i = 1; i <= 5; ++i)
            raid.members[i].auras.insert(SPELL_EXHAUSTION);
        fakeNow = 200000;
        check(!LustNow(&shaman, "heroism", memo), "5 of 10 Exhausted does not pay");
        raid.members[1].alive = false;
        raid.members[2].distance = 150.0f;
        raid.members[3].map = &elsewhere;
        fakeNow = 200999;
        check(!LustNow(&shaman, "heroism", memo), "the reading is kept for a second");
        fakeNow = 201000;
        check(LustNow(&shaman, "heroism", memo), "dead, distant and away members are not counted: 2 of 7 pays");
        raid.members[6].auras.insert(SPELL_SATED);
        raid.members[7].auras.insert(SPELL_SATED);
        fakeNow = 202000;
        check(!LustNow(&shaman, "heroism", memo), "4 of 7 Sated or Exhausted does not pay");

        // The dead do not dilute the share: 2 of the 3 living Sated refuses, though 2 of all 5 would pay.
        Raid wiped(5, 0x1F1000000000CCull);
        PlayerbotAI survivor;
        survivor.bot = &wiped.members[0];
        survivor.context.ids["heroism"].value = 2825;
        LustMemo survivorMemo;
        wiped.members[1].auras.insert(SPELL_SATED);
        wiped.members[2].auras.insert(SPELL_SATED);
        wiped.members[3].alive = false;
        wiped.members[4].alive = false;
        check(!LustNow(&survivor, "heroism", survivorMemo), "dead members are not counted");

        bloodlustInfo.Effects[0].radius = 0.0f;
        for (Player& member : raid.members)
            member.auras.clear();
        raid.members[2].distance = 39.0f;
        raid.members[4].distance = 41.0f;
        raid.members[4].auras.insert(SPELL_SATED);
        fakeNow = 300000;
        check(LustNow(&shaman, "heroism", memo), "a spell without a radius reads 40 yd");
        bloodlustInfo.Effects[0].radius = 100.0f;

        Player alone;
        alone.map = &raid.map;
        PlayerbotAI solo;
        solo.bot = &alone;
        solo.context.ids["heroism"].value = 2825;
        LustMemo soloMemo;
        check(LustNow(&solo, "heroism", soloMemo), "a shaman alone lusts when it is not Sated");
        alone.auras.insert(SPELL_EXHAUSTION);
        fakeNow = 301000;
        check(!LustNow(&solo, "heroism", soloMemo), "and not when it is Exhausted");
    }

    std::cout << "raid brain bloodlust regressions passed\n";
}
