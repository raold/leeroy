// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyTjsPolicy.h"
#include "TestHarness.h"

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iterator>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::TjsPolicy;

namespace
{
std::string ReadPath(std::filesystem::path const& path)
{
    std::ifstream in(path);
    return std::string{std::istreambuf_iterator<char>(in), {}};
}

std::string ReadTjs(char const* file)
{
    return ReadPath(std::string(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent/") + file);
}

// The braces after the first `head` in `text`, with what they hold; empty when there is no such head.
std::string Block(std::string const& text, std::string const& head)
{
    std::size_t const at = text.find(head);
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

// A `case` label's statements, up to its `break;`; empty when there is no such label.
std::string Branch(std::string const& text, std::string const& label)
{
    std::size_t const at = text.find(label);
    if (at == std::string::npos)
        return std::string();

    std::size_t const stop = text.find("break;", at);
    return text.substr(at, stop == std::string::npos ? std::string::npos : stop - at);
}

// The name a file gives `id`, as in `NAME = id`; empty when it gives none.
std::string NameOf(std::string const& text, std::uint32_t id)
{
    std::smatch match;
    std::regex const named(R"re(\b(\w+)\s*=\s*)re" + std::to_string(id) + R"re(\b)re");
    return std::regex_search(text, match, named) ? match[1].str() : std::string();
}

// Whether `first` comes before `then` in `text`, both being there.
bool Before(std::string const& text, std::string const& first, std::string const& then)
{
    std::size_t const a = text.find(first);
    std::size_t const b = text.find(then);
    return a != std::string::npos && b != std::string::npos && a < b;
}

bool Has(std::string const& text, std::string const& part)
{
    return text.find(part) != std::string::npos;
}

// `text` from the first `part` on, else empty.
std::string From(std::string const& text, std::string const& part)
{
    std::size_t const at = text.find(part);
    return at == std::string::npos ? std::string() : text.substr(at);
}

std::size_t Count(std::string const& text, std::string const& part)
{
    std::size_t count = 0;
    for (std::size_t at = text.find(part); at != std::string::npos; at = text.find(part, at + part.size()))
        ++count;
    return count;
}

// The arguments of every CastSpell in `text`, one string a call.
std::vector<std::string> CastArguments(std::string const& text)
{
    std::vector<std::string> calls;
    std::string const call = "CastSpell(";
    for (std::size_t at = text.find(call); at != std::string::npos; at = text.find(call, at + 1))
    {
        std::size_t const from = at + call.size();
        int depth = 1;
        for (std::size_t i = from; i < text.size() && depth; ++i)
        {
            depth += (text[i] == '(') - (text[i] == ')');
            if (!depth)
                calls.push_back(text.substr(from, i - from));
        }
    }

    return calls;
}

// The code of a file without its comments.
std::string Code(std::string const& text)
{
    std::string out;
    std::regex const comment(R"re(//.*)re");
    std::istringstream lines(text);
    for (std::string line; std::getline(lines, line);)
        out += std::regex_replace(line, comment, "") + "\n";
    return out;
}

// The area-select hooks a spell script registers: (handler, effect, target).
struct Hook
{
    std::string handler, effect, target;
};

std::vector<Hook> AreaHooks(std::string const& script)
{
    std::vector<Hook> hooks;
    std::regex const hook(R"re(SpellObjectAreaTargetSelectFn\(\s*\w+::(\w+)\s*,\s*(EFFECT_\d)\s*,\s*(\w+)\s*\))re");
    for (std::sregex_iterator it(script.begin(), script.end(), hook), end; it != end; ++it)
        hooks.push_back({ (*it)[1].str(), (*it)[2].str(), (*it)[3].str() });
    return hooks;
}

// The core's encounter states (InstanceScript.h).
enum : std::uint32_t
{
    NotStarted = 0,
    InProgress = 1,
    Done = 3
};
}

// The script names Temple of the Jade Serpent's rows give its creatures, objects, spells and instance (Task 4's
// staged rows, F-E and F-I): our sources register each of them, and nothing else.
LEEROY_TEST(TjsScripts_EveryScriptNameHasARow)
{
    std::set<std::string> const rows = {
        "boss_liu_flameheart", "boss_lorewalker_stonestep", "boss_sha_of_doubt", "boss_wise_mari", "boss_yu_lon_tjs",
        "go_tjs_twin_dragons_door",
        "instance_temple_of_the_jade_serpent",
        "npc_corrupt_living_water", "npc_corrupted_scroll", "npc_figment_of_doubt", "npc_golden_beetle",
        "npc_haunting_sha", "npc_jiang_xiang", "npc_lesser_sha", "npc_lie_flameheart_trash_base_ai",
        "npc_minion_of_doubt", "npc_nodding_tiger", "npc_songbird_queen", "npc_strife_peril", "npc_sun",
        "npc_talking_fish", "npc_wave_trigger_liu_flameheart", "npc_wise_stalker", "npc_zao",
        "spell_liu_flameheart_cleansing_breath", "spell_sod_release_doubt", "spell_tjs_corrupted_waters_damage",
        "spell_tjs_intensity", "spell_tjs_sha_residue", "spell_tjs_wash_away_proc", "spell_wash_away_tjs",
        "spell_wise_bubble_brust", "spell_wise_hydrolance", "spell_wise_hydrolance_pulse", "spell_yu_lon_tjs_jade_fire",
    };
    CHECK_EQ(rows.size(), std::size_t(35));

    // A registration names its script either as the type it registers or as a string handed to its base. Macro
    // definitions only name their parameters.
    std::regex const registered(R"re(Register\w*\(\s*(\w+)|Script\("(\w+)"\))re");
    std::set<std::string> found;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
    {
        std::ifstream in(entry.path());
        for (std::string line; std::getline(in, line);)
        {
            if (line.rfind("#", 0) == 0)
                continue;

            for (std::sregex_iterator it(line.begin(), line.end(), registered), end; it != end; ++it)
                found.insert((*it)[1].matched ? (*it)[1].str() : (*it)[2].str());
        }
    }
    CHECK(!found.empty());

    std::string missing, extra;
    for (std::string const& name : rows)
        if (!found.count(name))
            missing += name + " ";
    for (std::string const& name : found)
        if (!rows.count(name))
            extra += name + " ";
    CHECK_EQ(missing, std::string());
    CHECK_EQ(extra, std::string());
}

// The loader calls the dungeon's entry point, and it calls each file's Register function: a file it misses would leave
// every script in it unregistered, which no build notices.
LEEROY_TEST(TjsScripts_TheLoaderReachesEveryFile)
{
    std::string const loader = ReadPath(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    auto const body = loader.find("void Addmod_leeroyScripts()");
    CHECK(loader.find("void AddSC_leeroy_temple_of_the_jade_serpent();") < body);
    CHECK(body != std::string::npos &&
        loader.find("    AddSC_leeroy_temple_of_the_jade_serpent();", body) != std::string::npos);

    std::regex const defined(R"re(^void (Register\w+)\(\)$)re");
    std::regex const called(R"re(^    Leeroy::Tjs::(Register\w+)\(\);$)re");
    std::set<std::string> definitions, calls;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
    {
        std::string const text = ReadPath(entry.path());
        auto const entryPoint = text.find("void AddSC_leeroy_temple_of_the_jade_serpent()\n{\n");
        std::istringstream lines(text);
        std::size_t offset = 0;
        for (std::string line; std::getline(lines, line); offset += line.size() + 1)
        {
            std::smatch match;
            if (std::regex_match(line, match, defined))
                definitions.insert(match[1].str());
            else if (entryPoint != std::string::npos && offset > entryPoint && std::regex_match(line, match, called))
                calls.insert(match[1].str());
        }
    }
    CHECK_EQ(definitions.size(), std::size_t(6));
    CHECK(calls == definitions);
}

// F-H 1: every door is the instance's DoorData, and the rows give exactly the policy's rules, for every boss state.
// The core ANDs a door's rows: a room door shuts while its boss is in progress, a passage opens once its boss is done.
LEEROY_TEST(TjsScripts_DoorsMatchThePolicy)
{
    std::string const header = ReadTjs("TempleOfTheJadeSerpent.h");
    std::map<std::string, std::uint32_t> ids;
    std::regex const value(R"re(\b((?:GO|DATA)_\w+)\s*=\s*(\d+))re");
    for (std::sregex_iterator it(header.begin(), header.end(), value), end; it != end; ++it)
        ids[(*it)[1].str()] = static_cast<std::uint32_t>(std::stoul((*it)[2].str()));

    CHECK_EQ(ids["GO_DOOR_WISE_MARI"], 213545u);
    CHECK_EQ(ids["GO_DOOR_SCROLLKEEPERS_EXIT"], 213549u);
    CHECK_EQ(ids["GO_DOOR_FOUNTAIN_EXIT"], 213550u);
    CHECK_EQ(ids["GO_DOOR_SHA_OF_DOUBT"], 213548u);
    CHECK_EQ(ids["GO_DOOR_TWIN_DRAGONS"], 213544u);
    CHECK_EQ(ids["DATA_WISE_MARI"], BossMari);
    CHECK_EQ(ids["DATA_LOREWALKER"], BossLorewalker);
    CHECK_EQ(ids["DATA_LIU"], BossLiu);
    CHECK_EQ(ids["DATA_SHA_OF_DOUBT"], BossSha);

    std::string const doors = Block(ReadTjs("Instance.cpp"), "DoorData const doorData[] =");
    struct Row
    {
        std::uint32_t boss;
        bool room;
    };
    std::map<std::uint32_t, std::vector<Row>> rows;
    std::regex const row(R"re(\{\s*(GO_\w+)\s*,\s*(DATA_\w+)\s*,\s*DOOR_TYPE_(ROOM|PASSAGE)\s*\})re");
    for (std::sregex_iterator it(doors.begin(), doors.end(), row), end; it != end; ++it)
    {
        CHECK(ids.count((*it)[1].str()) && ids.count((*it)[2].str()));
        rows[ids[(*it)[1].str()]].push_back({ ids[(*it)[2].str()], (*it)[3].str() == "ROOM" });
    }
    CHECK_EQ(rows.size(), std::size_t(5));

    std::map<std::uint32_t, std::function<bool(std::uint32_t const*)>> const policy = {
        { 213545, [](std::uint32_t const* s) { return MariDoorOpen(s[BossMari] == InProgress); } },
        { 213549, [](std::uint32_t const* s) { return ExitsOpen(s[BossMari] == Done, s[BossLorewalker] == Done); } },
        { 213550, [](std::uint32_t const* s) { return ExitsOpen(s[BossMari] == Done, s[BossLorewalker] == Done); } },
        { 213548, [](std::uint32_t const* s) { return ShaDoorOpen(s[BossLiu] == Done, s[BossSha] == InProgress); } },
        { 213544, [](std::uint32_t const* s)
            {
                return TwinDoorOpen(s[BossMari] == Done, s[BossLorewalker] == Done, s[BossLiu] == InProgress);
            } },
    };

    std::uint32_t const states[] = { NotStarted, InProgress, Done };
    for (auto const& [door, rule] : policy)
    {
        CHECK(rows.count(door));
        for (std::uint32_t a : states)
            for (std::uint32_t b : states)
                for (std::uint32_t c : states)
                    for (std::uint32_t d : states)
                    {
                        std::uint32_t const s[4] = { a, b, c, d };
                        bool core = true;
                        for (Row const& r : rows[door])
                            core &= r.room ? s[r.boss] != InProgress : s[r.boss] == Done;
                        CHECK_EQ(core, rule(s));
                    }
    }
}

// F-H 1: no door is moved by hand, so the save and the doors cannot disagree after a restart.
LEEROY_TEST(TjsScripts_NoDoorOpensByHand)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    CHECK(!Has(instance, "SetGoState("));
    CHECK(!Has(instance, "HandleGameObject("));
    CHECK(!Has(instance, "TWIN_DRAGONS_DOOR, DONE"));
}

// F-H 2: the instance saves through the policy, with the core's header and persistent data, and Liu comes back from it.
LEEROY_TEST(TjsScripts_InstanceSavesThroughThePolicy)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const made =
        Block(instance, "explicit instance_temple_of_the_jade_serpent(Map* map) : JadeInstance(map)");
    CHECK(Has(made, "SetHeaders(SaveHeader);"));
    CHECK(Has(made, "SetBossNumber(ENCOUNTER_COUNT);"));
    CHECK(Has(made, "DeclareSave(*this);"));
    CHECK(Has(made, "LoadDoorData(doorData);"));
    CHECK(!Has(instance, "GetPersistentData("));
    CHECK(!Has(instance, "StorePersistentData("));
    CHECK(!Has(instance, "SetPersistentDataCount("));
    CHECK(!Has(instance, "GetSaveData("));
    CHECK(Has(instance, "SaveCourtyardKills(*this,"));
    CHECK(Has(instance, "SaveLiuSummoned(*this)"));

    // The core's own Update drives `scheduler`, which brings Liu back: an override must still call it.
    std::string const update = Block(instance, "void Update(uint32 diff) override");
    CHECK(update.empty() || Has(update, "InstanceScript::Update(diff);"));

    // F-H 3: Load summons Liu once, at the first update, only when the policy says so and she is not there.
    std::string const load = Block(instance, "void Load(char const* data) override");
    CHECK(Before(load, "InstanceScript::Load(data);",
        "ResummonLiu(SavedLiuSummoned(*this), GetBossState(DATA_LIU) == DONE)"));
    CHECK(Before(load, "ResummonLiu(", "scheduler.Schedule("));
    CHECK(Has(load, "SummonLiu();"));
    std::string const summon = Block(instance, "void SummonLiu()");
    CHECK(Before(summon, "if (instance->GetCreature(liuGUID))",
        "instance->SummonCreature(NPC_LIU_FLAMEHEART, LiuSpawnPosition)"));
}

// F-K: a Scroll created dead (a restart, its 2 h respawn saved) comes back at the next update, only before the
// story, and the task checks the rule again when it runs, through the helper that needs no object (C1).
LEEROY_TEST(TjsScripts_ScrollComesBackAfterARestart)
{
    std::string const create =
        Block(Code(ReadTjs("Instance.cpp")), "void OnCreatureCreate(Creature* creature) override");
    std::string const scroll = Branch(create, "case NPC_SCROLL:");
    CHECK(Before(scroll, "ScrollComesBack(", "scheduler.Schedule("));
    CHECK(Before(From(scroll, "scheduler.Schedule("), "ScrollComesBack(", "BringBackScroll(scroll)"));
}

// F-L: the core starts every boss at TO_BE_DECIDED and swallows its first state change; BossAI settles it at the
// boss's spawn, and Lorewalker has none, so the instance settles his when he is created.
LEEROY_TEST(TjsScripts_LorewalkerStateSettlesAtHisSpawn)
{
    std::string const create =
        Block(Code(ReadTjs("Instance.cpp")), "void OnCreatureCreate(Creature* creature) override");
    std::string const lorewalker = Branch(create, "case NPC_LOREWALKER_STONESTEP:");
    CHECK(Before(lorewalker, "GetBossState(DATA_LOREWALKER) == TO_BE_DECIDED",
        "SetBossState(DATA_LOREWALKER, NOT_STARTED)"));
}

// Liu comes at the courtyard's 17th kill, counted and saved through the policy; pandaria summoned her 5 yd above the
// floor, ours stands on it (180.069).
LEEROY_TEST(TjsScripts_LiuAtTheSeventeenthKill)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const death = Block(instance, "void OnUnitDeath(Unit* unit) override");
    CHECK(Has(death, "case NPC_MINION_OF_DOUBT:"));
    CHECK(Has(death, "case NPC_LESSER_SHA:"));
    CHECK(Before(death, "SaveCourtyardKills(*this,", "LiuDue("));
    CHECK(Has(instance, "929.787f, -2561.016f, 180.07f"));
    CHECK(!Has(instance, "185.070f"));
}

// S1 failed twice on this: Liu and Yu'lon may attack the Serpent Warriors, who refuse them, and the core never evades a
// creature that someone has on its threat list, so they held each other and Liu's wipe never ended. A warrior's
// leaving now ends its fights and lets no creature start another: immune first, since SetImmuneToNPC(true) ends every
// fight with a unit no player controls and keeps new ones out, then CombatStop, which clears whatever is left.
LEEROY_TEST(TjsScripts_AWarriorsLeavingEndsItsFights)
{
    std::string const warrior = Block(Code(ReadTjs("Trash.cpp")), "struct npc_lie_flameheart_trash_base_ai");
    std::string const evade = Block(warrior, "void EnterEvadeMode(EvadeReason /*why*/) override");
    CHECK(Before(From(evade, "if (!WarriorLeaves(me->IsAlive(), leaving))"), "return;", "leaving = true;"));
    CHECK(Before(evade, "leaving = true;", "me->SetImmuneToNPC(true);"));
    CHECK(Before(evade, "me->SetImmuneToNPC(true);", "me->CombatStop(true);"));
    CHECK(Before(evade, "me->CombatStop(true);", "init.MovebyPath(path);"));
}

// The warriors go in the call that summons Liu, before her, so she never has a tick with one in reach.
LEEROY_TEST(TjsScripts_TheWarriorsLeaveBeforeLiuComes)
{
    CHECK_EQ(NameOf(ReadTjs("TempleOfTheJadeSerpent.h"), 62171), "NPC_SERPENT_WARRIOR");
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const warrior =
        Branch(Block(instance, "void OnCreatureCreate(Creature* creature) override"), "case NPC_SERPENT_WARRIOR:");
    CHECK(Has(warrior, "warriors.push_back(creature->GetGUID());"));
    CHECK(Before(Block(instance, "void SummonLiu()"), "SendWarriorsOff();",
        "instance->SummonCreature(NPC_LIU_FLAMEHEART, LiuSpawnPosition)"));
    std::string const send = Block(instance, "void SendWarriorsOff()");
    CHECK(Before(send, "for (ObjectGuid const& guid : warriors)", "instance->GetCreature(guid)"));
    CHECK(Before(send, "if (warrior->IsAIEnabled)", "AI()->EnterEvadeMode();"));
}

// After a restart, or its 2 h respawn, a warrior is a new creature while Liu may be there: out of her reach from its
// creation, and off at the next update.
LEEROY_TEST(TjsScripts_AWarriorBackAfterLiuLeavesToo)
{
    std::string const create =
        Block(Code(ReadTjs("Instance.cpp")), "void OnCreatureCreate(Creature* creature) override");
    std::string const warrior = Branch(create, "case NPC_SERPENT_WARRIOR:");
    CHECK(Before(warrior, "if (SavedLiuSummoned(*this))", "creature->SetImmuneToNPC(true);"));
    CHECK(Before(warrior, "creature->SetImmuneToNPC(true);", "scheduler.Schedule(1s,"));
    CHECK(Has(From(warrior, "scheduler.Schedule(1s,"), "SendWarriorsOff();"));
}

// A creature's or an object's despawn lasts as long as its spawn row says, 2 h in our rows, and a group may still be
// inside then. A warrior who walked off is off for good.
LEEROY_TEST(TjsScripts_AWarriorWhoLeftStaysAway)
{
    std::string const warrior = Block(Code(ReadTjs("Trash.cpp")), "struct npc_lie_flameheart_trash_base_ai");
    CHECK_EQ(Count(warrior, "DespawnOrUnsummon("), std::size_t(1));
    CHECK(Has(warrior, "me->DespawnOrUnsummon(Milliseconds(init.Launch()), Seconds(YEAR));"));

    // The instance only sends them off; it never takes one away or brings one back itself.
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const send = Block(instance, "void SendWarriorsOff()");
    CHECK(Has(send, "warrior->AI()->EnterEvadeMode();"));
    CHECK(!Has(send, "Despawn"));
    CHECK_EQ(Count(instance, "warriors)"), std::size_t(1));
}

// Each boss's fight logs who it started with, from the shared base: Liu's and Yu'lon's own scripts stay as they are.
LEEROY_TEST(TjsScripts_AFightLogsWhoStartedIt)
{
    std::string const base = Block(Code(ReadTjs("Boss.h")), "struct JadeBossAI : public BossAI");
    CHECK(Has(base, "BossAI(creature, bossId), boss(bossId) { }"));
    CHECK(Before(Block(base, "void JustEngagedWith(Unit* who) override"), "BossAI::JustEngagedWith(who);",
        "->Engaged("));
    std::string const engaged =
        Block(Code(ReadTjs("Instance.cpp")), "void Engaged(uint32 boss, Unit const* who) override");
    CHECK(Has(engaged, "TjsPolicy::EngagedLine(BossNames[boss], who->IsPlayer(),"));
    CHECK(Has(engaged, "who->GetCharmerOrOwnerPlayerOrPlayerItself() != nullptr, who->GetEntry()));"));
}

// The trial's foes take up Intensity through the policy, whose cast no Agony refuses (UnitAI::DoCast). Peril fights
// Osong from the start, so he is often casting as the party's first hit on Strife reaches him.
LEEROY_TEST(TjsScripts_TheTrialsFoesTakeUpIntensityThroughThePolicy)
{
    std::string const foe = Block(Code(ReadTjs("Lorewalker.cpp")), "struct npc_strife_peril : public ScriptedAI");
    CHECK(Has(Block(foe, "void TakeUpIntensity()"),
        "TjsPolicy::TakeUpIntensity(*this, SPELL_INTENSITY, fighting, me->HasAura(SPELL_INTENSITY));"));
}

// Liu is a summon: an evade that despawned her would leave nothing to fight (S1), so neither she nor the shared base
// despawns on evade.
LEEROY_TEST(TjsScripts_LiuNeverDespawnsOnEvade)
{
    for (char const* file : { "Boss.h", "Liu.cpp" })
    {
        std::string const text = Code(ReadTjs(file));
        CHECK(!Has(text, "DespawnOnEvade"));
        CHECK(!Has(text, "DespawnAtEvade"));
    }
}

// pandaria's IsWipe() and GetPositionWithDistInOrientation have no AzerothCore twins: the policy stands in for both.
LEEROY_TEST(TjsScripts_PortedHelpersGoThroughThePolicy)
{
    std::string all;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
        all += Code(ReadPath(entry.path()));
    CHECK(!Has(all, "IsWipe()"));
    CHECK(Has(all, "IsWipe("));
    CHECK(!Has(all, "GetPositionWithDistInOrientation"));
    CHECK(!Has(all, "PrepareChanneledCast"));
    CHECK(Has(Code(ReadTjs("Instance.cpp")), "Ahead("));
}

// Lorewalkers' Alacrity for everyone at Lorewalker's DONE.
LEEROY_TEST(TjsScripts_AlacrityAtLorewalkerDone)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    CHECK(Has(Code(ReadTjs("TempleOfTheJadeSerpent.h")) + instance, "SPELL_LOREWALKER_ALACRITY = 122714"));
    CHECK(Has(Block(instance, "bool SetBossState(uint32 type, EncounterState state) override"),
        "SPELL_LOREWALKER_ALACRITY"));
}

// I12: a Lorewalker wipe takes back everything either story put out, and the counts of both start again.
LEEROY_TEST(TjsScripts_LorewalkerResetClearsBothVariants)
{
    std::string const reset = Block(Code(ReadTjs("Instance.cpp")), "void ResetLorewalker()");
    CHECK(!reset.empty());
    for (char const* part : { "suns", "sunTriggers", "shaSummoned", "zaoGUID", "strifeGUID", "perilGUID",
        "trialDefeated = 0;", "sunsDefeated = 0;", "sunTriggers.clear();", "suns.clear();", "shaSummoned.clear();",
        "scrollGUID" })
        CHECK(Has(reset, part));
}

// The room's corrupted creatures leave as the story starts, three Haunting Shas among them, and stay away for good:
// back after 2 h they would stand in the back of a group that had beaten him. Neither his kill nor a wipe brings them
// back: only Corrupt and BeginLorewalker know them, and all the instance ever respawns is the Scroll and, for the
// story's last show, the Shas that story summoned.
LEEROY_TEST(TjsScripts_TheStorysCreaturesStayAway)
{
    CHECK_EQ(NameOf(ReadTjs("TempleOfTheJadeSerpent.h"), 59555), "NPC_HAUNTING_SHA_3");
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    CHECK(Has(Branch(Block(instance, "void OnCreatureCreate(Creature* creature) override"), "case NPC_HAUNTING_SHA_3:"),
        "Corrupt(creature,"));

    std::string const begin = Block(instance, "void BeginLorewalker(Unit* scroll)");
    std::string const leave = Block(begin, "for (ObjectGuid const& guid : corruptedCreatures)");
    CHECK_EQ(Count(leave, "DespawnOrUnsummon("), std::size_t(1));
    CHECK(Has(leave, "creature->DespawnOrUnsummon(2s, Seconds(YEAR));"));

    std::string const kept = "corruptedCreatures";
    CHECK_EQ(Count(instance, kept), Count(begin, kept) + 2);
    CHECK_EQ(Count(Block(instance, "void Corrupt(Creature* creature, uint32 corruption, uint32 show)"), kept),
        std::size_t(1));
    CHECK(Has(instance, "std::vector<ObjectGuid> corruptedCreatures;"));
    std::string const show = Block(Block(instance, "void ShaDefeated()"), "for (ObjectGuid const& guid : shaSummoned)");
    CHECK_EQ(Count(instance, "Respawn("), Count(Block(instance, "void BringBackScroll(Creature* scroll)"), "Respawn(")
        + Count(show, "Respawn("));
}

// The bots kill the story's creatures before the Scroll: those get their year too, by spawn id, as the story starts and
// never without it. KeepAway's own tests are in TestTjsPolicy.cpp.
LEEROY_TEST(TjsScripts_TheStorysKilledCreaturesStayAwayToo)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const corrupt = Block(instance, "void Corrupt(Creature* creature, uint32 corruption, uint32 show)");
    CHECK(Has(corrupt, "if (ObjectGuid::LowType const spawnId = creature->GetSpawnId())"));
    CHECK(Has(corrupt, "corruptedSpawns.insert(spawnId);"));

    std::string const begin = Block(instance, "void BeginLorewalker(Unit* scroll)");
    std::string const keep = "KeepAway(*instance, corruptedSpawns, GameTime::GetGameTime().count(), YEAR);";
    CHECK(Before(begin, "SetBossState(DATA_LOREWALKER, IN_PROGRESS);", keep));
    CHECK(Before(begin, keep, "for (ObjectGuid const& guid : corruptedCreatures)"));
    CHECK_EQ(Count(instance, "KeepAway("), std::size_t(1));

    // Declared, filled and used once each: no reset empties it, and nothing else gives its spawns another time.
    CHECK(Has(instance, "std::set<ObjectGuid::LowType> corruptedSpawns;"));
    CHECK_EQ(Count(instance, "corruptedSpawns"), std::size_t(3));
    for (char const* other : { "SaveCreatureRespawnTime(", "RemoveCreatureRespawnTime(", "SetRespawnTime(",
        "SetRespawnDelay(" })
        CHECK(!Has(instance, other));
}

// I14: the instance corrupts Zao through the policy, at the fifth Haunting Sha.
LEEROY_TEST(TjsScripts_ZaoCorruptedByTheInstance)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    CHECK(Has(instance, "ZaoCorruptsAt(sunsDefeated)"));
    std::string const corrupt = Block(instance, "void CorruptZao()");
    std::string const corruption = NameOf(Code(ReadTjs("TempleOfTheJadeSerpent.h")) + instance, 120000);
    CHECK(!corruption.empty());
    std::vector<std::string> const parts = { "SetFaction(", "RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE)", corruption,
        "ENCOUNTER_FRAME_ENGAGE" };
    for (std::string const& part : parts)
        CHECK(Has(corrupt, part));
}

// I4: a figment that releases its doubt kills itself in C++; Quiet Suicide is not in our data.
LEEROY_TEST(TjsScripts_FigmentKillsItself)
{
    std::string const sha = Code(ReadTjs("ShaOfDoubt.cpp"));
    CHECK(!Has(sha, "115372"));
    CHECK(!Has(sha, "QUIET_SUICIDE"));
    CHECK(Before(sha, "SPELL_RELEASE_DOUBT", "KillSelf("));
}

// M15: the figments come from a triggered cast, so a stunned or casting member still gets one.
LEEROY_TEST(TjsScripts_FigmentSummonIsTriggered)
{
    std::string const sha = Code(ReadTjs("ShaOfDoubt.cpp"));
    CHECK(std::regex_search(sha,
        std::regex(R"re(CastSpell\(\s*\w+\s*,\s*SPELL_FIGMENT_OF_DOUBT_2\s*,\s*true\s*\))re")));
    CHECK(!std::regex_search(sha, std::regex(R"re(SPELL_FIGMENT_OF_DOUBT_2\s*,\s*false)re")));
}

// F-J: Touch of Nothingness goes on one member through AddAura. Cast, its converted area-entry target (100 yd, no
// conditions) would put it on every member, and each holder pulses Nothingness on its allies. The code says what
// AddAura skips, so nobody turns it back into a cast.
LEEROY_TEST(TjsScripts_TouchOfNothingnessOnOneMember)
{
    std::string const raw = ReadTjs("ShaOfDoubt.cpp");
    std::string const sha = Code(raw);
    std::string const touch = NameOf(sha + Code(ReadTjs("TempleOfTheJadeSerpent.h")), 106113);
    CHECK(!touch.empty());
    CHECK(std::regex_search(sha, std::regex(R"re(AddAura\(\s*)re" + touch + R"re(\s*,\s*\w+\s*\))re")));
    CHECK(!std::regex_search(sha, std::regex(R"re((CastSpell|DoCast\w*)\([^;]*)re" + touch)));
    CHECK(Has(raw, "F-J"));
    CHECK(Has(raw, "immunity"));
    CHECK(Has(raw, "resist"));
}

// I15: Mari's reach is set in Reset and again after every display or scale change.
LEEROY_TEST(TjsScripts_MariKeepsHerReach)
{
    std::string const mari = Code(ReadTjs("WiseMari.cpp"));
    CHECK(Has(Block(mari, "void Reset() override"), "KeepReach();"));
    std::regex const change(R"re((SetDisplayId|SetObjectScale)\([^;]*\);\s*(\S+))re");
    for (std::sregex_iterator it(mari.begin(), mari.end(), change), end; it != end; ++it)
        CHECK_EQ((*it)[2].str().substr(0, 11), std::string("KeepReach()"));
    CHECK(Has(Block(mari, "void KeepReach()"), "MariReach"));
}

// M15: Intensity's proc gate starts open.
LEEROY_TEST(TjsScripts_NoUnsetCanProc)
{
    std::string const text = Code(ReadTjs("Lorewalker.cpp"));
    CHECK(Has(text, "bool canProc = true;"));
    CHECK(!std::regex_search(text, std::regex(R"re(bool canProc;)re")));
}

// N3-I1 and N3-M2: Call Water waits for the whole Hydrolance volley, runs on the scheduler, and holds the trigger by
// GUID; the flag is set at the volley's start and cleared at its damage, a failed visual and Reset.
LEEROY_TEST(TjsScripts_CallWaterWaitsForTheVolley)
{
    std::string const mari = Code(ReadTjs("WiseMari.cpp"));
    std::string const call = Block(mari, "void CallWater(ObjectGuid triggerGuid)");
    CHECK(Has(call, "scheduler.Schedule("));
    CHECK(Has(call, "hydroVolley"));
    CHECK(Has(call, "ObjectAccessor::GetCreature(*me, triggerGuid)"));
    CHECK(!Has(call, "GetCurrentSpell"));
    CHECK(!Has(mari, "m_Events.AddEvent"));
    CHECK(Has(Branch(mari, "case EVENT_HYDROLANCE_START:"), "hydroVolley = true;"));
    CHECK(Has(Branch(mari, "case EVENT_HYDROLANCE:"), "hydroVolley = false;"));
    CHECK(Has(Block(mari, "void OnSpellFailed(SpellInfo const* spellInfo) override"), "hydroVolley = false;"));
    CHECK(Has(Block(mari, "void Reset() override"), "hydroVolley = false;"));
}

// N3-M1: the failed visual chains to BossAI's own hook first and re-arms the volley once, only in combat.
LEEROY_TEST(TjsScripts_OnSpellFailedChainsBoss)
{
    std::string const failed =
        Block(Code(ReadTjs("WiseMari.cpp")), "void OnSpellFailed(SpellInfo const* spellInfo) override");
    CHECK(Before(failed, "BossAI::OnSpellFailed(spellInfo);", "SPELL_HYDROLANCE_VISUAL"));
    CHECK(Before(failed, "me->IsEngaged()", "events.RescheduleEvent(EVENT_HYDROLANCE_START"));
    CHECK(!std::regex_search(failed, std::regex(R"re((^|[^\w])ScheduleEvent\(EVENT_HYDROLANCE_START)re")));
}

// An untriggered cast takes the caster's slot even when it is instant, and cuts what is being cast there
// (Unit::SetCurrentCastedSpell). So an aura's hooks (ticks, applies, removes, procs) cast triggered, with `true` in so
// many words: Hydrolance's pulse could end Bubble Burst, which went out once. The trial's Dissipation and Ultimate Power
// may cut Agony, which comes again 2 s later.
LEEROY_TEST(TjsScripts_NoTickCutsItsOwnersCast)
{
    std::size_t hooks = 0;
    std::set<std::string> untriggered;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
    {
        std::string const text = Code(ReadPath(entry.path()));
        std::regex const hook(R"re(\bAura\w*Fn\((\w+)::(\w+))re");
        for (std::sregex_iterator it(text.begin(), text.end(), hook), end; it != end; ++it, ++hooks)
        {
            std::string const handler =
                Block(Block(text, "class " + (*it)[1].str() + " "), " " + (*it)[2].str() + "(");
            CHECK(!handler.empty());
            for (std::string const& arguments : CastArguments(handler))
            {
                std::smatch spell;
                if (!std::regex_search(arguments, std::regex(R"re(,\s*true\s*$)re")))
                    untriggered.insert(std::regex_search(arguments, spell, std::regex(R"re(\bSPELL_\w+)re"))
                        ? spell[0].str() : arguments);
            }
        }
    }

    CHECK(hooks >= 8);
    CHECK(untriggered == std::set<std::string>({ "SPELL_DISSIPATION", "SPELL_ULTIMATE_POWER" }));
    CHECK(Has(Block(Code(ReadTjs("WiseMari.cpp")), "class spell_wise_hydrolance_pulse"),
        "SPELL_HYDROLANCE_PULSE_DAMAGE, true);"));
}

// Bubble Burst goes out once, and only its end takes Mari's bubble off: refused or cut, it comes again 1 s later.
LEEROY_TEST(TjsScripts_ALostBubbleBurstComesAgain)
{
    std::string const mari = Code(ReadTjs("WiseMari.cpp"));
    std::string const burst =
        Branch(Block(mari, "void ExecuteCosmeticEvent(uint32 eventId)"), "case EVENT_BUBBLE_BURST:");
    CHECK(Before(burst, "if (me->CastSpell(me, SPELL_BUBBLE_BURST, false) != SPELL_CAST_OK)", "RearmBurst();"));

    std::string const failed = Block(mari, "void OnSpellFailed(SpellInfo const* spellInfo) override");
    CHECK(Before(failed, "BossAI::OnSpellFailed(spellInfo);", "if (spellInfo->Id == SPELL_BUBBLE_BURST)"));
    CHECK(Has(Block(failed, "if (spellInfo->Id == SPELL_BUBBLE_BURST)"), "RearmBurst();"));
    CHECK_EQ(Count(failed, "RearmBurst();"), std::size_t(1));

    std::string const again = Block(mari, "void RearmBurst()");
    CHECK(Before(again, "if (!me->IsInEvadeMode() && BurstAgain(me->IsAlive(), me->IsEngaged(), beaten, washing))",
        "Note(instance, DATA_WISE_MARI, \"burst_rearm\");"));
    CHECK(Before(again, "Note(instance, DATA_WISE_MARI, \"burst_rearm\");",
        "cosmeticEvents.RescheduleEvent(EVENT_BUBBLE_BURST, 1s);"));
}

// Only the fourth water and RearmBurst() schedule the burst; a wipe, her beaten blow and phase two each end it.
LEEROY_TEST(TjsScripts_NothingElseCastsBubbleBurst)
{
    std::string const mari = Code(ReadTjs("WiseMari.cpp"));
    CHECK_EQ(Count(mari, "ScheduleEvent(EVENT_BUBBLE_BURST,"), std::size_t(1));
    CHECK_EQ(Count(mari, "RescheduleEvent(EVENT_BUBBLE_BURST,"), std::size_t(1));
    CHECK_EQ(Count(mari, "SPELL_BUBBLE_BURST, "), std::size_t(1));
    CHECK(!Has(Branch(Block(mari, "void ExecuteCosmeticEvent(uint32 eventId)"), "case EVENT_BUBBLE_BURST:"), "Events."));

    std::string const reset = Block(mari, "void Reset() override");
    CHECK(Before(reset, "cosmeticEvents.Reset();", "cosmeticEvents.ScheduleEvent("));
    CHECK(Has(reset, "beaten = false;"));
    CHECK(Has(reset, "washing = false;"));
    CHECK(Has(Branch(Block(mari, "void DoAction(int32 action) override"), "case ACTION_WASH_AWAY:"), "washing = true;"));

    std::string const blow = Block(mari, "void BeatenBlow()");
    CHECK(Before(blow, "beaten = true;", "me->CastStop();"));
    CHECK(Has(blow, "cosmeticEvents.CancelEvent(EVENT_BUBBLE_BURST);"));
}

// N3-I1: the pulse reads the volley's facing from the instance, never the caster's current orientation.
LEEROY_TEST(TjsScripts_PulseReadsVolleyFacing)
{
    std::string const pulse = Block(Code(ReadTjs("WiseMari.cpp")), "class spell_wise_hydrolance_pulse");
    CHECK(Has(pulse, "HydroFacing("));
    CHECK(Has(pulse, "DATA_HYDRO_PHASE"));
    CHECK(Has(pulse, "GetNearPoint2D("));
    CHECK(!Has(pulse, "GetOrientation()"));
}

// N-C1: each Hydrolance volley that casts its pulse is counted.
LEEROY_TEST(TjsScripts_VolleysAreCounted)
{
    std::string const lance = Block(Code(ReadTjs("WiseMari.cpp")), "class spell_wise_hydrolance :");
    CHECK(Before(lance, "SPELL_HYDROLANCE_PULSE", "DATA_HYDRO_VOLLEYS"));
    CHECK(Has(lance, "AfterCast"));
}

// N-I1: Wash Away's proc and Corrupted Waters filter on EFFECT_0 and EFFECT_1, as pandaria did, and count a tick only
// in a handler hooked on EFFECT_0 alone. The core runs the hooks of effects that share their targets once, with the
// first effect's index, so the count is one a cast whether the effects merge or not.
LEEROY_TEST(TjsScripts_TicksCountEffectZeroOnly)
{
    std::string const mari = Code(ReadTjs("WiseMari.cpp"));
    struct Case
    {
        char const* script;
        char const* data;
        char const* target;
        char const* rule;
    };
    for (Case const& c : { Case{ "class spell_tjs_wash_away_proc", "DATA_WASH_TICKS", "TARGET_UNIT_CONE_ENEMY_54",
                               "OutOfPool(" },
             Case{ "class spell_tjs_corrupted_waters_damage", "DATA_WATERS_TICKS", "TARGET_UNIT_SRC_AREA_ENTRY",
                 "InWadingPool(" } })
    {
        std::string const text = Block(mari, c.script);
        CHECK(Has(text, c.rule));

        std::set<std::string> effects, counters;
        std::regex const handler(R"re(void (\w+)\(std::list<WorldObject\*>&)re");
        for (std::sregex_iterator it(text.begin(), text.end(), handler), end; it != end; ++it)
            if (Has(Block(text.substr(static_cast<std::size_t>(it->position())), (*it)[0].str()), c.data))
                counters.insert((*it)[1].str());
        CHECK_EQ(counters.size(), std::size_t(1));

        for (Hook const& hook : AreaHooks(text))
        {
            CHECK_EQ(hook.target, std::string(c.target));
            effects.insert(hook.effect);
            if (counters.count(hook.handler))
                CHECK_EQ(hook.effect, std::string("EFFECT_0"));
        }
        CHECK(effects == std::set<std::string>({ "EFFECT_0", "EFFECT_1" }));
    }
    CHECK(Has(Block(mari, "class spell_tjs_corrupted_waters_damage"), "InLowerPool("));
}

// C6: each boss's beaten blow takes its fight's auras off the players, from the policy's list. Lorewalker's is empty.
LEEROY_TEST(TjsScripts_CleanupFromThePolicy)
{
    CHECK(Has(Code(ReadTjs("WiseMari.cpp")), "PlayerAuras(BossMari)"));
    CHECK(Has(Code(ReadTjs("Liu.cpp")), "PlayerAuras(BossLiu)"));
    CHECK(Has(Code(ReadTjs("ShaOfDoubt.cpp")), "PlayerAuras(BossSha)"));
    std::string all;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
        all += Code(ReadPath(entry.path()));
    CHECK(Has(all, "DoRemoveAurasDueToSpellOnPlayers("));
}

// I3: the end of Bounds of Reality is logged, with why it ended.
LEEROY_TEST(TjsScripts_ShaLogsBoundsEnd)
{
    std::string const sha = Code(ReadTjs("ShaOfDoubt.cpp"));
    CHECK(Has(sha, "\"bounds_end\""));
    CHECK(Has(sha, "\"figments\""));
    CHECK(Has(sha, "\"expiry\""));
}

// 117665 is channeled, so CastSpell returns before its aura is up. The Bounds' state follows what happened: the aura on
// him in SpellHit, a figment's death, the aura run out.
LEEROY_TEST(TjsScripts_BoundsFollowTheirAura)
{
    std::string const sha = Block(Code(ReadTjs("ShaOfDoubt.cpp")), "struct boss_sha_of_doubt");
    std::string const cast = Block(sha, "void BoundsOfReality()");
    CHECK(Before(cast, "alive.push_back(member->IsAlive());", "wave.Begin(FigmentCount(alive));"));
    CHECK(Before(cast, "wave.Begin(FigmentCount(alive));", "SPELL_BOUNDS_OF_REALITY, true)"));
    CHECK(Before(cast, "SPELL_BOUNDS_OF_REALITY, true)", "SPELL_FIGMENT_OF_DOUBT_2"));
    CHECK(!Has(cast, "HasAura("));

    std::string const hit = Block(sha, "void SpellHit(Unit* caster, SpellInfo const* spellInfo) override");
    CHECK(Has(hit, "JadeBossAI::SpellHit(caster, spellInfo);"));
    std::string const notUp = "if (spellInfo->Id != SPELL_BOUNDS_OF_REALITY || !me->HasAura(SPELL_BOUNDS_OF_REALITY))";
    CHECK(Before(hit, notUp, "return;"));
    CHECK(Before(hit, "return;", "if (wave.AuraUp())"));
    CHECK(Before(hit, "if (wave.AuraUp())", "EndBounds();"));

    std::string const died = Block(sha, "void SetData(uint32 type, uint32 generation) override");
    CHECK(Before(died, "wave.FigmentDied(generation)", "EndBounds();"));
    std::string const end = Block(sha, "void EndBounds()");
    CHECK(Before(end, "\"figments\"", "RemoveAurasDueToSpell(SPELL_BOUNDS_OF_REALITY)"));
    std::string const gone = Block(sha, "void OnAuraRemove(AuraApplication* aurApp, AuraRemoveMode mode) override");
    CHECK(Before(gone, "if (aurApp->GetBase()->GetId() != SPELL_BOUNDS_OF_REALITY)", "return;"));
    CHECK(Before(gone, "return;", "wave.AuraGone()"));
    CHECK(Before(gone, "wave.AuraGone()", "mode == AURA_REMOVE_BY_EXPIRE"));
    CHECK(Before(gone, "mode == AURA_REMOVE_BY_EXPIRE", "\"expiry\""));
    CHECK(Has(Block(sha, "void Cleanup()"), "wave.Clear();"));
}

// Between the cast and its aura he does nothing else: two of his events can come due in one update, and Wither Will and
// Touch of Nothingness ask for the aura, which isn't up yet.
LEEROY_TEST(TjsScripts_NothingGoesOffWhileTheBoundsWait)
{
    std::string const update =
        Block(Block(Code(ReadTjs("ShaOfDoubt.cpp")), "struct boss_sha_of_doubt"), "void UpdateAI(uint32 diff) override");
    std::string const loop = Block(update, "while (uint32 eventId = events.ExecuteEvent())");
    CHECK(Before(loop, "ExecuteEvent(eventId);", "if (me->HasUnitState(UNIT_STATE_CASTING))"));
    CHECK(Before(loop, "if (me->HasUnitState(UNIT_STATE_CASTING))", "return;"));
}

// A figment that released its doubt was not killed: it releases in the second the Bounds run out in, and must not turn
// that end into one by its figments.
LEEROY_TEST(TjsScripts_AReleasedFigmentIsNoKill)
{
    std::string const figment = Block(Code(ReadTjs("ShaOfDoubt.cpp")), "struct npc_figment_of_doubt");
    CHECK(Has(figment, "bool released = false;"));
    CHECK_EQ(Count(figment, "released = "), std::size_t(2));  // its declaration, and at the release:
    std::string const release = Block(figment, "bool ReleaseDoubt()");
    CHECK(Before(release, "return false;", "released = true;"));  // past the stacks it waits for
    CHECK(Before(release, "released = true;", "SPELL_RELEASE_DOUBT, true)"));
    CHECK(Before(release, "SPELL_RELEASE_DOUBT, true)", "me->KillSelf();"));
    std::string const died = Block(figment, "void JustDied(Unit* /*killer*/) override");
    CHECK(Before(died, "if (!instance || released)", "return;"));
    CHECK(Before(died, "return;", "SetData(FIGMENT_DIED, bounds)"));
}

// Every dungeon: a cast's aura is not asked for right after it. A channeled spell's isn't there yet, triggered or not,
// nor is one with a cast time. The ones named here are neither.
LEEROY_TEST(DungeonScripts_NoAuraAskedRightAfterItsCast)
{
    std::set<std::string> const allowed = { "Ozumat.cpp SPELL_TIDAL_SURGE_2", "WiseMari.cpp SPELL_HYDROLANCE_PULSE" };
    std::set<std::string> asked;
    for (auto const& entry : std::filesystem::recursive_directory_iterator(LEEROY_SOURCE "/Dungeons"))
    {
        if (entry.path().extension() != ".cpp")
            continue;
        std::string const text = Code(ReadPath(entry.path()));
        std::regex const cast(R"re(\b(?:Do)?Cast(?:Spell|CustomSpell|Self|Victim|AOE)?\([^;]*?\b(SPELL_\w+)[^;]*;)re");
        for (std::sregex_iterator it(text.begin(), text.end(), cast), end; it != end; ++it)
        {
            std::size_t const from = static_cast<std::size_t>(it->position() + it->length());
            std::string const after = text.substr(from, text.find('}', from) - from);
            if (std::regex_search(after, std::regex("(Has|Get)Aura\\w*\\(\\s*" + (*it)[1].str() + "\\b")))
                asked.insert(entry.path().filename().string() + " " + (*it)[1].str());
        }
    }
    std::string extra, missing;
    for (std::string const& pair : asked)
        if (!allowed.count(pair))
            extra += pair + "; ";
    for (std::string const& pair : allowed)
        if (!asked.count(pair))
            missing += pair + "; ";
    CHECK_EQ(extra, std::string());    // asked right after its cast: listen for the aura instead, or name it above
    CHECK_EQ(missing, std::string());  // named above, but no longer asked
}

// N-M5 and N3-M7: the kneel takes the residue's owners away, corpses too, and only the living droplets, before it
// strips Mari's auras from the players.
LEEROY_TEST(TjsScripts_KneelClearsTheResidue)
{
    std::string const kneel = Block(Code(ReadTjs("WiseMari.cpp")), "void Kneel()");
    CHECK(Before(kneel, "NPC_CORRUPT_LIVING_WATER", "PlayerAuras(BossMari)"));
    CHECK(Before(kneel, "NPC_CORRUPT_DROPLET", "PlayerAuras(BossMari)"));
    CHECK(Has(kneel, "IsAlive()"));
}

// N-M7: Liu has two guards: 10 s after the breath's cast and 25 s after Yu'lon's lethal hit.
LEEROY_TEST(TjsScripts_LiuHasTwoGuards)
{
    std::string const liu = Code(ReadTjs("Liu.cpp"));
    CHECK(Has(liu, "no_kill"));
    CHECK(Has(liu, "no_breath"));
    CHECK(Has(liu, "25s"));
    CHECK(Has(liu, "10s"));
    CHECK(Has(liu, "Killer("));
}

// Mari and Liu are killed through the policy's killer, never with nobody.
LEEROY_TEST(TjsScripts_ScriptedKillsUseTheKiller)
{
    for (char const* file : { "WiseMari.cpp", "Liu.cpp" })
    {
        std::string const text = Code(ReadTjs(file));
        CHECK(Has(text, "Killer("));
        CHECK(Has(text, "Unit::Kill("));
    }
}

// F-M: once Mari kneels, her kill waits for a living player, checked each second. The first living player in the map
// takes it, and becomes the loot recipient if none was set; nothing evades her back to full health meanwhile.
LEEROY_TEST(TjsScripts_MariKillWaitsForALivingPlayer)
{
    std::string const mari = Block(Code(ReadTjs("WiseMari.cpp")), "struct boss_wise_mari");
    std::string const give = Block(mari, "void GiveTheKill()");
    CHECK(Before(give, "Killer(me)", "ScheduleEvent(EVENT_KILL, 1s)"));
    CHECK(Before(give, "ScheduleEvent(EVENT_KILL, 1s)", "return;"));
    CHECK(Before(give, "return;", "Unit::Kill(killer, me)"));
    CHECK(Before(give, "if (!me->GetLootRecipient())", "SetLootRecipient(killer)"));
    CHECK(Before(give, "SetLootRecipient(killer)", "Unit::Kill(killer, me)"));
    CHECK(Has(Branch(mari, "case EVENT_KILL:"), "GiveTheKill()"));

    std::string const evade = Block(mari, "void EnterEvadeMode(EvadeReason why) override");
    CHECK(Before(evade, "if (beaten)", "return;"));
    CHECK(Before(evade, "return;", "JadeBossAI::EnterEvadeMode("));
    std::string const update = Block(mari, "void UpdateAI(uint32 diff) override");
    CHECK(Before(update, "cosmeticEvents.Update(", "if (beaten)"));
    CHECK(Before(update, "if (beaten)", "events.Update("));

    std::string const killer = Block(Code(ReadTjs("Boss.h")), "inline Player* Killer(Creature* victim)");
    CHECK(Before(killer, "Members(victim->GetMap())", "IsAlive()"));
}

// F-M: Liu's kill waits for a living player as Mari's does. The breath and both guards give it through one helper,
// which retries each second while there is no killer and makes the killer the loot recipient if there was none;
// once Yu'lon is beaten, nothing evades Liu back to full health.
LEEROY_TEST(TjsScripts_LiuKillWaitsForALivingPlayer)
{
    std::string const text = Code(ReadTjs("Liu.cpp"));
    std::string const give = Block(text, "void GiveLiuTheKill(Creature* liu)");
    CHECK(Before(give, "Killer(liu)", "AddEventAtOffset("));
    CHECK(Before(give, "AddEventAtOffset(", "1s"));
    CHECK(Before(give, "if (!liu->GetLootRecipient())", "SetLootRecipient(killer)"));
    CHECK(Before(give, "SetLootRecipient(killer)", "Unit::Kill(killer, liu)"));
    CHECK(text.find("Unit::Kill(") == text.rfind("Unit::Kill("));
    CHECK(Has(Block(text, "void GuardTheBreath("), "GiveLiuTheKill(liu)"));
    CHECK(Has(Block(text, "class spell_liu_flameheart_cleansing_breath"), "GiveLiuTheKill(liu)"));

    std::string const liu = Block(text, "struct boss_liu_flameheart");
    std::string const evade = Block(liu, "void EnterEvadeMode(EvadeReason why) override");
    CHECK(Before(evade, "if (beaten)", "return;"));
    CHECK(Before(evade, "return;", "JadeBossAI::EnterEvadeMode("));
    CHECK(Has(Block(text, "struct boss_yu_lon_tjs"), "DoAction(ACTION_LIU_BEATEN)"));
}

// Codex P2 on #696: the core runs OnEffectProc before the proc's own Intensity stack lands and AfterEffectProc after
// it, so only AfterEffectProc sees the tenth stack on the hit that lands it.
LEEROY_TEST(TjsScripts_IntensityCountsAfterTheStackLands)
{
    std::string const intensity = Block(Code(ReadTjs("Lorewalker.cpp")), "class spell_tjs_intensity");
    CHECK(Has(intensity, "AfterEffectProc += AuraEffectProcFn(spell_tjs_intensity::HandleProc, EFFECT_0,"));
    CHECK(!Has(intensity, "OnEffectProc"));
}

// Codex P2 on #696: Liu's waves go at the beaten blow, before Yu'lon's Jade Fire sweep, or a wave still crossing the
// room lays new fire after it.
LEEROY_TEST(TjsScripts_BeatenBlowStopsTheWaves)
{
    std::string const text = Code(ReadTjs("Liu.cpp"));
    std::string const liu = Block(Block(text, "struct boss_liu_flameheart"), "void DoAction(int32 action) override");
    CHECK(Before(liu, "ACTION_LIU_BEATEN", "summons.DespawnEntry(NPC_DRAGON_WAVE)"));
    std::string const beaten = Block(Block(text, "struct boss_yu_lon_tjs"), "void Beaten()");
    CHECK(Before(beaten, "DoAction(ACTION_LIU_BEATEN)", "GetCreatureListWithEntryInGrid(fires, NPC_JADE_FIRE"));
}

// F-B: the first trial foe to die drops nothing, its loot emptied, not just made unlootable.
LEEROY_TEST(TjsScripts_FirstTrialFoeDropsNothing)
{
    std::string const died = Block(Code(ReadTjs("Lorewalker.cpp")), "struct npc_strife_peril");
    CHECK(Before(died, "SetLootRecipient(nullptr)", "loot.clear()"));
}

// F-C: Lorewalker's credit comes from the map, with Lorewalker himself as its source.
LEEROY_TEST(TjsScripts_LorewalkerCreditHasASource)
{
    std::string all;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
        all += Code(ReadPath(entry.path()));
    CHECK(std::regex_search(all, std::regex(
        R"re(UpdateEncounterState\(\s*ENCOUNTER_CREDIT_KILL_CREATURE\s*,\s*)re"
        R"re(NPC_LOREWALKER_STONESTEP\s*,\s*lorewalker\s*\))re")));
}

// C1 (review r1): under dynamic respawn (this realm) the Scroll's corpse decays about 150 s after its death and takes
// its object with it. Both ways back, the wipe reset and F-K's restart, go through one helper: with no object the
// map respawns the stored spawn id; a dead object respawns itself, the only way back in compatibility mode; a living
// Scroll is left alone. Nothing else respawns the Scroll through its object.
LEEROY_TEST(TjsScripts_ScrollComesBackWithoutItsObject)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const create = Block(instance, "void OnCreatureCreate(Creature* creature) override");
    CHECK(Has(Branch(create, "case NPC_SCROLL:"), "scrollSpawnId = creature->GetSpawnId();"));
    CHECK(Has(instance, "ObjectGuid::LowType scrollSpawnId = 0;"));

    std::string const back = Block(instance, "void BringBackScroll(Creature* scroll)");
    CHECK(Before(back, "if (!scroll)", "instance->ForceCreatureRespawn(scrollSpawnId)"));
    CHECK(Before(back, "instance->ForceCreatureRespawn(scrollSpawnId)", "scroll->isDead()"));
    CHECK(Before(back, "scroll->isDead()", "scroll->Respawn()"));
    CHECK_EQ(Count(instance, "scroll->Respawn()"), std::size_t(1));

    CHECK(Has(Block(instance, "void ResetLorewalker()"), "BringBackScroll(instance->GetCreature(scrollGUID));"));
    std::string const restart = From(Branch(create, "case NPC_SCROLL:"), "scheduler.Schedule(");
    CHECK(Before(restart, "ScrollComesBack(!scroll || scroll->isDead(),", "BringBackScroll(scroll)"));
}

// C1 (re-review r2 N2): each way back logs its path once through the policy's line and counts it for the dojo
// (DATA_SCROLL_BACKS, DATA_SCROLL_BACK_PATH). A spawn-id return stays pending until the Scroll's creation, so a second
// reset before the map brings it back respawns it again but logs nothing more. The object path cannot repeat: a
// living Scroll is left alone.
LEEROY_TEST(TjsScripts_EachScrollReturnIsLoggedOnce)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const back = Block(instance, "void BringBackScroll(Creature* scroll)");
    CHECK(Before(back, "instance->ForceCreatureRespawn(scrollSpawnId)",
        "LogScrollBack(TjsPolicy::ScrollBack::SpawnId)"));
    CHECK(Before(back, "LogScrollBack(TjsPolicy::ScrollBack::SpawnId)", "scroll->isDead()"));
    CHECK(Before(back, "scroll->Respawn()", "LogScrollBack(TjsPolicy::ScrollBack::Object)"));
    CHECK_EQ(Count(instance, "LogScrollBack("), std::size_t(3));  // its two calls and its definition

    std::string const log = Block(instance, "void LogScrollBack(TjsPolicy::ScrollBack path)");
    CHECK(std::regex_search(log, std::regex(R"re(\{\s*if \(scrollBackPending\)\s*return;)re")));
    CHECK(Before(log, "return;", "scrollBackPending = path == TjsPolicy::ScrollBack::SpawnId;"));
    CHECK(Before(log, "return;", "++scrollBacks;"));
    CHECK(Before(log, "return;", "scrollBackPath = path;"));
    CHECK(Before(log, "return;", "LOG_INFO(\"module.leeroy\", \"{}\", TjsPolicy::ScrollBackLine(path));"));
    CHECK_EQ(Count(instance, "TjsPolicy::ScrollBackLine("), std::size_t(1));
    CHECK_EQ(Count(instance, "++scrollBacks;"), std::size_t(1));

    std::string const create = Block(instance, "void OnCreatureCreate(Creature* creature) override");
    CHECK(Has(Branch(create, "case NPC_SCROLL:"), "scrollBackPending = false;"));
    CHECK(Has(instance, "bool scrollBackPending = false;"));
    CHECK(Has(instance, "uint32 scrollBacks = 0;"));
    CHECK(Has(instance, "TjsPolicy::ScrollBack scrollBackPath = TjsPolicy::ScrollBack::None;"));

    std::string const data = Block(instance, "uint32 GetData(uint32 type) const override");
    CHECK(std::regex_search(data, std::regex(R"re(case DATA_SCROLL_BACKS:\s*return scrollBacks;)re")));
    CHECK(std::regex_search(data,
        std::regex(R"re(case DATA_SCROLL_BACK_PATH:\s*return static_cast<uint32>\(scrollBackPath\);)re")));
    // At the enum's end, so no number another module copies moves (playerbots' TJS_DATA_HYDRO_PHASE = 13).
    std::string const ids = Block(Code(ReadTjs("TempleOfTheJadeSerpent.h")), "enum DataId : uint32");
    CHECK(std::regex_search(ids,
        std::regex(R"re(DATA_YU_LON_GUID,\s*DATA_SCROLL_BACKS,\s*DATA_SCROLL_BACK_PATH\s*\})re")));
}

// C1, from three's audit: a DB spawn respawned under dynamic respawn is a new object with a new guid, so every guid
// the instance keeps is set at each creation, straight after its case label, never behind an empty check or a
// once-flag. The instance keeps no GameObject guid: its doors are DoorData.
LEEROY_TEST(TjsScripts_EveryCreationSetsItsGuid)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    std::string const create = Block(instance, "void OnCreatureCreate(Creature* creature) override");
    std::regex const first(R"re(case\s+\w+:\s*\w+GUID = creature->GetGUID\(\);)re");
    std::size_t const straight = static_cast<std::size_t>(
        std::distance(std::sregex_iterator(create.begin(), create.end(), first), std::sregex_iterator()));
    CHECK(straight >= 10);
    CHECK_EQ(straight, Count(create, "GUID = creature->GetGUID();"));
    CHECK(!Has(create, "IsEmpty()"));
    CHECK(!Has(instance, "OnGameObjectCreate"));
}

// M1 (review r1): a kill outside DamageTaken (a GM's .die runs Unit::Kill) is Yu'lon's beaten blow too. Dead, she
// can't fly to breathe, so Liu's guard gives the kill a second later.
LEEROY_TEST(TjsScripts_YulonsDeathIsTheBeatenBlow)
{
    std::string const yulon = Block(Code(ReadTjs("Liu.cpp")), "struct boss_yu_lon_tjs");
    CHECK(Before(Block(yulon, "void JustDied(Unit* /*killer*/) override"), "if (!beaten)", "Beaten();"));
    std::string const beaten = Block(yulon, "void Beaten()");
    CHECK(Before(beaten, "DoAction(ACTION_LIU_BEATEN)", "if (!me->IsAlive())"));
    CHECK(Before(beaten, "if (!me->IsAlive())", "GuardTheBreath(liu, 25s, \"no_breath\")"));
    std::string const dead = From(beaten, "if (!me->IsAlive())");
    CHECK(Before(dead, "GuardTheBreath(liu, 1s, \"no_breath\")", "return;"));
    CHECK(Before(dead, "return;", "Movement::MoveSplineInit init(me);"));
}

// M2 (review r1): once the breath has landed and only the kill waits for a living player, a guard logs that by its
// own reason and starts no second wait. M3: the guard keeps its reason as a string of its own, never a view.
LEEROY_TEST(TjsScripts_AWaitingKillIsNotARetry)
{
    std::string const text = Code(ReadTjs("Liu.cpp"));
    std::string const give = Block(text, "void GiveLiuTheKill(Creature* liu)");
    CHECK(Before(give, "if (!killer)", "SetData(LIU_KILL_WAITING, 1)"));
    CHECK(Before(give, "SetData(LIU_KILL_WAITING, 1)", "AddEventAtOffset("));

    std::string const guard = Block(text, "void GuardTheBreath(Creature* liu, Milliseconds delay, std::string reason)");
    CHECK(Has(guard, "reason = std::move(reason)"));
    std::string const waiting = From(guard, "GetData(LIU_KILL_WAITING)");
    CHECK(Before(waiting, "\"no_killer\"", "return;"));
    CHECK(Before(waiting, "return;", "GiveLiuTheKill(liu)"));
    CHECK(!Has(text, "std::string_view reason"));

    std::string const liu = Block(text, "struct boss_liu_flameheart");
    CHECK(Has(Block(liu, "void Reset() override"), "killWaiting = false;"));
    CHECK(Has(Block(liu, "uint32 GetData(uint32 type) const override"), "killWaiting"));
    CHECK(Has(Block(liu, "void SetData(uint32 type, uint32 value) override"), "killWaiting"));
}

// M4 (review r1): a figment counts only for the Bounds of Reality that made it. Each Bounds is numbered, never reset
// with a pull; a figment takes the number at its summoning and reports its death with it.
LEEROY_TEST(TjsScripts_FigmentsCountForTheirOwnBounds)
{
    std::string const text = Code(ReadTjs("ShaOfDoubt.cpp"));
    std::string const sha = Block(text, "struct boss_sha_of_doubt");
    CHECK(Before(Block(sha, "void BoundsOfReality()"), "wave.Begin(", "SPELL_FIGMENT_OF_DOUBT_2"));
    // One numbering for his whole life: a wave made anew would hand an earlier pull's numbers out again.
    CHECK(Has(sha, "BoundsWave wave;"));
    CHECK(!std::regex_search(sha, std::regex(R"re(\bwave\s*(=|\{|\())re")));
    CHECK(Has(Block(sha, "void Reset() override"), "wave.Clear();"));
    CHECK(Has(Block(sha, "uint32 GetData(uint32 type) const override"),
        "return type == BOUNDS_GENERATION ? wave.Generation() : 0;"));
    std::string const died = Block(sha, "void SetData(uint32 type, uint32 generation) override");
    CHECK(Before(died, "if (type == FIGMENT_DIED && wave.FigmentDied(generation))", "EndBounds();"));

    std::string const figment = Block(text, "struct npc_figment_of_doubt");
    CHECK(Has(Block(figment, "void IsSummonedBy(WorldObject* summoner) override"),
        "bounds = sha->AI()->GetData(BOUNDS_GENERATION);"));
    CHECK_EQ(Count(figment, "bounds = "), std::size_t(2));  // that one, and where it is declared
    CHECK(Has(Block(figment, "void JustDied(Unit* /*killer*/) override"), "SetData(FIGMENT_DIED, bounds)"));
    CHECK(!Has(text, "ACTION_FIGMENT_DIE"));
}

// M6 (review r1): GetData(DATA_LOREWALKER_VARIANT) is the story Lorewalker told last, set as he starts it (before his
// engage line) and kept through a wipe, so the observer reads it rather than guess it from the summons.
LEEROY_TEST(TjsScripts_LorewalkerTellsWhichStory)
{
    std::string const instance = Code(ReadTjs("Instance.cpp"));
    CHECK(Has(Code(ReadTjs("TempleOfTheJadeSerpent.h")), "DATA_LOREWALKER_VARIANT"));
    std::string const told = From(Block(instance, "uint32 GetData(uint32 type) const override"),
        "case DATA_LOREWALKER_VARIANT:");
    CHECK(Before(told, "case DATA_LOREWALKER_VARIANT:", "return toldVariant;"));
    CHECK(told.find("return") == told.find("return toldVariant;"));

    std::string const begin = Block(instance, "void BeginLorewalker(Unit* scroll)");
    CHECK(Before(begin, "PickVariant(", "toldVariant = ToldVariant(variant);"));
    CHECK(Before(begin, "toldVariant = ToldVariant(variant);", "SetBossState(DATA_LOREWALKER, IN_PROGRESS)"));
    CHECK(!Has(Block(instance, "void ResetLorewalker()"), "toldVariant"));
}

// Every dungeon: a hostile helper that no player can select stays out of combat. The core sees to that for a trigger
// creature without a script. One with a script of ours has to take the core's AI for it; otherwise it joins the fight,
// follows the tank and holds the group in combat when the boss is long dead. The names come from the creatures' rows.
LEEROY_TEST(DungeonScripts_HelpersStayOutOfCombat)
{
    std::set<std::string> const helpers = {
        "npc_asaad_unstable_grounding_field", "npc_azil_gravity_well", "npc_azil_seismic_shard",
        "npc_ertan_ertans_vortex", "npc_lurking_tempest", "npc_romogg_chains_of_woe", "npc_slabhide_lava_fissure",
        "npc_slabhide_stalactite_trigger", "npc_vp_howling_gale", "npc_wise_stalker",
    };
    std::set<std::string> quiet;
    std::regex const base(R"re(\bstruct (\w+)(?: final)? : public [^\n{]*\bNullCreatureAI\b)re");
    for (auto const& entry : std::filesystem::recursive_directory_iterator(LEEROY_SOURCE "/Dungeons"))
    {
        if (entry.path().extension() != ".cpp")
            continue;
        std::string const text = Code(ReadPath(entry.path()));
        for (std::sregex_iterator it(text.begin(), text.end(), base), end; it != end; ++it)
            quiet.insert((*it)[1].str());
    }
    std::string fights, unnamed;
    for (std::string const& name : helpers)
        if (!quiet.count(name))
            fights += name + " ";
    for (std::string const& name : quiet)
        if (!helpers.count(name))
            unnamed += name + " ";
    CHECK_EQ(fights, std::string());   // give it NullCreatureAI
    CHECK_EQ(unnamed, std::string());  // a new helper: name it above
}
