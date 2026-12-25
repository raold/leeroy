// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "../Dungeons/VortexPinnacle/VortexPinnacle.h"
#include "LeeroyVortexPinnaclePolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

using namespace Leeroy::VortexPinnacle;

namespace
{
constexpr float Pi = 3.14159265f;

std::string ReadVortexPinnacle(std::string const& file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/VortexPinnacle/") + file);
    return std::string{std::istreambuf_iterator<char>(in), {}};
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

// `text` with every `head` and the braces after it taken out.
std::string Without(std::string text, std::string const& head)
{
    for (std::size_t at = text.find(head); at != std::string::npos; at = text.find(head))
    {
        std::string const block = Block(text, head, at);
        std::size_t const end = block.empty() ? at + head.size() : text.find(block, at) + block.size();
        text.erase(at, end - at);
    }

    return text;
}

// Whether `first` comes before `then` in `text`, both being there.
bool Before(std::string const& text, std::string const& first, std::string const& then)
{
    std::size_t const a = text.find(first);
    std::size_t const b = text.find(then);
    return a != std::string::npos && b != std::string::npos && a < b;
}

bool Has(std::string const& text, std::string const& what)
{
    return text.find(what) != std::string::npos;
}

// `text` without its line comments, spaces and line breaks, so a check can pin a statement's shape and its place.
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

// Whether `what` stands in `text` (a Code()'d block) as a statement of its own at the block's top level.
bool TopLevelStatement(std::string const& text, std::string const& what)
{
    std::size_t const at = text.find(what);
    if (at == std::string::npos || at == 0)
        return false;

    int depth = 0;
    for (std::size_t i = 0; i < at; ++i)
        depth += text[i] == '{' ? 1 : text[i] == '}' ? -1 : 0;
    char const before = text[at - 1];
    return depth == 1 && (before == ';' || before == '{' || before == '}');
}

std::vector<std::filesystem::path> FolderFiles()
{
    std::vector<std::filesystem::path> files;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/VortexPinnacle");
    if (std::filesystem::is_directory(folder))
        for (auto const& entry : std::filesystem::directory_iterator(folder))
            files.push_back(entry.path());
    std::sort(files.begin(), files.end());
    return files;
}

char const* const BossFiles[] = { "Ertan.cpp", "Altairus.cpp", "Asaad.cpp" };
}

// Each boss's engage runs BossAI's, which starts its health-check events and sets the fight IN_PROGRESS.
LEEROY_TEST(VortexPinnacleBosses_EngageRunsTheBase)
{
    for (char const* file : BossFiles)
    {
        std::string const text = ReadVortexPinnacle(file);
        CHECK(!text.empty());
        CHECK(Has(Code(Block(text, "void JustEngagedWith(")), "{VortexPinnacleBossAI::JustEngagedWith(who);"));
    }
}

// However a fight ends, a quick kill included, each boss's summons go (BossAI's death, the shared base's evade) and
// what it leaves on players comes off everyone; Safe Area never.
LEEROY_TEST(VortexPinnacleBosses_QuickKillFreesEveryone)
{
    for (char const* file : BossFiles)
    {
        std::string const text = ReadVortexPinnacle(file);
        CHECK(Has(Code(Block(text, "void JustDied(")), "VortexPinnacleBossAI::JustDied(killer);"));
        CHECK(Has(Code(Block(text, "void EnterEvadeMode(")), "{VortexPinnacleBossAI::EnterEvadeMode(why);"));
        // A summon the boss makes reaches BossAI's list: no JustSummoned of its own keeps one off it. Asaad's, as
        // CPP's, puts each on the list itself and pulls none into the fight.
        std::string const summoned = Code(Block(text, "void JustSummoned("));
        CHECK(summoned.empty() || Has(summoned, "VortexPinnacleBossAI::JustSummoned(summon);")
            || TopLevelStatement(summoned, "summons.Summon(summon);"));
    }
    // The summons go first: the state's change takes the player auras off, and a vortex or a Grounding Field still
    // standing then could put its own straight back. A death keeps that order in BossAI::_JustDied, so the shared base
    // has no JustDied of its own.
    std::string const base = ReadVortexPinnacle("Boss.h");
    CHECK(Before(Code(Block(base, "void EnterEvadeMode(")), "{summons.DespawnAll();",
        "BossAI::EnterEvadeMode(why);"));
    CHECK(!Has(base, "JustDied("));

    CHECK(PlayerAuras(DATA_GRAND_VIZIER_ERTAN) == std::vector<std::uint32_t>({ 86292 }));  // the vortices' slow
    CHECK(PlayerAuras(DATA_ALTAIRUS) == std::vector<std::uint32_t>({ 88282, 88286 }));  // Upwind, Downwind
    CHECK(PlayerAuras(DATA_ASAAD) == std::vector<std::uint32_t>({ 87474 }));  // the Grounding Field's
    CHECK(PlayerAuras(3).empty());
    for (std::uint32_t boss = 0; boss < 4; ++boss)
        for (std::uint32_t aura : PlayerAuras(boss))
            CHECK(aura != 88350);

    // Each aura is a spell its boss's script declares.
    std::regex const declaration(R"((SPELL_\w+)\s*=\s*(\d+))");
    std::string const altairus = ReadVortexPinnacle("Altairus.cpp");
    std::set<std::uint32_t> declared;
    for (std::sregex_iterator it(altairus.begin(), altairus.end(), declaration), end; it != end; ++it)
        declared.insert(static_cast<std::uint32_t>(std::stoul((*it)[2].str())));
    for (std::uint32_t aura : PlayerAuras(DATA_ALTAIRUS))
        CHECK(declared.count(aura) == 1);

    // The instance takes them off on any change out of IN_PROGRESS, under no other condition, and nothing returns
    // before it but the core's own refusal of the change.
    std::string const state = Code(Block(ReadVortexPinnacle("Instance.cpp"), "bool SetBossState("));
    std::string const clear = "if(before==IN_PROGRESS)for(uint32aura:PlayerAuras(type))"
                              "DoRemoveAurasDueToSpellOnPlayers(aura);";
    CHECK(TopLevelStatement(state, clear));
    std::string const above = state.substr(0, state.find(clear));
    std::string const refusal = "if(!InstanceScript::SetBossState(type,state))returnfalse;";
    std::size_t const at = above.find(refusal);
    CHECK(at != std::string::npos);
    if (at != std::string::npos)
    {
        CHECK(!Has(above.substr(0, at) + above.substr(at + refusal.size()), "return"));
    }
}

// The Air Currents calm whenever Altairus's fight ends (decision 10's "DONE or FAIL"). AC's BossAI evades to
// NOT_STARTED, never FAIL (BossAI::_EnterEvadeMode), so the instance keys on leaving IN_PROGRESS, as the player auras
// do.
LEEROY_TEST(VortexPinnacleScripts_AirCurrentsCalmWheneverAltairusFightEnds)
{
    std::string const state = Code(Block(ReadVortexPinnacle("Instance.cpp"), "bool SetBossState("));
    std::string const calm = "if(type==DATA_ALTAIRUS&&before==IN_PROGRESS)for(uint32spawnId:AirCurrentSpawns)";
    CHECK(TopLevelStatement(state, calm));
    CHECK(!Has(state, "FAIL"));
}

// Review r1 I1: the instance refuses a save the policy refuses, before the core reads it, and the core loads every
// other one; the headers and the boss count it saves with are the policy's. windows.h defines LoadString (trap 6).
LEEROY_TEST(VortexPinnacleScripts_SaveRunsThroughThePolicy)
{
    std::string const instance = ReadVortexPinnacle("Instance.cpp");
    CHECK(Has(Code(instance), "SetHeaders(SaveHeader);SetBossNumber(ENCOUNTER_COUNT);"));
    CHECK(Has(ReadVortexPinnacle("VortexPinnacle.h"), "static_assert(ENCOUNTER_COUNT == BossCount);"));

    std::string const load = Code(Block(instance, "void Load(char const* data)"));
    std::string const refuse = "if(!data||!ParseSave(data)){";
    std::string const fail = "OUT_LOAD_INST_DATA_FAIL;return;}";
    CHECK(TopLevelStatement(load, refuse));
    CHECK(Has(load, "\"vp_saverefusedcode={}\""));
    CHECK(Before(load, refuse, fail));
    CHECK(Before(load, fail, "InstanceScript::Load(data);"));

    std::ifstream in(LEEROY_SOURCE "/Lib/LeeroyVortexPinnaclePolicy.h");
    std::string const policy{std::istreambuf_iterator<char>(in), {}};
    CHECK(Has(policy, "ParseSave("));
    CHECK(!Has(policy, "LoadString"));
    CHECK(!Has(policy, "SaveString"));
}

// Review r1 M1: the core never runs the override's own steps while loading (InstanceScript::SetBossState refuses a
// TO_BE_DECIDED boss), so SetBossState keeps no loading branch.
LEEROY_TEST(VortexPinnacleScripts_SetBossStateHasNoLoadingBranch)
{
    CHECK(!Has(Code(Block(ReadVortexPinnacle("Instance.cpp"), "bool SetBossState(")), "TO_BE_DECIDED"));
}

// Review r1 M2: the plan's `vp_catch island=<n>` and `vp_relocate island=<n>`, which Task 9's judge reads, name the
// island by number: 0 the entrance, 1 Altairus's, 2 Asaad's.
LEEROY_TEST(VortexPinnacleScripts_LogsNameTheIslandByNumber)
{
    std::string const instance = Code(ReadVortexPinnacle("Instance.cpp"));
    CHECK(Has(instance, "\"vp_catchisland={}via={}guid={}\",uint32("));
    CHECK(Has(instance, "\"vp_relocateisland={}guid={}\",uint32("));
    CHECK(!Has(instance, "IslandLetter("));
    CHECK_EQ(static_cast<unsigned>(Island::Entrance), 0u);
    CHECK_EQ(static_cast<unsigned>(Island::Altairus), 1u);
    CHECK_EQ(static_cast<unsigned>(Island::Asaad), 2u);
}

// Task 4 r2: a catch lands where the policy's CatchLanding says, and the policy keeps no helper the game never calls.
LEEROY_TEST(VortexPinnacleScripts_CatchLandsByThePolicy)
{
    std::string const caught = Code(Block(ReadVortexPinnacle("Instance.cpp"), "void Catch(Player* player"));
    CHECK(Has(caught, "Pointconstspot=CatchLanding(caught,states);"));
    CHECK(!Has(caught, "CatchSpot("));

    std::ifstream in(LEEROY_SOURCE "/Lib/LeeroyVortexPinnaclePolicy.h");
    std::string const policy{std::istreambuf_iterator<char>(in), {}};
    CHECK(!Has(policy, "IslandLetter"));
    CHECK(!Has(policy, "DoneOf"));
}

// Task 4 r2: a refused save leaves the bosses TO_BE_DECIDED, AC's fresh-instance state, and each boss's Reset moves
// it to NOT_STARTED through BossAI's _Reset. Each boss is the shared base's, which keeps BossAI's Reset, and a Reset of
// its own still calls _Reset.
LEEROY_TEST(VortexPinnacleBosses_ResetRunsBossAIs)
{
    for (char const* file : BossFiles)
    {
        std::string const text = ReadVortexPinnacle(file);
        CHECK(Has(Code(text), ":publicVortexPinnacleBossAI{"));
        std::string const reset = Code(Block(Block(text, "struct boss_"), "void Reset("));
        CHECK(reset.empty() || Has(reset, "_Reset();"));
    }
    CHECK(!Has(ReadVortexPinnacle("Boss.h"), "void Reset("));
}

// Asaad falls when he dies in the air: gravity back and no hover before BossAI's death runs. AC's core already does
// the death fall (Creature::setDeathState, before JustDied); the FallDown that matters is the mid-fight one.
LEEROY_TEST(VortexPinnacleBosses_AsaadFallsAtDeath)
{
    std::string const asaad = ReadVortexPinnacle("Asaad.cpp");
    std::string const died = Code(Block(asaad, "void JustDied("));
    CHECK(Before(died, "FallDown();", "VortexPinnacleBossAI::JustDied(killer);"));
    std::string const fall = Code(Block(asaad, "void FallDown("));
    CHECK(Has(fall, "me->SetDisableGravity(false);"));
    CHECK(Has(fall, "me->SetHover(false);"));
    CHECK(Has(fall, "me->SetReactState(REACT_AGGRESSIVE);"));
}

// The bosses stand in the rows: a win sends each away for CPP's 30 seconds, and none unsummons itself (Asaad's
// grounding field, a summon, still leaves as CPP's does).
LEEROY_TEST(VortexPinnacleSource_BossesLeaveByDespawnAtEvade)
{
    for (char const* file : BossFiles)
    {
        std::string const boss = Block(ReadVortexPinnacle(file), "struct boss_");
        CHECK(Has(Code(Block(boss, "void EnterEvadeMode(")), "Cpp::DespawnAtEvade(me);"));
        CHECK(!Has(boss, "UnSummon"));
        CHECK(!Has(boss, "me->DespawnOrUnsummon("));
    }

    std::string const base = ReadVortexPinnacle("Boss.h");
    CHECK(!Has(base, "DespawnAtEvade("));
    CHECK(!Has(base, "DespawnOrUnsummon"));
}

namespace
{
// The summon calls in `file`'s `text` outside the bosses' JustEngagedWith, their event handlers and the spell scripts.
std::string UnfoughtSummons(std::string const& file, std::string text)
{
    char const* const summons[] = { "SummonCreature(", "DoSummon(", "SummonGameObject(", "DoSpawnCreature(",
        "SummonCreatureGroup(" };
    for (std::size_t at = text.find("struct boss_"); at != std::string::npos; at = text.find("struct boss_", at + 1))
    {
        std::string const boss = Block(text, "struct boss_", at);
        std::size_t const from = boss.empty() ? std::string::npos : text.find(boss, at);
        if (from == std::string::npos)
            break;
        std::string fought = boss;
        for (char const* head : { "void JustEngagedWith(", "void UpdateAI(" })
            fought = Without(fought, head);
        text.replace(from, boss.size(), fought);
    }
    text = Without(text, "class spell_");
    std::string found;
    for (char const* call : summons)
        for (std::size_t at = text.find(call); at != std::string::npos; at = text.find(call, at + 1))
            found += file + ":" + text.substr(at, text.find(';', at) - at) + "; ";
    return found;
}
}

// r1 M6: nothing that can pull is summoned outside a fight. Outside the bosses' JustEngagedWith, their event handlers
// and the spell scripts, the folder's only summon is the instance's prism corner, entry 47085, which has no script.
LEEROY_TEST(VortexPinnacleSource_NoPullingCreatureSummonedOutsideAFight)
{
    std::string found;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::ifstream in(path);
        found += UnfoughtSummons(path.filename().string(), std::string{std::istreambuf_iterator<char>(in), {}});
    }

    CHECK_EQ(found, std::string("Instance.cpp:SummonCreature(NPC_GROUNDING_FIELD, spot); "));
    CHECK(Has(ReadVortexPinnacle("VortexPinnacle.h"), "NPC_GROUNDING_FIELD = 47085"));
}

// Task 5 review M3: the exemption is the bosses' own. A summon in a trash creature's UpdateAI is seen; one in a boss's
// UpdateAI or a spell script is not.
LEEROY_TEST(VortexPinnacleSource_TrashUpdateAISummonIsSeen)
{
    std::string const trash = "struct npc_trash : public ScriptedAI\n{\n    void UpdateAI(uint32 diff) override\n"
                              "    {\n        me->SummonCreature(NPC_SKYFALL, pos);\n    }\n};\n";
    CHECK_EQ(UnfoughtSummons("Trash.cpp", trash), std::string("Trash.cpp:SummonCreature(NPC_SKYFALL, pos); "));
    std::string const boss = "struct boss_one : public BossAI\n{\n    void UpdateAI(uint32 diff) override\n"
                             "    {\n        DoSummon(NPC_SKYFALL, pos);\n    }\n};\n"
                             "class spell_one : public SpellScript\n{\n"
                             "    void Hit() { DoSummon(NPC_SKYFALL, pos); }\n};\n";
    CHECK_EQ(UnfoughtSummons("Boss.cpp", boss), std::string());
}

// r1 M4: the Upwind/Downwind split compares facings on the circle.
LEEROY_TEST(VortexPinnacleBosses_AltairusFacingWraps)
{
    CHECK(Downwind(0.1f, 6.2f));
    CHECK(Downwind(6.2f, 0.1f));
    CHECK(Downwind(0.0f, 4.8f));  // 1.48 apart the short way round; CPP's raw difference reads 4.8
    CHECK(Downwind(1.0f, 1.0f));
    CHECK(Downwind(0.0f, Pi / 2 - 0.01f));
    CHECK(!Downwind(0.0f, Pi / 2 + 0.01f));
    CHECK(!Downwind(0.0f, Pi));
    CHECK(!Downwind(3.0f, 3.0f + Pi));
    CHECK(!Downwind(6.0f, 6.0f - Pi + 0.01f));

    std::string const upwind = Block(ReadVortexPinnacle("Altairus.cpp"), "class spell_altairus_upwind_of_altairus ");
    CHECK(Has(upwind, "Downwind("));
    CHECK(!Has(upwind, "std::abs("));
    CHECK(!Has(upwind, "std::fabs("));
}

// Reach comes from the rows (the models' combat reach and scale), never from a script.
LEEROY_TEST(VortexPinnacleSource_NoScriptedCombatDistance)
{
    std::size_t files = 0;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::ifstream in(path);
        std::string const text{std::istreambuf_iterator<char>(in), {}};
        CHECK(!Has(text, "m_CombatDistance"));
        CHECK(!Has(text, "SetCombatReach"));
        ++files;
    }
    CHECK_EQ(files, std::size_t(7));
}

// The script names The Vortex Pinnacle's rows give its creatures, triggers, spells and instance: CPP's registered names
// less VP_LEFT_OUT (test_creatures.py), and our at_vp_slipstream. Our sources register each of them, and nothing else.
LEEROY_TEST(VortexPinnacleScripts_RegisterEveryNameTheRowsUse)
{
    std::set<std::string> const rows = {
        "at_vp_catch_fall", "at_vp_slipstream",
        "boss_altairus", "boss_asaad", "boss_grand_vizier_ertan",
        "instance_vortex_pinnacle",
        "npc_asaad_unstable_grounding_field", "npc_ertan_ertans_vortex", "npc_lurking_tempest", "npc_skyfall",
        "npc_skyfall_star", "npc_vp_howling_gale", "npc_vp_young_storm_dragon",
        "spell_altairus_call_the_wind", "spell_altairus_call_the_wind_channel", "spell_altairus_chilling_breath",
        "spell_altairus_safe_area", "spell_altairus_upwind_of_altairus",
        "spell_asaad_grounding_field", "spell_asaad_grounding_field_visual_beams", "spell_asaad_sots_targeting",
        "spell_asaad_sots_trigger", "spell_asaad_storm_rune_beam", "spell_asaad_supremacy_of_the_storm_damage",
        "spell_asaad_supremacy_of_the_storm_visual",
        "spell_ertan_storms_edge", "spell_ertan_storms_edge_script",
        "spell_skyfall",
        "spell_vp_feign_death", "spell_vp_healing_well", "spell_vp_howling_gale", "spell_vp_howling_gale_knockback",
        "spell_vp_lurk_ressurect", "spell_vp_lurk_search", "spell_vp_lurk_search_periodic",
    };

    // A registration names its script either as the type it registers or as a string handed to its base. Macro
    // definitions only name their parameters.
    std::regex const registered(R"re(Register\w*\(\s*(\w+)|Script\("(\w+)"\))re");
    std::set<std::string> found;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::ifstream in(path);
        for (std::string line; std::getline(in, line);)
        {
            if (line.rfind("#", 0) == 0)
                continue;

            for (std::sregex_iterator it(line.begin(), line.end(), registered), end; it != end; ++it)
                found.insert((*it)[1].matched ? (*it)[1].str() : (*it)[2].str());
        }
    }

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

// The loader calls the dungeon's entry point, and it calls each file's Register function.
LEEROY_TEST(VortexPinnacleScripts_TheLoaderReachesEveryFile)
{
    auto const read = [](std::filesystem::path const& path)
    {
        std::ifstream file(path);
        return std::string{std::istreambuf_iterator<char>(file), {}};
    };

    std::string const loader = read(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    auto const body = loader.find("void Addmod_leeroyScripts()");
    CHECK(loader.find("void AddSC_leeroy_vortex_pinnacle();") < body);
    CHECK(body != std::string::npos && loader.find("    AddSC_leeroy_vortex_pinnacle();", body) != std::string::npos);

    std::regex const defined(R"re(^void (Register\w+)\(\)$)re");
    std::regex const called(R"re(^    Leeroy::VortexPinnacle::(Register\w+)\(\);$)re");
    std::set<std::string> definitions, calls;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::string const text = read(path);
        auto const entryPoint = text.find("void AddSC_leeroy_vortex_pinnacle()\n{\n");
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
    CHECK(definitions == std::set<std::string>({ "RegisterAltairus", "RegisterAsaad", "RegisterErtan",
        "RegisterInstance", "RegisterTrash" }));
    CHECK(calls == definitions);
}

// Ertan's Storm's Edge as CPP has it: each member hit casts 86299 on themselves, whose effect casts the damage
// (boss_grand_vizier_ertan.cpp:244-271); 86284 only for a member farther out than the spell's value.
LEEROY_TEST(VortexPinnacleBosses_StormsEdgeAsCpp)
{
    std::string const ertan = ReadVortexPinnacle("Ertan.cpp");
    std::string const edge = Code(Block(ertan, "class spell_ertan_storms_edge "));
    CHECK(Has(edge, "if(caster->GetExactDist2d(target)>GetEffectValue())"
                    "target->CastSpell(target,SPELL_STORMS_EDGE_SCRIPT,true);"));
    std::string const script = Code(Block(ertan, "class spell_ertan_storms_edge_script "));
    CHECK(Has(script, "GetHitUnit()->CastSpell(caster,uint32(GetEffectValue()),true);"));
}

// A kick on his Lightning Bolt locks his Nature school, and Spell::CheckCast refuses a creature's untriggered cast of a
// locked school without a word. TDB's Ertan can't be kicked; ours can. So Storm's Edge and the ticker it replaces are
// cast triggered: a kick stops his bolt, never his timed mechanic.
LEEROY_TEST(VortexPinnacleBosses_StormsEdgeSurvivesAKickedBolt)
{
    std::string const boss = Code(Block(ReadVortexPinnacle("Ertan.cpp"), "struct boss_grand_vizier_ertan "));
    for (char const* ticker : { "SPELL_STORMS_EDGE_PERIODIC", "SPELL_STORMS_EDGE_PERIODIC_2" })
    {
        CHECK(Has(boss, "DoCastSelf(" + std::string(ticker) + ",true);"));
        CHECK(!Has(boss, "DoCastSelf(" + std::string(ticker) + ");"));
    }
    CHECK(Has(boss, "DoCastVictim(SPELL_LIGHTNING_BOLT);"));
}

// A cast that starts leaves the other due events queued until it ends, as BossAI::UpdateAI does. Run on, and an event
// due in the same tick is refused but spent: a breath would cost Altairus his next wind for 20 s or more, and after a
// stalled tick Asaad's Chain Lightning would cost him a star.
LEEROY_TEST(VortexPinnacleBosses_EventsWaitForACast)
{
    struct Loop
    {
        char const* file;
        char const* owner;
        char const* head;
    };
    Loop const loops[] = {
        { "Ertan.cpp", "struct boss_grand_vizier_ertan ", "while (uint32 eventId = events.ExecuteEvent())" },
        { "Altairus.cpp", "struct boss_altairus ", "while (uint32 eventId = events.ExecuteEvent())" },
        { "Asaad.cpp", "struct boss_asaad ", "while (uint32 eventId = events.ExecuteEvent())" },
        { "Trash.cpp", "struct npc_vp_young_storm_dragon ", "while (uint32 eventId = _events.ExecuteEvent())" },
    };
    std::string const recheck = "if(me->HasUnitState(UNIT_STATE_CASTING))return;}";
    for (Loop const& loop : loops)
    {
        std::string const body = Code(Block(Block(ReadVortexPinnacle(loop.file), loop.owner), loop.head));
        CHECK(body.size() > recheck.size());
        bool const waits = body.size() > recheck.size()
            && body.compare(body.size() - recheck.size(), recheck.size(), recheck) == 0;
        CHECK_EQ(waits ? std::string() : std::string(loop.file), std::string());
    }
}
