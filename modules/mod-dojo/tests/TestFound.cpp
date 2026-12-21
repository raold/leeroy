// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The level 90 foundation stimuli's pure parts: their lines (the shared fixture tests/fixtures/found_lines.jsonl, which
// dojo/tests/test_found_lines_golden.py reads back through the judge) and the before and after comparisons.

#include "DojoFound.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <limits>
#include <string>
#include <vector>

using namespace Dojo::Found;

namespace
{
std::vector<nlohmann::json> LoadCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/found_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

LiftSnapshot LiftOf(nlohmann::json const& s)
{
    std::vector<double> const pos = s.at("pos").get<std::vector<double>>();
    return { s.at("level").get<uint32_t>(), s.at("items").get<std::vector<uint64_t>>(),
             s.at("talents").get<std::vector<uint32_t>>(), s.at("guild").get<uint32_t>(), s.at("map").get<uint32_t>(),
             pos.at(0), pos.at(1), pos.at(2) };
}

RegearSnapshot RegearOf(nlohmann::json const& s)
{
    return { s.at("items").get<std::vector<uint64_t>>(), s.at("mail").get<std::vector<uint32_t>>() };
}

std::string Format(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& a = c.at("args");
    if (kind == "regen")
        return FormatRegen(a.at("guid").get<uint32_t>(), a.at("class").get<uint32_t>(), a.at("level").get<uint32_t>(),
                           a.at("spirit").get<double>(), a.at("intellect").get<double>(), a.at("regen").get<double>(),
                           a.at("interrupted").get<double>(), a.at("interrupt_pct").get<uint32_t>());
    if (kind == "equip")
        return FormatEquip(a.at("guid").get<uint32_t>(), a.at("level").get<uint32_t>(), a.at("item").get<uint32_t>(),
                           a.at("required").get<uint32_t>(), a.at("error").get<uint32_t>(),
                           a.at("equipped").get<bool>());
    if (kind == "lift")
        return FormatLift(a.at("guid").get<uint32_t>(), a.at("journal").get<bool>(), LiftOf(a.at("before")),
                          LiftOf(a.at("after")));
    if (kind == "regear")
        return FormatRegear(a.at("guid").get<uint32_t>(), a.at("level").get<uint32_t>(), RegearOf(a.at("before")),
                            RegearOf(a.at("after")));
    if (kind == "arena")
        return FormatArena(a.at("level").get<uint32_t>(), a.at("type").get<uint32_t>(), a.at("queued").get<bool>(),
                           a.at("bracket").get<uint32_t>());
    if (kind == "charter")
    {
        std::string const step = a.at("step").get<std::string>();
        CharterStep const which = step == "buy" ? CharterStep::Buy : step == "sign" ? CharterStep::Sign
            : step == "offer" ? CharterStep::Offer : CharterStep::Invite;
        return FormatCharter(which, a.at("bot").get<bool>(), a.at("level").get<uint32_t>(), a.at("effect").get<bool>(),
                             a.at("too_low").get<bool>(), a.at("cap").get<uint32_t>());
    }
    return "unknown kind " + kind;
}

// Reads a client packet's bytes the way the core's handlers do: little-endian integers, a guid as its raw uint64, a
// string up to its NUL. A read past the end marks the packet short, where the core's ByteBuffer would throw.
struct Reader
{
    Bytes const& bytes;
    std::size_t pos = 0;
    bool overrun = false;

    uint64_t Int(std::size_t size)
    {
        if (pos + size > bytes.size())
        {
            overrun = true;
            pos = bytes.size();
            return 0;
        }
        uint64_t value = 0;
        for (std::size_t i = 0; i < size; ++i)
            value |= uint64_t(bytes[pos + i]) << (8 * i);
        pos += size;
        return value;
    }
    std::string Str()
    {
        std::string value;
        while (pos < bytes.size() && bytes[pos] != 0)
            value.push_back(char(bytes[pos++]));
        if (pos == bytes.size())
            overrun = true;
        else
            ++pos;
        return value;
    }
    bool Done() const { return !overrun && pos == bytes.size(); }
};
}  // namespace

DOJO_TEST(FoundLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadCases();
    CHECK_EQ(cases.size(), std::size_t(15));
    for (nlohmann::json const& c : cases)
        CHECK_EQ(Format(c), c.at("line").get<std::string>());
}

DOJO_TEST(FoundSameIgnoresOrderButNotContent)
{
    CHECK(SameSet(std::vector<uint64_t>{ 3, 1, 2 }, std::vector<uint64_t>{ 1, 2, 3 }));
    CHECK(!SameSet(std::vector<uint64_t>{ 1, 2 }, std::vector<uint64_t>{ 1, 2, 2 }));
    CHECK(!SameSet(std::vector<uint64_t>{ 1, 2 }, std::vector<uint64_t>{ 1, 3 }));
    CHECK(SameSet(std::vector<uint64_t>{}, std::vector<uint64_t>{}));
}

DOJO_TEST(FoundDecimalsFailClosed)
{
    CHECK_EQ(Decimal6(0.0), std::string("0.000000"));
    CHECK_EQ(Decimal6(1.0000004), std::string("1.000000"));
    CHECK_EQ(Decimal6(1.0000006), std::string("1.000001"));
    CHECK_EQ(Decimal6(-0.000001), std::string("invalid"));
    CHECK_EQ(Decimal6(std::numeric_limits<double>::quiet_NaN()), std::string("invalid"));
    CHECK_EQ(Decimal6(std::numeric_limits<double>::infinity()), std::string("invalid"));
    CHECK_EQ(Decimal6(2e12), std::string("invalid"));
}

// Each packet the foundation's stimuli hand to the core, read back in its handler's order (core Handlers/): every field
// where the handler reads it, and nothing left over or missing.
DOJO_TEST(FoundPetitionBuyIsReadAsItsHandlerReadsIt)
{
    // HandlePetitionBuyOpcode: npc, uint32, uint64, name, string, 7 x uint32, uint16, 3 x uint32, 10 strings, the
    // client's index, uint32.
    Bytes const b = PetitionBuy(0xF1300012340000ABull, "Dojofoundtwo", 2);
    Reader r{ b };
    CHECK_EQ(r.Int(8), uint64_t(0xF1300012340000ABull));
    CHECK_EQ(r.Int(4), uint64_t(0));
    CHECK_EQ(r.Int(8), uint64_t(0));
    CHECK_EQ(r.Str(), std::string("Dojofoundtwo"));
    CHECK_EQ(r.Str(), std::string());
    for (int i = 0; i < 7; ++i)
        CHECK_EQ(r.Int(4), uint64_t(0));
    CHECK_EQ(r.Int(2), uint64_t(0));
    for (int i = 0; i < 3; ++i)
        CHECK_EQ(r.Int(4), uint64_t(0));
    for (int i = 0; i < 10; ++i)
        CHECK_EQ(r.Str(), std::string());
    CHECK_EQ(r.Int(4), uint64_t(2));
    CHECK_EQ(r.Int(4), uint64_t(0));
    CHECK(r.Done());
    CHECK_EQ(b.size(), std::size_t(94));
    CHECK(Bytes(b.begin(), b.begin() + 8) == (Bytes{ 0xAB, 0, 0, 0x34, 0x12, 0, 0x30, 0xF1 }));
}

DOJO_TEST(FoundPetitionSignIsReadAsItsHandlerReadsIt)
{
    // HandlePetitionSignOpcode: the charter, uint8. A bot's queued signature is the same packet.
    Bytes const b = PetitionSign(0x0102030405060708ull);
    CHECK(b == (Bytes{ 8, 7, 6, 5, 4, 3, 2, 1, 0 }));
    Reader r{ b };
    CHECK_EQ(r.Int(8), uint64_t(0x0102030405060708ull));
    CHECK_EQ(r.Int(1), uint64_t(0));
    CHECK(r.Done());
}

DOJO_TEST(FoundOfferPetitionIsReadAsItsHandlerReadsIt)
{
    // HandleOfferPetitionOpcode: uint32 (not the charter's type), the charter, the player offered it.
    Bytes const b = OfferPetition(0x0102030405060708ull, 0x1112131415161718ull);
    Reader r{ b };
    CHECK_EQ(r.Int(4), uint64_t(0));
    CHECK_EQ(r.Int(8), uint64_t(0x0102030405060708ull));
    CHECK_EQ(r.Int(8), uint64_t(0x1112131415161718ull));
    CHECK(r.Done());
    CHECK_EQ(b.size(), std::size_t(20));
}

DOJO_TEST(FoundArenaTurnInCarriesTheEmblem)
{
    // HandleTurnInPetitionOpcode: the charter; for an arena charter, once the charter item is destroyed, background,
    // icon, icon colour, border and border colour. Without them the handler throws there.
    Bytes const b = TurnInArenaPetition(0x0102030405060708ull);
    CHECK(b == (Bytes{ 8, 7, 6, 5, 4, 3, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 }));
    Reader r{ b };
    CHECK_EQ(r.Int(8), uint64_t(0x0102030405060708ull));
    for (int i = 0; i < 5; ++i)
        CHECK_EQ(r.Int(4), uint64_t(0));
    CHECK(r.Done());
}

DOJO_TEST(FoundArenaTeamInviteIsReadAsItsHandlerReadsIt)
{
    // HandleArenaTeamInviteOpcode: the team, the invited player's name.
    Bytes const b = ArenaTeamInvite(0x01020304u, "Dojodpse");
    Reader r{ b };
    CHECK_EQ(r.Int(4), uint64_t(0x01020304u));
    CHECK_EQ(r.Str(), std::string("Dojodpse"));
    CHECK(r.Done());
    CHECK(Bytes(b.begin(), b.begin() + 4) == (Bytes{ 4, 3, 2, 1 }));
    CHECK_EQ(b.back(), uint8_t(0));
}

DOJO_TEST(FoundJoinArenaIsReadAsItsHandlerReadsIt)
{
    // HandleBattlemasterJoinArena: the battlemaster, the arena slot, as a group, rated.
    Bytes const b = JoinArena(0x0102030405060708ull, 2);
    CHECK(b == (Bytes{ 8, 7, 6, 5, 4, 3, 2, 1, 2, 0, 0 }));
    Reader r{ b };
    CHECK_EQ(r.Int(8), uint64_t(0x0102030405060708ull));
    CHECK_EQ(r.Int(1), uint64_t(2));
    CHECK_EQ(r.Int(1), uint64_t(0));
    CHECK_EQ(r.Int(1), uint64_t(0));
    CHECK(r.Done());
}
