// Patch 0115: what a member uses against Rom'ogg's The Skullcracker when it cannot get out of its reach. The real
// functions (BRCTriggers.cpp, BRCActions.cpp, BRCScripts.cpp) are compiled against fake game objects, as the escape's
// wiring test does. The spells carry what the client's Spell.dbc gives each (read on 2026-12-25). Every case is read
// before the program fails.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <list>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "BRCDefenses.h"
#include "BRCRules.h"

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using int32 = std::int32_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;
using Milliseconds = std::chrono::milliseconds;

namespace
{
int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc defense wiring regression: " << what << "\n";
    ++failed;
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_ROMOGG_BONECRUSHER = 39665,
    NPC_CHAINS_OF_WOE = 40447,
    SPELL_SKULLCRACKER_BLOW = 75428,
    SPELL_THE_SKULLCRACKER = 75543
};
float const BOSS_RANGE = 100.0f;
float const CHAIN_NEAR_ROMOGG = 60.0f;
float const SKULLCRACKER_SAFE = BrcRules::SKULLCRACKER_SAFE;

enum CurrentSpellTypes
{
    CURRENT_MELEE_SPELL = 0,
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_MAX_SPELL = 4
};
enum BotState
{
    BOT_STATE_COMBAT = 0
};
enum SpellState
{
    SPELL_STATE_PREPARING = 1,
    SPELL_STATE_CASTING = 2,
    SPELL_STATE_DELAYED = 5
};
enum SpellEffects : uint32
{
    SPELL_EFFECT_SCHOOL_DAMAGE = 2,
    SPELL_EFFECT_APPLY_AURA = 6,
    SPELL_EFFECT_LEAP = 29
};
enum AuraType : uint32
{
    SPELL_AURA_NONE = 0,
    SPELL_AURA_MOD_ROOT = 26,
    SPELL_AURA_SCHOOL_IMMUNITY = 39,
    SPELL_AURA_DAMAGE_IMMUNITY = 40,
    SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN = 87,
    SPELL_AURA_DEFLECT_SPELLS = 287
};
enum Targets : uint32
{
    TARGET_UNIT_CASTER = 1,
    TARGET_UNIT_TARGET_ENEMY = 6,
    TARGET_UNIT_TARGET_ALLY = 21,
    TARGET_UNIT_TARGET_RAID = 57
};
enum SpellSchoolMask : uint32
{
    SPELL_SCHOOL_MASK_NORMAL = 1
};
enum SpellMissInfo
{
    SPELL_MISS_NONE = 0,
    SPELL_MISS_IMMUNE = 7,
    SPELL_MISS_DEFLECT = 9
};
enum SpellEffIndex : uint8
{
    EFFECT_0 = 0
};
enum TriggerCastFlags : uint32
{
    TRIGGERED_NONE = 0,
    TRIGGERED_IGNORE_GCD = 1,
    TRIGGERED_IGNORE_POWER_AND_REAGENT_COST = 4
};
enum SpellCastResult
{
    SPELL_FAILED_NOT_READY = 0,
    SPELL_FAILED_ONLY_SHAPESHIFT = 1,
    SPELL_FAILED_TARGET_AURASTATE = 2,
    SPELL_CAST_OK = 255
};
enum Powers : uint32
{
    POWER_MANA = 0,
    MAX_POWERS = 7
};
enum UnitMoveType
{
    MOVE_RUN = 1
};

// The core's: the same all through one update of the world.
uint32 now = 1000000;
namespace GameTime
{
Milliseconds GetGameTimeMS() { return Milliseconds(now); }
}  // namespace GameTime
using namespace std::chrono_literals;

// The log: each line as the format fills it, "{}" and "{:.2f}" alike.
std::vector<std::string> logged;
void Fill(std::ostringstream& out, std::string const& format, std::size_t at) { out << format.substr(at); }
template <typename First, typename... Rest>
void Fill(std::ostringstream& out, std::string const& format, std::size_t at, First const& first, Rest const&... rest)
{
    std::size_t const open = format.find('{', at);
    std::size_t const close = format.find('}', open);
    out << format.substr(at, open - at);
    if (format.compare(open, close - open + 1, "{:.2f}") == 0)
    {
        std::ostringstream fixed;
        fixed.setf(std::ios::fixed);
        fixed.precision(2);
        fixed << first;
        out << fixed.str();
    }
    else
        out << first;
    Fill(out, format, close + 1, rest...);
}
template <typename... Args>
void Log(char const* filter, std::string const& format, Args const&... args)
{
    std::ostringstream out;
    Fill(out, format, 0, args...);
    logged.push_back(std::string(filter) + ": " + out.str());
}
#define LOG_INFO(filter, ...) Log(filter, __VA_ARGS__)

struct TargetOf
{
    uint32 target = 0;
    Targets GetTarget() const { return Targets(target); }
};
struct Player;
struct SpellEffectInfo
{
    uint32 Effect = 0;
    uint32 ApplyAuraName = 0;
    int32 MiscValue = 0;
    int32 BasePoints = 0;  // as the core keeps it: the value less the die
    TargetOf TargetA;
    int32 DieSides = 1;
    bool IsEffect(SpellEffects effect) const { return Effect == effect; }
    int32 CalcValue(Player const* caster = nullptr) const;  // with the caster's glyphs, if it is given
    float CalcRadius(Player* /*caster*/) const { return 20.0f; }
};
struct SpellInfo
{
    uint32 Id = 0;
    std::vector<SpellEffectInfo> Effects;
    uint32 recovery = 0;
    int32 duration = 0;
    float range = 0.0f;
    uint32 castTime = 0;
    bool channeled = false;
    bool passive = false;
    uint32 next = 0;  // the next rank
    uint32 PowerType = POWER_MANA;
    int32 cost = 0;
    bool HasAura(AuraType type) const
    {
        return std::any_of(Effects.begin(), Effects.end(),
                           [type](SpellEffectInfo const& effect) { return effect.ApplyAuraName == type; });
    }
    bool IsPassive() const { return passive; }
    bool IsChanneled() const { return channeled; }
    uint32 CalcCastTime() const { return castTime; }
    uint32 GetRecoveryTime() const { return recovery; }
    int32 GetMaxDuration() const { return duration; }
    float GetMaxRange(bool /*positive*/ = false) const { return range; }
    SpellInfo const* GetNextRankSpell() const;
    bool IsRankOf(SpellInfo const* other) const;
    SpellSchoolMask GetSchoolMask() const { return SPELL_SCHOOL_MASK_NORMAL; }
    int32 CalcPowerCost(Player const* /*caster*/, SpellSchoolMask /*school*/) const { return cost; }
};
enum SpellGroupStackRule
{
    SPELL_GROUP_STACK_RULE_DEFAULT,
    SPELL_GROUP_STACK_RULE_EXCLUSIVE
};
struct SpellMgr
{
    std::map<uint32, SpellInfo> spells;
    std::set<uint32> group;  // one group of spells of which only one stands on a target
    SpellGroupStackRule CheckSpellGroupStackRules(SpellInfo const* one, SpellInfo const* other) const
    {
        return group.count(one->Id) && group.count(other->Id) ? SPELL_GROUP_STACK_RULE_EXCLUSIVE
                                                              : SPELL_GROUP_STACK_RULE_DEFAULT;
    }
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const it = spells.find(id);
        return it == spells.end() ? nullptr : &it->second;
    }
};
SpellMgr spellMgr;
#define sSpellMgr (&spellMgr)
SpellInfo const* SpellInfo::GetNextRankSpell() const { return spellMgr.GetSpellInfo(next); }
bool SpellInfo::IsRankOf(SpellInfo const* other) const
{
    for (SpellInfo const* rank = this; rank; rank = rank->GetNextRankSpell())
        if (rank->Id == other->Id)
            return true;
    for (SpellInfo const* rank = other; rank; rank = rank->GetNextRankSpell())
        if (rank->Id == Id)
            return true;
    return false;
}

struct Config
{
    bool BrcSkullcrackerDefenses = true;
};
Config sPlayerbotAIConfig;

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    uint32 GetCounter() const { return uint32(raw & 0xFFFFFFFF); }
    bool operator==(ObjectGuid const& other) const { return raw == other.raw; }
};
struct TargetInfo
{
    ObjectGuid targetGUID;
    SpellMissInfo missCondition = SPELL_MISS_NONE;
};
struct WorldObject;
struct Unit;
struct SpellCastTargets
{
    Unit* unit = nullptr;
    void SetUnitTarget(Unit* to) { unit = to; }
};
struct Spell
{
    Spell() = default;
    Spell(Player* bot, SpellInfo const* spell, TriggerCastFlags flags);
    // As the core's: the caster's cooldown, stance and shield, the global cooldown unless told not to ask, and what the
    // spell's scripts say, but those only once they are loaded, which a cast does and playerbots' own check doesn't.
    SpellCastResult CheckCast(bool strict) const;
    void LoadScripts() { scripts = true; }

    SpellInfo info;
    int32 left = 0;
    uint32 state = SPELL_STATE_PREPARING;
    WorldObject* caster = nullptr;
    std::list<TargetInfo> targets;
    SpellCastTargets m_targets;
    TriggerCastFlags flags = TRIGGERED_NONE;
    bool scripts = false;
    uint32 getState() const { return state; }
    int32 GetCastTimeRemaining() const { return left; }
    SpellInfo const* GetSpellInfo() const { return &info; }
    WorldObject* GetCaster() const { return caster; }
    std::list<TargetInfo>* GetUniqueTargetInfo() { return &targets; }
};
struct HeldAura
{
    uint32 spell = 0;
    int32 duration = 0;
    int32 GetDuration() const { return duration; }
};
struct AuraEffect
{
    int32 misc = 0;
    HeldAura* base = nullptr;
    int32 amount = 0;
    int32 GetMiscValue() const { return misc; }
    int32 GetAmount() const { return amount; }
    HeldAura* GetBase() const { return base; }
    SpellInfo const* GetSpellInfo() const { return spellMgr.GetSpellInfo(base->spell); }
};
struct DroppedAura
{
    SpellInfo info;
    SpellInfo const* GetSpellInfo() const { return &info; }
};
struct AuraApplication
{
    DroppedAura* base = nullptr;
    DroppedAura* GetBase() const { return base; }
};
enum AuraRemoveMode
{
    AURA_REMOVE_BY_DEFAULT = 1
};

namespace G3D
{
struct Vector3
{
    float x;
    float y;
    float z;
};
}  // namespace G3D

struct EventProcessor
{
    std::vector<std::pair<int, std::function<void()>>> events;
    template <typename T>
    void AddEventAtOffset(T&& event, Milliseconds offset)
    {
        events.push_back({ static_cast<int>(offset.count()), std::forward<T>(event) });
    }
};

struct MapReference
{
    Player* player = nullptr;
    Player* GetSource() const { return player; }
};
struct Map
{
    using PlayerList = std::vector<MapReference>;
    PlayerList players;
    // How far a leap along the ground gets towards a spot: all the way unless a test says otherwise.
    std::function<bool(float& x, float& y)> ground;
    PlayerList const& GetPlayers() const { return players; }
    bool CheckCollisionAndGetValidCoords(Player const* /*source*/, float /*startX*/, float /*startY*/, float /*startZ*/,
                                         float& x, float& y, float& /*z*/) const
    {
        return !ground || ground(x, y);
    }
};

struct Creature;
struct Unit;
struct WorldObject
{
    virtual ~WorldObject() = default;
    virtual Unit* ToUnit() { return nullptr; }
    virtual Creature* ToCreature() { return nullptr; }
};
std::vector<Creature*> world;

struct Unit : WorldObject
{
    uint32 entry = 0;
    uint64 guid = 0;
    float x = 0.0f;
    float y = 0.0f;
    float facing = 0.0f;
    bool alive = true;
    bool inCombat = true;
    Map* map = nullptr;
    uint32 mapId = BRC_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};
    std::vector<CurrentSpellTypes> cut;
    EventProcessor m_Events;

    Unit* ToUnit() override { return this; }
    virtual Player* ToPlayer() { return nullptr; }
    uint32 GetEntry() const { return entry; }
    ObjectGuid GetGUID() const { return { guid }; }
    uint32 GetInstanceId() const { return 7; }
    uint32 GetMapId() const { return mapId; }
    Map* GetMap() const { return map; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return 53.0f; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    float GetExactDist2d(Unit const* other) const { return std::hypot(x - other->x, y - other->y); }
    float GetAngle(float toX, float toY) const { return std::atan2(toY - y, toX - x); }
    void SetOrientation(float to) { facing = to; }
    Spell* GetCurrentSpell(CurrentSpellTypes type) const { return current[type]; }
    void InterruptSpell(CurrentSpellTypes type)
    {
        cut.push_back(type);
        current[type] = nullptr;
    }
    Spell* FindCurrentSpellBySpellId(uint32 id) const
    {
        for (Spell* spell : current)
            if (spell && spell->info.Id == id)
                return spell;
        return nullptr;
    }
    Creature* FindNearestCreature(uint32 wanted, float range) const;
    static uint32 CalcArmorReducedDamage(Unit const* attacker, Unit const* victim, uint32 damage,
                                         SpellInfo const* spell);
};
struct Creature : Unit
{
    Creature* ToCreature() override { return this; }
};
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && creature->map == map && GetExactDist2d(creature) <= range)
            return creature;
    return nullptr;
}

std::set<uint32> const OFF_GLOBAL{ 498, 871, 19263, 47788 };  // the spells without a global cooldown
struct SpellHistory
{
    std::set<uint32> cooling;
    bool global = false;
    bool HasCooldown(uint32 id) const { return cooling.count(id) > 0; }
    bool HasGlobalCooldown(SpellInfo const* spell) const { return global && !OFF_GLOBAL.count(spell->Id); }
};
struct WorldSession
{
    bool loggingOut = false;
    bool IsLoggingOut() const { return loggingOut; }
};
class PlayerbotAI;
struct GroupReference
{
    Player* player = nullptr;
    GroupReference* following = nullptr;
    Player* GetSource() const { return player; }
    GroupReference* next() const { return following; }
};
struct Group
{
    std::list<GroupReference> links;
    void Seat(std::vector<Player*> const& players)
    {
        links.clear();
        GroupReference* before = nullptr;
        for (Player* player : players)
        {
            links.push_back({ player, nullptr });
            if (before)
                before->following = &links.back();
            before = &links.back();
        }
    }
    GroupReference* GetFirstMember() { return links.empty() ? nullptr : &links.front(); }
};
struct PlayerSpell
{
    bool Active = true;
};
enum Role
{
    ROLE_DAMAGE,
    ROLE_TANK,
    ROLE_HEALER
};
// Told as a player's root goes because an immunity took it off, with the immunity already on, as the core does.
std::function<void(Player&)> rootGone;
struct Player : Unit
{
    bool rooted = false;
    bool moving = false;
    int stops = 0;
    float speed = 7.0f;
    uint32 health = 25000;
    float armor = 1.0f;   // what its armour lets through
    float takes = 1.0f;   // what auras of its that never end let through; those it holds come on top
    std::set<uint32> misfits;   // the spells its stance, or a missing shield, keeps it from
    bool forbearance = false;   // a paladin's three are refused on it, by their script
    uint32 power = 10000;
    int32 glyph = 0;            // what its glyphs add to its spells' values
    std::list<HeldAura> held;
    std::list<AuraEffect> parts;
    std::map<uint32, std::vector<AuraEffect*>> effects;
    std::map<uint32, std::unique_ptr<PlayerSpell>> known;
    std::unordered_map<uint32, PlayerSpell*> spells;
    SpellHistory history;
    Role role = ROLE_DAMAGE;
    PlayerbotAI* ai = nullptr;
    WorldSession session;
    Group* group = nullptr;
    bool inWorld = true;
    bool teleporting = false;
    bool removing = false;

    void Learn(uint32 id, bool active = true)
    {
        known[id] = std::make_unique<PlayerSpell>();
        known[id]->Active = active;
        spells[id] = known[id].get();
    }
    Player* ToPlayer() override { return this; }
    WorldSession* GetSession() { return &session; }
    Group* GetGroup() { return group; }
    std::unordered_map<uint32, PlayerSpell*> const& GetSpellMap() const { return spells; }
    bool HasActiveSpell(uint32 id) const
    {
        auto const it = spells.find(id);
        return it != spells.end() && it->second->Active;
    }
    SpellHistory* GetSpellHistory() { return &history; }
    // The spell's auras land on it, for their whole time unless a test says otherwise. They take the place of the same
    // spell's or another rank's, whoever cast it, and of one from a group that bears only one (Aura::CanStackWith).
    void Hold(uint32 id, std::optional<int32> lasts = std::nullopt)
    {
        SpellInfo const& spell = spellMgr.spells.at(id);
        std::vector<uint32> gone;
        for (HeldAura const& aura : held)
        {
            SpellInfo const* there = spellMgr.GetSpellInfo(aura.spell);
            if (spell.IsRankOf(there) || spellMgr.CheckSpellGroupStackRules(&spell, there))
                gone.push_back(aura.spell);
        }
        for (uint32 there : gone)
            RemoveAurasDueToSpell(there);
        held.push_back({ id, lasts.value_or(spell.duration) });
        bool immune = false;
        for (SpellEffectInfo const& effect : spell.Effects)
        {
            if (!effect.IsEffect(SPELL_EFFECT_APPLY_AURA))
                continue;
            parts.push_back({ effect.MiscValue, &held.back(), effect.CalcValue() });
            effects[effect.ApplyAuraName].push_back(&parts.back());
            immune = immune || (effect.ApplyAuraName == SPELL_AURA_SCHOOL_IMMUNITY &&
                                (effect.MiscValue & SPELL_SCHOOL_MASK_NORMAL));
        }
        if (!immune || !rooted)
            return;
        rooted = false;
        if (rootGone)
            rootGone(*this);
    }
    void RemoveAurasDueToSpell(uint32 id)
    {
        for (auto& [type, some] : effects)
            some.erase(std::remove_if(some.begin(), some.end(),
                                      [id](AuraEffect const* effect) { return effect->base->spell == id; }),
                       some.end());
        parts.remove_if([id](AuraEffect const& effect) { return effect.base->spell == id; });
        held.remove_if([id](HeldAura const& aura) { return aura.spell == id; });
    }
    bool HasAura(uint32 id) const
    {
        return std::any_of(held.begin(), held.end(), [id](HeldAura const& aura) { return aura.spell == id; });
    }
    HeldAura const* GetAura(uint32 id) const
    {
        auto const it = std::find_if(held.begin(), held.end(), [id](HeldAura const& aura) { return aura.spell == id; });
        return it == held.end() ? nullptr : &*it;
    }
    std::vector<AuraEffect*> const& GetAuraEffectsByType(AuraType type) const
    {
        static std::vector<AuraEffect*> const none;
        auto const it = effects.find(type);
        return it == effects.end() ? none : it->second;
    }
    bool HasAuraType(AuraType type) const { return !GetAuraEffectsByType(type).empty(); }
    bool HasUnitState(uint32 state) const;
    uint32 GetPower(Powers /*type*/) const { return power; }
    float GetTotalAuraMultiplierByMiscMask(AuraType type, uint32 mask) const
    {
        check(type == SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN && mask == SPELL_SCHOOL_MASK_NORMAL,
              "what auras take off the blow is asked for physical damage taken");
        return GetTotalAuraMultiplier(type, [mask](AuraEffect const* effect) { return effect->misc & int32(mask); });
    }
    float GetTotalAuraMultiplier(AuraType type, std::function<bool(AuraEffect const*)> const& counts) const
    {
        check(type == SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN, "what auras take off the blow is asked for damage taken");
        float all = takes;
        for (AuraEffect const* effect : GetAuraEffectsByType(type))
            if (counts(effect))
                all *= static_cast<float>(100 + effect->amount) / 100.0f;
        return all;
    }
    float GetSpeed(UnitMoveType /*type*/) const { return speed; }
    uint32 GetHealth() const { return health; }
    bool isMoving() const { return moving; }
    void StopMoving()
    {
        moving = false;
        ++stops;
    }
    bool IsInWorld() const { return inWorld; }
    bool IsBeingTeleported() const { return teleporting; }
    bool IsDuringRemoveFromWorld() const { return removing; }
};
uint32 Unit::CalcArmorReducedDamage(Unit const* /*attacker*/, Unit const* victim, uint32 damage, SpellInfo const* spell)
{
    check(spell && spell->Id == SPELL_SKULLCRACKER_BLOW, "the armour is asked about the blow itself");
    return uint32(static_cast<float>(damage) * static_cast<Player const*>(victim)->armor);
}
int32 SpellEffectInfo::CalcValue(Player const* caster) const
{
    return BasePoints + DieSides + (caster ? caster->glyph : 0);
}
Spell::Spell(Player* bot, SpellInfo const* spell, TriggerCastFlags flags) : info(*spell), caster(bot), flags(flags) {}
SpellCastResult Spell::CheckCast(bool strict) const
{
    static std::set<uint32> const PALADINS{ 498, 642, 1022, 5599, 10278 };
    Player const* bot = static_cast<Player const*>(caster);
    Player const* target = static_cast<Player const*>(m_targets.unit);
    if (bot->history.HasCooldown(info.Id) ||
        (strict && !(flags & TRIGGERED_IGNORE_GCD) && bot->history.HasGlobalCooldown(&info)))
        return SPELL_FAILED_NOT_READY;
    if (strict && bot->misfits.count(info.Id))
        return SPELL_FAILED_ONLY_SHAPESHIFT;
    if (scripts && PALADINS.count(info.Id) && target && target->forbearance)
        return SPELL_FAILED_TARGET_AURASTATE;
    return SPELL_CAST_OK;
}
// 0092's Rooted reads the root state and the root aura; a one-liner, so it is faked rather than extracted.
bool Rooted(Player* bot) { return bot->rooted; }

struct Cast
{
    uint32 spell;
    Unit* target;
    float facing;
};
class PlayerbotAI
{
public:
    explicit PlayerbotAI(Player* bot) : bot(bot) {}
    bool HasStrategy(std::string const& name, BotState state) const
    {
        return state == BOT_STATE_COMBAT && strategies.count(name) > 0;
    }
    static bool IsTank(Player* player) { return player->role == ROLE_TANK; }
    static bool IsHeal(Player* player) { return player->role == ROLE_HEALER; }
    // As playerbots': refused in a channel, while stunned or feared, and by what the core's check says. It leaves the
    // power out, and the spell's scripts unloaded, so it knows nothing of Forbearance.
    bool CanCastSpell(uint32 id, Unit* target)
    {
        Spell spell(bot, spellMgr.GetSpellInfo(id), TRIGGERED_IGNORE_POWER_AND_REAGENT_COST);
        spell.m_targets.SetUnitTarget(target);
        return !lostControl && !bot->current[CURRENT_CHANNELED_SPELL] && spell.CheckCast(true) == SPELL_CAST_OK;
    }
    // The game asks everything. A cast that starts puts the spell on cooldown and the bot on the global one; its auras
    // land, and a leap takes the bot where it faces.
    bool CastSpell(uint32 id, Unit* target)
    {
        SpellInfo const* info = spellMgr.GetSpellInfo(id);
        Spell spell(bot, info, TRIGGERED_NONE);
        spell.LoadScripts();
        spell.m_targets.SetUnitTarget(target);
        if (fails || spell.CheckCast(true) != SPELL_CAST_OK || int32(bot->power) < info->cost)
            return false;
        casts.push_back({ id, target, bot->facing });
        bot->history.cooling.insert(id);
        if (!OFF_GLOBAL.count(id))
            bot->history.global = true;
        static_cast<Player*>(target)->Hold(id);
        if (info->Effects.front().IsEffect(SPELL_EFFECT_LEAP))
        {
            bot->x += 20.0f * std::cos(bot->facing);
            bot->y += 20.0f * std::sin(bot->facing);
        }
        return true;
    }
    void SetNextCheckDelay(uint32 to) { delay = to; }

    Player* bot;
    uint32 delay = 600;
    std::set<std::string> strategies{ "cata-brc" };
    std::vector<Cast> casts;
    bool lostControl = false;
    bool fails = false;
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)
enum UnitState : uint32
{
    UNIT_STATE_LOST_CONTROL = 1
};
bool Player::HasUnitState(uint32 state) const { return state == UNIT_STATE_LOST_CONTROL && ai && ai->lostControl; }

class ServerFacade
{
public:
    static ServerFacade& instance()
    {
        static ServerFacade facade;
        return facade;
    }
    void SetFacingTo(Player* bot, Unit* to) { bot->facing = bot->GetAngle(to->x, to->y); }
};

std::vector<G3D::Vector3> lava;
bool InLavaOrSlime(Player* /*bot*/, G3D::Vector3 const& point)
{
    return std::any_of(lava.begin(), lava.end(), [&point](G3D::Vector3 const& at)
                       { return std::hypot(point.x - at.x, point.y - at.y) <= 1.0f; });
}

struct Event
{
};
struct BrcDefensePlan
{
    uint32 spell = 0;
    BrcRules::DefenseKind kind = BrcRules::DefenseKind::None;
    Player* target = nullptr;
    float facing = 0.0f;
    float yd = 0.0f;
    bool rooted = false;
};
enum class BrcDefenseCheck
{
    Known,
    Allowed,
    Now
};
BrcDefensePlan BrcPlanDefense(Player* bot, Creature* romogg, int leftMs, BrcDefenseCheck check);
bool BrcDeflectsBlow(Player* bot, Creature* romogg, int leftMs);
void BrcDefenseUsed(Player* bot, Creature* romogg, BrcDefensePlan const& plan, int leftMs);
void BrcCutCastsForDefense(Creature* romogg);
void BrcBlowComes(Creature* romogg);
void BrcBlowLanded(Creature* romogg, Spell* blow);
void BrcRootEnded(Player* bot, Creature* romogg);
void BrcWatchFirstStep(Player* bot);
void BrcLogFirstSteps(Creature* romogg);
void BrcChainDied(Unit* chain);

namespace
{
#include "BrcCasterOf.inc"
#include "BrcCastOf.inc"
#include "BrcActsNow.inc"
#include "BrcCountsAtBlow.inc"
#include "BrcImmuneToBlow.inc"
#include "BrcFreeInBlast.inc"
#include "BrcImmuneToThisBlow.inc"
#include "BrcGameAllows.inc"
#include "BrcDefenseOf.inc"
#include "BrcReadyDefenses.inc"
#include "BrcBlowScene.inc"
;
#include "BrcLeapsOut.inc"
#include "BrcOnlyReplaces.inc"
#include "BrcDoesItsWork.inc"
#include "BrcDeflectsAtBlow.inc"
#include "BrcWhoIsHit.inc"
}  // namespace
#include "BrcEngagedBoss.inc"
#include "BrcPlanDefense.inc"
#include "BrcDeflectsBlow.inc"
#include "BrcDefenseUsed.inc"
#include "BrcCutCastsForDefense.inc"
#include "BrcBlowComes.inc"
#include "BrcBlowLanded.inc"
#include "BrcRootEnded.inc"
#include "BrcWatchFirstStep.inc"
#include "BrcLogFirstSteps.inc"
#include "BrcChainDied.inc"

class BrcSkullcrackerDefenseTrigger
{
public:
    explicit BrcSkullcrackerDefenseTrigger(Player* bot) : bot(bot) {}
    bool IsActive();
    Player* bot;
};
#include "BrcDefenseTrigger.inc"

class BrcSkullcrackerDefenseAction
{
public:
    BrcSkullcrackerDefenseAction(Player* bot, PlayerbotAI* botAI) : bot(bot), botAI(botAI) {}
    bool Execute(Event event);
    Player* bot;
    PlayerbotAI* botAI;
};
#include "BrcDefenseExecute.inc"

class AllSpellScript
{
public:
    AllSpellScript(char const* /*name*/, std::vector<uint16> hooks) : hooks(hooks.begin(), hooks.end()) {}
    virtual ~AllSpellScript() = default;
    std::set<uint16> const hooks;  // the core calls a script for these alone
    virtual void OnSpellPrepare(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/) {}
    virtual bool CanPrepare(Spell* /*spell*/, SpellCastTargets const* /*targets*/, AuraEffect const* /*triggered*/)
    {
        return true;
    }
    virtual void OnSpellCast(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/, bool /*skipCheck*/) {}
};
enum AllSpellHook : uint16
{
    ALLSPELLHOOK_CAN_PREPARE,
    ALLSPELLHOOK_ON_CAST,
    ALLSPELLHOOK_ON_PREPARE
};
#include "BrcDefenseListener.inc"
;
class UnitScript
{
public:
    UnitScript(char const* /*name*/, bool /*addToScripts*/, std::vector<uint16> hooks)
        : hooks(hooks.begin(), hooks.end())
    {
    }
    virtual ~UnitScript() = default;
    std::set<uint16> const hooks;
    virtual void OnUnitDeath(Unit* /*unit*/, Unit* /*killer*/) {}
    virtual void OnAuraRemove(Unit* /*unit*/, AuraApplication* /*aurApp*/, AuraRemoveMode /*mode*/) {}
};
enum UnitHook : uint16
{
    UNITHOOK_ON_AURA_REMOVE = 1,
    UNITHOOK_ON_UNIT_DEATH = 2
};
#include "BrcFirstStepListener.inc"
;

namespace
{
uint32 const BLINK = 1953;
uint32 const ICE_BLOCK = 45438;
uint32 const DIVINE_SHIELD = 642;
uint32 const PROTECTION = 10278;
uint32 const DIVINE_PROTECTION = 498;
uint32 const DETERRENCE = 19263;
uint32 const BARKSKIN = 22812;

SpellEffectInfo Aura(uint32 aura, int32 misc, int32 value, uint32 target = TARGET_UNIT_CASTER)
{
    return { SPELL_EFFECT_APPLY_AURA, aura, misc, value - 1, { target }, 1 };
}

// Spell.dbc's rows, as far as 0115 reads them.
void TeachTheClient()
{
    auto const add = [](uint32 id, std::vector<SpellEffectInfo> effects, uint32 recovery, int32 duration, float range)
    { spellMgr.spells[id] = SpellInfo{ id, std::move(effects), recovery, duration, range }; };
    uint32 const raid = TARGET_UNIT_TARGET_RAID;
    uint32 const ally = TARGET_UNIT_TARGET_ALLY;
    uint32 const enemy = TARGET_UNIT_TARGET_ENEMY;
    add(SPELL_SKULLCRACKER_BLOW, { { SPELL_EFFECT_SCHOOL_DAMAGE, 0, 0, 56999, { 22 }, 6001 } }, 0, 0, 0.0f);
    add(BLINK, { { SPELL_EFFECT_LEAP, 0, 0, 0, { TARGET_UNIT_CASTER }, 1 }, Aura(77, 12, 1), Aura(77, 7, 1) }, 15000,
        1000, 0.0f);
    spellMgr.spells[BLINK].cost = 800;
    add(ICE_BLOCK, { Aura(12, 0, 0), Aura(39, 1, 0), Aura(39, 126, 1) }, 300000, 10000, 0.0f);
    add(DIVINE_SHIELD, { Aura(79, 127, -50), Aura(39, 127, 0), Aura(39, 126, 1) }, 300000, 12000, 0.0f);
    add(1022, { Aura(39, 1, 0, raid), Aura(25, 0, 0, raid) }, 300000, 6000, 30.0f);
    add(5599, { Aura(39, 1, 0, raid), Aura(25, 0, 0, raid) }, 300000, 8000, 30.0f);
    add(PROTECTION, { Aura(39, 1, 0, raid), Aura(25, 0, 0, raid) }, 300000, 10000, 30.0f);
    spellMgr.spells[1022].next = 5599;
    spellMgr.spells[5599].next = PROTECTION;
    add(DIVINE_PROTECTION, { Aura(87, 127, -50) }, 180000, 12000, 0.0f);
    add(871, { Aura(87, 127, -60) }, 300000, 12000, 0.0f);
    add(DETERRENCE, { Aura(47, 0, 100), Aura(287, 0, 100), Aura(25, 0, 0) }, 90000, 5000, 0.0f);
    add(47585, { Aura(87, 127, -90), Aura(60, 0, 0) }, 120000, 6000, 0.0f);
    add(47788, { Aura(118, 127, 40, ally), Aura(69, 127, 1, ally) }, 180000, 10000, 40.0f);
    add(33206, { Aura(87, 127, -40, ally), Aura(235, 0, 65, ally) }, 180000, 8000, 40.0f);
    add(BARKSKIN, { Aura(149, 127, 100), Aura(87, 127, -20), Aura(42, 0, 1) }, 60000, 12000, 0.0f);
    add(31224, { Aura(186, 126, 90), Aura(87, 1, 0) }, 60000, 5000, 0.0f);       // Cloak of Shadows
    add(48707, { Aura(69, 126, 1), Aura(39, 126, 1) }, 45000, 5000, 0.0f);       // Anti-Magic Shell
    add(710, { Aura(12, 0, 0, enemy), Aura(39, 127, 0, enemy) }, 0, 20000, 30.0f);  // Banish
    spellMgr.spells[710].castTime = 1500;
    add(33786, { Aura(39, 127, 0, enemy) }, 6000, 6000, 20.0f);                 // Cyclone, were it instant
    add(15473, { Aura(36, 28, 1), Aura(87, 127, -15) }, 1500, -1, 0.0f);        // Shadowform
    add(42650, { Aura(23, 0, 0), Aura(87, 127, -50) }, 600000, 4000, 0.0f);     // Army of the Dead
    spellMgr.spells[42650].channeled = true;
    add(16237, { Aura(87, 1, -10, ally) }, 0, 15000, 0.0f);                     // Ancestral Fortitude, a proc
    add(7376, { Aura(87, 127, -10) }, 1000, 1000, 0.0f);                        // Defensive Stance's passive
    spellMgr.spells[7376].passive = true;
    // Two made-up ones, for what no spell of a class combines.
    add(90001, { Aura(39, 1, 0, ally) }, 1000, 1000, 40.0f);
    spellMgr.spells[90001].castTime = 1500;
    add(90002, { Aura(39, 1, 0), Aura(87, 127, -50) }, 1000, 1000, 0.0f);
    // And two that lessen damage: one only magic, one in a group with Pain Suppression.
    add(90003, { Aura(87, 126, -90) }, 1000, 8000, 0.0f);
    add(90004, { Aura(87, 127, -40) }, 1000, 8000, 0.0f);
}

Map room;
Creature romogg;
Spell skullcracker;
Spell blow;
Group party;
BrcSkullcrackerDefenseListenerScript listener;
BrcFirstStepListenerScript stepListener;

// One of the party: rooted 5 yd east of him unless a case says otherwise.
struct Actor
{
    Player player;
    PlayerbotAI ai{ &player };
    BrcSkullcrackerDefenseTrigger trigger{ &player };
    BrcSkullcrackerDefenseAction action{ &player, &ai };

    Actor(uint64 guid, Role role, std::vector<uint32> const& spells, float x = 105.0f)
    {
        player.guid = guid;
        player.role = role;
        player.map = &room;
        player.x = x;
        player.y = 200.0f;
        player.rooted = true;
        player.ai = &ai;
        player.group = &party;
        for (uint32 spell : spells)
            player.Learn(spell);
    }
    // One of its turns with this much of his cast left.
    bool Turn(int left)
    {
        skullcracker.left = left;
        return trigger.IsActive() && action.Execute(Event());
    }
    bool Cast(uint32 spell, Unit const* target) const
    {
        return !ai.casts.empty() && ai.casts.back().spell == spell && ai.casts.back().target == target;
    }
};

// A new cast of his, with these around him.
void Begin(std::vector<Actor*> const& actors)
{
    BrcRules::Escapes().Begin(CasterOf(&romogg));
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    romogg.m_Events.events.clear();
    skullcracker.left = 12000;
    room.players.clear();
    room.ground = nullptr;
    lava.clear();
    world = { &romogg };
    rootGone = nullptr;
    std::vector<Player*> players;
    for (Actor* actor : actors)
    {
        room.players.push_back({ &actor->player });
        players.push_back(&actor->player);
    }
    party.Seat(players);
    logged.clear();
}

std::string CastNumber() { return std::to_string(BrcRules::Escapes().Current(CasterOf(&romogg))); }

std::ptrdiff_t Count(std::string const& start)
{
    return std::count_if(logged.begin(), logged.end(), [&start](std::string const& line)
                         { return line.rfind("playerbots: " + start, 0) == 0; });
}

// One update of a bot, up to its events: they run before its AI. What they add waits for the next.
void Update(Player& bot)
{
    std::vector<std::pair<int, std::function<void()>>> due;
    due.swap(bot.m_Events.events);
    for (auto const& event : due)
    {
        check(event.first == 1, "never in the same update again");
        event.second();
    }
}

bool Logs(std::string const& line)
{
    return std::find(logged.begin(), logged.end(), "playerbots: " + line) != logged.end();
}
}  // namespace

int main()
{
    TeachTheClient();
    romogg.entry = NPC_ROMOGG_BONECRUSHER;
    romogg.guid = 1001;
    romogg.map = &room;
    romogg.x = 100.0f;
    romogg.y = 200.0f;
    world = { &romogg };
    skullcracker.info.Id = SPELL_THE_SKULLCRACKER;
    skullcracker.caster = &romogg;
    blow.info = spellMgr.spells[SPELL_SKULLCRACKER_BLOW];
    blow.caster = &romogg;

    // The first question about this patch: 0108's run is never cut off by one of these while there is time for it. A
    // free mage 5 yd out has 7 yd to the edge, a second's run. Its turns do nothing until less is left.
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        mage.player.rooted = false;
        mage.player.moving = true;
        Begin({ &mage });
        bool ran = true;
        for (int left : { 4000, 2500, 1500, 1001 })
            ran = ran && !mage.Turn(left);
        check(ran && mage.ai.casts.empty() && mage.player.stops == 0,
              "a free member with time to run out uses nothing, and its run goes on");
        check(mage.Turn(990) && mage.Cast(BLINK, &mage.player), "without that time it does: a leap");
        check(Logs("brc_defense_used instance=7 bot=11 cast=" + CastNumber() +
                   " spell=1953 kind=leap target=11 left_ms=990 yd=5.00 rooted=0"),
              "logged with who, what, on whom, when, how far out and whether rooted");
    }

    // A rooted mage: late in the cast, a leap straight away from him, whatever way it faced.
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK }, 95.0f);
        Begin({ &mage });
        check(!mage.Turn(4000) && !mage.Turn(2501) && mage.ai.casts.empty(), "a rooted one waits until 2.5 s are left");
        check(mage.Turn(2500) && mage.Cast(BLINK, &mage.player) && !mage.ai.casts.empty() &&
                  same(std::fabs(mage.ai.casts.back().facing), 3.14159f),
              "then Blink, faced straight away from him");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        Begin({ &mage });
        room.ground = [](float& x, float& y)
        {
            float const bearing = std::atan2(y - 200.0f, x - 100.0f);
            x = 100.0f + 12.0f * std::cos(bearing);
            y = 200.0f + 12.0f * std::sin(bearing);
            return true;
        };
        check(mage.Turn(2000) && mage.Cast(ICE_BLOCK, &mage.player), "walls 12 yd from him all round: Ice Block");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        Begin({ &mage });
        room.ground = [](float& x, float&)
        {
            x = std::min(x, 114.0f);
            return true;
        };
        check(mage.Turn(2000) && mage.Cast(BLINK, &mage.player) && same(mage.ai.casts.back().facing, 0.0f),
              "a wall 14 yd out on its side: the short leap is enough");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        Begin({ &mage });
        lava = { { 125.0f, 200.0f, 53.0f } };
        check(mage.Turn(2000) && mage.Cast(BLINK, &mage.player) &&
                  same(std::fabs(mage.ai.casts.back().facing), 3.14159f / 8.0f),
              "lava where the straight leap ends: the next bearing");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        Begin({ &mage });
        mage.player.history.global = true;
        check(!mage.Turn(2400) && mage.ai.casts.empty(), "the global cooldown runs: nothing, so its turn goes on");
        mage.player.history.global = false;
        mage.ai.fails = true;
        check(!mage.Turn(1800) && !Logs("brc_defense_used instance=7 bot=11 cast=" + CastNumber() +
                                        " spell=1953 kind=leap target=11 left_ms=1800 yd=5.00 rooted=1"),
              "a cast that does not start is not used");
        mage.ai.fails = false;
        check(mage.Turn(1100) && mage.Cast(BLINK, &mage.player), "its next turn");
    }

    // A hunter's Deterrence turns the blow aside only from the front.
    {
        Actor hunter(12, ROLE_DAMAGE, { DETERRENCE }, 110.0f);
        Begin({ &hunter });
        float const toHim = 3.14159f;
        check(hunter.Turn(2300) && hunter.Cast(DETERRENCE, &hunter.player) &&
                  same(std::fabs(hunter.player.facing), toHim),
              "Deterrence, faced to him");
        hunter.player.facing = 0.0f;
        check(hunter.Turn(1700) && same(std::fabs(hunter.player.facing), toHim) && hunter.ai.casts.size() == 1,
              "turned to the chain since: back to him, and nothing else that turn");
        hunter.player.facing = 0.0f;
        check(!hunter.Turn(2501) && same(hunter.player.facing, 0.0f), "not before 2.5 s are left");
        hunter.player.rooted = false;
        hunter.player.moving = true;
        check(!hunter.Turn(1500) && same(hunter.player.facing, 0.0f) && hunter.player.stops == 0,
              "free, with time to run: it runs, Deterrence or not");
        hunter.player.x = 101.0f;
        check(hunter.Turn(1000) && same(std::fabs(hunter.player.facing), toHim) && hunter.player.stops == 1,
              "free, without that time: it stops and faces him");
    }

    // The tank keeps him: no immunity on it, neither its own nor another's.
    {
        Actor tank(13, ROLE_TANK, { DIVINE_SHIELD, PROTECTION, DIVINE_PROTECTION });
        Begin({ &tank });
        check(!tank.Turn(2000) && tank.ai.casts.empty(),
              "half of 63,000 is more than its 25,000 health: Divine Protection is kept, and no immunity used");
        tank.player.armor = 0.6f;
        check(tank.Turn(2000) && tank.Cast(DIVINE_PROTECTION, &tank.player), "its armour counted, it is enough");
    }
    {
        Actor tank(13, ROLE_TANK, { DIVINE_PROTECTION });
        tank.player.takes = 0.7f;
        Begin({ &tank });
        check(tank.Turn(2000), "what is on it already counted, it is enough");
    }
    {
        Actor tank(13, ROLE_TANK, { DIVINE_PROTECTION });
        tank.player.armor = 0.6f;
        tank.player.health = 18900;
        Begin({ &tank });
        check(!tank.Turn(2000), "by its health now: all of it gone is not enough");
        tank.player.health = 38000;
        check(!tank.Turn(2000), "and nothing is used on one that outlives the blow as it is");
    }
    {
        Actor tank(13, ROLE_TANK, {});
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        paladin.player.rooted = false;
        Begin({ &tank, &paladin });
        check(!paladin.Turn(2000) && paladin.ai.casts.empty(), "another's Hand of Protection never goes on the tank");
    }

    // The healer first, and a paladin with two to save starts a global cooldown earlier.
    {
        Actor druid(15, ROLE_HEALER, { BARKSKIN });
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD, 1022, 5599, PROTECTION }, 108.0f);
        Begin({ &paladin, &druid });
        check(!druid.Turn(2000), "a druid's Barkskin is not enough: kept");
        check(paladin.Turn(3900) && paladin.Cast(PROTECTION, &druid.player),
              "Hand of Protection on the healer at 3.9 s");
        check(Logs("brc_defense_used instance=7 bot=14 cast=" + CastNumber() +
                   " spell=10278 kind=immune target=15 left_ms=3900 yd=5.00 rooted=1"),
              "logged with whom it saved");
        check(!paladin.Turn(3300), "its global cooldown runs");
        paladin.player.history.global = false;
        check(!paladin.Turn(2600), "one left to save, itself: 2.5 s");
        check(paladin.Turn(2300) && paladin.Cast(DIVINE_SHIELD, &paladin.player), "then Divine Shield on itself");
    }
    {
        Actor druid(15, ROLE_HEALER, { BARKSKIN });
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD, PROTECTION });
        Begin({ &paladin, &druid });
        druid.player.forbearance = true;
        check(paladin.Turn(2000) && paladin.Cast(DIVINE_SHIELD, &paladin.player),
              "the healer cannot have it (Forbearance): the paladin saves itself");
    }

    // Something of its own counts only if the game would let the member use it: else nobody sees to it, and it is
    // refused at each of its turns.
    {
        Actor fury(25, ROLE_DAMAGE, { 871 });
        fury.player.armor = 0.7f;
        Actor tank(13, ROLE_TANK, { PROTECTION });
        Begin({ &tank, &fury });
        check(!tank.Turn(2000), "a warrior that can use its Shield Wall needs nobody");
        fury.player.misfits.insert(871);
        check(tank.Turn(2000) && tank.Cast(PROTECTION, &fury.player),
              "one with no shield, or in another stance, gets Hand of Protection");
    }
    {
        // The game lets a stunned mage use Ice Block; playerbots lets a stunned bot use nothing.
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Actor tank(13, ROLE_TANK, { PROTECTION });
        Begin({ &tank, &mage });
        check(!tank.Turn(2000), "a mage with Ice Block ready needs nobody");
        mage.ai.lostControl = true;
        check(!mage.Turn(2000) && mage.ai.casts.empty(), "a stunned one doesn't try it");
        check(tank.Turn(2000) && tank.Cast(PROTECTION, &mage.player), "it gets Hand of Protection");
    }
    {
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD, DIVINE_PROTECTION });
        paladin.player.armor = 0.6f;
        Actor priest(16, ROLE_HEALER, { 47788 }, 120.0f);
        priest.player.rooted = false;
        Begin({ &priest, &paladin });
        check(!priest.Turn(2000), "a paladin with its shields ready needs nobody");
        paladin.player.forbearance = true;
        check(priest.Turn(2000) && priest.Cast(47788, &paladin.player), "one with Forbearance gets Guardian Spirit");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK });
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        paladin.player.rooted = false;
        Begin({ &paladin, &mage });
        mage.player.history.global = true;
        check(!paladin.Turn(2000), "a mage's global cooldown runs out in time: its Blink is its own means");
        mage.player.power = 799;
        check(paladin.Turn(2000) && paladin.Cast(PROTECTION, &mage.player), "without the mana for it, it is none");
    }
    {
        // A leap counts only if it ends outside his zone, from where the mage stands: walls 12 yd from him all round,
        // which stop nobody who is past them already.
        auto const walls = [](float& x, float& y)
        {
            float const bearing = std::atan2(y - 200.0f, x - 100.0f);
            if (std::hypot(x - 100.0f, y - 200.0f) > 26.0f)
                return true;
            x = 100.0f + 12.0f * std::cos(bearing);
            y = 200.0f + 12.0f * std::sin(bearing);
            return true;
        };
        Actor mage(11, ROLE_DAMAGE, { BLINK });
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        paladin.player.rooted = false;
        Begin({ &paladin, &mage });
        room.ground = walls;
        check(!mage.Turn(2000), "a mage whose Blink would end at a wall in his zone has none");
        check(paladin.Turn(2000) && paladin.Cast(PROTECTION, &mage.player), "so it gets Hand of Protection");
        Actor other(30, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        Actor holy(31, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        holy.player.rooted = false;
        Begin({ &holy, &other });
        room.ground = walls;
        check(!holy.Turn(2000), "one with Ice Block ready as well needs nobody");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { BLINK, ICE_BLOCK });
        mage.player.power = 799;
        Begin({ &mage });
        check(mage.Turn(2000) && mage.Cast(ICE_BLOCK, &mage.player), "without the mana for Blink: Ice Block");
    }
    {
        Actor druid(15, ROLE_HEALER, {});
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD, PROTECTION });
        paladin.player.forbearance = true;
        Begin({ &paladin, &druid });
        check(!paladin.Turn(3900) && paladin.ai.casts.empty(),
              "two to save, but only one spell the game allows: not a global cooldown earlier");
        check(paladin.Turn(2300) && paladin.Cast(PROTECTION, &druid.player), "at 2.5 s, on the healer");
    }

    // A tank's own glyph counts: Shield Wall takes off 40% with it, not 60%.
    {
        Actor tank(13, ROLE_TANK, { 871 });
        tank.player.armor = 0.6f;
        tank.player.health = 20000;
        Begin({ &tank });
        tank.player.glyph = 20;
        check(!tank.Turn(2000), "Shield Wall with its glyph is not enough here: kept");
        Actor priest(16, ROLE_HEALER, { 47788 }, 120.0f);
        priest.player.rooted = false;
        Begin({ &tank, &priest });
        check(priest.Turn(2000) && priest.Cast(47788, &tank.player), "so the tank gets Guardian Spirit");
        tank.player.RemoveAurasDueToSpell(47788);
        tank.player.glyph = 0;
        check(tank.Turn(2000) && tank.Cast(871, &tank.player), "without the glyph it is enough");
    }
    {
        Actor priest(16, ROLE_HEALER, { 47788 });
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD, PROTECTION });
        Begin({ &paladin, &priest });
        check(!paladin.Turn(2600), "a healer with Guardian Spirit ready needs nobody");
        check(priest.Turn(2300) && priest.Cast(47788, &priest.player), "it uses it on itself");
        check(paladin.Turn(2300) && paladin.Cast(DIVINE_SHIELD, &paladin.player), "and the paladin saves itself");
        check(!priest.Turn(1500) && priest.ai.casts.size() == 1, "with it up it needs nothing more");
    }
    {
        Actor priest(16, ROLE_HEALER, { 47788 });
        priest.player.history.cooling.insert(47788);
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION });
        Begin({ &paladin, &priest });
        check(paladin.Turn(2400) && paladin.Cast(PROTECTION, &priest.player), "on cooldown it is no means");
    }
    {
        Actor person(17, ROLE_HEALER, { DIVINE_SHIELD });
        person.player.ai = nullptr;
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION });
        Begin({ &paladin, &person });
        check(paladin.Turn(2400) && paladin.Cast(PROTECTION, &person.player),
              "whether a person presses theirs is not for a bot to count on");
    }
    {
        Actor druid(15, ROLE_HEALER, {}, 95.0f);
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 126.0f);
        paladin.player.rooted = false;
        Begin({ &paladin, &druid });
        check(!paladin.Turn(2000) && paladin.ai.casts.empty(), "31 yd from the healer: out of its reach");
        paladin.player.x = 124.0f;
        check(paladin.Turn(2000) && paladin.Cast(PROTECTION, &druid.player), "29 yd: in it");
    }
    {
        Actor dead(15, ROLE_HEALER, {});
        dead.player.alive = false;
        Map elsewhere;
        Actor gone(18, ROLE_HEALER, {});
        gone.player.map = &elsewhere;
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        paladin.player.rooted = false;
        Begin({ &paladin, &dead, &gone });
        check(!paladin.Turn(2000), "nothing for the dead, nor for one on another map");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Begin({ &mage });
        mage.player.Hold(PROTECTION);
        mage.player.rooted = true;
        check(!mage.Turn(2000) && mage.ai.casts.empty(), "one immune to the blow already uses nothing more");
    }
    {
        auto const uses = [](uint32 spell, int32 lasts)
        {
            Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
            Begin({ &mage });
            mage.player.Hold(spell, lasts);
            mage.player.rooted = true;
            return mage.Turn(2000);
        };
        check(!uses(PROTECTION, 2001) && !uses(PROTECTION, -1), "an immunity that lasts until the blow, or for good");
        check(uses(PROTECTION, 2000) && uses(PROTECTION, 500), "one that is over by then helps nobody");
        check(uses(48707, 5000), "nor does one against magic only");
        check(!uses(47788, 2001) && !uses(47788, -1), "Guardian Spirit that lasts until the blow is enough");
        check(uses(47788, 2000) && uses(47788, 1000), "one that is over by then is not");
        check(!uses(47585, 2001) && !uses(47585, -1), "so is 90% less damage that lasts until the blow");
        check(uses(47585, 2000) && uses(47585, 1000), "and 90% less that is over by then is not");
        check(uses(90003, 8000), "nor less magic damage");
    }

    // Pain Suppression on one that has it already takes the first one's place: 40% less, as before, not 64%.
    {
        auto const saves = [](uint32 there, int32 lasts, uint32 health)
        {
            Actor priest(16, ROLE_HEALER, { 33206 }, 120.0f);
            priest.player.rooted = false;
            Actor rogue(26, ROLE_DAMAGE, {});
            rogue.player.health = health;
            Begin({ &priest, &rogue });
            rogue.player.Hold(there, lasts);
            return priest.Turn(2000) && priest.Cast(33206, &rogue.player);
        };
        check(!saves(33206, 8000, 25000) && !saves(33206, 2001, 25000), "a second Pain Suppression saves nobody");
        check(saves(33206, 2000, 38000), "it does when the first is over before the blow");
        check(!saves(33206, 2000, 37000), "with 40% off then, not 64%");
        check(saves(BARKSKIN, 8000, 31000), "on top of a druid's Barkskin it counts in full");
        spellMgr.group = { 33206, 90004 };
        check(!saves(90004, 8000, 25000), "a spell of a group that bears only one is no better than the same one");
        spellMgr.group.clear();
        check(saves(90004, 8000, 25000), "with no such group both count");
    }
    {
        // The same when it is asked what a member could do for itself.
        Actor priest(16, ROLE_HEALER, { 33206 });
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        paladin.player.rooted = false;
        Begin({ &paladin, &priest });
        priest.player.Hold(33206);
        check(paladin.Turn(2000) && paladin.Cast(PROTECTION, &priest.player),
              "a priest under another's Pain Suppression has none of its own to add");
    }

    // One with Deterrence up comes after those with nothing, and whoever saves another runs on.
    {
        Actor hunter(12, ROLE_DAMAGE, {});
        hunter.player.Hold(DETERRENCE);
        Actor rogue(26, ROLE_DAMAGE, {});
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 110.0f);
        paladin.player.rooted = false;
        paladin.player.moving = true;
        Begin({ &paladin, &hunter, &rogue });
        check(paladin.Turn(2000) && paladin.Cast(PROTECTION, &rogue.player),
              "Hand of Protection goes to one with nothing before a hunter with Deterrence up");
        check(paladin.player.stops == 0 && paladin.player.moving, "and the paladin's own run out goes on");
    }
    {
        Actor hunter(12, ROLE_DAMAGE, {});
        hunter.player.facing = 0.0f;
        hunter.player.Hold(DETERRENCE, 2000);
        Actor rogue(26, ROLE_DAMAGE, {});
        Actor paladin(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        paladin.player.rooted = false;
        Begin({ &paladin, &hunter, &rogue });
        check(!hunter.Turn(2000) && same(hunter.player.facing, 0.0f),
              "Deterrence that is over before the blow turns nothing aside: the hunter goes on with its turn");
        check(paladin.Turn(2000) && paladin.Cast(PROTECTION, &hunter.player), "nor does it put the hunter last");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        mage.player.group = nullptr;
        Begin({ &mage });
        check(mage.Turn(2000) && mage.Cast(ICE_BLOCK, &mage.player), "alone, without a group: itself");
    }

    // What counts, by each spell's data. Nothing is known by its name but Guardian Spirit, whose data says nothing.
    {
        using Kind = BrcRules::DefenseKind;
        auto const is = [](uint32 id, Kind kind, bool onOthers, int percent)
        {
            Player anyone;
            BrcRules::Defense const got = DefenseOf(spellMgr.GetSpellInfo(id), &anyone);
            check(got.kind == kind && (kind == Kind::None || (got.spell == id && got.onOthers == onOthers &&
                                                               (kind != Kind::Reduce || got.percent == percent))),
                  "spell " + std::to_string(id) + " is what its data says");
        };
        is(BLINK, Kind::Leap, false, 0);
        is(ICE_BLOCK, Kind::Immune, false, 0);
        is(DIVINE_SHIELD, Kind::Immune, false, 0);
        is(PROTECTION, Kind::Immune, true, 0);
        is(DIVINE_PROTECTION, Kind::Reduce, false, 50);
        is(871, Kind::Reduce, false, 60);
        is(DETERRENCE, Kind::Deflect, false, 0);
        is(47585, Kind::Reduce, false, 90);
        is(47788, Kind::Spirit, true, 0);
        is(33206, Kind::Reduce, true, 40);
        is(BARKSKIN, Kind::Reduce, false, 20);
        is(90002, Kind::Immune, false, 0);
        for (uint32 id : { 31224, 48707, 710, 33786, 15473, 42650, 16237, 7376, 90001 })
            is(id, Kind::None, false, 0);

        Actor paladin(14, ROLE_DAMAGE, { 1022, 5599, PROTECTION, DIVINE_SHIELD, 99999 });
        auto const ready = [&paladin]()
        {
            std::set<uint32> spells;
            for (BrcRules::Defense const& defense : ReadyDefenses(&paladin.player))
                spells.insert(defense.spell);
            return spells;
        };
        check(ready() == std::set<uint32>{ PROTECTION, DIVINE_SHIELD }, "of a spell's ranks, the highest it knows");
        paladin.player.Learn(PROTECTION, false);
        paladin.player.history.cooling.insert(DIVINE_SHIELD);
        check(ready() == std::set<uint32>{ 5599 }, "an inactive one is not known, and one on cooldown is not ready");
    }
    {
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Begin({ &mage });
        SpellInfo const kept = spellMgr.spells[SPELL_SKULLCRACKER_BLOW];
        spellMgr.spells.erase(SPELL_SKULLCRACKER_BLOW);
        check(!mage.Turn(2000), "with no such spell on the server nothing lands, so nothing is used");
        spellMgr.spells[SPELL_SKULLCRACKER_BLOW] = kept;
    }

    // Nobody decides anything while it makes a hard cast, so the casts in the way are cut as the time comes: a tenth
    // of a second into it, so whatever the bot does next, it finds it is time.
    {
        Actor two(14, ROLE_DAMAGE, { DIVINE_SHIELD, PROTECTION });
        Actor druid(15, ROLE_HEALER, {});
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Actor priest(16, ROLE_DAMAGE, { 47585 });
        Actor runner(19, ROLE_DAMAGE, { ICE_BLOCK });
        runner.player.rooted = false;
        Actor plain(20, ROLE_DAMAGE, { ICE_BLOCK });
        plain.ai.strategies.clear();
        Actor flying(21, ROLE_DAMAGE, { ICE_BLOCK });
        Actor barred(27, ROLE_HEALER, { DIVINE_SHIELD });
        barred.player.forbearance = true;
        std::vector<Actor*> const all{ &two, &druid, &mage, &priest, &runner, &plain, &flying, &barred };
        Begin(all);
        Spell casting;
        Spell bolt;
        bolt.state = SPELL_STATE_DELAYED;
        for (Actor* actor : all)
        {
            actor->player.current[CURRENT_GENERIC_SPELL] = &casting;
            actor->ai.delay = 700;  // the longest a bot in a fight waits between two decisions
        }
        priest.player.current[CURRENT_GENERIC_SPELL] = nullptr;
        priest.player.current[CURRENT_CHANNELED_SPELL] = &casting;
        flying.player.current[CURRENT_GENERIC_SPELL] = &bolt;

        listener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        auto const& events = romogg.m_Events.events;
        check(events.size() == 2 && events[0].first == 8100 && events[1].first == 9600,
              "12 s of cast: looked at with 3.9 s and with 2.4 s left");
        if (events.size() == 2)
        {
            skullcracker.left = 3900;
            events[0].second();
            check(two.player.cut == std::vector<CurrentSpellTypes>{ CURRENT_GENERIC_SPELL } &&
                      mage.player.cut.empty() && priest.player.cut.empty(),
                  "first only the one with two to save");
            skullcracker.left = 2400;
            events[1].second();
            check(mage.player.cut == std::vector<CurrentSpellTypes>{ CURRENT_GENERIC_SPELL } &&
                      priest.player.cut == std::vector<CurrentSpellTypes>{ CURRENT_CHANNELED_SPELL },
                  "then everyone with something to use, a channel too");
            check(two.ai.delay == 0 && mage.ai.delay == 0 && priest.ai.delay == 0,
                  "and it decides at once, not up to 0.7 s later");
            check(druid.ai.delay == 700 && runner.ai.delay == 700 && plain.ai.delay == 700 && flying.ai.delay == 700 &&
                      barred.ai.delay == 700,
                  "nobody else is woken");
            check(barred.player.cut.empty(), "a holy paladin's heal goes on when the game refuses its Divine Shield");
            check(druid.player.cut.empty(), "not one with nothing to use: its heal goes on");
            check(runner.player.cut.empty(), "nor a free one with time to run");
            check(plain.player.cut.empty(), "nor one without the dungeon's strategy");
            check(flying.player.cut.empty(), "nor a bolt already on its way");
            mage.player.cut.clear();
            mage.player.current[CURRENT_GENERIC_SPELL] = &casting;
            romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
            events[1].second();
            check(mage.player.cut.empty(), "and nobody once he has stopped");
            romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
            mage.player.session.loggingOut = true;
            events[1].second();
            mage.player.session.loggingOut = false;
            mage.player.teleporting = true;
            events[1].second();
            mage.player.teleporting = false;
            mage.player.alive = false;
            events[1].second();
            mage.player.alive = true;
            check(mage.player.cut.empty(), "nor one logging out, teleporting or dead");
        }
    }

    // As the blow comes: what was ready and stayed unused, and why. It is asked before the blow is dealt.
    {
        Actor waits(11, ROLE_DAMAGE, { ICE_BLOCK });
        waits.player.history.global = true;
        Actor casts(16, ROLE_DAMAGE, { 47585 });
        Spell casting;
        casts.player.current[CURRENT_GENERIC_SPELL] = &casting;
        Actor late(14, ROLE_DAMAGE, { DIVINE_SHIELD });
        Actor barred(22, ROLE_DAMAGE, { DIVINE_SHIELD });
        barred.player.forbearance = true;
        Actor stunned(28, ROLE_DAMAGE, { DIVINE_SHIELD });
        stunned.ai.lostControl = true;
        Actor none(23, ROLE_DAMAGE, {});
        Actor out(24, ROLE_DAMAGE, { ICE_BLOCK }, 113.5f);
        Begin({ &waits, &casts, &late, &barred, &stunned, &none, &out });
        check(listener.CanPrepare(&blow, nullptr, nullptr), "the blow is never held up");
        std::string const start = "brc_defense_unused instance=7 bot=";
        std::string const cast = " cast=" + CastNumber();
        check(Logs(start + "11" + cast + " spell=45438 kind=immune target=11 why=gcd"), "the global cooldown");
        check(Logs(start + "16" + cast + " spell=47585 kind=reduce target=16 why=casting"), "a cast of its own");
        check(Logs(start + "14" + cast + " spell=642 kind=immune target=14 why=turn"), "its turn never came");
        check(Logs(start + "22" + cast + " spell=642 kind=immune target=22 why=refused"), "the game refuses it");
        check(Logs(start + "28" + cast + " spell=642 kind=immune target=28 why=refused"), "stunned: its AI refuses it");
        check(Count("brc_defense_") == 5, "nothing for one with nothing ready, nor for one out of his reach");
        logged.clear();
        listener.CanPrepare(&skullcracker, nullptr, nullptr);
        check(logged.empty(), "no other spell is the blow");
    }
    {
        Actor fury(25, ROLE_DAMAGE, { 871 });
        fury.player.armor = 0.7f;
        fury.player.misfits.insert(871);
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD, PROTECTION }, 110.0f);
        paladin.player.forbearance = true;
        Begin({ &paladin, &fury });
        listener.CanPrepare(&blow, nullptr, nullptr);
        std::string const cast = " cast=" + CastNumber();
        check(Logs("brc_defense_unused instance=7 bot=14" + cast + " spell=10278 kind=immune target=25 why=turn"),
              "what the game would have allowed comes before what it refuses");
        check(Logs("brc_defense_unused instance=7 bot=25" + cast + " spell=871 kind=reduce target=25 why=refused"),
              "and a warrior's Shield Wall reads as refused");
        check(Count("brc_defense_") == 2, "one line for each");
    }

    // After it: what became of everyone something was used on, so a means that does not hold shows in the first build.
    {
        Actor hunter(12, ROLE_DAMAGE, { DETERRENCE }, 110.0f);
        Actor mage(11, ROLE_DAMAGE, { BLINK });
        Actor paladin(14, ROLE_DAMAGE, { DIVINE_SHIELD });
        Begin({ &hunter, &mage, &paladin });
        hunter.Turn(2000);
        mage.Turn(2000);
        paladin.Turn(2000);
        blow.targets = { { { 12 }, SPELL_MISS_DEFLECT }, { { 14 }, SPELL_MISS_NONE } };
        paladin.player.alive = false;
        logged.clear();
        listener.OnSpellCast(&skullcracker, &romogg, &skullcracker.info, false);
        check(logged.empty(), "not at another spell of his");
        listener.OnSpellCast(&blow, &romogg, &blow.info, false);
        std::string const start = "brc_defense_result instance=7 bot=";
        std::string const cast = " cast=" + CastNumber();
        check(Logs(start + "12" + cast + " spell=19263 kind=deflect target=12 struck=1 miss=9 alive=1"),
              "in his reach, and deflected");
        check(Logs(start + "11" + cast + " spell=1953 kind=leap target=11 struck=0 miss=-1 alive=1"),
              "out of his reach");
        check(Logs(start + "14" + cast + " spell=642 kind=immune target=14 struck=1 miss=0 alive=0"),
              "and one it did not save");
        check(logged.size() == 3, "one line for each use");
        listener.OnSpellCast(&blow, &romogg, &blow.info, false);
        check(logged.size() == 3, "once");
    }

    // An immunity's work is done with the blow: who is still under it could do nothing, or hit nothing, for seconds.
    {
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Actor person(17, ROLE_HEALER, {});
        person.player.ai = nullptr;
        Actor rogue(26, ROLE_DAMAGE, {});
        Actor priest(16, ROLE_DAMAGE, { 47585 });
        Actor first(14, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        Actor second(29, ROLE_DAMAGE, { PROTECTION }, 120.0f);
        Begin({ &mage, &person, &rogue, &priest, &first, &second });
        for (Actor* actor : { &mage, &first, &second, &priest })
            actor->Turn(2000);
        check(mage.player.HasAura(ICE_BLOCK) && person.player.HasAura(PROTECTION) && rogue.player.HasAura(PROTECTION) &&
                  priest.player.HasAura(47585),
              "each has its own before the blow");
        blow.targets.clear();
        listener.OnSpellCast(&blow, &romogg, &blow.info, false);
        check(!mage.player.HasAura(ICE_BLOCK) && !rogue.player.HasAura(PROTECTION),
              "after it Ice Block ends, and a Hand of Protection on another bot");
        check(person.player.HasAura(PROTECTION), "a person ends theirs");
        check(priest.player.HasAura(47585), "and less damage is left on");
    }

    // How long a bot stood after its root dropped in his cast: one line for each bot at each blow, so that a missing
    // line never reads as "nobody was rooted".
    {
        DroppedAura chains{ { 82192, { Aura(SPELL_AURA_MOD_ROOT, 0, 0) } } };
        DroppedAura slow{ { 1604, { Aura(33, 0, -50) } } };
        AuraApplication rootGone{ &chains };
        AuraApplication slowGone{ &slow };
        auto const drop = [&](Actor& actor, AuraApplication& aura)
        {
            actor.player.rooted = false;
            stepListener.OnAuraRemove(&actor.player, &aura, AURA_REMOVE_BY_DEFAULT);
        };
        Actor runs(11, ROLE_DAMAGE, {});
        Actor atOnce(12, ROLE_DAMAGE, {});
        Actor stands(13, ROLE_DAMAGE, {});
        Actor held(14, ROLE_DAMAGE, {});
        Actor free(15, ROLE_HEALER, {});
        free.player.rooted = false;
        Actor slowed(16, ROLE_DAMAGE, {});
        Actor outside(17, ROLE_DAMAGE, {}, 113.5f);
        Actor dead(18, ROLE_DAMAGE, {});
        Actor plain(19, ROLE_DAMAGE, {});
        plain.ai.strategies.clear();
        Actor person(20, ROLE_DAMAGE, {});
        person.player.ai = nullptr;
        Begin({ &runs, &atOnce, &stands, &held, &free, &slowed, &outside, &dead, &plain, &person });
        skullcracker.left = 5000;
        for (Actor* actor : { &runs, &atOnce, &stands, &outside, &dead, &plain, &person })
            drop(*actor, rootGone);
        drop(slowed, slowGone);
        for (Actor* actor : { &held, &free, &slowed, &outside, &plain, &person })
            check(actor->player.m_Events.events.empty(), "nobody looks at one that was not freed in his blast");
        atOnce.player.moving = true;
        now += 50;
        for (Actor* actor : { &runs, &atOnce, &stands })
            Update(actor->player);
        now += 50;
        Update(runs.player);
        runs.player.moving = true;
        now += 50;
        Update(runs.player);
        check(runs.player.m_Events.events.empty() && atOnce.player.m_Events.events.empty() &&
                  stands.player.m_Events.events.size() == 1,
              "looked at until it sets off, once in each of its updates");
        dead.player.alive = false;
        listener.CanPrepare(&skullcracker, nullptr, nullptr);
        check(logged.empty(), "not at another spell of his");
        listener.CanPrepare(&blow, nullptr, nullptr);
        auto const line = [](std::string const& bot, std::string const& times)
        {
            return Logs("brc_escape_start instance=7 bot=" + bot + " cast=" + CastNumber() + " " + times +
                        " chain_left_ms=na");
        };
        check(line("11", "freed_left_ms=5000 step_ms=100"), "freed with 5 s left, and off 0.1 s later");
        check(line("12", "freed_left_ms=5000 step_ms=0"), "off in the update its root dropped in");
        check(line("13", "freed_left_ms=5000 step_ms=na"), "freed, and it never took a step");
        check(line("14", "freed_left_ms=na step_ms=na"), "still rooted as the blow came");
        check(line("15", "freed_left_ms=na step_ms=na"), "never rooted");
        check(line("16", "freed_left_ms=na step_ms=na"), "another aura than a root is not timed");
        check(line("17", "freed_left_ms=na step_ms=na"), "nor a root that dropped out of his blast");
        check(Count("brc_escape_start") == 7, "no line for the dead, for a person, or without the dungeon's strategy");
    }
    // An immunity takes the root off by itself. That is no way out of the chain, so nothing is timed from there, and
    // what was logged as it was used says that the bot was rooted.
    {
        DroppedAura chains{ { 82192, { Aura(SPELL_AURA_MOD_ROOT, 0, 0) } } };
        AuraApplication gone{ &chains };
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Begin({ &mage });
        rootGone = [&gone](Player& player) { stepListener.OnAuraRemove(&player, &gone, AURA_REMOVE_BY_DEFAULT); };
        check(mage.Turn(2000) && !mage.player.rooted, "Ice Block takes the root off");
        check(Logs("brc_defense_used instance=7 bot=11 cast=" + CastNumber() +
                   " spell=45438 kind=immune target=11 left_ms=2000 yd=5.00 rooted=1"),
              "it was rooted when it used it");
        check(mage.player.m_Events.events.empty(), "and is not timed from there");
        listener.CanPrepare(&blow, nullptr, nullptr);
        check(Logs("brc_escape_start instance=7 bot=11 cast=" + CastNumber() +
                   " freed_left_ms=na step_ms=na chain_left_ms=na"),
              "its line says so");
    }
    // What his cast had left when the last chain died, on each of these lines: whether a root would have ended in time.
    {
        Actor mage(11, ROLE_DAMAGE, {});
        Creature chain;
        chain.entry = NPC_CHAINS_OF_WOE;
        chain.map = &room;
        chain.x = 106.0f;
        chain.y = 200.0f;
        Creature other = chain;
        auto const shows = [](std::string const& left)
        {
            logged.clear();
            listener.CanPrepare(&blow, nullptr, nullptr);
            return Logs("brc_escape_start instance=7 bot=11 cast=" + CastNumber() +
                        " freed_left_ms=na step_ms=na chain_left_ms=" + left);
        };
        auto const dies = [](Creature& creature, int left)
        {
            skullcracker.left = left;
            creature.alive = false;
            stepListener.OnUnitDeath(&creature, nullptr);
        };
        Begin({ &mage });
        world = { &romogg, &chain, &other };
        dies(chain, 6100);
        check(shows("up"), "one died, another still stands");
        dies(other, 3200);
        check(shows("3200"), "the last one's death counts");
        Begin({ &mage });
        check(shows("na"), "none died in the next cast");
        world = { &romogg, &chain };
        romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
        dies(chain, 5000);
        romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
        check(shows("na"), "nor does one count that died before he began it");
        Creature guard = chain;
        guard.entry = 1;
        dies(guard, 4000);
        check(shows("na"), "nor any other creature's death");
        chain.mapId = 0;
        dies(chain, 4000);
        check(shows("na"), "nor one in another dungeon");
    }
    check(listener.hooks == std::set<uint16>{ ALLSPELLHOOK_CAN_PREPARE, ALLSPELLHOOK_ON_CAST, ALLSPELLHOOK_ON_PREPARE },
          "the core calls the listener for all three it reads");
    check(stepListener.hooks == std::set<uint16>{ UNITHOOK_ON_AURA_REMOVE, UNITHOOK_ON_UNIT_DEATH },
          "and the other for a root's end and for a death");
    {
        Actor mage(11, ROLE_DAMAGE, {});
        Begin({ &mage });
        DroppedAura chains{ { 82192, { Aura(SPELL_AURA_MOD_ROOT, 0, 0) } } };
        AuraApplication rootGone{ &chains };
        mage.player.rooted = false;
        mage.player.mapId = 0;
        stepListener.OnAuraRemove(&mage.player, &rootGone, AURA_REMOVE_BY_DEFAULT);
        mage.player.mapId = BRC_MAP_ID;
        stepListener.OnAuraRemove(&romogg, &rootGone, AURA_REMOVE_BY_DEFAULT);
        romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
        stepListener.OnAuraRemove(&mage.player, &rootGone, AURA_REMOVE_BY_DEFAULT);
        romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
        check(mage.player.m_Events.events.empty(), "not in another dungeon, for a creature, or without his cast");
    }

    // The switch, and when the bot looks at all.
    {
        Actor mage(11, ROLE_DAMAGE, { ICE_BLOCK });
        Begin({ &mage });
        skullcracker.left = 4000;
        check(mage.trigger.IsActive(), "with 4 s left it looks");
        skullcracker.left = 4001;
        check(!mage.trigger.IsActive(), "not before");
        skullcracker.left = 2000;
        romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
        check(!mage.trigger.IsActive() && !mage.action.Execute(Event()), "nor without his cast");
        romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
        // As a cast begins: with 2 s left nothing would be planned anyway.
        skullcracker.left = 12000;
        romogg.mapId = 0;
        romogg.m_Events.events.clear();
        listener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        romogg.mapId = BRC_MAP_ID;
        romogg.entry = 1;
        listener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        romogg.entry = NPC_ROMOGG_BONECRUSHER;
        check(romogg.m_Events.events.empty(), "another map's or creature's cast plans nothing");
        sPlayerbotAIConfig.BrcSkullcrackerDefenses = false;
        listener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        skullcracker.left = 2000;
        logged.clear();
        check(listener.CanPrepare(&blow, nullptr, nullptr), "the switch off: the blow is never held up either");
        check(!mage.trigger.IsActive() && romogg.m_Events.events.empty() && Count("brc_defense_") == 0,
              "the switch off: no turn, no cut cast, no line on it");
        check(Count("brc_escape_start") == 1, "but the time to the first step, to compare it with the switches on");
        sPlayerbotAIConfig.BrcSkullcrackerDefenses = true;
    }

    if (failed)
        return 1;
    std::cout << "brc defense wiring: ok\n";
    return 0;
}
