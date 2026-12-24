// The game boundaries under InvalidTargetValue::Calculate: units, a bot, its AI, the config and the values it reads.
// The rule itself, IsUnavailableCombatTarget and AttackersValue's two checks come from the applied module.
#ifndef INVALID_TARGET_FAKES_H
#define INVALID_TARGET_FAKES_H

#include <cstdint>
#include <functional>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

// Every failed check is printed, so one run names each clause that refuses a target.
int failures = 0;
void check(bool pass, char const* what)
{
    if (pass)
        return;
    ++failures;
    std::cerr << "FAIL: " << what << "\n";
}

enum UnitFields
{
    UNIT_FIELD_FLAGS
};
enum UnitFlags : uint32
{
    UNIT_FLAG_NON_ATTACKABLE = 0x00000002,
    UNIT_FLAG_IMMUNE_TO_PC = 0x00000100,
    UNIT_FLAG_NON_ATTACKABLE_2 = 0x00010000,
    UNIT_FLAG_NOT_SELECTABLE = 0x02000000
};
enum UnitState : uint32
{
    UNIT_STATE_ISOLATED = 0x00000001
};
enum PlayerFlags : uint32
{
    PLAYER_FLAGS_GHOST = 0x00000010
};
enum SpellSchoolMask : uint32
{
    SPELL_SCHOOL_MASK_NORMAL = 1,
    SPELL_SCHOOL_MASK_MAGIC = 126
};
enum CreatureType : uint32
{
    CREATURE_TYPE_HUMANOID = 7,
    CREATURE_TYPE_CRITTER = 8
};
enum TeamId
{
    TEAM_ALLIANCE,
    TEAM_HORDE
};
enum BotState
{
    BOT_STATE_COMBAT,
    BOT_STATE_NON_COMBAT
};

struct ObjectGuid
{
    bool player = false;
    bool IsPlayer() const { return player; }
    bool IsPet() const { return false; }
};
struct Map
{
};
Map tides;
Map elsewhere;

struct Unit;
struct Player;
struct Creature;
struct ThreatManager
{
    float GetThreat(Unit const*) const { return 0.0f; }
};

struct Unit
{
    using ControlSet = std::set<Unit*>;
    Map* map = &tides;
    uint32 mapId = 643;
    uint32 flags = 0;
    std::set<uint32> auras;
    bool alive = true;
    bool inWorld = true;
    bool visible = true;
    bool friendly = false;
    bool charmed = false;
    bool polymorphed = false;
    bool feared = false;
    bool isolated = false;  // Cyclone, Banish
    bool immune = false;    // to all damage: Ice Block, Divine Shield
    bool pvp = false;
    bool los = true;
    float distance = 10.0f;
    ThreatManager threat;

    virtual ~Unit() = default;
    virtual bool IsPlayer() const { return false; }
    virtual Player* ToPlayer() { return nullptr; }
    virtual Player const* ToPlayer() const { return nullptr; }
    virtual Creature* ToCreature() { return nullptr; }
    ObjectGuid GetGUID() const { return {IsPlayer()}; }
    Map* GetMap() const { return map; }
    uint32 GetMapId() const { return mapId; }
    uint32 GetZoneId() const { return 1; }
    uint32 GetAreaId() const { return 1; }
    bool IsInWorld() const { return inWorld; }
    bool IsVisible() const { return visible; }
    bool IsAlive() const { return alive; }
    bool isDead() const { return !alive; }
    bool HasSpiritOfRedemptionAura() const { return false; }
    bool HasFlag(UnitFields, uint32 mask) const { return flags & mask; }
    bool HasUnitFlag(UnitFlags flag) const { return flags & flag; }
    bool HasUnitState(UnitState) const { return isolated; }
    bool HasFearAura() const { return feared; }
    bool HasAura(uint32 spell) const { return auras.count(spell); }
    bool IsPolymorphed() const { return polymorphed; }
    bool IsCharmed() const { return charmed; }
    bool IsFriendlyTo(Unit const* other) const { return friendly || other->friendly; }
    bool IsImmunedToDamage(SpellSchoolMask) const { return immune; }
    bool IsInCombat() const { return true; }
    bool IsPvP() const { return pvp; }
    bool IsFFAPvP() const { return false; }
    uint32 GetCreatureType() const { return CREATURE_TYPE_HUMANOID; }
    ThreatManager& GetThreatMgr() { return threat; }
    Unit* GetVictim() const { return nullptr; }
    Player* GetCharmerOrOwnerPlayerOrPlayerItself() const { return nullptr; }
};

struct CharmInfo
{
    void SetIsCommandAttack(bool) {}
};
struct Creature : Unit
{
    Creature* ToCreature() override { return this; }
    bool IsInEvadeMode() const { return false; }
    bool isTappedBy(Player const*) const { return true; }
    bool IsInCombatWith(Unit const*) const { return true; }
    bool hasLootRecipient() const { return true; }
    void AttackStop() {}
    CharmInfo* GetCharmInfo() { return nullptr; }
};

struct Group;
struct DuelInfo
{
    Unit* Opponent = nullptr;
};
struct Player : Unit
{
    TeamId team = TEAM_ALLIANCE;
    bool ghost = false;
    bool healer = false;
    Group* group = nullptr;
    DuelInfo* duel = nullptr;
    ControlSet m_Controlled;
    bool IsPlayer() const override { return true; }
    Player* ToPlayer() override { return this; }
    Player const* ToPlayer() const override { return this; }
    TeamId GetTeamId(bool) const { return team; }
    bool HasPlayerFlag(PlayerFlags) const { return ghost; }
    Group* GetGroup() const { return group; }
    bool CanSeeOrDetect(Unit const* unit) const { return unit->visible; }
    bool IsWithinLOSInMap(Unit const* unit) const { return unit->los; }
    bool IsWithinDistInMap(Unit const* unit, float range) const { return unit->distance <= range; }
    // As the core judges it: never a friend, nor a unit whose flags forbid it.
    bool IsValidAttackTarget(Unit const* unit) const
    {
        return !unit->friendly &&
               !(unit->flags & (UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_NON_ATTACKABLE_2 | UNIT_FLAG_NOT_SELECTABLE));
    }
};

class Strategy;
class PlayerbotAI
{
public:
    explicit PlayerbotAI(Player* player) : bot(player) {}
    static bool IsHeal(Player* player) { return player->healer; }
    Player* GetBot() const { return bot; }
    Player* GetMaster() const { return nullptr; }
    bool HasStrategy(char const*, BotState) const { return false; }
    // What the encounter's forced target asks: whether any combat strategy forces one, and the strategies themselves.
    bool HasForcedTarget() const { return forces; }
    std::vector<std::string> GetStrategies(BotState state) const
    {
        return state == BOT_STATE_COMBAT ? names : std::vector<std::string>{};
    }
    Strategy* GetStrategy(std::string const& name, BotState) const
    {
        ++asked;
        for (std::size_t i = 0; i < names.size(); ++i)
            if (names[i] == name)
                return strategies[i];
        return nullptr;
    }

    bool forces = false;
    std::vector<std::string> names;
    std::vector<Strategy*> strategies;
    mutable int asked = 0;

private:
    Player* bot;
};
PlayerbotAI* theAI = nullptr;
#define GET_PLAYERBOT_AI(player) theAI

struct PlayerbotAIConfig
{
    bool prohibited = false;
    bool IsPvpProhibited(uint32, uint32) const { return prohibited; }
};
PlayerbotAIConfig sPlayerbotAIConfig;

class AttackersValue
{
public:
    static bool IsPossibleTarget(Unit* attacker, Player* bot, float range = 100.0f);
    static bool IsValidTarget(Unit* attacker, Player* bot);
};

// The bot's values by name. A name the rule reads that is not here is a mistake, not a null.
Unit* currentTarget = nullptr;
Unit* rtiTarget = nullptr;
Unit* enemyPlayer = nullptr;
std::function<Unit*()> encounterForcedTarget;
int forcedReads = 0;
Unit* ValueNamed(std::string const& name)
{
    if (name == "current target")
        return currentTarget;
    if (name == "rti target")
        return rtiTarget;
    if (name == "enemy player target")
        return enemyPlayer;
    if (name == "encounter forced target")
    {
        ++forcedReads;
        return encounterForcedTarget();
    }
    throw std::logic_error("no such value: " + name);
}
#define AI_VALUE(type, name) ValueNamed(name)

class InvalidTargetValue
{
public:
    InvalidTargetValue(Player* player, std::string const& what) : botAI(theAI), bot(player), qualifier(what) {}
    bool Calculate();

private:
    PlayerbotAI* botAI;
    Player* bot;
    std::string qualifier;
};

#include "ForcedUnavailable.inc"
#include "ForcedPossibleTarget.inc"
#include "ForcedValidTarget.inc"
#include "ForcedInvalidTarget.inc"

#endif
