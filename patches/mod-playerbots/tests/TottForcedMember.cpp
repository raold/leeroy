// Patch 0103: the encounter's forced target, from Throne of the Tides' strategy to "invalid target". The value, the
// strategy's answer, R8's member and the rule that reads them come from the applied module; the fight and the group
// are game boundaries.
#include "InvalidTargetFakes.h"
#include "TOTTRules.h"

struct GroupReference
{
    Player* member = nullptr;
    GroupReference* following = nullptr;
    Player* GetSource() const { return member; }
    GroupReference* next() const { return following; }
};
struct Group
{
    GroupReference* first = nullptr;
    GroupReference* GetFirstMember() const { return first; }
};

class Strategy
{
public:
    explicit Strategy(PlayerbotAI* ai) : botAI(ai) {}
    virtual ~Strategy() = default;
    virtual Unit* GetForcedTarget() { return nullptr; }

protected:
    PlayerbotAI* botAI;
};
class CataDungeonTottStrategy : public Strategy
{
public:
    using Strategy::Strategy;
    Unit* GetForcedTarget() override;
};
class EncounterForcedTargetValue
{
public:
    explicit EncounterForcedTargetValue(PlayerbotAI* ai) : botAI(ai) {}
    Unit* Calculate();

private:
    PlayerbotAI* botAI;
};

namespace
{
float const TARGET_RANGE = 60.0f;
Creature ghursha;
Creature tempestWitch;
bool fighting = true;
}  // namespace

Creature* TottEngaged(Player*, uint32 entry)
{
    return entry == NPC_MINDBENDER_GHURSHA && fighting ? &ghursha : nullptr;
}
// The other rules' targets (R2, R9 to R11): creatures, which "invalid target" accepts without any help.
Unit* TottForcedTarget(Player*) { return &tempestWitch; }

#include "ForcedAttackable.inc"
#include "ForcedTottEnslavedMember.inc"
#include "ForcedTottStrategy.inc"
#include "ForcedValue.inc"

int main()
{
    Player dps;
    Player member;
    GroupReference second{&member, nullptr};
    GroupReference first{&dps, &second};
    Group group{&first};
    dps.group = &group;
    member.group = &group;

    PlayerbotAI ai(&dps);
    theAI = &ai;
    Strategy plain(&ai);
    CataDungeonTottStrategy tott(&ai);
    EncounterForcedTargetValue value(&ai);
    encounterForcedTarget = [&] { return value.Calculate(); };
    auto const invalid = [&] { return InvalidTargetValue(&dps, "current target").Calculate(); };

    auto const enslave = [&]
    {
        member.charmed = true;
        member.friendly = false;
        member.auras = {SPELL_GHURSHA_ENSLAVE};
    };
    auto const release = [&]
    {
        member.charmed = false;
        member.friendly = true;
        member.auras.clear();
    };

    // The strategy answers R8's member, and only that.
    release();
    check(!tott.GetForcedTarget(), "R8: no enslaved member, no forced target, whatever the other rules give");
    enslave();
    check(tott.GetForcedTarget() == &member, "R8: a damage dealer or the tank is held on the enslaved member");
    dps.healer = true;
    check(!tott.GetForcedTarget(), "R8: a healer is not");
    dps.healer = false;
    member.auras.clear();
    check(!tott.GetForcedTarget(), "a member charmed by anything but Enslave is not named");
    enslave();
    member.friendly = true;
    check(!tott.GetForcedTarget(), "a member who is a friend again is not named, whatever auras are left");
    member.friendly = false;
    fighting = false;
    check(!tott.GetForcedTarget(), "without Ghur'sha in the fight nobody is named");
    fighting = true;
    member.distance = 61.0f;
    check(!tott.GetForcedTarget(), "a member past 60 yd is not named");
    member.distance = 10.0f;
    member.los = false;
    check(!tott.GetForcedTarget(), "a member out of sight is not named");
    member.los = true;
    member.alive = false;
    check(!tott.GetForcedTarget(), "a dead member is not named");
    member.alive = true;

    // The value: empty by default, the first answer of the combat strategies, worked out anew on every read.
    ai.names = {"plain", "gone", "cata-tott"};
    ai.strategies = {&plain, nullptr, &tott};
    ai.forces = false;
    check(!value.Calculate() && !ai.asked, "no strategy forces a target: the value is empty and asks none of them");
    ai.forces = true;
    check(value.Calculate() == &member, "the value is the one strategy's answer, past those that have none");
    release();
    check(!value.Calculate(), "the value keeps nothing from the last read");
    ai.names = {"plain"};
    ai.strategies = {&plain};
    enslave();
    check(!value.Calculate(), "a strategy that overrides nothing forces nothing");
    ai.names = {"plain", "gone", "cata-tott"};
    ai.strategies = {&plain, nullptr, &tott};

    // The whole chain, on an unflagged member of the bot's own faction, as the capture had them.
    currentTarget = &member;
    check(!invalid(), "the enslaved member is a valid target for the whole enslave");
    check(!invalid(), "and on the next read");
    release();
    check(invalid(), "the read after the release refuses the freed member");
    member.charmed = true;
    member.friendly = false;
    check(invalid(), "a teammate somebody else charms stays off limits in the same fight");
    enslave();
    dps.healer = true;
    check(invalid(), "a healer never keeps the enslaved member as a target");
    dps.healer = false;
    ai.names = {"plain"};
    ai.strategies = {&plain};
    ai.forces = false;
    check(invalid(), "without the dungeon's strategy the enslaved member stays off limits");

    if (failures)
        return 1;
    std::cout << "tott forced member: ok\n";
    return 0;
}
