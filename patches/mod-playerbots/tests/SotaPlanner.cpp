// Game-free: SotaPlan.h/.cpp come from the patched module and include no game header.
#include "SotaPlan.h"
#include <cmath>
#include <cstdio>
#include <initializer_list>
using namespace Sota;
namespace
{
int checks = 0, failures = 0;
void Check(bool pass, char const* what)
{
    ++checks;
    if (!pass)
    {
        ++failures;
        std::fprintf(stderr, "sota plan regression: %s\n", what);
    }
}
bool Near(Vec3 a, Vec3 b, float tol) { return std::fabs(a.x - b.x) <= tol && std::fabs(a.y - b.y) <= tol && std::fabs(a.z - b.z) <= tol; }
GateMask Mask(std::initializer_list<Gate> gates) { GateMask m = 0; for (Gate g : gates) m |= Bit(g); return m; }
// One check of the exhaustive sweep, naming the mask when it fails.
void CheckMask(bool pass, unsigned mask, char const* what)
{
    if (pass)
    {
        Check(true, what);
        return;
    }
    char line[160];
    std::snprintf(line, sizeof(line), "destroyed mask 0x%02x: %s", mask, what);
    Check(false, line);
}
// NextGate sends this lane to that gate (not to the relic).
bool Gives(GateMask destroyed, Lane lane, Gate gate)
{
    Objective const next = NextGate(destroyed, lane);
    return !next.relic && next.gate == gate;
}
}
void TestReaders();
void TestNextGate();
int main()
{
    TestReaders();
    TestNextGate();
    // later tasks add their Test* calls here
    if (failures)
        return 1;
    std::printf("sota plan: ok (%d checks)\n", checks);
    return 0;
}

void TestReaders()
{
    // The Titan Relic carries the attackers' faction (BG_SA_Factions); anything else is the swap window.
    Check(AttackersFromRelicFaction(true, 1732) == Side::Alliance, "relic faction 1732 did not read as Alliance");
    Check(AttackersFromRelicFaction(true, 1735) == Side::Horde, "relic faction 1735 did not read as Horde");
    Check(AttackersFromRelicFaction(true, 35) == Side::None, "a neutral relic named attackers");
    Check(AttackersFromRelicFaction(false, 1732) == Side::None, "a missing relic named attackers");

    // Banner entries: Alliance 191306/191308/191310, Horde one less; the flagpole 191311 belongs to nobody.
    Check(BannerOwner(191308) == Side::Alliance, "banner 191308 is not Alliance");
    Check(BannerOwner(191307) == Side::Horde, "banner 191307 is not Horde");
    Check(BannerOwner(191304) == Side::None, "entry 191304 read as a banner owner");
    Check(BannerOwner(191306) == Side::Alliance && BannerOwner(191310) == Side::Alliance,
          "banners 191306/191310 are not Alliance");
    Check(BannerOwner(191305) == Side::Horde && BannerOwner(191309) == Side::Horde,
          "banners 191305/191309 are not Horde");
    Check(BannerOwner(191311) == Side::None, "the flagpole 191311 read as a banner owner");

    struct BannerFact { std::uint32_t entry; Banner banner; };
    BannerFact const banners[] = {{191307, Banner::West}, {191308, Banner::West}, {191305, Banner::East},
                                  {191306, Banner::East}, {191309, Banner::Central}, {191310, Banner::Central}};
    for (BannerFact const& fact : banners)
    {
        Banner banner = fact.banner == Banner::West ? Banner::East : Banner::West;  // wrong on purpose
        Check(BannerFromEntry(fact.entry, banner) && banner == fact.banner, "a banner entry mapped to the wrong flag");
    }
    Banner untouched = Banner::Central;
    Check(!BannerFromEntry(190722, untouched), "gate entry 190722 read as a banner");
    Check(!BannerFromEntry(191311, untouched), "the flagpole 191311 read as a banner");

    for (std::uint32_t entry = 193182; entry <= 193185; ++entry)
        Check(IsBoatEntry(entry), "a SotA boat entry was not recognised");
    Check(!IsBoatEntry(193186), "entry 193186 read as a boat");
    Check(!IsBoatEntry(190722), "gate entry 190722 read as a boat");

    // StaticTransport with a pause: active sails to the pause point and waits; ready goes on round to the start.
    Check(BoatPhaseOf(false, 60133, 0) == BoatPhase::Idle, "a boat waiting at its start is not Idle");
    Check(BoatPhaseOf(true, 60133, 30000) == BoatPhase::Sailing, "a boat half-way out is not Sailing");
    Check(BoatPhaseOf(true, 60133, 60133) == BoatPhase::Docked, "a boat at its pause point is not Docked");
    Check(BoatPhaseOf(false, 60133, 70000) == BoatPhase::Returning, "a boat past its pause point is not Returning");
    Check(BoatPhaseOf(true, 60133, 70000) == BoatPhase::Docked, "an active boat past its pause point is not Docked");
    Check(BoatPhaseOf(false, 60133, 30000) == BoatPhase::Idle, "a ready boat short of its pause point is not Idle");
    Check(BoatPhaseOf(true, 0, 30000) == BoatPhase::Sailing, "a boat without a pause point is not Sailing");

    struct GateFact { Gate gate; Vec3 pos; float facing; char const* what; };
    GateFact const gates[] = {
        {Gate::Green, {1411.57f, 108.163f, 28.692f}, 5.441f, "green gate position or facing"},
        {Gate::Yellow, {1055.452f, -108.1f, 82.134f}, 0.034f, "yellow gate position or facing"},
        {Gate::Blue, {1431.3413f, -219.437f, 30.893f}, 0.9736f, "blue gate position or facing"},
        {Gate::Red, {1227.667f, -212.555f, 55.372f}, 0.5023f, "red gate position or facing"},
        {Gate::Purple, {1214.681f, 81.21f, 53.413f}, 5.745f, "purple gate position or facing"},
        {Gate::Chamber, {878.555f, -108.2f, 117.845f}, 0.0f, "chamber gate position or facing"}};
    for (GateFact const& fact : gates)
        Check(Near(GatePos(fact.gate), fact.pos, 0.001f) && std::fabs(GateFacing(fact.gate) - fact.facing) <= 0.001f,
              fact.what);

    Snapshot snapshot;
    Check(Destroyed(snapshot) == 0, "a fresh snapshot has destroyed gates");
    snapshot.gates[std::size_t(Gate::Green)].destroyed = true;
    snapshot.gates[std::size_t(Gate::Chamber)].destroyed = true;
    Check(Destroyed(snapshot) == Mask({Gate::Green, Gate::Chamber}), "Destroyed misread the gate flags");
}

void TestNextGate()
{
    Check(Gives(0, Lane::West, Gate::Green), "nothing down: west did not start at green");
    Check(Gives(0, Lane::East, Gate::Blue), "nothing down: east did not start at blue");
    Check(Gives(Mask({Gate::Green, Gate::Blue}), Lane::West, Gate::Purple), "both outer gates down: west not purple");
    Check(Gives(Mask({Gate::Green, Gate::Blue}), Lane::East, Gate::Red), "both outer gates down: east not red");
    for (Lane lane : {Lane::West, Lane::East})
    {
        Check(Gives(Mask({Gate::Green}), lane, Gate::Purple), "green down: not purple");
        Check(Gives(Mask({Gate::Blue}), lane, Gate::Red), "blue down: not red");
        Check(Gives(Mask({Gate::Green, Gate::Purple}), lane, Gate::Yellow), "west lane open: not yellow");
        Check(Gives(Mask({Gate::Blue, Gate::Red}), lane, Gate::Yellow), "east lane open: not yellow");
        Check(Gives(Mask({Gate::Green, Gate::Blue, Gate::Red}), lane, Gate::Yellow), "the deeper east lane lost");
        Check(Gives(Mask({Gate::Green, Gate::Blue, Gate::Purple}), lane, Gate::Yellow), "the deeper west lane lost");
        Check(Gives(Mask({Gate::Green, Gate::Purple, Gate::Yellow}), lane, Gate::Chamber), "yellow down: not chamber");
        Check(NextGate(Mask({Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber}), lane).relic,
              "chamber down: not the relic");
    }
    GateMask const impossible = Mask({Gate::Yellow, Gate::Chamber});
    Check(Gives(impossible, Lane::West, Gate::Green), "inner gates down alone: west not green");
    Check(Gives(impossible, Lane::East, Gate::Blue), "inner gates down alone: east not blue");

    // Only the gate behind an open breach can be reached, whatever the core has unlocked.
    Check(!Reachable(Gate::Purple, 0) && Reachable(Gate::Purple, Mask({Gate::Green})), "purple reachability");
    Check(!Reachable(Gate::Red, Mask({Gate::Green})) && Reachable(Gate::Red, Mask({Gate::Blue})), "red reachability");
    Check(!Reachable(Gate::Yellow, Mask({Gate::Green, Gate::Red})), "yellow reached through two half-open lanes");
    Check(!Reachable(Gate::Chamber, Mask({Gate::Yellow})), "the chamber reached past intact outer gates");
    Check(Reachable(Gate::Chamber, Mask({Gate::Blue, Gate::Red, Gate::Yellow})), "the chamber unreachable");

    for (unsigned m = 0; m < 64; ++m)
    {
        GateMask const mask = GateMask(m);
        bool const g = (mask & Bit(Gate::Green)) != 0, y = (mask & Bit(Gate::Yellow)) != 0;
        bool const b = (mask & Bit(Gate::Blue)) != 0, r = (mask & Bit(Gate::Red)) != 0;
        bool const p = (mask & Bit(Gate::Purple)) != 0, c = (mask & Bit(Gate::Chamber)) != 0;
        CheckMask(RelicUsable(mask) == (c && y && (r || p) && (g || b)), m, "RelicUsable differs from the core rule");
        CheckMask(BannerOpen(Banner::West, mask) == (g || b), m, "the west banner differs from the core rule");
        CheckMask(BannerOpen(Banner::East, mask) == (g || b), m, "the east banner differs from the core rule");
        CheckMask(BannerOpen(Banner::Central, mask) == ((r || p) && (g || b)), m,
                  "the central banner differs from the core rule");
        for (Lane lane : {Lane::West, Lane::East})
        {
            Objective const next = NextGate(mask, lane);
            CheckMask(next.relic == RelicUsable(mask), m, "NextGate's relic differs from RelicUsable");
            if (!next.relic)
                CheckMask((mask & Bit(next.gate)) == 0 && Reachable(next.gate, mask), m,
                          "NextGate chose a destroyed or unreachable gate");
        }
    }
}
