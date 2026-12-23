// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyStonecorePolicy.h"
#include "TestHarness.h"

#include <algorithm>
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

    // The instance takes them off everyone as a fight ends, whichever way it ends.
    std::string const instance = ReadStonecore("Instance.cpp");
    CHECK(Has(instance, "PlayerAuras(type)"));
    CHECK(Has(instance, "DoRemoveAurasDueToSpellOnPlayers(aura)"));
}

// Force Grip holds its victim only while Azil channels it: each squeeze checks the channel and the victim, and every
// way the channel ends (an interrupt, its full time) lets the victim go and makes her uninterruptible again. The stun
// is hers on the victim; the victim never casts at her, which is how CPP seats it on her.
LEEROY_TEST(StonecoreBosses_ForceGripEndsWithItsChannel)
{
    CHECK(ForceGripTick(true, true) == GripStep::Squeeze);
    CHECK(ForceGripTick(false, true) == GripStep::Release);
    CHECK(ForceGripTick(true, false) == GripStep::Release);
    CHECK(ForceGripTick(false, false) == GripStep::Release);
    CHECK(ForceGripSqueezeEvery == std::chrono::milliseconds(1200));

    std::string const azil = ReadStonecore("Azil.cpp");
    CHECK(Has(Block(azil, "void OnSpellFailed("), "ReleaseGrip("));
    CHECK(Has(Block(azil, "void OnChannelFinished("), "ReleaseGrip("));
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

    // The two formation ids the policy knows are the ones the header pins for the rows.
    std::string const header = ReadStonecore("Stonecore.h");
    CHECK(Has(header, "CREATURE_FORMATION_MILLHOUSE_EVENT_TRASH = 5403002"));
    CHECK(Has(header, "CREATURE_FORMATION_MILLHOUSE_EVENT_LAST_GROUP = 5403075"));
}
