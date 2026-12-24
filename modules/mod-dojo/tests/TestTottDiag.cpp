// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The R8 capture's pure parts (DojoTottR8.h): its start command, its lines (the shared fixture
// tests/fixtures/tott_diag_lines.jsonl, which dojo/tests/test_tott_diag.py parses back, Naz'jar's case's lines from
// DojoTottNazjar.h among them), the hold's rule, the Enslave windows, each hold's clock and damage tally, a freed
// member's 15 s, the damage hook's gate and the capture's end. Naz'jar's own parts are TestTottNazjar.cpp's.

#include "DojoTottNazjar.h"
#include "DojoTottR8.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <string>
#include <vector>

using namespace Dojo::TottR8;

namespace
{
std::vector<nlohmann::json> LoadDiagCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/tott_diag_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

char CharOf(nlohmann::json const& value)
{
    std::string const text = value.get<std::string>();
    CHECK_EQ(text.size(), std::size_t(1));
    return text.empty() ? '?' : text.front();
}

Ending EndingFrom(std::string const& name)
{
    for (Ending e : { Ending::Killed, Ending::Reset, Ending::Windows, Ending::Deadline, Ending::Wipe })
        if (name == EndingName(e))
            return e;
    return Ending::None;
}

// Naz'jar's case's lines: its opening line, the sampler's three and its events.
std::string NazjarFormat(std::string const& kind, nlohmann::json const& f)
{
    if (kind == "case")
        return CaseLine(f.at("case").get<std::string>() == "nazjar" ? Case::Nazjar : Case::Ghursha,
            f.at("held").get<int>() != 0);
    uint64_t const ms = f.at("ms").get<uint64_t>();
    if (kind == "nz_boss")
        return BossLine({ ms, f.at("hp").get<double>(), f.at("shield").get<int>() != 0,
            f.at("casting").get<uint32_t>() });
    if (kind == "nz_party")
        return MemberLine({ ms, f.at("bot").get<uint64_t>(), CharOf(f.at("role")), f.at("hp").get<double>(),
            f.at("power").get<double>(), f.at("alive").get<int>() != 0 });
    if (kind == "nz_add")
        return AddLine({ ms, f.at("add").get<uint64_t>(), f.at("entry").get<uint32_t>(), f.at("hp").get<double>(),
            f.at("victim").get<uint64_t>(), f.at("on").get<uint32_t>() });
    if (kind == "nz_pull")
    {
        nlohmann::json const& yd = f.at("yd");
        return PullLine(ms, f.at("early").get<int>() != 0,
            yd.is_null() ? std::optional<double>() : std::optional<double>(yd.get<double>()));
    }
    if (kind == "nz_shield_raise")
        return ShieldRaiseLine(ms, f.at("wave").get<uint32_t>());
    if (kind == "nz_shield_up")
        return ShieldUpLine(ms, f.at("shield").get<uint32_t>());
    if (kind == "nz_shield_down")
        return ShieldDownLine(ms, f.at("shield").get<uint32_t>(), f.at("adds_alive").get<uint32_t>(),
            f.at("wave_alive").get<uint32_t>(), f.at("held_ms").get<uint64_t>(), f.at("mode").get<std::string>());
    if (kind == "nz_add_died")
        return AddDiedLine(ms, f.at("add").get<uint64_t>(), f.at("entry").get<uint32_t>(),
            f.at("wave").get<uint32_t>(), f.at("since_shield_ms").get<uint64_t>());
    if (kind == "nz_add_despawned")
        return AddDespawnedLine(ms, f.at("add").get<uint64_t>(), f.at("entry").get<uint32_t>(),
            f.at("wave").get<uint32_t>());
    if (kind == "nz_shock_cast")
        return ShockLine(Shock::Cast, ms, f.at("victim").get<uint64_t>());
    if (kind == "nz_shock_kicked")
        return ShockLine(Shock::Kicked, ms, f.at("by").get<uint64_t>());
    if (kind == "nz_shock_done")
        return ShockLine(Shock::Done, ms, f.at("victim").get<uint64_t>());
    if (kind == "nz_shock_cut")
        return ShockCutLine(ms, f.at("kick").get<int>() != 0);
    if (kind == "nz_shock_failed")
        return ShockLine(Shock::Failed, ms, f.at("victim").get<uint64_t>());
    if (kind == "nz_death")
        return DeathLine(ms, f.at("bot").get<uint64_t>(), f.at("nazjar_hp").get<double>());
    if (kind == "nz_end")
        return EndLine(ms, EndingFrom(f.at("ending").get<std::string>()));
    return {};
}

std::string DiagFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "case" || kind.rfind("nz_", 0) == 0)
        return NazjarFormat(kind, f);
    if (kind == "roster")
        return RosterLine({ f.at("bot").get<uint64_t>(), f.at("name").get<std::string>(), CharOf(f.at("role")) });
    if (kind == "party")
        return PartyLine({ f.at("ms").get<uint64_t>(), f.at("enslaved").get<uint64_t>(),
            f.at("charmed").get<int>() != 0, f.at("enslaved_hp").get<double>(), f.at("ghursha_hp").get<double>() });
    if (kind == "release")
        return ReleaseLine({ f.at("ms").get<uint64_t>(), f.at("enslaved").get<uint64_t>(),
            f.at("held_ms").get<uint64_t>(), f.at("hp").get<double>(), f.at("max").get<uint64_t>(),
            f.at("alive").get<int>() != 0,
            f.at("by").get<uint64_t>(), CharOf(f.at("by_role")), f.at("cut").get<int>() != 0 });
    if (kind == "damage")
        return DamageLine({ f.at("ms").get<uint64_t>(), f.at("enslaved").get<uint64_t>(), f.at("by").get<uint64_t>(),
            CharOf(f.at("role")), f.at("amount").get<uint64_t>(), f.at("hits").get<uint32_t>() });
    if (kind == "after")
        return AfterLine({ f.at("ms").get<uint64_t>(), f.at("enslaved").get<uint64_t>(),
            f.at("after_ms").get<uint64_t>(), f.at("alive").get<int>() != 0, f.at("low_hp").get<double>(),
            f.at("lost").get<uint64_t>(), f.at("party").get<uint64_t>() });
    BotSample s;
    s.ms = f.at("ms").get<uint64_t>();
    s.bot = f.at("bot").get<uint64_t>();
    s.role = CharOf(f.at("role"));
    s.alive = f.at("alive").get<int>() != 0;
    s.engine = CharOf(f.at("engine"));
    s.ctarget = f.at("ctarget").get<uint64_t>();
    s.victim = f.at("victim").get<uint64_t>();
    s.forced = f.at("forced").get<uint64_t>();
    s.engaged = f.at("engaged").get<int>() != 0;
    s.hostile = f.at("hostile").get<int>() != 0;
    s.range = f.at("range").get<int>() != 0;
    s.los = f.at("los").get<int>() != 0;
    s.sel = f.at("sel").get<int>() != 0;
    return BotLine(s);
}
}  // namespace

DOJO_TEST(TottDiagLinesMatchTheGoldenFixture)
{
    std::vector<nlohmann::json> const cases = LoadDiagCases();
    CHECK(cases.size() >= 33u);
    for (nlohmann::json const& c : cases)
        CHECK_EQ(DiagFormat(c), c.at("line").get<std::string>());
}

DOJO_TEST(TottDiagStartTakesTheCaseAndAToken)
{
    Parsed const ok = ParseStart("ghursha tottdiag-ghursha-0123abcd");
    CHECK(ok.start.has_value());
    CHECK(ok.start && ok.start->kind == Case::Ghursha);
    CHECK_EQ(ok.start ? ok.start->token : std::string(), std::string("tottdiag-ghursha-0123abcd"));
    CHECK_EQ(std::string(CaseName(Case::Ghursha)), std::string("ghursha"));
    CHECK_EQ(ParseStart("").refusal, std::string("unknown_case"));
    CHECK_EQ(ParseStart("ozumat tok").refusal, std::string("unknown_case"));
    CHECK_EQ(ParseStart("ghursha").refusal, std::string("invalid_token"));
    CHECK_EQ(ParseStart("ghursha Bad_Token").refusal, std::string("invalid_token"));
    CHECK_EQ(ParseStart("ghursha tok 4").refusal, std::string("invalid_arguments"));
    CHECK(!ParseStart("ghursha tok 4").start.has_value());
    CHECK(ok.start && !ok.start->held);
}

DOJO_TEST(TottDiagStartTakesNazjarAndOnlyItsRulingsHeldRerun)
{
    Parsed const plain = ParseStart("nazjar tottdiag-nazjar-0123abcd");
    CHECK(plain.start && plain.start->kind == Case::Nazjar && !plain.start->held);
    Parsed const held = ParseStart("nazjar tottdiag-nazjar-held-0123abcd held");
    CHECK(held.start && held.start->kind == Case::Nazjar && held.start->held);
    CHECK_EQ(held.start ? held.start->token : std::string(), std::string("tottdiag-nazjar-held-0123abcd"));
    CHECK_EQ(std::string(CaseName(Case::Nazjar)), std::string("nazjar"));
    CHECK_EQ(ParseStart("nazjar").refusal, std::string("invalid_token"));
    CHECK_EQ(ParseStart("nazjar tok kept").refusal, std::string("invalid_arguments"));
    CHECK_EQ(ParseStart("nazjar tok held 4").refusal, std::string("invalid_arguments"));
    CHECK_EQ(ParseStart("ghursha tok held").refusal, std::string("invalid_arguments"));  // only Naz'jar's re-run holds
}

DOJO_TEST(TottDiagRolesAndEngineStates)
{
    CHECK_EQ(RoleOf(true, false), 't');
    CHECK_EQ(RoleOf(false, true), 'h');
    CHECK_EQ(RoleOf(false, false), 'd');
    // playerbots' BotState: COMBAT 0, NON_COMBAT 1, DEAD 2, REACTION 3.
    CHECK_EQ(EngineOf(0), 'c');
    CHECK_EQ(EngineOf(1), 'n');
    CHECK_EQ(EngineOf(2), 'd');
    CHECK_EQ(EngineOf(3), 'r');
    CHECK_EQ(EngineOf(4), '?');
}

DOJO_TEST(TottDiagHoldLeavesTheEnslavedTheFreedAndTheDeadAlone)
{
    CHECK(HoldsWhole(true, false, false));
    CHECK(!HoldsWhole(true, true, false));
    CHECK(!HoldsWhole(true, false, true));
    CHECK(!HoldsWhole(true, true, true));
    for (int mask = 0; mask < 4; ++mask)
        CHECK(!HoldsWhole(false, mask & 1, mask & 2));
}

DOJO_TEST(TottDiagReadsAFreedMemberForFifteenSeconds)
{
    AfterWatch a;
    CHECK(!a.Held(4103, 10000).has_value());
    CHECK(!a.Watches(4103));  // still held
    CHECK(!a.Open());
    a.Hit(4103, true, 100, 500, 1000);  // 76207 just gone, its release not yet read: the party's hit counts already
    a.Freed(4103, 22000);
    CHECK(a.Watches(4103));
    CHECK(!a.Watches(4101));
    CHECK(a.Open());
    CHECK(!a.See(4103, 22000, true, 40.0).has_value());
    a.Hit(4103, false, 150, 400, 1000);  // Ghur'sha takes it to 25%, and it is healed before the next look
    a.Hit(4103, true, 0, 250, 1000);     // absorbed
    a.Hit(4101, true, 500, 1000, 1000);  // nobody Ghur'sha held
    CHECK(!a.See(4103, 36999, true, 90.0).has_value());
    std::optional<Aftermath> const line = a.See(4103, 37000, true, 100.0);
    CHECK(line && line->ms == 37000 && line->enslaved == 4103 && line->afterMs == AfterMs && line->alive);
    CHECK(line && line->lowPct == 25.0 && line->lost == 250 && line->party == 100);
    CHECK(!a.Watches(4103));
    CHECK(!a.Open());
    CHECK(!a.See(4103, 37100, true, 100.0).has_value());
    static_assert(AfterMs == 15000, "the capture's registered 15 s");
}

DOJO_TEST(TottDiagAFreedMembersDeathEndsItsReading)
{
    AfterWatch a;
    a.Held(4103, 10000);
    a.Freed(4103, 22000);
    a.Held(4104, 25000);
    a.Freed(4104, 26000);
    a.See(4103, 26000, true, 45.0);
    a.See(4104, 26000, true, 80.0);
    a.Hit(4103, true, 9000, 450, 1000);  // an overkill takes no more than it had
    a.Hit(4104, false, 300, 800, 1000);
    std::optional<Aftermath> const died = a.See(4103, 26100, false, 0.0);
    CHECK(died && died->afterMs == 4100 && !died->alive && died->lowPct == 0.0);
    CHECK(died && died->lost == 450 && died->party == 450);
    CHECK(!a.Watches(4103));
    CHECK(a.Watches(4104));
    std::optional<Aftermath> const other = a.See(4104, 41000, true, 100.0);
    CHECK(other && other->afterMs == AfterMs && other->alive && other->lowPct == 50.0);
    CHECK(other && other->lost == 300 && other->party == 0);

    AfterWatch atOnce;  // dead on the very tick its release is read
    atOnce.Held(4103, 10000);
    atOnce.Hit(4103, true, 600, 500, 1000);
    atOnce.Freed(4103, 22000);
    std::optional<Aftermath> const now = atOnce.See(4103, 22000, false, 0.0);
    CHECK(now && now->afterMs == 0 && !now->alive && now->lost == 500 && now->party == 500);
}

DOJO_TEST(TottDiagTheNextEnslaveOrTheEndCutsAReadingShort)
{
    AfterWatch a;
    a.Held(4103, 10000);
    a.Freed(4103, 30000);
    a.See(4103, 30000, true, 60.0);
    std::optional<Aftermath> const again = a.Held(4103, 40000);  // Ghur'sha takes the same member again
    CHECK(again && again->ms == 40000 && again->afterMs == 10000 && again->alive && again->lowPct == 60.0);
    CHECK(!a.Watches(4103));
    CHECK(!a.Held(4103, 40100).has_value());
    a.Freed(4103, 52000);
    a.See(4103, 52000, true, 49.0);
    a.Held(4104, 53000);  // held at the end: its own release line says so, and nothing follows it
    std::vector<Aftermath> const cut = a.Cut(55000);
    CHECK_EQ(cut.size(), std::size_t(1));
    if (cut.size() == 1)
        CHECK(cut[0].enslaved == 4103 && cut[0].afterMs == 3000 && cut[0].alive && cut[0].lowPct == 49.0 &&
              cut[0].lost == 0);  // nothing left over from the reading before
    CHECK(!a.Open());
    CHECK(a.Cut(56000).empty());
}

DOJO_TEST(TottDiagWindowsOpenAndCloseOnTheEnslavedMember)
{
    Windows w;
    w.Sample(0, 0);
    CHECK(!w.Open());
    w.Sample(4103, 10000);
    w.Sample(4103, 10200);
    CHECK(w.Open());
    CHECK_EQ(w.Closed(), 0u);
    w.Sample(0, 10400);
    CHECK(!w.Open());
    CHECK_EQ(w.Closed(), 1u);
    w.Sample(4104, 40000);
    w.Sample(4101, 40200);  // a new member without a free sample between: the first window ends there
    CHECK_EQ(w.Closed(), 2u);
    CHECK(w.Open());
    w.Sample(0, 41000);
    CHECK_EQ(w.Closed(), 3u);
    std::vector<Windows::Window> const& all = w.All();
    CHECK_EQ(all.size(), std::size_t(3));
    if (all.size() == 3)
    {
        CHECK_EQ(all[0].enslaved, uint64_t(4103));
        CHECK_EQ(all[0].fromMs, uint64_t(10000));
        CHECK_EQ(all[0].toMs, uint64_t(10400));
        CHECK_EQ(all[1].enslaved, uint64_t(4104));
        CHECK_EQ(all[1].toMs, uint64_t(40200));
        CHECK_EQ(all[2].enslaved, uint64_t(4101));
        CHECK_EQ(all[2].fromMs, uint64_t(40200));
    }
}

DOJO_TEST(TottDiagEndsAtTheKillTheResetThreeWindowsOrItsWatch)
{
    for (bool after : { false, true })  // nobody waits for a fight that is over
    {
        CHECK(EndOf(true, false, 0, 1000, after) == Ending::Killed);
        CHECK(EndOf(false, false, 0, 1000, after) == Ending::Reset);
        CHECK(EndOf(false, true, 2, WatchMs - 1, after) == Ending::None);
    }
    CHECK(EndOf(false, true, WindowsWanted, 1000, false) == Ending::Windows);
    CHECK(EndOf(false, true, 1, WatchMs, false) == Ending::Deadline);
    // A freed member's reading goes on: the third window and the deadline wait for it, at most AfterMs more.
    CHECK(EndOf(false, true, WindowsWanted, 1000, true) == Ending::None);
    CHECK(EndOf(false, true, 1, WatchMs, true) == Ending::None);
    CHECK(EndOf(false, true, 1, WatchMs + AfterMs - 1, true) == Ending::None);
    CHECK(EndOf(false, true, 1, WatchMs + AfterMs, true) == Ending::Deadline);
    CHECK(EndOf(false, true, WindowsWanted, WatchMs + AfterMs, true) == Ending::Windows);
    CHECK_EQ(std::string(EndingName(Ending::Windows)), std::string("windows"));
    CHECK_EQ(std::string(EndingName(Ending::Deadline)), std::string("deadline"));
    static_assert(WindowsWanted == 3 && WatchMs == 120000 && SampleMs == 200, "the design's three windows in 120 s");
}

DOJO_TEST(TottDiagTallyNamesWhoTookTheHeldMemberToHalf)
{
    Tally t;
    t.Hit(4104, 'd', 300, 1000, 1000);  // 1000 -> 700: above half still
    CHECK_EQ(t.CrossedBy(), uint64_t(0));
    CHECK_EQ(t.CrossedRole(), '-');
    t.Hit(4102, 'h', 250, 700, 1000);   // 700 -> 450: the healer took it to half
    CHECK_EQ(t.CrossedBy(), uint64_t(4102));
    CHECK_EQ(t.CrossedRole(), 'h');
    t.Hit(4104, 'd', 100, 450, 1000);   // at half already: no new crossing
    CHECK_EQ(t.CrossedBy(), uint64_t(4102));
    t.Hit(4104, 'd', 100, 600, 1000);   // healed back to 600, then 600 -> 500: exactly half crosses
    CHECK_EQ(t.CrossedBy(), uint64_t(4104));
    CHECK_EQ(t.CrossedRole(), 'd');
    t.Hit(77, 'x', 5000, 900, 1000);    // an overkill crosses too
    CHECK_EQ(t.CrossedBy(), uint64_t(77));
    t.Hit(4101, 't', 10, 900, 0);       // no maximum health: counted, never a crossing
    CHECK_EQ(t.CrossedBy(), uint64_t(77));
    t.Hit(4199, 'x', 0, 1000, 1000);    // a zero hit (a full absorb, a no-damage call): no source, no hit
    t.Hit(4104, 'd', 0, 600, 1000);
    std::vector<Tally::Source> const& all = t.Sources();  // in first-hit order
    CHECK_EQ(all.size(), std::size_t(4));
    if (all.size() == 4)
    {
        CHECK_EQ(all[0].by, uint64_t(4104));
        CHECK_EQ(all[0].role, 'd');
        CHECK_EQ(all[0].amount, uint64_t(500));
        CHECK_EQ(all[0].hits, 3u);
        CHECK_EQ(all[1].by, uint64_t(4102));
        CHECK_EQ(all[1].amount, uint64_t(250));
        CHECK_EQ(all[2].by, uint64_t(77));
        CHECK_EQ(all[3].hits, 1u);
    }
    t.Reset();
    CHECK(t.Sources().empty());
    CHECK_EQ(t.CrossedBy(), uint64_t(0));
    CHECK_EQ(t.CrossedRole(), '-');
}

DOJO_TEST(TottDiagEnslaveClockTimesEachHoldPerTick)
{
    EnslaveClock c;
    CHECK(!c.Tick(0, 0).has_value());
    CHECK(!c.Tick(4103, 10010).has_value());
    CHECK(c.Open());
    CHECK(!c.Tick(4103, 20000).has_value());
    std::optional<EnslaveClock::Ended> const first = c.Tick(0, 22040);
    CHECK(first.has_value());
    CHECK(first && first->enslaved == 4103 && first->fromMs == 10010 && first->toMs == 22040);
    CHECK(!c.Open());
    CHECK(!c.Tick(4104, 40000).has_value());
    std::optional<EnslaveClock::Ended> const second = c.Tick(4101, 40100);  // another member without a free tick
    CHECK(second && second->enslaved == 4104 && second->fromMs == 40000 && second->toMs == 40100);
    CHECK(c.Open());
    std::optional<EnslaveClock::Ended> const cut = c.Cut(45000);
    CHECK(cut && cut->enslaved == 4101 && cut->fromMs == 40100 && cut->toMs == 45000);
    CHECK(!c.Open());
    CHECK(!c.Cut(46000).has_value());
}

DOJO_TEST(TottDiagDamageHookCountsOnlyTheCapturesHeldMember)
{
    // Inert anywhere else: not watching, another map or instance, not one of its party, or not under 76207.
    for (int mask = 0; mask < 16; ++mask)
        CHECK_EQ(Counts(mask & 1, mask & 2, mask & 4, mask & 8), mask == 15);
    static_assert(EnslaveBuff == 76213, "Ghur'sha's SPELL_ENSLAVE_BUFF, cast beside 76207");
    static_assert(TargetRangeYards == 60.0f, "R8's TARGET_RANGE (patch 0094)");
}
