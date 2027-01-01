// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyStonecorePolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <optional>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::Stonecore;

namespace
{
std::string ReadStonecore(char const* file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/Stonecore/") + file);
    return std::string{std::istreambuf_iterator<char>(in), {}};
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

// Whether `what` stands in `text` (a Code()'d block) as a statement of its own at the block's top level: at brace
// depth one, right after another statement's end or the block's opening brace, so under no condition of its own.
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
}

// What a boss leaves on players, checked against the boss's own script rather than a copy of the table: each aura is
// a spell that script declares, and none is one its creatures only cast on themselves.
LEEROY_TEST(StonecoreBosses_QuickKillFreesEveryone)
{
    std::pair<std::uint32_t, char const*> const bosses[] = {
        { 0, "Corborus.cpp" }, { 1, "Slabhide.cpp" }, { 2, "Ozruk.cpp" }, { 3, "Azil.cpp" }
    };
    std::regex const declaration(R"((SPELL_\w+)\s*=\s*(\d+))");
    std::regex const selfCast(R"(DoCastSelf\((SPELL_\w+))");
    std::string problems;
    for (auto const& [boss, file] : bosses)
    {
        std::string const text = ReadStonecore(file);
        CHECK(!text.empty());
        std::map<std::string, std::uint32_t> declared;
        for (std::sregex_iterator it(text.begin(), text.end(), declaration), end; it != end; ++it)
            declared[(*it)[1].str()] = static_cast<std::uint32_t>(std::stoul((*it)[2].str()));
        std::set<std::uint32_t> ids, onSelf;
        for (auto const& [name, id] : declared)
            ids.insert(id);
        for (std::sregex_iterator it(text.begin(), text.end(), selfCast), end; it != end; ++it)
            if (auto found = declared.find((*it)[1].str()); found != declared.end())
                onSelf.insert(found->second);
        for (std::uint32_t aura : PlayerAuras(boss))
        {
            if (!ids.count(aura))
                problems += std::string(file) + " does not declare " + std::to_string(aura) + "; ";
            if (onSelf.count(aura))
                problems += std::string(file) + " casts " + std::to_string(aura) + " on its own creature; ";
        }
    }
    CHECK_EQ(problems, std::string());

    auto has = [](std::uint32_t boss, std::uint32_t aura)
    {
        std::vector<std::uint32_t> const& auras = PlayerAuras(boss);
        return std::find(auras.begin(), auras.end(), aura) != auras.end();
    };
    CHECK(has(0, 82415)); // Dampening Wave's heal absorb
    CHECK(has(0, 80028)); // Rock Bore
    CHECK(has(2, 78859)); // the Spike Shield's bleed on whoever strikes him
    CHECK(has(3, 79345)); // Curse of Blood
    CHECK(has(3, 79351)); // Force Grip
    CHECK(has(3, 79354)); // and its stun
    CHECK(PlayerAuras(4).empty());
    CHECK(PlayerAuras(99).empty());

    // The instance takes them off everyone as a fight ends, whichever way it ends: on any change out of IN_PROGRESS,
    // under no other condition.
    std::string const state = Code(Block(ReadStonecore("Instance.cpp"), "bool SetBossState("));
    std::string const clear = "if(from==Brc::State::InProgress)for(uint32aura:PlayerAuras(type))"
                              "DoRemoveAurasDueToSpellOnPlayers(aura);";
    CHECK(TopLevelStatement(state, clear));
    CHECK(Before(state, clear, "switch(type)"));
    // Nothing returns before it but the core's own refusal of the change.
    std::string const above = state.substr(0, state.find(clear));
    std::string const refusal = "if(!InstanceScript::SetBossState(type,state))returnfalse;";
    std::size_t const at = above.find(refusal);
    CHECK(at != std::string::npos);
    if (at != std::string::npos)
    {
        CHECK(!Has(above.substr(0, at) + above.substr(at + refusal.size()), "return"));
    }
}

// Force Grip holds its victim only while Azil channels it, and every way the grip ends lets the victim go and makes
// her uninterruptible again: an interrupt (OnSpellFailed), the channel's full time (OnChannelFinished), a cast refused
// at once, and the ends no AI hook hears, a cast bar that fails at its end or a lost target (each tick, the grip spell
// no longer live), and a victim dead mid-channel (the squeeze). The stun is hers on the victim; the victim never casts
// at her, which is how CPP seats it on her.
LEEROY_TEST(StonecoreBosses_ForceGripEndsWithItsChannel)
{
    CHECK(ForceGripTick(true, true) == GripStep::Squeeze);
    CHECK(ForceGripTick(false, true) == GripStep::Release);
    CHECK(ForceGripTick(true, false) == GripStep::Release);
    CHECK(ForceGripTick(false, false) == GripStep::Release);
    CHECK(ForceGripSqueezeEvery == std::chrono::milliseconds(1200));
    CHECK(ForceGripLost(true, false));
    CHECK(!ForceGripLost(true, true));
    CHECK(!ForceGripLost(false, false));
    CHECK(!ForceGripLost(false, true));

    std::string const azil = ReadStonecore("Azil.cpp");
    CHECK(Has(Block(azil, "void OnSpellFailed("), "ReleaseGrip("));
    CHECK(Has(Block(azil, "void OnChannelFinished("), "ReleaseGrip("));
    CHECK(TopLevelStatement(Code(Block(azil, "case EVENT_FORCE_GRIP:")),
        "if(DoCast(victim,SPELL_FORCE_GRIP)!=SPELL_CAST_OK)ReleaseGrip();"));
    std::string const update = Code(Block(azil, "void UpdateAI("));
    CHECK(TopLevelStatement(update, "if(ForceGripLost(!_gripVictim.IsEmpty(),GripLive()))ReleaseGrip();"));
    CHECK(Before(update, "ForceGripLost(", "HasUnitState(UNIT_STATE_CASTING)"));
    std::string const live = Code(Block(azil, "bool GripLive("));
    CHECK(Has(live, "FindCurrentSpellBySpellId(SPELL_FORCE_GRIP)"));
    CHECK(Has(live, "returngrip&&grip->getState()!=SPELL_STATE_FINISHED;"));
    CHECK(TopLevelStatement(Code(Block(azil, "void Squeeze(")),
        "if(ForceGripTick(GripLive(),victim&&victim->IsAlive())==GripStep::Release){ReleaseGrip();return;}"));
    std::string const release = Block(azil, "void ReleaseGrip(");
    CHECK(Has(release, "RemoveAurasDueToSpell(SPELL_FORCE_GRIP_STUN"));
    CHECK(Has(release, "Cpp::MakeInterruptible(me, false)"));

    std::string const grip = Block(azil, "class spell_azil_force_grip");
    CHECK(Has(grip, "SPELL_FORCE_GRIP_STUN"));
    CHECK(!Has(grip, "GetHitUnit()->CastSpell"));
}

// The Seismic Shards rise and hover where they rose: none boards Azil (her vehicle is not in 3.3.5), and each launch
// takes the next one that rose, until none is left.
LEEROY_TEST(StonecoreBosses_ShardsNeverSeatOnAzil)
{
    CHECK(SeismicShardCount == 3u);
    CHECK(SeismicShardRise == 25.0f);
    CHECK(NextShard(0, 3) == std::optional<std::size_t>(0));
    CHECK(NextShard(2, 3) == std::optional<std::size_t>(2));
    CHECK(!NextShard(3, 3));
    CHECK(!NextShard(1, 1));
    CHECK(!NextShard(0, 0));

    std::string const azil = ReadStonecore("Azil.cpp");
    for (char const* vehicle : { "EnterVehicle", "ExitVehicle", "VehicleKit", "GetVehicle",
        "SPELL_EJECT_ALL_PASSENGERS", "68576", "SPELL_SEISMIC_SHARD_LAUNCH" })
        CHECK(!Has(azil, vehicle));
}

// Ozruk's Bouncer Spikes stand round him instead of riding him: one for each of his vehicle's eight seats, 3 yd off,
// following him, and gone before Shatter lands.
LEEROY_TEST(StonecoreBosses_SpikesGoneAtShatter)
{
    CHECK(BouncerSpikeCount == 8u);
    CHECK(BouncerSpikeDistance == 3.0f);
    auto const angles = BouncerSpikeAngles();
    for (std::size_t i = 0; i < BouncerSpikeCount; ++i)
        CHECK(std::abs(angles[i] - static_cast<float>(i) * 2.0f * 3.14159265f / BouncerSpikeCount) < 1e-5f);

    std::string const ozruk = ReadStonecore("Ozruk.cpp");
    CHECK(Before(ozruk, "summons.DespawnEntry(NPC_BOUNCER_SPIKE);", "DoCastSelf(SPELL_SHATTER);"));
    std::string const shield = Block(ozruk, "class spell_ozruk_elementium_spike_shield");
    CHECK(Has(shield, "BouncerSpikeAngles()"));
    CHECK(Has(shield, "MoveFollow("));
    for (char const* vehicle : { "EnterVehicle", "VehicleKit", "GetVehicle", "GetAvailableSeatCount" })
        CHECK(!Has(ozruk, vehicle));
}

// Slabhide can be brought to 1 health in the air but dies only on the ground.
LEEROY_TEST(StonecoreBosses_SlabhideNeverDiesInTheAir)
{
    CHECK_EQ(AirborneDamage(true, 100, 150), 99u);
    CHECK_EQ(AirborneDamage(true, 100, 100), 99u);
    CHECK_EQ(AirborneDamage(true, 100, 99), 99u);
    CHECK_EQ(AirborneDamage(true, 100, 20), 20u);
    CHECK_EQ(AirborneDamage(true, 1, 50), 0u);
    CHECK_EQ(AirborneDamage(false, 100, 150), 150u);

    CHECK(Has(Block(ReadStonecore("Slabhide.cpp"), "void DamageTaken("), "AirborneDamage("));
}

// An event that starts a cast leaves the boss's other due events queued until the cast ends, as Ozruk's loop does in
// CPP: run on, their casts would be refused and the events spent anyway (Azil's Energy Shield would move her to phase
// two without its shield).
LEEROY_TEST(StonecoreBosses_EventsWaitForACast)
{
    std::string const recheck = "if(me->HasUnitState(UNIT_STATE_CASTING))return;}";
    std::string runOn;
    for (char const* file : {"Corborus.cpp", "Slabhide.cpp", "Ozruk.cpp", "Azil.cpp"})
    {
        std::string const loop = Code(Block(ReadStonecore(file), "while (uint32 eventId = events.ExecuteEvent())"));
        if (loop.size() <= recheck.size() || loop.compare(loop.size() - recheck.size(), recheck.size(), recheck) != 0)
            runOn += std::string(runOn.empty() ? "" : " ") + file;
    }
    CHECK_EQ(runOn, std::string());
}

// Each hook a boss overrides still runs BossAI's, which drives its health-check events, as BRC's and ToT's bosses do.
// Slabhide's caps the hit first, so a health check sees the damage the hit really does.
LEEROY_TEST(StonecoreScripts_OverridesRunBossAI)
{
    std::string const azil = ReadStonecore("Azil.cpp");
    for (std::string const hook : {"OnSpellCast", "OnSpellFailed", "OnChannelFinished"})
        CHECK(Has(Code(Block(azil, "void " + hook + "(")), "{StonecoreBossAI::" + hook + "(spell);"));
    CHECK(Has(Code(Block(ReadStonecore("Ozruk.cpp"), "void DamageTaken(")),
        "{StonecoreBossAI::DamageTaken(attacker,damage,damagetype,damageSchoolMask);"));
    CHECK(Has(Code(Block(ReadStonecore("Slabhide.cpp"), "void DamageTaken(")),
        "{damage=AirborneDamage(_isFlying,me->GetHealth(),damage);"
        "StonecoreBossAI::DamageTaken(attacker,damage,damagetype,damageSchoolMask);}"));
}

// Corborus and Slabhide are the instance's summons: when they win they go for good, and only the instance brings them
// back (decision 10). The core's evade respawn would bring a second one beside the instance's.
LEEROY_TEST(StonecoreSource_SummonedBossesLeaveByUnsummon)
{
    std::pair<char const*, char const*> const summoned[] = {
        { "Corborus.cpp", "SetBossState(DATA_CORBORUS, FAIL)" }, { "Slabhide.cpp", "SetBossState(DATA_SLABHIDE, FAIL)" }
    };
    for (auto const& [file, fail] : summoned)
    {
        std::string const text = ReadStonecore(file);
        CHECK(!text.empty());
        CHECK(!Has(text, "DespawnAtEvade"));
        CHECK(!Has(text, "DespawnOnEvade"));
        std::string const evade = Block(text, "void EnterEvadeMode(");
        CHECK(Has(evade, "me->DespawnOrUnsummon();"));
        CHECK(Has(evade, fail));
    }

    // Ozruk and Azil stand in the rows: theirs is CPP's 30 seconds away. The shared base leaves it to each boss.
    for (char const* file : { "Ozruk.cpp", "Azil.cpp" })
        CHECK(Has(Block(ReadStonecore(file), "void EnterEvadeMode("), "Cpp::DespawnAtEvade(me);"));
    std::string const base = ReadStonecore("Boss.h");
    CHECK(!base.empty());
    CHECK(!Has(base, "DespawnAtEvade"));
    CHECK(!Has(base, "DespawnOrUnsummon"));
}

// Both come in from outside their room, and their home comes along before anybody can attack them. A creature's home
// says whose room it belongs to: with Corborus's still in his tunnel, 48 yards outside, dungeon-clear takes no fight in
// his room for one in a boss's room.
LEEROY_TEST(StonecoreSource_SummonedBossesAreAtHomeWhereTheyFight)
{
    std::string const corborus = Code(Block(ReadStonecore("Corborus.cpp"), "while (uint32 eventId"));
    std::string const facing = "caseEVENT_CORBORUS_FACE_PLAYERS:";
    std::string const moved = "me->SetHomePosition(CorborusRespawnPos);";
    CHECK(Before(corborus, facing, moved));
    CHECK(Before(corborus, moved, "me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);"));
    CHECK(Before(corborus, moved, "me->SetImmuneToPC(false);"));
    CHECK(Before(corborus, moved, "break;caseEVENT_DAMPENING_WAVE:"));

    std::string const slabhide = Code(Block(ReadStonecore("Slabhide.cpp"), "void MovementInform("));
    CHECK(Before(slabhide, "casePOINT_SLABHIDE_INTRO_LAND:", "me->SetHomePosition(SlabhideIntroLandPos);"));
    CHECK(Before(slabhide, "me->SetHomePosition(SlabhideIntroLandPos);", "me->SetReactState(REACT_AGGRESSIVE);"));
}

// The script names The Stonecore's rows give its creatures, triggers, spells and instance: our sources register each
// of them, and nothing else.
LEEROY_TEST(StonecoreScripts_RegisterEveryNameTheRowsUse)
{
    std::set<std::string> const rows = {
        "at_sc_corborus_intro", "at_sc_slabhide_intro", "at_sc_teleporter",
        "boss_corborus", "boss_high_priestess_azil", "boss_ozruk", "boss_slabhide",
        "instance_stonecore",
        "npc_azil_devout_follower", "npc_azil_gravity_well", "npc_azil_seismic_shard", "npc_rock_borer",
        "npc_sc_millhouse_manastorm", "npc_slabhide_lava_fissure", "npc_slabhide_stalactite_trigger",
        "spell_azil_force_grip", "spell_azil_gravity_well_damage", "spell_azil_gravity_well_damage_nearby",
        "spell_azil_gravity_well_pull", "spell_azil_summon_follower", "spell_azil_summon_wave_south",
        "spell_azil_summon_wave_west", "spell_corborus_crystal_barrage_targeting", "spell_force_of_earth",
        "spell_ozruk_elementium_spike_shield", "spell_sc_quake", "spell_sc_ring_wyrm_knockback",
        "spell_slabhide_stalactite", "spell_slabhide_stalactite_dest_relocation", "spell_slabhide_stalactite_summon",
    };

    // A registration names its script either as the type it registers or as a string handed to its base. Macro
    // definitions only name their parameters.
    std::regex const registered(R"re(Register\w*\(\s*(\w+)|Script\("(\w+)"\))re");
    std::set<std::string> found;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/Stonecore");
    CHECK(std::filesystem::is_directory(folder));
    if (std::filesystem::is_directory(folder))
        for (auto const& entry : std::filesystem::directory_iterator(folder))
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
LEEROY_TEST(StonecoreScripts_TheLoaderReachesEveryFile)
{
    auto const read = [](std::filesystem::path const& path)
    {
        std::ifstream file(path);
        return std::string{std::istreambuf_iterator<char>(file), {}};
    };

    std::string const loader = read(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    auto const body = loader.find("void Addmod_leeroyScripts()");
    CHECK(loader.find("void AddSC_leeroy_stonecore();") < body);
    CHECK(body != std::string::npos && loader.find("    AddSC_leeroy_stonecore();", body) != std::string::npos);

    std::regex const defined(R"re(^void (Register\w+)\(\)$)re");
    std::regex const called(R"re(^    Leeroy::Stonecore::(Register\w+)\(\);$)re");
    std::set<std::string> definitions, calls;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/Stonecore");
    if (std::filesystem::is_directory(folder))
        for (auto const& entry : std::filesystem::directory_iterator(folder))
        {
            std::string const text = read(entry.path());
            auto const entryPoint = text.find("void AddSC_leeroy_stonecore()\n{\n");
            std::istringstream lines(text);
            std::size_t offset = 0;
            for (std::string line; std::getline(lines, line); offset += line.size() + 1)
            {
                std::smatch match;
                if (std::regex_match(line, match, defined))
                    definitions.insert(match[1].str());
                else if (entryPoint != std::string::npos && offset > entryPoint
                    && std::regex_match(line, match, called))
                    calls.insert(match[1].str());
            }
        }
    CHECK_EQ(definitions.size(), std::size_t(6));
    CHECK(calls == definitions);
}

// The instance saves through the policy, so the save the tests round-trip is the one it writes; and the event's
// members are found by formation and spawn id, never by a guid list a restart empties.
LEEROY_TEST(StonecoreScripts_InstanceKeepsTheEventBySpawnId)
{
    std::string const instance = ReadStonecore("Instance.cpp");
    CHECK(Has(instance, "DeclareSave(*this)"));
    CHECK(Has(instance, "SaveEventIndex(*this, "));
    CHECK(Has(instance, "SavedEventIndex(*this)"));
    CHECK(Has(instance, "GetCreatureBySpawnIdStore()"));
    CHECK(Has(instance, "IsEventMember("));
    CHECK(Has(instance, "EventMemberStaysDown("));
    CHECK(Has(instance, "DespawnOrUnsummon(EventDespawnDelay, EventDespawnRespawn)"));
    CHECK(!Has(instance, "_millhouseTrashGUIDs"));
    CHECK(!Has(instance, "_millhouseLastGroupGUIDs"));

    // Recreated after a restart, a member that stays down neither fights nor can be picked before it goes.
    std::string const down = Code(Block(instance, "if (EventMemberStaysDown(Index()))"));
    std::string const despawn = "creature->DespawnOrUnsummon(EventDespawnDelay,EventDespawnRespawn);";
    CHECK(TopLevelStatement(down, despawn));
    for (std::string const call : {"creature->SetReactState(REACT_PASSIVE);", "creature->SetImmuneToAll(true);",
                                   "creature->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);"})
    {
        CHECK(TopLevelStatement(down, call));
        CHECK(Before(down, call, despawn));
    }

    // One boss after a restart during the respawn: each summon asks the policy whether, and where, and no other code
    // summons a boss.
    std::string const summon = Code(Block(instance, "void SummonIfAbsent("));
    CHECK(TopLevelStatement(summon, "if(!SummonBoss(GetBossState(boss)==DONE,GetCreature(boss)!=nullptr))return;"));
    CHECK(Before(summon, "SummonBoss(", "SummonCreature("));
    CHECK(Has(summon, "BossSpot(Index(),EventIndex::CorborusIntro)==Spot::Respawn"
                      "?CorborusRespawnPos:CorborusSpawnPos"));
    CHECK(Has(summon, "BossSpot(Index(),EventIndex::SlabhideIntro)==Spot::Respawn"
                      "?SlabhideRespawnPos:SlabhideSpawnPos"));
    std::size_t summons = 0;
    for (std::size_t at = instance.find("SummonCreature(BOSS_"); at != std::string::npos;
         at = instance.find("SummonCreature(BOSS_", at + 1))
        ++summons;
    CHECK_EQ(summons, std::size_t(2));

    // The two formation ids the policy knows are the ones the header pins for the rows.
    std::string const header = ReadStonecore("Stonecore.h");
    CHECK(Has(header, "CREATURE_FORMATION_MILLHOUSE_EVENT_TRASH = 5403002"));
    CHECK(Has(header, "CREATURE_FORMATION_MILLHOUSE_EVENT_LAST_GROUP = 5403075"));
}
