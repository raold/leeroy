// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroySbPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <cctype>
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
#include <vector>

using namespace Leeroy::Sb;

namespace
{
std::string ReadPath(std::filesystem::path const& path)
{
    std::ifstream in(path);
    return std::string{std::istreambuf_iterator<char>(in), {}};
}

std::string ReadSb(std::string const& file)
{
    return ReadPath(std::string(LEEROY_SOURCE "/Dungeons/StormstoutBrewery/") + file);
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

std::size_t Count(std::string const& text, std::string const& part)
{
    std::size_t count = 0;
    for (std::size_t at = text.find(part); at != std::string::npos; at = text.find(part, at + part.size()))
        ++count;
    return count;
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

// `text` without its comments and string literals, lines kept, so a check can look for words in the code alone.
std::string Words(std::string text)
{
    for (std::size_t at = text.find("/*"); at != std::string::npos; at = text.find("/*", at))
    {
        std::size_t const end = text.find("*/", at + 2);
        text.erase(at, end == std::string::npos ? std::string::npos : end + 2 - at);
    }

    std::string out;
    std::regex const comment(R"re(//.*)re");
    std::regex const literal(R"re("(?:[^"\\]|\\.)*")re");
    std::istringstream lines(text);
    for (std::string line; std::getline(lines, line);)
        out += std::regex_replace(std::regex_replace(line, literal, "\"\""), comment, "") + "\n";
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
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/StormstoutBrewery");
    if (std::filesystem::is_directory(folder))
        for (auto const& entry : std::filesystem::directory_iterator(folder))
            files.push_back(entry.path());
    std::sort(files.begin(), files.end());
    return files;
}

// The `NAME = value` constants a file gives, by name.
std::map<std::string, std::uint32_t> Constants(std::string const& text)
{
    std::map<std::string, std::uint32_t> ids;
    std::regex const value(R"re(\b([A-Z][A-Z0-9_]+)\s*=\s*(\d+)\b)re");
    for (std::sregex_iterator it(text.begin(), text.end(), value), end; it != end; ++it)
        ids[(*it)[1].str()] = static_cast<std::uint32_t>(std::stoul((*it)[2].str()));
    return ids;
}

// The numbers a braced list after `head` holds.
std::vector<std::uint32_t> Numbers(std::string const& text, std::string const& head)
{
    std::vector<std::uint32_t> numbers;
    std::string const list = Block(text, head);
    std::regex const number(R"re(\b\d+\b)re");
    for (std::sregex_iterator it(list.begin(), list.end(), number), end; it != end; ++it)
        numbers.push_back(static_cast<std::uint32_t>(std::stoul(it->str())));
    return numbers;
}
}

// Review lessons from VP and GB: the instance refuses a save the policy refuses, before the core reads it, and the core
// loads every other one. It saves with the policy's header, boss count and persistent slots, and only through the
// policy's setters, so the save and the tests cannot drift apart.
LEEROY_TEST(SbScripts_SaveRefusedBeforeTheCore)
{
    std::string const instance = ReadSb("Instance.cpp");
    CHECK(!instance.empty());

    std::string const made = Code(Block(instance, "explicit instance_stormstout_brewery(Map* map)"));
    CHECK(Has(made, "SetHeaders(SaveHeader);SetBossNumber(ENCOUNTER_COUNT);"));
    CHECK(Has(made, "DeclareSave(*this);"));
    CHECK(Has(made, "LoadDoorData(doorData);"));

    std::string const load = Code(Block(instance, "void Load(char const* data) override"));
    std::string const refuse = "if(!data||!ParseSave(data)){";
    std::string const fail = "OUT_LOAD_INST_DATA_FAIL;return;}";
    CHECK(TopLevelStatement(load, refuse));
    CHECK(Has(load, "\"sb_saverefusedcode={}\""));
    CHECK(Before(load, refuse, fail));
    CHECK(Before(load, fail, "InstanceScript::Load(data);"));

    std::string const code = Code(instance);
    for (char const* raw : { "GetPersistentData(", "StorePersistentData(", "SetPersistentDataCount(", "GetSaveData(" })
        CHECK(!Has(code, raw));
    CHECK(Has(code, "SaveHozenSlain(*this,"));
    CHECK(Has(code, "SaveGaoWaves(*this,"));
    CHECK(Has(code, "SaveHoptallusIntro(*this);"));
}

// Gate audit, sb-1: GetData answers from the save, where the core's own answers 0 to everything, and a load says what
// it brought back through the same answers.
LEEROY_TEST(SbScripts_InstanceTellsItsCounts)
{
    std::string const instance = ReadSb("Instance.cpp");
    CHECK(Has(Code(Block(instance, "uint32 GetData(uint32 type) const override")), "returnSavedData(*this,type);"));
    CHECK(Before(Code(Block(instance, "void Load(char const* data) override")), "InstanceScript::Load(data);",
        "\"sb_restoredslain={}waves={}intro={}\",GetData(DATA_HOZEN_SLAIN),GetData(DATA_GAO_WAVES),"
        "GetData(DATA_HOPTALLUS_INTRO));"));
}

// The PM's rule: no SaveString or LoadString pair that only the tests call, and nothing named LoadString (windows.h
// defines it, trap 6).
LEEROY_TEST(SbSource_NoSaveStringPair)
{
    std::vector<std::filesystem::path> files = FolderFiles();
    CHECK(!files.empty());
    files.push_back(LEEROY_SOURCE "/Lib/LeeroySbPolicy.h");
    files.push_back(LEEROY_SOURCE "/Lib/LeeroySbPolicy.cpp");
    for (std::filesystem::path const& path : files)
    {
        std::string const text = ReadPath(path);
        CHECK(!text.empty());
        CHECK(!Has(text, "SaveString"));
        CHECK(!Has(text, "LoadString"));
    }
}

// Build trap 6 and the plan's global rule: no identifier windows.h defines as a macro, in the folder or the policy.
// min and max are called in parentheses, (std::min)(a, b), so the macros cannot expand.
LEEROY_TEST(SbSource_NoWindowsMacroNames)
{
    std::vector<std::filesystem::path> files = FolderFiles();
    CHECK_EQ(files.size(), std::size_t(7));
    files.push_back(LEEROY_SOURCE "/Lib/LeeroySbPolicy.h");
    files.push_back(LEEROY_SOURCE "/Lib/LeeroySbPolicy.cpp");

    std::regex const macro(R"re(\b(near|far|small|IN|OUT|OPTIONAL|ERROR|DELETE|interface|LoadString|min|max)\b)re");
    std::string found;
    for (std::filesystem::path const& path : files)
    {
        std::string code = Words(ReadPath(path));
        for (char const* call : { "(std::min)", "(std::max)" })
            for (std::size_t at = code.find(call); at != std::string::npos; at = code.find(call))
                code.erase(at, std::string(call).size());
        for (std::sregex_iterator it(code.begin(), code.end(), macro), end; it != end; ++it)
            found += path.filename().string() + ":" + it->str() + " ";
    }
    CHECK_EQ(found, std::string());
}

// Decision 9 (r2: m11): the instance loads each boss's room right after SetBossNumber, since BossAI's constructor keeps
// the boundary's address. Each room is the policy's region: its shape and its height.
LEEROY_TEST(SbScripts_BossesLoadBoundaries)
{
    std::string const instance = ReadSb("Instance.cpp");
    std::string const made = Code(Block(instance, "explicit instance_stormstout_brewery(Map* map)"));
    CHECK(Has(made, "SetBossNumber(ENCOUNTER_COUNT);LoadBossBoundaries(boundaries);"));

    std::string const data = Code(Block(instance, "BossBoundaryData const boundaries ="));
    CHECK_EQ(Count(data, "{DATA_"), std::size_t(6));
    for (char const* room : { "{DATA_OOK_OOK,RoomShape(kOokBoundary)}", "{DATA_OOK_OOK,RoomHeight(kOokBoundary)}",
        "{DATA_HOPTALLUS,RoomShape(kHoptallusBoundary)}", "{DATA_HOPTALLUS,RoomHeight(kHoptallusBoundary)}",
        "{DATA_YAN_ZHU,RoomShape(kYanZhuBoundary)}", "{DATA_YAN_ZHU,RoomHeight(kYanZhuBoundary)}" })
        CHECK(Has(data, room));

    // A box is the core's RectangleBoundary (south x, north x, east y, west y: the low and high x, then y), a cylinder
    // its CircleBoundary, which measures in 2D; the height is a ZRangeBoundary.
    std::string const header = ReadSb("StormstoutBrewery.h");
    std::string const shape = Code(Block(header, "inline AreaBoundary const* RoomShape(Region const& region)"));
    CHECK(Has(shape, "if(region.shape==Shape::Cylinder)returnnewCircleBoundary(Position(region.x0,region.y0),"
        "region.x1);"));
    CHECK(Has(shape, "returnnewRectangleBoundary(region.x0,region.x1,region.y0,region.y1);"));
    std::string const height = Code(Block(header, "inline AreaBoundary const* RoomHeight(Region const& region)"));
    CHECK(Has(height, "returnnewZRangeBoundary(region.minZ,region.maxZ);"));
}

// Decision 9 (r2: m10): a hostile, attackable summon goes through BossAI's own JustSummoned, so the stock pull still
// runs on it, then opens on the nearest living member in the room; a passive one is only registered. Every evade
// despawns the summons, then the boss leaves by Cpp::DespawnAtEvade, as BRC's CavernsBossAI.
LEEROY_TEST(SbSource_SummonsGoWithTheirBoss)
{
    std::string const base = Block(ReadSb("Boss.h"), "struct SbBossAI : public BossAI");
    CHECK(!base.empty());

    std::string const summoned = Code(Block(base, "void JustSummoned(Creature* summon) override"));
    CHECK(Has(summoned, "BossAI::JustSummoned(summon);"));
    CHECK(Has(summoned, "summons.Summon(summon);"));
    CHECK(Before(summoned, "BossAI::JustSummoned(summon);", "AddThreat("));

    std::string const evade = Code(Block(base, "void EnterEvadeMode(EvadeReason"));
    CHECK(Before(evade, "summons.DespawnAll();", "Cpp::DespawnAtEvade(me);"));
    CHECK(!Has(base, "UnSummon"));
    CHECK(!Has(base, "me->DespawnOrUnsummon("));
}

// Decision 9 (r2: N1): while engaged, a poll each second counts the living, non-GM players who aren't spirits inside
// the boss's boundary; five empty polls in a row (RoomEmptyNext) log `sb_room_empty boss=<id>` and evade. BossAI's
// engage runs as it is. The polls come from every update, before BossAI's own: its scheduler stands still while he
// casts (review of #758, M2). An update that made him evade ends there.
LEEROY_TEST(SbSource_RoomWatchEvades)
{
    std::string const base = Block(ReadSb("Boss.h"), "struct SbBossAI : public BossAI");
    std::string const engaged = Code(Block(base, "void JustEngagedWith(Unit* who) override"));
    CHECK(Before(engaged, "BossAI::JustEngagedWith(who);", "room=RoomWatch{};"));

    std::string const update = Code(Block(base, "void UpdateAI(uint32 diff) override"));
    CHECK(Before(update, "if(me->IsEngaged()&&RoomPollDue(room,diff)&&!WatchRoom())return;",
        "BossAI::UpdateAI(diff);"));
    CHECK(!Has(base, "scheduler."));

    std::string const watch = Code(base);
    CHECK(Has(watch, "IsInBoundary("));
    CHECK(Has(watch, "CountsForRoom("));
    CHECK(Has(watch, "RoomEmptyNext("));
    CHECK(Before(watch, "\"sb_room_emptyboss={}at={}\",me->GetEntry(),NowMs());",
        "EnterEvadeMode(EVADE_REASON_OTHER);"));
    CHECK(Has(watch, "RoomWatch"));
}

// Decision 9: no SB script zone-pulls. The three bosses keep BossAI's engage, pulse and summon pulls (the core's own
// DoZoneInCombat, never named here); Cpp::FightAfter zone-pulls too, so it is not used.
LEEROY_TEST(SbSource_NoZoneInCombat)
{
    std::vector<std::filesystem::path> const files = FolderFiles();
    CHECK(!files.empty());
    for (std::filesystem::path const& path : files)
    {
        std::string const code = Code(ReadPath(path));
        CHECK(!Has(code, "DoZoneInCombat"));
        CHECK(!Has(code, "SetInCombatWithZone"));
        CHECK(!Has(code, "FightAfter("));
    }
}

// r3: I-r3-2: at the gate the party animals still alive walk off as scenery. Each is made immune to players and not
// selectable before its first move, through SetImmuneToPC(true) without keepCombat, which ends its fights with
// players; it despawns with a year's respawn. With the gate open at a restart, they despawn at once.
LEEROY_TEST(SbScripts_WalkersAreScenery)
{
    std::string const animal = Block(ReadSb("Trash.cpp"), "struct npc_hozen_party_animal");
    CHECK(!animal.empty());

    std::string const walk = Code(Block(animal, "void DoAction(int32 action) override"));
    CHECK(Before(walk, "me->SetImmuneToPC(true);", "me->GetMotionMaster()->"));
    CHECK(Before(walk, "me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);", "me->GetMotionMaster()->"));
    CHECK(!Has(walk, "SetImmuneToPC(true,true)"));
    CHECK(Has(Code(animal), "Seconds(YEAR)"));

    std::string const instance = Code(ReadSb("Instance.cpp"));
    CHECK(Has(instance, "HozenGateOpen(SavedHozenSlain(*this))"));
}

// Decision 8 (r1: C1): the instance counts the policy's hozen and saves the count; at the gate it calls the living
// Ook-Ook, found by spawn id, with an action, and every party animal still alive, by spawn id too. No boss state
// changes: SPECIAL is not used.
LEEROY_TEST(SbScripts_GateCountsThroughThePolicy)
{
    std::string const instance = Code(ReadSb("Instance.cpp"));
    std::string const death = Code(Block(ReadSb("Instance.cpp"), "void OnUnitDeath(Unit* unit) override"));
    CHECK(Before(death, "IsCountedHozen(", "SaveHozenSlain(*this,"));
    CHECK(Has(death, "HozenGateOpen("));
    CHECK(Has(instance, "SPAWN_OOK_OOK"));
    CHECK(Has(instance, "PartyAnimalSpawns"));
    CHECK(Has(instance, "DoAction("));
    CHECK(!Has(instance, "SPECIAL"));
}

// Decision 10 (r1: I3, I4; r2: N4): the keg's and Gao's starts poll every 1 s, keep the all-alive count through the
// policy and fire only on StartFires; Gao's waves follow GaoNext and save their count.
LEEROY_TEST(SbScripts_StartsWaitThroughThePolicy)
{
    std::string const instance = Code(ReadSb("Instance.cpp"));
    CHECK(Has(instance, "AnyDown("));
    CHECK(Has(instance, "AllAliveNext("));
    CHECK(Has(instance, "StartFires(kKegRegion,"));
    CHECK(Has(instance, "StartFires(kGaoRegion,"));
    CHECK(Has(instance, "GaoNext("));
    CHECK(Has(instance, "GaoWave("));
    CHECK(Has(instance, "SPAWN_HOPTALLUS"));
}

// The gate reads times across two modules (P1a, PM ruling 2026-12-24): each line that opens or closes something carries
// the core's game time, the clock the dojo's observer writes too. An encounter line's length and time are one reading.
LEEROY_TEST(SbScripts_LinesCarryTheGameTime)
{
    CHECK(Has(Code(ReadSb("Boss.h")), "inlineuint32NowMs(){returnuint32(GameTime::GetGameTimeMS().count());}"));

    std::string const instance = Code(ReadSb("Instance.cpp"));
    for (char const* line : { "\"sb_hozenslain={}at={}\",slain,NowMs());",
        "\"sb_hozen_gateslain={}at={}\",SavedHozenSlain(*this),NowMs());", "\"sb_hoptallus_introat={}\",NowMs());",
        "\"sb_wavewave={}event={}at={}\",number+1,event,NowMs());" })
        CHECK(Has(instance, line));

    std::string const record = Code(Block(ReadSb("Instance.cpp"), "void Record(uint32 boss, std::string_view event)"));
    CHECK(Before(record, "uint32constnow=NowMs();", "\"sb_encounterboss={}event={}ms={}alive={}deaths={}at={}\""));
    CHECK(Has(record, "pull.deaths,now);"));
}

// Decision 6 and Task 4: every door is the instance's DoorData, as decision 6 sets them, and the scripts reach DB
// spawns by the spawn ids the header names, never by a literal. 211135 and 211137 wait for Task 3's navcheck.
LEEROY_TEST(SbScripts_DoorsAndSpawnIdsComeFromTheHeader)
{
    std::string const header = ReadSb("StormstoutBrewery.h");
    std::map<std::string, std::uint32_t> ids = Constants(header);
    CHECK_EQ(ids["GO_OOK_EXIT_DOOR"], 211132u);
    CHECK_EQ(ids["GO_OOK_DOOR"], 211127u);
    CHECK_EQ(ids["GO_HOPTAL_ENTRANCE"], 211133u);
    CHECK_EQ(ids["GO_INVIS_DOOR"], 211126u);
    CHECK_EQ(ids["GO_YANJU_ENTRANCE"], 211136u);
    CHECK(!Has(header, "211135"));
    CHECK(!Has(header, "211137"));

    std::string const doors = Code(Block(ReadSb("Instance.cpp"), "DoorData const doorData[] ="));
    for (char const* row : { "{GO_OOK_EXIT_DOOR,DATA_OOK_OOK,DOOR_TYPE_PASSAGE}",
        "{GO_OOK_DOOR,DATA_OOK_OOK,DOOR_TYPE_PASSAGE}", "{GO_HOPTAL_ENTRANCE,DATA_HOPTALLUS,DOOR_TYPE_ROOM}",
        "{GO_INVIS_DOOR,DATA_HOPTALLUS,DOOR_TYPE_PASSAGE}", "{GO_YANJU_ENTRANCE,DATA_YAN_ZHU,DOOR_TYPE_ROOM}" })
        CHECK(Has(doors, row));
    CHECK_EQ(Count(doors, "{GO_"), std::size_t(5));

    // The spawn ids by creatures.py's guid rule (base 5406000 and pandaria's map-961 guids in order), which the local
    // test_sb_scripts_match_cpp.py checks against the rule and, once SB's block is built, its rows.
    CHECK_EQ(ids["SPAWN_OOK_OOK"], 5406020u);
    CHECK_EQ(ids["SPAWN_HOPTALLUS"], 5406081u);
    CHECK_EQ(ids["SPAWN_UNCLE_GAO"], 5406070u);
    CHECK_EQ(ids["SPAWN_CHEN"], 5406044u);
    CHECK_EQ(ids["SPAWN_AUNTIE"], 5406043u);
    CHECK_EQ(ids["SPAWN_CHEN_YANZHU"], 5406102u);
    CHECK_EQ(ids["SPAWN_YAN_ZHU"], 5406273u);
    CHECK_EQ(ids["SPAWN_CARROT_BUNNY"], 5406104u);
    CHECK(Numbers(header, "HollererSpawns =") ==
        std::vector<std::uint32_t>({ 5406023, 5406024, 5406270, 5406271, 5406272 }));
    std::vector<std::uint32_t> const animals = Numbers(header, "PartyAnimalSpawns =");
    CHECK_EQ(animals.size(), std::size_t(41));
    CHECK_EQ(std::set<std::uint32_t>(animals.begin(), animals.end()).size(), std::size_t(41));

    std::regex const literal(R"re(\b5406\d{3}\b)re");
    for (std::filesystem::path const& path : FolderFiles())
        if (path.filename().string() != "StormstoutBrewery.h")
        {
            std::string const code = Words(ReadPath(path));
            CHECK(!std::regex_search(code, literal));
        }
}

// The script names Stormstout Brewery's rows give its creatures, spells and instance: pandaria's registered names, and
// five of ours: npc_bloated_stalker, spell_sb_blazing_spark, spell_sb_brew_bolt, spell_sb_gushing_brew and
// spell_sb_hit. Our sources register each of them, and nothing else; the local test_sb_scripts_match_cpp.py checks them
// against the built rows.
LEEROY_TEST(SbScripts_RegisterEveryNameTheRowsUse)
{
    std::set<std::string> const rows = {
        "boss_hoptallus", "boss_ook_ook", "boss_yanzhu",
        "instance_stormstout_brewery",
        "npc_aqua_dancer", "npc_auntie_stormstout", "npc_barrel", "npc_bloated_alemental", "npc_bloated_stalker",
        "npc_bubble_shield", "npc_bubbling_alemental", "npc_carbonate_trigger", "npc_carrot_breath_stalker",
        "npc_chen_stormstout", "npc_chen_yanzhu", "npc_controlled_hozen", "npc_explosive_hopper",
        "npc_fiery_trickster", "npc_fizzy_alemental", "npc_fizzy_bubble", "npc_habanero_brew", "npc_hammer_bopper",
        "npc_hozen_bouncer", "npc_hozen_hollerer", "npc_hozen_party_animal", "npc_sb_hopling", "npc_stout_alemental",
        "npc_uncle_gao",
        "spell_blackout_brew", "spell_bloat_aura", "spell_carbonation", "spell_carrot_breath", "spell_furlwind",
        "spell_ground_pound", "spell_sb_blazing_spark", "spell_sb_brew_bolt", "spell_sb_gushing_brew", "spell_sb_hit",
        "spell_spicy_explosion",
    };
    CHECK_EQ(rows.size(), std::size_t(39));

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

// Review of #758, I1: a brawler takes his illusion back after the core's evade through the policy, which casts nothing.
LEEROY_TEST(SbScripts_BrawlersKeepTheirIllusion)
{
    std::string const evade = Code(Block(Block(ReadSb("Trash.cpp"), "struct npc_controlled_hozen "),
        "void EnterEvadeMode("));
    CHECK(Before(evade, "ScriptedAI::EnterEvadeMode(why);", "KeepIllusion(*me,illusion);"));
    CHECK(!evade.empty() && !Has(evade, "Cast"));
}

// The loader calls the dungeon's entry point, and it calls each file's Register function: a file it misses would leave
// every script in it unregistered, which no build notices.
LEEROY_TEST(SbScripts_TheLoaderReachesEveryFile)
{
    std::string const loader = ReadPath(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    auto const body = loader.find("void Addmod_leeroyScripts()");
    CHECK(loader.find("void AddSC_leeroy_stormstout_brewery();") < body);
    CHECK(body != std::string::npos &&
        loader.find("    AddSC_leeroy_stormstout_brewery();", body) != std::string::npos);

    std::regex const defined(R"re(^void (Register\w+)\(\)$)re");
    std::regex const called(R"re(^    Leeroy::Sb::(Register\w+)\(\);$)re");
    std::set<std::string> definitions, calls;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::string const text = ReadPath(path);
        auto const entryPoint = text.find("void AddSC_leeroy_stormstout_brewery()\n{\n");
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
    CHECK(definitions == std::set<std::string>({ "RegisterHoptallus", "RegisterInstance", "RegisterOokOok",
        "RegisterTrash", "RegisterYanZhu" }));
    CHECK(calls == definitions);
}

// PM, 2026-12-24: a placed spawn that a script removes comes back after its own respawn time, 7200 s here, while a party
// may still be inside. So every removal carries a year, but for those of summons, which have no spawn to come back to.
LEEROY_TEST(SbSource_WhatIsRemovedStaysGone)
{
    std::set<std::string> const summoned = { "struct npc_barrel ", "struct ScreechAddAI ", "struct npc_carbonate_trigger ",
        "struct npc_bubble_shield ", "struct npc_bloated_stalker " };
    std::set<std::string> const summons = { "barrel", "carrot" };
    std::regex const removal(R"re((\w+)->DespawnOrUnsummon\(([^;]*)\);)re");
    std::set<std::string> found;
    std::size_t kept = 0;
    for (std::filesystem::path const& path : FolderFiles())
    {
        std::string text = ReadPath(path);
        for (std::string const& head : summoned)
            if (std::string const body = Block(text, head); !body.empty())
            {
                found.insert(head);
                text.erase(text.find(body, text.find(head)), body.size());
            }

        std::string const code = Code(text);
        for (std::sregex_iterator it(code.begin(), code.end(), removal), last; it != last; ++it)
        {
            bool const stays = Has((*it)[2].str(), "Seconds(YEAR)");
            kept += stays;
            CHECK(stays || summons.count((*it)[1].str()));
        }
    }
    CHECK(found == summoned);
    CHECK_EQ(kept, std::size_t(4)); // the instance's, a party animal's, a brew's death and its blast
}

// Review r2: m1: a Fiery Trickster's Blazing Spark patch (107135, an area aura) logs one `sb_hit` line per landing on a
// member, from its aura's apply hook, with ids and its cast number only. The bosses' eight are in TestSbBosses.cpp.
LEEROY_TEST(SbScripts_TrashHitsAreLogged)
{
    std::map<std::string, std::uint32_t> ids = Constants(ReadSb("StormstoutBrewery.h"));
    CHECK_EQ(ids["SPELL_BLAZING_SPARK_AREA"], 107135u);

    std::string const spark = Block(ReadSb("Trash.cpp"), "class spell_sb_blazing_spark");
    CHECK(!spark.empty());
    std::string const code = Code(spark);
    CHECK(Has(code, "AuraEffectApplyFn("));
    CHECK(Has(code, "\"sb_hitspell={}target={}cast={}\""));
    CHECK(Has(code, "SPELL_BLAZING_SPARK_AREA"));
}
