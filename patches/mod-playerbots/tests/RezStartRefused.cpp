// Game boundaries only. ResurrectPartyMemberAction::Execute comes from the applied module.
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "rez start regression: " << what << "\n";
    throw std::runtime_error(what);
}

struct Event
{
};
struct Player;
struct Unit
{
    Player* asPlayer = nullptr;
    Player* ToPlayer() { return asPlayer; }
};
struct Player : Unit
{
    float x = 0, y = 0, z = 0;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};
struct SpellInfo
{
    uint32 castMs = 0;
    uint32 CalcCastTime(Player*) const { return castMs; }
};
struct SpellMgr
{
    std::map<uint32, SpellInfo> spells;
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const found = spells.find(id);
        return found == spells.end() ? nullptr : &found->second;
    }
};
SpellMgr spellMgr;
#define sSpellMgr (&spellMgr)

// What another module answers, and what it was asked.
class PlayerbotHazardFilter
{
public:
    bool refuse = false;
    float spotX = 0, spotY = 0, spotZ = 0;
    bool moveSpot = false;
    int asked = 0;
    Player* askedBot = nullptr;
    Player* askedBody = nullptr;
    uint32 askedCastMs = 0;
    float askedRange = 0, askedX = 0, askedY = 0, askedZ = 0;

    bool RezStartRefused(Player* bot, Player* body, uint32 castMs, float range, float& x, float& y, float& z)
    {
        ++asked;
        askedBot = bot;
        askedBody = body;
        askedCastMs = castMs;
        askedRange = range;
        askedX = x;
        askedY = y;
        askedZ = z;
        if (refuse && moveSpot)
        {
            x = spotX;
            y = spotY;
            z = spotZ;
        }
        return refuse;
    }

    static PlayerbotHazardFilter* installed;
    static PlayerbotHazardFilter* Get() { return installed; }
};
PlayerbotHazardFilter* PlayerbotHazardFilter::installed = nullptr;

struct CastSpellAction
{
    int casts = 0;
    bool Execute(Event)
    {
        ++casts;
        return true;
    }
};

// AI_VALUE2(uint32, "spell id", spell): the spell id the bot knows by that name, 0 when none.
#define AI_VALUE2(type, name, param) static_cast<type>(SpellIdFor(param))

class ResurrectPartyMemberAction : public CastSpellAction
{
public:
    Player* bot = nullptr;
    std::string spell = "resurrection";
    float range = 30.0f;
    Unit* target = nullptr;
    std::map<std::string, uint32> known;

    Unit* GetTarget() { return target; }
    uint32 SpellIdFor(std::string const& name)
    {
        auto const found = known.find(name);
        return found == known.end() ? 0 : found->second;
    }
    bool Execute(Event event);
};

#include "ResurrectExecute.inc"

namespace
{
constexpr uint32 RESURRECTION = 25435;

struct Scene
{
    Player bot;
    Player body;
    ResurrectPartyMemberAction action;
    Scene()
    {
        bot.x = 3050.0f;
        bot.y = -3136.0f;
        bot.z = 293.3f;
        body.asPlayer = &body;
        action.bot = &bot;
        action.target = &body;
        action.known["resurrection"] = RESURRECTION;
    }
};
}

int main()
{
    spellMgr.spells[RESURRECTION] = SpellInfo{10000};

    {
        // No filter installed: the stock rez casts as before.
        PlayerbotHazardFilter::installed = nullptr;
        Scene scene;
        check(scene.action.Execute(Event{}), "no filter: the rez starts");
        check(scene.action.casts == 1, "no filter: one cast");
    }

    PlayerbotHazardFilter filter;
    PlayerbotHazardFilter::installed = &filter;
    {
        // A filter that allows: asked once with the body, the cast time, the action's range and the bot's spot.
        Scene scene;
        check(scene.action.Execute(Event{}), "allowed: the rez starts");
        check(scene.action.casts == 1, "allowed: one cast");
        check(filter.asked == 1, "allowed: the filter is asked once");
        check(filter.askedBot == &scene.bot && filter.askedBody == &scene.body, "allowed: asked for this bot and body");
        check(filter.askedCastMs == 10000, "allowed: asked with the spell's cast time");
        check(filter.askedRange == 30.0f, "allowed: asked with the action's range");
        check(filter.askedX == 3050.0f && filter.askedY == -3136.0f && filter.askedZ == 293.3f,
              "allowed: asked with the bot's own position");
    }
    {
        // A refusal holds the bot: no cast, and the action fails, so the bot asks again on a later tick.
        filter = PlayerbotHazardFilter{};
        filter.refuse = true;
        Scene scene;
        check(!scene.action.Execute(Event{}), "refused: the action fails");
        check(scene.action.casts == 0, "refused: no cast starts");
        check(filter.asked == 1, "refused: the filter is asked");
    }
    {
        // A refusal with a spot to cast from still holds the stock rez: it does not walk there itself.
        filter = PlayerbotHazardFilter{};
        filter.refuse = true;
        filter.moveSpot = true;
        filter.spotX = 3060.0f;
        Scene scene;
        check(!scene.action.Execute(Event{}), "refused with a spot: the action fails");
        check(scene.action.casts == 0, "refused with a spot: no cast starts");
    }
    {
        // A spell the bot does not know by that name: asked with no cast time, and the cast goes on to fail as stock.
        filter = PlayerbotHazardFilter{};
        Scene scene;
        scene.action.known.clear();
        check(scene.action.Execute(Event{}), "unknown spell: the stock cast path runs");
        check(filter.askedCastMs == 0, "unknown spell: asked with no cast time");
    }
    {
        // A target that is not a player: nothing to ask about, the stock path runs.
        filter = PlayerbotHazardFilter{};
        filter.refuse = true;
        Scene scene;
        Unit creature;
        scene.action.target = &creature;
        check(scene.action.Execute(Event{}), "not a player: the stock path runs");
        check(filter.asked == 0, "not a player: the filter is not asked");
        scene.action.target = nullptr;
        check(scene.action.Execute(Event{}), "no target: the stock path runs");
        check(filter.asked == 0, "no target: the filter is not asked");
    }

    std::cout << "rez start refused: ok\n";
    return 0;
}
