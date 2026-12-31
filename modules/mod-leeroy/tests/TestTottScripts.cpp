// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <filesystem>
#include <fstream>
#include <iterator>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace
{
std::string ReadTott(char const* file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides/") + file);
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

// What `text` does in a switch's `case label:`, up to its break; empty when there is no such case.
std::string Case(std::string const& text, std::string const& label)
{
    std::size_t const at = text.find("case " + label + ":");
    return at == std::string::npos ? std::string() : text.substr(at, text.find("break;", at) - at);
}

std::size_t Count(std::string const& text, std::string const& what)
{
    std::size_t count = 0;
    for (std::size_t at = text.find(what); at != std::string::npos; at = text.find(what, at + what.size()))
        ++count;
    return count;
}

// Whether `first` comes before `then` in `text`, both being there.
bool Before(std::string const& text, std::string const& first, std::string const& then)
{
    std::size_t const a = text.find(first);
    std::size_t const b = text.find(then);
    return a != std::string::npos && b != std::string::npos && a < b;
}
}

// The script names Throne of the Tides' rows give its creatures, objects, triggers, spells and instance: our sources
// register each of them, and nothing else.
LEEROY_TEST(TottScripts_RegisterEveryNameTheRowsUse)
{
    std::set<std::string> const rows = {
        "at_tott_commander_ulthok_summon", "at_tott_first_invader_event", "at_tott_lady_nazjar_gauntlet",
        "at_tott_neptulon_intro", "at_tott_tentacle_knockback",
        "boss_commander_ulthok", "boss_lady_nazjar", "boss_mindbender_ghursha", "boss_ozumat",
        "go_tott_defense_system",
        "instance_throne_of_the_tides",
        "npc_nazjar_nazjar_honor_guard", "npc_nazjar_nazjar_tempest_witch", "npc_ozumat_neptulon",
        "npc_ozumat_unyielding_behemoth", "npc_ozumat_vicious_mindlasher", "npc_tott_erunak_stonespeaker",
        "npc_tott_lady_nazjar",
        "spell_ozumat_blight_of_ozumat", "spell_ozumat_blight_puddle", "spell_ozumat_charge_to_window",
        "spell_ozumat_jump_to_ground", "spell_ozumat_purify", "spell_ozumat_shadow_blast",
        "spell_ozumat_shadow_blast_missile",
        "spell_tott_shock_defense", "spell_tott_shock_defense_script", "spell_tott_trigger_murloc",
        "spell_tott_ulthok_intro_visual_impact", "spell_ulthok_dark_fissure",
    };

    // A registration names its script either as the type it registers or as a string handed to its base. Macro
    // definitions only name their parameters.
    std::regex const registered(R"re(Register\w*\(\s*(\w+)|Script\("(\w+)"\))re");
    std::set<std::string> found;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides");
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
LEEROY_TEST(TottScripts_TheLoaderReachesEveryFile)
{
    auto const read = [](std::filesystem::path const& path)
    {
        std::ifstream file(path);
        return std::string{std::istreambuf_iterator<char>(file), {}};
    };

    std::string const loader = read(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    auto const body = loader.find("void Addmod_leeroyScripts()");
    CHECK(loader.find("void AddSC_leeroy_throne_of_the_tides();") < body);
    CHECK(body != std::string::npos && loader.find("    AddSC_leeroy_throne_of_the_tides();", body) != std::string::npos);

    std::regex const defined(R"re(^void (Register\w+)\(\)$)re");
    std::regex const called(R"re(^    Leeroy::Tott::(Register\w+)\(\);$)re");
    std::set<std::string> definitions, calls;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides");
    for (auto const& entry : std::filesystem::directory_iterator(folder))
    {
        std::string const text = read(entry.path());
        auto const entryPoint = text.find("void AddSC_leeroy_throne_of_the_tides()\n{\n");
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

// TDB keeps Ghur'sha out of combat (CREATURE_FLAG_EXTRA_CANNOT_ENTER_COMBAT) for the hidden phase: his release must
// lift that before it puts him in combat, or he never fights.
LEEROY_TEST(TottScripts_GhurshaFightsOnceReleased)
{
    std::string const ghursha = Block(ReadTott("ErunakGhursha.cpp"), "struct boss_mindbender_ghursha");
    std::string const release = Block(ghursha, "void DoAction(int32 action) override");
    CHECK(Before(release, "me->SetIsCombatDisallowed(false);", "DoZoneInCombat();"));
}

// Earth Shards cast at the players around them, which no stalker immune to players may (Unit::_IsValidAttackTarget).
LEEROY_TEST(TottScripts_EarthShardsCanHitPlayers)
{
    std::string const shards = Block(ReadTott("ErunakGhursha.cpp"), "void EarthShards(Unit* target)");
    CHECK(shards.find("SummonCreature(NPC_WORLD_TRIGGER_NOT_IMMUNE_PC,") != std::string::npos);
    CHECK(shards.find("SummonCreature(NPC_WORLD_TRIGGER,") == std::string::npos);
}

// Neptulon can be fought, so Ozumat's adds go for him; Ozumat keeps TDB's flag and never fights, as in CPP.
LEEROY_TEST(TottScripts_NeptulonCanBeFoughtOzumatCannot)
{
    std::string const text = ReadTott("Ozumat.cpp");
    std::string const neptulon = Block(Block(text, "struct npc_ozumat_neptulonAI"), "void Reset() override");
    CHECK(neptulon.find("me->SetIsCombatDisallowed(false);") != std::string::npos);
    std::string const ozumat = Block(text, "struct boss_ozumat");
    CHECK(!ozumat.empty());
    CHECK(ozumat.find("DoZoneInCombat") == std::string::npos);
    CHECK(ozumat.find("SetIsCombatDisallowed") == std::string::npos);
}

// The sappers and Ozumat are never in combat, and the core gives a creature out of combat a third of its health every
// two seconds, more than any party deals. Neptulon, who summons them, turns that off.
LEEROY_TEST(TottScripts_SappersAndOzumatDoNotRegenerate)
{
    std::string const neptulon = Block(ReadTott("Ozumat.cpp"), "struct npc_ozumat_neptulonAI");
    std::string const summoned = Block(neptulon, "void JustSummoned(Creature* summon) override");
    // The whole line at the case's own indentation: in no comment, condition or event. And nothing sets it back.
    std::string const off = "\n                summon->SetRegeneratingHealth(false);\n";
    CHECK(Case(summoned, "NPC_FACELESS_SAPPER").find(off) != std::string::npos);
    CHECK(Case(summoned, "BOSS_OZUMAT").find(off) != std::string::npos);
    CHECK_EQ(Count(ReadTott("Ozumat.cpp"), "SetRegeneratingHealth("), std::size_t(2));
}

// A member raised after Tidal Surge gets it too, within half a second, for as long as the fight lasts.
LEEROY_TEST(TottScripts_TidalSurgeReachesWhoeverLacksIt)
{
    std::string const neptulon = Block(ReadTott("Ozumat.cpp"), "struct npc_ozumat_neptulonAI");
    std::string const update = Block(neptulon, "void UpdateAI(uint32 diff) override");
    CHECK(Case(update, "EVENT_TIDAL_SURGE_2").find("_events.ScheduleEvent(EVENT_RENEW_TIDAL_SURGE, 500ms);")
        != std::string::npos);
    CHECK(Before(Case(update, "EVENT_RENEW_TIDAL_SURGE"), "RenewTidalSurge();", "_events.Repeat(500ms);"));
    CHECK(Block(neptulon, "void RenewTidalSurge()").find(
        "\n            if (!player->IsAlive() || player->HasAura(SPELL_TIDAL_SURGE_2))\n                return;\n"
        "\n            player->CastSpell(player, SPELL_TIDAL_SURGE_2, true);\n") != std::string::npos);
    // The last blow and a failure both stop it, or it would give back what they took off.
    CHECK(Case(Block(neptulon, "void DoAction(int32 action) override"), "ACTION_COMPLETE_ENCOUNTER")
        .find("_events.Reset();") != std::string::npos);
    CHECK(Block(neptulon, "void Fail()").find("_events.Reset();") != std::string::npos);
}

// Each pulse of a phase 2 Blight asks the rule about every member it reaches, by the mark they have and how long ago it
// was last fed. A mark that is taken over keeps its stacks and its next tick.
LEEROY_TEST(TottScripts_BlightsShareOneMark)
{
    std::string const spell = Block(ReadTott("Ozumat.cpp"), "class spell_ozumat_blight_puddle : public SpellScript");
    std::string const ask = Block(spell, "BlightPulse PulseOn(Unit* target)");
    CHECK(ask.find("target->GetAura(SPELL_BLIGHT_PUDDLE_1)") != std::string::npos);
    CHECK(ask.find("mark->GetCasterGUID() == GetCaster()->GetGUID()") != std::string::npos);
    CHECK(ask.find("mark->GetMaxDuration() - mark->GetDuration()") != std::string::npos);
    CHECK(Block(spell, "void FilterTargets(std::list<WorldObject*>& targets)").find("BlightPulse::LeavesOut")
        != std::string::npos);

    std::string const before = Block(spell, "void Remember(SpellMissInfo /*missInfo*/)");
    CHECK(Before(before, "_stacks = 0;", "BlightPulse::TakesOver"));
    CHECK(Before(before, "BlightPulse::TakesOver", "_stacks = mark->GetStackAmount();"));
    CHECK(before.find("_timer = mark->GetEffect(EFFECT_0)->GetPeriodicTimer();") != std::string::npos);

    std::string const after = Block(spell, "void Carry()");
    CHECK(Before(after, "mark->ModStackAmount(_stacks);", "mark->GetEffect(EFFECT_0)->SetPeriodicTimer(_timer);"));

    std::string const hooks = Block(spell, "void Register() override");
    for (char const* hook : { "OnObjectAreaTargetSelect += ", "EFFECT_0,\n            TARGET_UNIT_SRC_AREA_ENEMY);",
        "BeforeHit += BeforeSpellHitFn(spell_ozumat_blight_puddle::Remember);",
        "AfterHit += SpellHitFn(spell_ozumat_blight_puddle::Carry);" })
        CHECK(hooks.find(hook) != std::string::npos);
}

// A renewal that gives it to somebody says so: with the whole party in the log half a second after Neptulon's cast,
// that cast reached nobody.
LEEROY_TEST(TottScripts_TidalSurgeRenewalsAreLogged)
{
    std::string const neptulon = Block(ReadTott("Ozumat.cpp"), "struct npc_ozumat_neptulonAI");
    CHECK(Before(Block(neptulon, "void RenewTidalSurge()"),
        "\n            player->CastSpell(player, SPELL_TIDAL_SURGE_2, true);\n",
        "\n            if (player->HasAura(SPELL_TIDAL_SURGE_2))\n                LOG_INFO(\"module.leeroy\", "
        "\"tott_surge_renewed player={}\", player->GetGUID().GetCounter());\n"));
}

// A member who has Tidal Surge is not given it again: beside its declaration, the file names it in the one cast on the
// whole party, in the check for who lacks it, in the cast behind that check and in the look at what that cast gave.
LEEROY_TEST(TottScripts_TidalSurgeIsNotGivenTwice)
{
    std::string const text = ReadTott("Ozumat.cpp");
    CHECK_EQ(Count(text, "SPELL_TIDAL_SURGE_2"), std::size_t(5));
    CHECK_EQ(Count(text, "DoCastSpellOnPlayers(SPELL_TIDAL_SURGE_2);"), std::size_t(1));
    std::string const renew = Block(Block(text, "struct npc_ozumat_neptulonAI"), "void RenewTidalSurge()");
    CHECK_EQ(Count(renew, "|| player->HasAura(SPELL_TIDAL_SURGE_2))\n                return;"), std::size_t(1));
    CHECK_EQ(Count(renew, "CastSpell("), std::size_t(1));
}

// Nor is anyone given it before Neptulon has cast it on the party: only that cast starts the renewal, and nothing else
// runs it.
LEEROY_TEST(TottScripts_TidalSurgeIsRenewedOnlyOnceCast)
{
    std::string const text = ReadTott("Ozumat.cpp");
    std::string const neptulon = Block(text, "struct npc_ozumat_neptulonAI");
    std::string const update = Block(neptulon, "void UpdateAI(uint32 diff) override");
    CHECK(Before(Case(update, "EVENT_TIDAL_SURGE_2"),
        "\n                    _instance->DoCastSpellOnPlayers(SPELL_TIDAL_SURGE_2);\n",
        "\n                    _events.ScheduleEvent(EVENT_RENEW_TIDAL_SURGE, 500ms);\n"));
    CHECK_EQ(Count(text, "ScheduleEvent(EVENT_RENEW_TIDAL_SURGE,"), std::size_t(1));
    CHECK_EQ(Count(text, "RenewTidalSurge();"), std::size_t(1));
    CHECK(Case(update, "EVENT_RENEW_TIDAL_SURGE").find("RenewTidalSurge();") != std::string::npos);
}

// The blow that beats Ozumat frees the players at once, not at DONE three seconds on.
LEEROY_TEST(TottScripts_OzumatsLastBlowFreesEveryone)
{
    std::string const hit = Block(Block(ReadTott("Ozumat.cpp"), "struct boss_ozumat"), "void DamageTaken(");
    std::size_t const beaten = hit.find("_beaten = true;");
    CHECK(beaten != std::string::npos);
    std::string const branch = hit.substr(beaten == std::string::npos ? hit.size() : beaten);
    CHECK(Before(branch, "PlayerAuras(DATA_OZUMAT)", "EVENT_COMPLETE_ENCOUNTER"));
    CHECK(branch.find("DoRemoveAurasDueToSpellOnPlayers(") != std::string::npos);
}

// Enslave's strength is a savable aura: a player who comes in or goes out takes neither it nor the charm along,
// unless they come in as the one Ghur'sha holds right now.
LEEROY_TEST(TottScripts_EnslaveStaysInTheFight)
{
    std::string const instance = ReadTott("Instance.cpp");
    std::string const enter = Block(instance, "void OnPlayerEnter(Player* player) override");
    std::string const leave = Block(instance, "void OnPlayerLeave(Player* player) override");
    CHECK(enter.find("EnslaveAuras()") != std::string::npos);
    CHECK(enter.find("GetGUID(DATA_GHURSHA_ENSLAVED)") != std::string::npos);
    CHECK(leave.find("EnslaveAuras()") != std::string::npos);
    std::string const ghursha = Block(ReadTott("ErunakGhursha.cpp"), "struct boss_mindbender_ghursha");
    std::string const held = Block(ghursha, "ObjectGuid GetGUID(int32 type) const override");
    CHECK(held.find("DATA_GHURSHA_ENSLAVED") != std::string::npos);
    CHECK(held.find("_enslaved") != std::string::npos);
}

// The charm ends on time whether or not Ghur'sha has a victim this update.
LEEROY_TEST(TottScripts_EnslaveEndsWithoutAVictim)
{
    std::string const ghursha = Block(ReadTott("ErunakGhursha.cpp"), "struct boss_mindbender_ghursha");
    std::string const update = Block(ghursha, "void UpdateAI(uint32 diff) override");
    CHECK(Before(update, "if (!_released)", "WatchEnslaved(diff);"));
    CHECK(Before(update, "WatchEnslaved(diff);", "UpdateVictim()"));
}

// The log says why each Enslave ended and what health it left, read before the auras that carry it come off.
LEEROY_TEST(TottScripts_EnslaveEndSaysWhy)
{
    std::string const ghursha = Block(ReadTott("ErunakGhursha.cpp"), "struct boss_mindbender_ghursha");
    CHECK(Block(ghursha, "void EnterEvadeMode(EvadeReason why) override").find("FreeEnslaved(EnslaveEnd::Reset);")
        != std::string::npos);
    CHECK(Block(ghursha, "void JustDied(Unit* killer) override").find("FreeEnslaved(EnslaveEnd::GhurshaDead);")
        != std::string::npos);
    CHECK(Block(ghursha, "void WatchEnslaved(uint32 diff)").find("EnslaveEndOf(_enslavedMs, ") != std::string::npos);
    std::string const freed = Block(ghursha, "void FreeEnslaved(EnslaveEnd why)");
    CHECK(Before(freed, "HeldMember()", "RemoveAurasDueToSpell(SPELL_ENSLAVE_BUFF)"));
    CHECK(freed.find("EnslaveEndLine(") != std::string::npos);
    std::string const held = Block(ghursha, "Held HeldMember() const");
    CHECK(held.find("player->GetHealthPct()") != std::string::npos);
    // The core leaves a priest in Spirit of Redemption alive, without the charm: dead, not freed some other way.
    CHECK(held.find(".alive = player->IsAlive() && !player->HasSpiritOfRedemptionAura(),") != std::string::npos);
}

// A member taken below half health goes free at once and nobody broke them free: the start line has the health to tell.
LEEROY_TEST(TottScripts_EnslaveStartSaysTheHealth)
{
    std::string const ghursha = Block(ReadTott("ErunakGhursha.cpp"), "struct boss_mindbender_ghursha");
    std::string const enslave = Block(ghursha, "void Enslave(Player* target)");
    CHECK(Before(enslave, "float const healthPct = target->GetHealthPct();", "DoCast(target, SPELL_ENSLAVE, true);"));
    CHECK(Before(enslave, "DoCast(target, SPELL_ENSLAVE, true);",
        "EnslaveLine(target->GetGUID().GetCounter(), healthPct)"));
}

// The instance saves through the policy's helpers, which TottPolicy_SaveDataRoundTrips round-trips, and reads every
// part of the layout it restarts with.
LEEROY_TEST(TottScripts_InstanceSavesThroughThePolicy)
{
    std::string const instance = ReadTott("Instance.cpp");
    std::string const made = Block(instance, "explicit instance_throne_of_the_tides(Map* map) : InstanceScript(map)");
    CHECK(made.find("DeclareSave(*this);") != std::string::npos);
    CHECK(instance.find("GetPersistentData(") == std::string::npos);
    CHECK(instance.find("StorePersistentData(") == std::string::npos);
    CHECK(instance.find("SetPersistentDataCount(") == std::string::npos);
    for (char const* part : { ".defenseUsable", ".corridorOpen", ".coralBroken", ".ulthokAtHome", ".wingSpawned",
        ".doorFourOpen" })
        CHECK(instance.find(part) != std::string::npos);
    std::string const load = Block(instance, "void Load(char const* data) override");
    CHECK(Before(load, "wingSpawned", "SpawnGroupDespawn(SpawnGroupOzumatWing)"));
}

// An object's despawn lasts as long as its spawn row says, 2 h in our rows; then the core shows it again where it was,
// and OnGameObjectCreate never hears of it. So the tentacles the defense system removes and the coral Ulthok breaks
// go for good, at the moment itself and after a restart.
LEEROY_TEST(TottScripts_WhatIsClearedStaysAway)
{
    std::string const instance = ReadTott("Instance.cpp");
    std::string const create = Block(instance, "void OnGameObjectCreate(GameObject* go) override");
    for (char const* gone : { "GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_1", "GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_2",
        "GO_DOODAD_ABYSSAL_CORAL_CHUNK_CEILING" })
        CHECK(Case(create, gone).find("go->DespawnOrUnsummon(0ms, Seconds(YEAR));") != std::string::npos);
    CHECK_EQ(Count(create, "DespawnOrUnsummon("), std::size_t(2));

    std::string const defense = Block(instance, "void ActivateDefenseSystem()");
    std::vector<std::string> const leave = {
        "GetGameObject(DATA_LEVIATHAN_TENTACLE_1))\n            tentacle->DespawnOrUnsummon(20s, Seconds(YEAR));",
        "GetGameObject(DATA_LEVIATHAN_TENTACLE_2))\n            tentacle->DespawnOrUnsummon(15s, Seconds(YEAR));" };
    for (std::string const& part : leave)
        CHECK(defense.find(part) != std::string::npos);
    CHECK_EQ(Count(defense, "DespawnOrUnsummon("), std::size_t(2));

    CHECK(instance.find("coral->DespawnOrUnsummon(800ms, Seconds(YEAR));") != std::string::npos);
    CHECK_EQ(Count(instance, "coral->DespawnOrUnsummon("), std::size_t(1));

    // Nothing brings one back: no respawn at all, and the only times set are those of the sentries' wing.
    CHECK_EQ(Count(instance, "Respawn("), std::size_t(0));
    std::string const wing = Block(instance, "void SentryKilled()");
    for (char const* time : { "RespawnTime(", "RespawnDelay(" })
        CHECK_EQ(Count(instance, time), Count(wing, time));
}

// The login hook takes Enslave's auras off a player who logs in outside the dungeon, and Ghur'sha's file registers it.
LEEROY_TEST(TottScripts_EnslaveGoesAtALoginElsewhere)
{
    std::string const text = ReadTott("ErunakGhursha.cpp");
    std::string const hook = Block(text, "class TottEnslaveLoginScript : public PlayerScript");
    CHECK(hook.find("PLAYERHOOK_ON_LOGIN") != std::string::npos);
    std::string const login = Block(hook, "void OnPlayerLogin(Player* player) override");
    CHECK(Before(login, "if (!EnslaveLeftTheFight(player->GetMapId()))", "EnslaveAuras()"));
    CHECK(login.find("player->RemoveAurasDueToSpell(") != std::string::npos);
    CHECK(Block(text, "void RegisterErunakGhursha()").find("new TottEnslaveLoginScript();") != std::string::npos);
}
