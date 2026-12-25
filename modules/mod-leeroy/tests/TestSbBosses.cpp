// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroySbPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::Sb;

namespace
{
constexpr float Pi = 3.14159265f;

// Each boss's file, his boss id and his script.
struct BossFile
{
    char const* file;
    std::uint32_t boss;
    char const* script;
};
constexpr BossFile Bosses[] = {
    { "OokOok.cpp", DATA_OOK_OOK, "boss_ook_ook" },
    { "Hoptallus.cpp", DATA_HOPTALLUS, "boss_hoptallus" },
    { "YanZhu.cpp", DATA_YAN_ZHU, "boss_yanzhu" },
};

std::string ReadSb(std::string const& file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/StormstoutBrewery/") + file);
    return std::string{std::istreambuf_iterator<char>(in), {}};
}

std::vector<std::filesystem::path> FolderFiles()
{
    std::vector<std::filesystem::path> files;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/StormstoutBrewery");
    if (std::filesystem::is_directory(folder))
        for (auto const& entry : std::filesystem::directory_iterator(folder))
            files.push_back(entry.path());
    std::sort(files.begin(), files.end());
    return files;
}

// The braces after the first `head` in `text` from `from` on, with what they hold; empty when there is no such head.
std::string Block(std::string const& text, std::string const& head, std::size_t from = 0)
{
    std::size_t const at = text.find(head, from);
    std::size_t const open = at == std::string::npos ? at : text.find('{', at);
    int depth = 0;
    for (std::size_t i = open; i < text.size(); ++i)
    {
        if (text[i] == '{')
            ++depth;
        else if (text[i] == '}' && --depth == 0)
            return text.substr(open, i - open + 1);
    }

    return std::string();
}

// `text` without the braces after each `head`, and what they hold.
std::string Without(std::string text, std::string const& head)
{
    for (std::size_t at = text.find(head); at != std::string::npos; at = text.find(head, at + 1))
    {
        std::string const block = Block(text, head, at);
        std::size_t const from = block.empty() ? std::string::npos : text.find(block, at);
        if (from == std::string::npos)
            break;
        text.erase(from, block.size());
    }

    return text;
}

bool Has(std::string const& text, std::string const& what)
{
    return text.find(what) != std::string::npos;
}

// Whether `first` comes before `then` in `text`, both being there.
bool Before(std::string const& text, std::string const& first, std::string const& then)
{
    std::size_t const a = text.find(first);
    std::size_t const b = text.find(then);
    return a != std::string::npos && b != std::string::npos && a < b;
}

std::size_t Count(std::string const& text, std::string const& part)
{
    std::size_t count = 0;
    for (std::size_t at = text.find(part); at != std::string::npos; at = text.find(part, at + part.size()))
        ++count;
    return count;
}

// `text` without its line comments, spaces and line breaks, so a check can pin a statement's shape.
std::string Code(std::string const& text)
{
    std::string out;
    for (std::size_t i = 0; i < text.size(); ++i)
    {
        if (text.compare(i, 2, "//") == 0)
        {
            i = text.find('\n', i);
            if (i == std::string::npos)
                break;
            continue;
        }
        if (!std::isspace(static_cast<unsigned char>(text[i])))
            out += text[i];
    }

    return out;
}

// The `NAME = value` constants the whole folder gives, by name.
std::map<std::string, std::uint32_t> Constants()
{
    std::map<std::string, std::uint32_t> ids;
    std::regex const value(R"re(\b([A-Z][A-Z0-9_]+)\s*=\s*(\d+)\b)re");
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::string const text = ReadSb(path.filename().string());
        for (std::sregex_iterator it(text.begin(), text.end(), value), end; it != end; ++it)
            ids[(*it)[1].str()] = static_cast<std::uint32_t>(std::stoul((*it)[2].str()));
    }
    return ids;
}

// The name `file` uses for a spell, or one nothing has.
std::string SpellName(std::string const& file, std::uint32_t spell)
{
    std::string const text = ReadSb(file);
    for (auto const& [name, id] : Constants())
        if (id == spell && name.rfind("SPELL_", 0) == 0 && Has(text, name))
            return name;
    return "SPELL_NOT_NAMED";
}

// A boss's own struct, and one of its functions.
std::string BossCode(BossFile const& boss)
{
    return Block(ReadSb(boss.file), std::string("struct ") + boss.script + " ");
}

bool Close(float a, float b)
{
    return std::abs(a - b) < 0.001f;
}

float Between(Spot const& a, Spot const& b)
{
    return std::hypot(a.x - b.x, a.y - b.y);
}

// The summon calls in `file`'s `text`, each to its first argument, outside the bosses' event handlers and the spell
// scripts.
std::string UnfoughtSummons(std::string const& file, std::string text)
{
    for (std::size_t at = text.find("struct boss_"); at != std::string::npos; at = text.find("struct boss_", at + 1))
    {
        std::string const boss = Block(text, "struct boss_", at);
        std::size_t const from = boss.empty() ? std::string::npos : text.find(boss, at);
        if (from == std::string::npos)
            break;
        text.replace(from, boss.size(), Without(boss, "void ExecuteEvent("));
    }
    text = Without(text, "class spell_");

    std::string found;
    std::regex const summon(R"re(\b(\w*Summon\w*|DoSpawnCreature)\(([^,;()]+),)re");
    for (std::sregex_iterator it(text.begin(), text.end(), summon), end; it != end; ++it)
        found += file + ":" + (*it)[1].str() + "(" + (*it)[2].str() + "; ";
    return found;
}
}

// G9: a fight's end takes its auras off every member. The scripts give the list: each spell a boss's file names is in
// the table below with what it leaves on a member, itself or by a trigger. The table is written by hand from the 5.5.4
// rows. A spell named later fails here until it is in the table, and its aura until the policy takes it off.
LEEROY_TEST(SbBosses_PlayerAurasComeFromTheScripts)
{
    std::map<std::uint32_t, std::set<std::uint32_t>> const leaves = {
        // Ook-Ook and his barrels
        { 106647, {} },                  // the barrel's look
        { 106651, {} },                  // Going Bananas, his own
        { 106769, {} },                  // a barrel's blast on him and his hozen
        { 106807, { 106808 } },          // Ground Pound: each second's stun
        { 107016, { 106648 } },          // a barrel's blast on members: Brew Explosion
        // Hoptallus and his adds
        { 106790, {} }, { 114366, {} }, { 114367, {} }, { 114928, {} },  // his intro and screech: sights and sounds
        { 112944, { 112945 } },          // Carrot Breath: each half second's hit
        { 112992, {} },                  // Furlwind: damage only
        { 114284, {} }, { 114287, {} }, { 114290, {} },  // the adds' looks and the fuse
        { 114291, { 114291 } },          // Explosive Brew's stun
        // Yan-Zhu
        { 106546, { 106546, 106560 } },  // Bloat, and its stalkers' Gushing Brew
        { 106549, { 106560 } },
        { 106563, {} }, { 128708, {} }, { 114458, {} },  // the shields' stacks and the bubbles' look
        { 106851, { 106851, 106857 } },  // Blackout Brew and, at ten, Blackout Drunk
        { 106857, { 106857 } },
        { 114548, { 114548 } },          // Brew Bolt
        { 115003, { 114386 } },          // Carbonation: each second's silence
    };

    std::map<std::string, std::uint32_t> const ids = Constants();
    std::regex const named(R"re(\bSPELL_[A-Z0-9_]+\b)re");
    std::regex const core(R"re(SPELL_((AURA|EFFECT|SCHOOL|ATTR\d*|MISS)_.*|CAST_OK))re");
    std::string unknown;
    std::set<std::uint32_t> all;
    for (BossFile const& boss : Bosses)
    {
        std::string const text = ReadSb(boss.file);
        std::set<std::uint32_t> left;
        for (std::sregex_iterator it(text.begin(), text.end(), named), end; it != end; ++it)
        {
            if (std::regex_match(it->str(), core))
                continue;

            auto const id = ids.find(it->str());
            auto const row = id == ids.end() ? leaves.end() : leaves.find(id->second);
            if (row == leaves.end())
                unknown += it->str() + " ";
            else
                left.insert(row->second.begin(), row->second.end());
        }

        std::vector<std::uint32_t> const& taken = PlayerAuras(boss.boss);
        CHECK(std::set<std::uint32_t>(taken.begin(), taken.end()) == left);
        all.insert(left.begin(), left.end());
    }
    CHECK_EQ(unknown, std::string());
    CHECK_EQ(all.size(), std::size_t(10));
    CHECK(PlayerAuras(ENCOUNTER_COUNT).empty());
}

// The instance takes a boss's auras off through the policy, once his state has left IN_PROGRESS: a kill, an evade and a
// wipe alike. BossAI's own death runs in each, so his summons go before the state changes.
LEEROY_TEST(SbBosses_QuickKillFreesEveryone)
{
    std::string const state = Code(Block(ReadSb("Instance.cpp"), "bool SetBossState("));
    CHECK(Before(state, "InstanceScript::SetBossState(type,state)", "for(uint32aura:PlayerAuras(type))"));
    CHECK(Has(state, "if(before==IN_PROGRESS)for(uint32aura:PlayerAuras(type))DoRemoveAurasDueToSpellOnPlayers(aura);"));

    for (BossFile const& boss : Bosses)
    {
        std::string const code = BossCode(boss);
        std::string const died = Code(Block(code, "void JustDied("));
        CHECK(!code.empty() && (died.empty() || Has(died, "_JustDied();")));
    }
}

// An evade in the same order (PM, from VP's review): the summons first, then the state, which takes the auras off, so
// nothing is left that could put one back; then the boss goes.
LEEROY_TEST(SbBosses_EvadeTakesSummonsThenStateThenAuras)
{
    std::string const base = Block(ReadSb("Boss.h"), "struct SbBossAI : public BossAI");
    std::string const evade = Code(Block(base, "void EnterEvadeMode(EvadeReason"));
    CHECK(Before(evade, "summons.DespawnAll();", "BossAI::EnterEvadeMode(why);"));
    CHECK(Before(evade, "summons.DespawnAll();", "Cpp::DespawnAtEvade(me);") &&
        Before(evade, "BossAI::EnterEvadeMode(why);", "Cpp::DespawnAtEvade(me);") &&
        !Before(evade, "BossAI::EnterEvadeMode(why);", "summons.DespawnAll();"));

    for (BossFile const& boss : Bosses)
    {
        std::string const code = BossCode(boss);
        std::string const own = Code(Block(code, "void EnterEvadeMode("));
        CHECK(!code.empty() && (own.empty() || Has(own, "SbBossAI::EnterEvadeMode(why);")));
    }
}

// Decision 7: the barrels are the hollerers', so Ook-Ook's summons don't hold them. He sends every barrel away himself
// before his state changes at an evade.
LEEROY_TEST(SbBosses_BarrelsGoAtAnEvade)
{
    std::string const ook = BossCode(Bosses[0]);
    CHECK(Before(Code(Block(ook, "void EnterEvadeMode(")), "SweepBarrels();", "SbBossAI::EnterEvadeMode(why);"));
    std::string const sweep = Code(Block(ook, "void SweepBarrels("));
    CHECK(Has(sweep, "NPC_BARREL"));
    CHECK(Has(sweep, "->DespawnOrUnsummon();"));
}

// And at his death.
LEEROY_TEST(SbBosses_BarrelsGoAtHisDeath)
{
    CHECK(Before(Code(Block(BossCode(Bosses[0]), "void JustDied(")), "SweepBarrels();", "_JustDied();"));
}

// A barrel still in the air as the fight ends lands after the sweep: it goes at its first update, before it can burst.
LEEROY_TEST(SbBosses_ALateBarrelNeverBursts)
{
    std::string const update = Code(Block(Block(ReadSb("OokOok.cpp"), "struct npc_barrel "), "void UpdateAI("));
    std::string const over = "if(!HazardsLive(BossEncounter(me->GetInstanceScript(),DATA_OOK_OOK)))"
        "{me->DespawnOrUnsummon();return;}";
    CHECK(Before(update, over, "Burst();"));
}

// r2: N3: faction_of makes the barrel and the stalker hostile, so their blasts and sprays reach players. A bot may then
// attack them too, and a barrel has 1% health: both can't be fought, from before their summoner hears of them. Immune to
// players would be wrong, since a caster with it can't hit one.
LEEROY_TEST(SbBosses_HostileHazardsCantBeFought)
{
    for (auto const& [file, head] : { std::pair{ "OokOok.cpp", "struct npc_barrel " },
        std::pair{ "YanZhu.cpp", "struct npc_bloated_stalker " } })
    {
        std::string const hazard = Block(ReadSb(file), head);
        std::string const begin = Code(Block(hazard, "void InitializeAI("));
        CHECK(Has(begin, "me->SetReactState(REACT_PASSIVE);"));
        CHECK(Has(begin, "me->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE|UNIT_FLAG_NOT_SELECTABLE);"));
        CHECK(!hazard.empty() && !Has(hazard, "SetImmuneToPC(") && !Has(hazard, "SetImmuneToAll("));
    }
}

// Decision 4: his home is his DB spawn, the floor below the balcony, so the jump lands there and an evade stands him
// there. Hoptallus's is his landing. No script moves a home.
LEEROY_TEST(SbBosses_OokHomeIsHisSpawn)
{
    CHECK(Has(Code(BossCode(Bosses[0])), "->MoveJump(me->GetHomePosition(),25.0f,25.0f"));
    CHECK(Has(Code(BossCode(Bosses[1])), "->MoveJump(me->GetHomePosition(),10.0f,10.0f"));
    for (BossFile const& boss : Bosses)
    {
        std::string const code = BossCode(boss);
        CHECK(!code.empty() && !Has(code, "SetHomePosition("));
    }
}

// Decision 4: each boss's place comes from the save as he appears, after a respawn and a restart alike.
LEEROY_TEST(SbBosses_AppearFromTheSave)
{
    std::string const appear[] = { "OokOnAppear(SavedHozenSlain(*instance))",
        "HoptallusOnAppear(SavedHoptallusIntro(*instance))", "YanZhuOnAppear(SavedGaoWaves(*instance))" };
    for (std::size_t i = 0; i < std::size(Bosses); ++i)
        CHECK(Has(Code(Block(BossCode(Bosses[i]), "void OnAppear() override")), appear[i]));
}

// pandaria's thresholds: under 90% with no stack, under 60 with one, under 30 with two, and never a fourth.
LEEROY_TEST(SbBosses_GoingBananasAt90_60_30)
{
    CHECK(!BananasDue(90.0f, 0));
    CHECK(BananasDue(89.9f, 0));
    CHECK(!BananasDue(60.0f, 1));
    CHECK(BananasDue(59.9f, 1));
    CHECK(!BananasDue(89.9f, 1));
    CHECK(!BananasDue(30.0f, 2));
    CHECK(BananasDue(29.9f, 2));
    CHECK(!BananasDue(1.0f, 3));
    CHECK(Has(Code(BossCode(Bosses[0])), "BananasDue(me->GetHealthPct(),"));
}

// r1: I1: Ground Pound is its own 3 s aura, whose three pulses the spell casts, never a script. He neither turns nor
// moves while it is on him: the core's root with DisableRotate, both undone as it goes.
LEEROY_TEST(SbBosses_GroundPoundLocksFacingForThreeTicks)
{
    std::string const hold = Code(Block(ReadSb("Boss.h"), "inline void HoldFacing(Creature* creature, bool held)"));
    CHECK(Has(hold, "creature->SetControlled(held,UNIT_STATE_ROOT);"));
    CHECK(Has(hold, "creature->DisableRotate(held);"));

    std::string const ook = ReadSb("OokOok.cpp");
    std::string const pound = Code(Block(ook, "class spell_ground_pound "));
    CHECK(Has(pound, "AuraEffectApplyFn(spell_ground_pound::"));
    CHECK(Has(pound, "AuraEffectRemoveFn(spell_ground_pound::"));
    CHECK(Has(pound, "HoldPound(boss,true);"));
    CHECK(Has(pound, "HoldPound(boss,false);"));
    CHECK(!ook.empty() && !Has(ook, "106808"));
}

// pandaria turns him to his victim as he begins and stops his attack until the pound is over
// (Creature::PrepareChanneledCast), so a pound is its three pulses and no swing. He is held from the start of the 1.5 s
// cast (review of #758, M3), and let go if the cast is refused or broken off, which never brings the aura. The hold
// comes before the turn: a root stops a turn that has only begun, and one begun under it goes through.
LEEROY_TEST(SbBosses_NoSwingsWhileHePounds)
{
    std::string const boss = BossCode(Bosses[0]);
    std::string const fight = Code(Block(boss, "void ExecuteEvent("));
    std::string const turn = "me->SetFacingTo(me->GetAngle(victim));";
    CHECK(Before(fight, "HoldPound(me,true);", turn));
    CHECK(Before(fight, turn, "if(DoCastSelf(SPELL_GROUND_POUND)!=SPELL_CAST_OK)"
        "{HoldPound(me,false);events.Repeat(1s,2s);break;}"));
    CHECK(Has(Code(Block(boss, "void OnSpellFailed(")), "if(spell->Id==SPELL_GROUND_POUND)HoldPound(me,false);"));

    std::string const pound = Code(Block(ReadSb("OokOok.cpp"), "void HoldPound(Creature* boss, bool held)"));
    CHECK(Has(pound, "HoldFacing(boss,held);"));
    CHECK(Has(pound, "boss->SetReactState(held?REACT_PASSIVE:REACT_AGGRESSIVE);"));
}

// The hollerers' barrels: one burst each, numbered, on the members and on Ook-Ook and his hozen.
LEEROY_TEST(SbBosses_ABarrelBurstsOnceAndIsNumbered)
{
    std::string const burst = Code(Block(Block(ReadSb("OokOok.cpp"), "struct npc_barrel "), "void Burst("));
    CHECK(Has(burst, "\"sb_barrel_blastcast={}\""));
    CHECK(Has(burst, SpellName("OokOok.cpp", 106769)));
    CHECK(Has(burst, SpellName("OokOok.cpp", 107016)));
    CHECK(Before(burst, SpellName("OokOok.cpp", 107016), "me->DespawnOrUnsummon("));
}

// Hoptallus's carrot: 32 steps to a circle, 10 yd out, from his east side, either way round.
LEEROY_TEST(SbBosses_CarrotCirclesHim)
{
    Spot const boss{ -698.62f, 1259.4f };
    for (std::uint32_t step = 0; step < 32; ++step)
    {
        Spot const left = CarrotSpot(boss, step, false);
        Spot const right = CarrotSpot(boss, step, true);
        CHECK(Close(Between(left, boss), 10.0f));
        CHECK(Close(left.x, right.x));
        CHECK(Close(left.y - boss.y, boss.y - right.y) && Close(left.y, boss.y + 10.0f * std::sin(step * Pi / 16)));
    }
    CHECK(Close(CarrotSpot(boss, 0, false).x, boss.x + 10.0f));
    CHECK(Close(CarrotSpot(boss, 8, false).y, boss.y + 10.0f));
    CHECK(Close(CarrotSpot(boss, 8, true).y, boss.y - 10.0f));

    // C++ summons the carrot, never 112956, whose place is the caster's target.
    std::string const hoptallus = ReadSb("Hoptallus.cpp");
    CHECK(Has(Block(hoptallus, "struct npc_carrot_breath_stalker "), "CarrotSpot("));
    CHECK(Has(Code(Block(hoptallus, "struct boss_hoptallus ")), "me->SummonCreature(NPC_CARROT_BREATH_STALKER,"));
    CHECK(!hoptallus.empty() && !Has(hoptallus, "112956"));
}

// While he breathes he turns only with the carrot, and he fights on once the breath and the carrot are gone. Furlwind
// is a channel he moves through.
LEEROY_TEST(SbBosses_CarrotBreathHoldsHimOnTheCarrot)
{
    std::string const hoptallus = ReadSb("Hoptallus.cpp");
    std::string const breath = Code(Block(hoptallus, "class spell_carrot_breath "));
    CHECK(Has(breath, "HoldFacing(boss,true);"));
    CHECK(Has(breath, "HoldFacing(boss,false);"));
    CHECK(Has(breath, "boss->SetReactState(REACT_PASSIVE);"));
    CHECK(Has(breath, "boss->SetReactState(REACT_AGGRESSIVE);"));
    CHECK(Has(Code(Block(Block(hoptallus, "struct boss_hoptallus "), "void OnAuraRemove(")),
        "summons.DespawnEntry(NPC_CARROT_BREATH_STALKER);"));
    CHECK(Has(Code(Block(hoptallus, "class spell_furlwind ")), "ClearUnitState(UNIT_STATE_CASTING);"));
}

// The carrot turns him as it circles, so a breath he can't begin (review of #758, M1's case) leaves none: it goes, and
// he tries again.
LEEROY_TEST(SbBosses_NoCarrotWithoutABreath)
{
    std::string const fight = Code(Block(BossCode(Bosses[1]), "void ExecuteEvent("));
    CHECK(Has(fight, "if(DoCast(carrot,SPELL_CARROT_BREATH)!=SPELL_CAST_OK)"
        "{carrot->DespawnOrUnsummon();events.Repeat(1s,2s);break;}"));
}

// A hopper lights its fuse 3 to 5 s into its fight and explodes when Explosive Brew's cast is done. The line counts the
// casts that began: G7's floor asks for a blast that could have hit (P1c, PM ruling 2026-12-24).
LEEROY_TEST(SbBosses_HoppersLightTheirFuse)
{
    std::string const hopper = Block(ReadSb("Hoptallus.cpp"), "struct npc_explosive_hopper ");
    CHECK(Has(Code(Block(hopper, "void JustEngagedWith(")), "ScheduleEvent(EVENT_EXPLODE,3s,5s);"));
    CHECK(Has(Code(Block(hopper, "void OnTimer(")), "if(DoCastSelf(" + SpellName("Hoptallus.cpp", 114291) +
        ")==SPELL_CAST_OK)LOG_INFO(\"module.leeroy\",\"sb_hopper_litcast={}\",NextCast());"));
    CHECK(Before(Code(hopper), SpellName("Hoptallus.cpp", 114290), SpellName("Hoptallus.cpp", 114291)));
}

// Eight shields, a stack of 106563 for each, 3 yd out and in a melee member's reach.
LEEROY_TEST(SbBosses_ShieldsRingHim)
{
    Spot const boss{ -703.44f, 1162.43f };
    for (std::uint8_t shield = 0; shield < kBubbleShields; ++shield)
    {
        Spot const spot = ShieldSpot(boss, shield);
        Spot const next = ShieldSpot(boss, (shield + 1) % kBubbleShields);
        CHECK(Close(Between(spot, boss), 3.0f));
        CHECK(Close(Between(spot, next), 2 * 3.0f * std::sin(Pi / 8)));
    }
    CHECK(Close(Between(ShieldSpot(boss, 0), ShieldSpot(boss, 4)), 6.0f));
}

// Each shield's end takes one stack off whoever summoned it, Yan-Zhu's 106563 or a Bubbling Alemental's 128708. An
// evade takes the shields with his summons, and the stacks with him.
LEEROY_TEST(SbBosses_BubbleShieldStacksFollowShields)
{
    std::string const file = "YanZhu.cpp";
    std::string const fight = Code(Block(BossCode(Bosses[2]), "void ExecuteEvent("));
    CHECK(Has(fight, "shield<kBubbleShields;"));
    CHECK(Before(fight, "ShieldSpot(", "me->AddAura(" + SpellName(file, 106563) + ",me)"));

    std::string const shield = Block(ReadSb(file), "struct npc_bubble_shield ");
    std::string const taken = Code(Block(shield, "void DamageTaken("));
    CHECK(Before(taken, "if(damage<me->GetHealth())return;", "damage=0;"));
    CHECK(Has(taken, "RemoveAuraFromStack("));
    CHECK(Has(taken, "me->DespawnOrUnsummon();"));
    CHECK(Has(shield, SpellName(file, 106563)) && Has(shield, SpellName(file, 128708)));
}

// r1: I7, r2: m2: Bloat's two stalkers stand on their host at every update, one facing as the host does, one away.
// Neither ever hits the host, and both go with the aura of the one who summoned them (review of #758, I2).
LEEROY_TEST(SbBosses_BloatSpraysFrontAndBack)
{
    CHECK(Close(StalkerFacing(1.0f, 0), 1.0f));
    CHECK(Close(StalkerFacing(1.0f, 1), 1.0f + Pi));
    CHECK(Close(StalkerFacing(4.0f, 0), 4.0f));
    CHECK(Close(StalkerFacing(4.0f, 1), 4.0f - Pi));

    std::string const yanZhu = ReadSb("YanZhu.cpp");
    std::string const stalker = Code(Block(Block(yanZhu, "struct npc_bloated_stalker "), "void UpdateAI("));
    CHECK(Before(stalker, "if(!SprayStays(carrier,SPELL_BLOAT,summon?summon->GetSummonerGUID():ObjectGuid::Empty))",
        "me->DespawnOrUnsummon();"));
    CHECK(Has(stalker, "me->UpdatePosition("));
    CHECK(Has(stalker, "StalkerFacing("));

    std::string const spray = Code(Block(yanZhu, "class spell_sb_gushing_brew "));
    CHECK(Has(spray, "OnObjectAreaTargetSelect+="));
    CHECK(Has(spray, "GetGUID("));
    CHECK(Has(spray, "\"sb_spray"));
}

// r3: m-r3-6: Bloat's caster summons the stalkers, never the member, so a Bloated Alemental's go at its death and reset
// with its other summons, and Yan-Zhu's with his.
LEEROY_TEST(SbBosses_BloatedAlementalStalkersGoWithIt)
{
    std::string const bloat = Code(Block(ReadSb("YanZhu.cpp"), "class spell_bloat_aura "));
    CHECK(Has(bloat, "Unit*caster=GetCaster();"));
    CHECK(Has(bloat, "caster->SummonCreature(NPC_BLOATED_STALKER,"));
    CHECK(Has(bloat, "stalker<kBloatStalkers;"));
    CHECK(!bloat.empty() && !Has(bloat, "GetTarget()->SummonCreature("));

    std::string const alemental = Block(ReadSb("Trash.cpp"), "struct AlementalAI ");
    for (char const* end : { "void Reset() override", "void JustDied(" })
        CHECK(!bloat.empty() && Has(Code(Block(alemental, end)), "summons.DespawnAll();"));
}

// Review of #758, I3: Yan-Zhu's three flying brews can land after he is dead and the auras are off. Each asks first
// whether its caster lives, and ends if not: a Bloat before it brings its sprays, a Blackout Brew before it counts.
// That is all a bolt's script does, so while he lives the bolt and its 6 s mark are the source's.
LEEROY_TEST(SbBosses_LateBrewsEndWithHim)
{
    std::string const yanZhu = ReadSb("YanZhu.cpp");
    std::string const over = "if(!BrewHolds(caster)){Remove();return;}";
    CHECK(Before(Code(Block(yanZhu, "void Swell(")), over, "NextCast()"));
    CHECK(Before(Code(Block(yanZhu, "void Tick(")), over, "BlackoutNext("));

    std::string const bolt = Block(yanZhu, "class spell_sb_brew_bolt ");
    CHECK_EQ(Code(Block(bolt, "void Mark(")), std::string("{if(!BrewHolds(GetCaster()))Remove();}"));
    CHECK_EQ(Count(bolt, "+="), std::size_t(1));
    CHECK(Has(Code(bolt), "AfterEffectApply+=AuraEffectApplyFn(spell_sb_brew_bolt::Mark,"));
}

// Review of #758, M1: the bubbles come with a Carbonation he has begun. One that is refused brings none, and he tries
// again in a second or two.
LEEROY_TEST(SbBosses_NoBubblesWithoutACarbonation)
{
    std::string const fight = Code(Block(BossCode(Bosses[2]), "void ExecuteEvent("));
    CHECK(Before(fight, "if(DoCastSelf(SPELL_CARBONATION)!=SPELL_CAST_OK){events.Repeat(1s,2s);break;}",
        "me->SummonCreature(NPC_FIZZY_BUBBLE,"));
}

// r2: Q7: Carbonation passes whoever is within 3 yd of a living bubble in 2D. The six bubbles have no time of their
// own: they go as 115003 leaves Yan-Zhu, or with his summons.
LEEROY_TEST(SbBosses_CarbonationSparesTheSheltered)
{
    Spot const bubbles[] = { { 0.0f, 0.0f }, { 20.0f, 0.0f } };
    CHECK(Sheltered(Spot{ 2.9f, 0.0f }, bubbles));
    CHECK(!Sheltered(Spot{ 3.1f, 0.0f }, bubbles));
    CHECK(Sheltered(Spot{ 20.0f, -2.9f }, bubbles));
    CHECK(!Sheltered(Spot{ 2.2f, 2.2f }, bubbles));
    CHECK(!Sheltered(Spot{ 0.0f, 0.0f }, {}));

    std::string const yanZhu = ReadSb("YanZhu.cpp");
    std::string const tick = Code(Block(yanZhu, "class spell_carbonation "));
    CHECK(Has(tick, "OnObjectAreaTargetSelect+="));
    CHECK(Has(tick, "Sheltered("));

    std::string const gone = Code(Block(BossCode(Bosses[2]), "void OnAuraRemove("));
    CHECK(Before(gone, SpellName("YanZhu.cpp", 115003), "summons.DespawnEntry(NPC_FIZZY_BUBBLE);"));
    CHECK(!yanZhu.empty() && !Has(yanZhu, "TIMED_DESPAWN"));
    std::string const bubble = Block(yanZhu, "struct npc_fizzy_bubble ");
    CHECK(!bubble.empty() && !Has(bubble, "DespawnOrUnsummon("));
}

// r3: Brew Bolt: the first bubble lies 8 yd from him toward his victim, and whoever stands within 3 yd of it is in his
// melee reach: his combat reach of 10, a member's 1.5 and the core's 4/3.
LEEROY_TEST(SbBosses_CarbonationHasAMeleeBubble)
{
    Spot const boss{ -703.44f, 1162.43f };
    for (float angle : { 0.0f, 0.7f, 2.5f, 4.0f, 5.9f })
    {
        Spot const victim{ boss.x + 12.0f * std::cos(angle), boss.y + 12.0f * std::sin(angle) };
        Spot const bubble = MeleeBubble(boss, victim);
        CHECK(Close(Between(bubble, boss), 8.0f));
        CHECK(Close(Between(bubble, victim), 4.0f));
    }
    CHECK(Close(Between(MeleeBubble(boss, boss), boss), 8.0f));
    CHECK(kMeleeBubbleYd + kShelterYd < 10.0f + 1.5f + 4.0f / 3.0f);

    std::string const fight = Code(Block(BossCode(Bosses[2]), "void ExecuteEvent("));
    CHECK(Has(fight, "MeleeBubble("));
    CHECK(Has(fight, "bubble<kFizzyBubbles;"));
}

// r3: Brew Bolt: he stands where he is and swings at a victim in melee reach; one out of it gets 114548 at each swing,
// and nothing else throws it.
LEEROY_TEST(SbBosses_BrewBoltOnlyOutOfMelee)
{
    std::string const boss = BossCode(Bosses[2]);
    std::string const bolt = SpellName("YanZhu.cpp", 114548);
    CHECK(Has(Code(boss), "me->SetCombatMovement(false);"));
    CHECK(Has(Code(boss), "!me->IsWithinMeleeRange(victim))DoSpellAttackIfReady(" + bolt + ");"));
    CHECK_EQ(Count(boss, bolt), std::size_t(1));
}

// r1: M12: his brews are Bubbling, Fizzy and Bloating whatever the hozen count was; the other sets aren't ported.
LEEROY_TEST(SbBosses_YanZhuBrewsAreFixed)
{
    std::string const yanZhu = ReadSb("YanZhu.cpp");
    std::string const engaged = Code(Block(BossCode(Bosses[2]), "void JustEngagedWith("));
    for (char const* event : { "ScheduleEvent(EVENT_BUBBLE_SHIELD,", "ScheduleEvent(EVENT_BLOAT,",
        "ScheduleEvent(EVENT_CARBONATION,", "ScheduleEvent(EVENT_BLACKOUT," })
        CHECK(Has(engaged, event));
    CHECK(!yanZhu.empty() && !Has(yanZhu, "HozenSlain"));
    CHECK(!yanZhu.empty() && !std::regex_search(yanZhu, std::regex("(YEASTY|SUDSY|SUDS)")));
}

// r1: I2: Blackout Brew's tick is the policy's: its stacks, and movement by flag, by fall or by the ground covered
// since the last tick.
LEEROY_TEST(SbBosses_BlackoutTicksThroughThePolicy)
{
    std::string const brew = Code(Block(ReadSb("YanZhu.cpp"), "class spell_blackout_brew "));
    CHECK(Has(brew, "BlackoutNext("));
    CHECK(Has(brew, "BlackoutMoving("));
    CHECK(Has(brew, "GetExactDist2d("));
    CHECK(Has(brew, "SPELL_AURA_PERIODIC_DUMMY"));
    CHECK(Has(brew, "AddAura(SPELL_BLACKOUT_DRUNK,"));
}

// r2: m1, r3: m-r3-2: one `sb_hit` line for each member each of the eight spells lands on, ids and a cast number only.
// A barrel's two spells carry its burst's number.
LEEROY_TEST(SbBosses_HitsAreLogged)
{
    std::string const hit = Code(Block(ReadSb("Trash.cpp"), "class spell_sb_hit "));
    CHECK(Has(hit, "AfterHit+=SpellHitFn(spell_sb_hit::"));
    CHECK(Has(hit, "GetHitPlayer()"));
    CHECK(Has(hit, "\"sb_hitspell={}target={}cast={}\",GetSpellInfo()->Id,"));
    CHECK(Has(hit, "GetData(DATA_BLAST)"));
}

// Gate audit, sb-3: two or three members carry a Bloat at once, so each spray and each of its hits names its Bloat, the
// member who carries it and which of the two stalkers sprayed. Both stalkers of a Bloat have its one number.
LEEROY_TEST(SbBosses_SpraysNameTheirBloat)
{
    std::string const yanZhu = ReadSb("YanZhu.cpp");
    std::string const bloat = Code(Block(yanZhu, "class spell_bloat_aura "));
    CHECK_EQ(Count(bloat, "NextCast()"), std::size_t(1));
    CHECK(Before(bloat, "NextCast()", "stalker<kBloatStalkers;"));

    std::string const told = Code(Block(Block(yanZhu, "struct npc_bloated_stalker "), "uint32 GetData("));
    for (char const* id : { "caseDATA_BLOAT:", "caseDATA_BLOAT_HOST:", "caseDATA_BLOAT_STALKER:" })
        CHECK(Has(told, id));

    CHECK(Has(Code(Block(yanZhu, "class spell_sb_gushing_brew ")),
        "\"sb_spraycast={}bloat={}host={}stalker={}\""));
    CHECK(Has(Code(Block(ReadSb("Trash.cpp"), "class spell_sb_hit ")),
        "\"sb_hitspell={}target={}cast={}bloat={}host={}stalker={}\""));
}

// Gate audit, sb-2: Blackout Drunk is put on a member and never cast, so no hit hook sees it: the brew logs it, once it
// is on them.
LEEROY_TEST(SbBosses_BlackoutDrunkIsLogged)
{
    std::string const brew = Code(Block(ReadSb("YanZhu.cpp"), "class spell_blackout_brew "));
    CHECK(Before(brew, "if(drunk&&caster->AddAura(SPELL_BLACKOUT_DRUNK,member))",
        "\"sb_hitspell={}target={}cast={}\",uint32(SPELL_BLACKOUT_DRUNK),"));
}

// The bosses stand in the rows: an evade sends each away through the base for its 30 s, and none unsummons itself.
LEEROY_TEST(SbSource_BossesLeaveByDespawnAtEvade)
{
    for (BossFile const& boss : Bosses)
    {
        std::string const code = BossCode(boss);
        CHECK(!code.empty() && !Has(code, "UnSummon"));
        CHECK(!code.empty() && !Has(code, "me->DespawnOrUnsummon("));
    }
}

// A refused save leaves the bosses TO_BE_DECIDED, and each boss's Reset moves it to NOT_STARTED through BossAI's
// _Reset. Each is the shared base's, which keeps BossAI's Reset, and a Reset of its own still calls _Reset.
LEEROY_TEST(SbBosses_ResetRunsBossAIs)
{
    for (BossFile const& boss : Bosses)
    {
        CHECK(Has(Code(ReadSb(boss.file)), std::string("struct") + boss.script + ":publicCpp::Appearing<SbBossAI>{"));
        std::string const code = BossCode(boss);
        std::string const reset = Code(Block(code, "void Reset("));
        CHECK(!code.empty() && (reset.empty() || Has(reset, "_Reset();")));
    }
}

// Decision 7: nothing hostile is summoned outside a fight. Outside the bosses' event handlers and the spell scripts,
// the folder's only summons are Gao's waves and the Bubbling Alementals' shields.
LEEROY_TEST(SbSource_NoHostileSummonedOutsideAFight)
{
    std::string found;
    for (std::filesystem::path const& path : FolderFiles())
        found += UnfoughtSummons(path.filename().string(), ReadSb(path.filename().string()));
    CHECK_EQ(found, std::string("Instance.cpp:SummonCreature(wave.entry; "
        "Trash.cpp:SummonCreature(NPC_BUBBLE_SHIELD; "));
}

// Reach comes from the rows (the models' combat reach and scale), never from a script.
LEEROY_TEST(SbSource_NoScriptedCombatDistance)
{
    std::string found;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::string const text = ReadSb(path.filename().string());
        for (char const* call : { "m_CombatDistance", "SetCombatReach", "UNIT_FIELD_COMBATREACH" })
            if (Has(text, call))
                found += path.filename().string() + ":" + call + " ";
    }
    CHECK_EQ(found, std::string());
}
