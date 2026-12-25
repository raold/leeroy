// Patch 0092: the pure rules of Blackrock Caverns' bot strategy, compiled from the applied module's BRCRules.h.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "BRCRules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc rules regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }

using namespace BrcRules;

bool at(Point p, float x, float y) { return same(p.x, x) && same(p.y, y); }

// A path over level ground, on the bot's floor.
EscapePath Flat(bool normal, Point end, bool hazard, float length)
{
    return EscapePath{ normal, end, hazard, length, true, 50.0f };
}
}  // namespace

int main()
{
    // Corla: a beam is entered only once the aura is gone.
    check(EnterBeam(0), "takes the beam with no stacks");
    check(!EnterBeam(1) && !EnterBeam(69) && !EnterBeam(70), "takes the beam at 0 stacks only");

    // Out of a beam: straight out on the bot's own side, straight out on the other, then slanted out 22.5 and 45
    // degrees each way, own side first. Every spot is 4 yards from the beam's line.
    std::vector<Point> const out = BeamEscapes({ 0.0f, 0.0f }, { 0.0f, 10.0f }, { 0.5f, 5.0f });
    check(out.size() == 10, "ten spots out of a beam");
    check(at(out[0], 4.0f, 5.0f), "first straight out on the bot's own side");
    check(at(out[1], -4.0f, 5.0f), "then straight out on the other side");
    check(at(out[2], 4.0f, 6.45f) && at(out[3], 4.0f, 3.55f), "then 22.5 degrees each way on its own side");
    check(at(out[4], 4.0f, 8.5f) && at(out[5], 4.0f, 1.5f), "then 45 degrees each way on its own side");
    check(at(out[6], -4.0f, 6.86f) && at(out[7], -4.0f, 3.14f), "then 22.5 degrees each way on the other side");
    check(at(out[8], -4.0f, 9.5f) && at(out[9], -4.0f, 0.5f), "then 45 degrees each way on the other side");
    check(at(BeamEscapes({ 0.0f, 0.0f }, { 0.0f, 10.0f }, { -0.5f, 5.0f })[0], -4.0f, 5.0f),
          "a bot on the other side steps out on that side first");

    // The first free spot wins; none free means the bot is stuck.
    std::vector<Point> const three = { { 1.0f, 0.0f }, { 2.0f, 0.0f }, { 3.0f, 0.0f } };
    check(FirstFree(three, [](Point p) { return p.x > 2.5f; }) == 2, "walls on the first two: the third spot");
    check(FirstFree(three, [](Point) { return true; }) == 0, "nothing in the way: the first spot");
    check(FirstFree(three, [](Point) { return false; }) == -1, "nothing free: stuck");
    // A navmesh wall cuts a move short without failing it, so a spot is free only if the way there ends near it.
    check(Reaches({ 4.0f, 5.0f }, { 4.5f, 5.6f }), "a way that ends 0.8 yards off reaches the spot");
    check(!Reaches({ 4.0f, 5.0f }, { 2.9f, 5.0f }), "a way cut 1.1 yards short does not");

    // Karsh: the tank takes him into the lava until 5 stacks, and back in when under 5 s are left.
    check(KarshStep(0, 0) == LavaStep::Enter, "enters at 0 stacks");
    check(KarshStep(3, 16000) == LavaStep::Enter, "stays in while heating");
    check(KarshStep(5, 17000) == LavaStep::Hold, "holds at 5 stacks");
    check(KarshStep(5, 4999) == LavaStep::Enter, "enters again at 4,999 ms");
    check(KarshStep(5, 5000) == LavaStep::Hold, "holds at 5,000 ms");
    check(KarshStep(9, 4000) == LavaStep::Enter, "more stacks still need a refresh");

    // Into the lava: 2 yards past the middle away from him, then the middle, then 2 yards out turned 45 and 90 degrees
    // each way. Wherever the tank stands, he stops inside the 5 yards that heat his armour.
    std::vector<Point> const in = KarshLavaSpots({ 0.0f, 0.0f }, { 10.0f, 0.0f });
    check(in.size() == 6, "six spots to take him into the lava");
    check(at(in[0], -2.0f, 0.0f) && at(in[1], 0.0f, 0.0f), "first past the middle away from him, then the middle");
    check(at(in[2], -1.41f, -1.41f) && at(in[3], -1.41f, 1.41f), "then turned 45 degrees each way");
    check(at(in[4], 0.0f, -2.0f) && at(in[5], 0.0f, 2.0f), "then turned 90 degrees each way");

    // Out of it: 15 yards from the middle on the tank's own side, then turned 45, 90, 135 and 180 degrees, then the
    // same bearings at 18 yards. Every one is past the 13 yards that end the walk.
    std::vector<Point> const hold = KarshHoldSpots({ 0.0f, 0.0f }, { 3.0f, 0.0f });
    check(hold.size() == 16, "sixteen spots to hold him out");
    check(at(hold[0], 15.0f, 0.0f), "first 15 yards out on the tank's own side");
    check(at(hold[1], 10.61f, 10.61f) && at(hold[2], 10.61f, -10.61f), "then turned 45 degrees each way");
    check(at(hold[3], 0.0f, 15.0f) && at(hold[4], 0.0f, -15.0f), "then 90 degrees each way");
    check(at(hold[5], -10.61f, 10.61f) && at(hold[6], -10.61f, -10.61f), "then 135 degrees each way");
    check(at(hold[7], -15.0f, 0.0f), "then the far side");
    check(at(hold[8], 18.0f, 0.0f) && at(hold[15], -18.0f, 0.0f), "then the same bearings at 18 yards");

    // His tank keeps every stock move held while it has somewhere to take him, and lets go when nothing is free.
    check(HoldsKarsh(true, MovePlan::Stay) && HoldsKarsh(true, MovePlan::Go), "his tank in place or walking: held");
    check(!HoldsKarsh(true, MovePlan::Stuck), "his tank with nowhere free to go: stock tanking resumes");
    check(!HoldsKarsh(false, MovePlan::Go), "a bot he is not attacking is never held for him");

    // Patch 0098, Rom'ogg's chain. A damage dealer attacks it as 0092 had it: while The Skullcracker comes, a free one
    // runs instead, unless it is ranged and already clear of the blast.
    // Arguments: role, rooted, The Skullcracker cast, Rom'ogg has a victim, clear of the blast, healing.
    check(AttacksChain(ChainRole::Damage, false, false, true, false, false), "a damage dealer attacks the chain");
    check(AttacksChain(ChainRole::Damage, true, true, false, false, false),
          "a rooted one keeps attacking through the cast");
    check(AttacksChain(ChainRole::Damage, false, true, false, true, false),
          "a free one clear of the blast keeps shooting");
    check(!AttacksChain(ChainRole::Damage, false, true, false, false, false), "a free one in the blast runs instead");
    // The tank: only while rooted and Rom'ogg attacks nobody: no victim (his Chains of Woe stops his swings) or The
    // Skullcracker's cast.
    check(AttacksChain(ChainRole::Tank, true, false, false, false, false),
          "a rooted tank attacks the chain while Rom'ogg swings at nobody");
    check(AttacksChain(ChainRole::Tank, true, true, true, false, false), "and while he casts The Skullcracker");
    check(!AttacksChain(ChainRole::Tank, true, false, true, false, false), "a rooted tank he is hitting stays on him");
    check(!AttacksChain(ChainRole::Tank, false, true, false, true, false), "a free tank stays on stock tanking");
    check(!AttacksChain(ChainRole::Tank, false, false, false, false, false), "even with Rom'ogg swinging at nobody");
    // The healer: only while rooted, and not while its guard has it healing.
    check(AttacksChain(ChainRole::Healer, true, false, true, false, false), "a rooted healer attacks the chain");
    check(AttacksChain(ChainRole::Healer, true, true, false, false, false), "through the cast too");
    check(!AttacksChain(ChainRole::Healer, true, false, false, false, true), "a healer its guard has healing does not");
    check(!AttacksChain(ChainRole::Healer, false, false, false, true, false), "a free healer stays on stock healing");

    // The healer's guard: off the chain when anyone living is below 50% or the tank below 60%, back only once everyone
    // living is at 70% or more. The 20-point gap keeps it from flipping at a boundary; mana never counts.
    check(!HealerHeals(false, 50, 60), "everyone at 50% and the tank at 60%: the healer stays on the chain");
    check(HealerHeals(false, 49, 100), "anyone below 50%: it breaks off to heal");
    check(HealerHeals(false, 100, 59), "the tank below 60%: it breaks off");
    check(HealerHeals(true, 69, 100), "healing, with someone at 69%: it keeps healing");
    check(HealerHeals(true, 100, 65), "healing, with the tank at 65%: it keeps healing");
    check(!HealerHeals(true, 70, 70), "healing, with everyone at 70% or more: it goes back to the chain");
    check(!HealerHeals(false, 55, 65), "on the chain between the thresholds: it stays on the chain");

    // Turning to the chain: a damage cast at Rom'ogg is cut short; a heal or a buff never is, nor a cast at anything
    // else (the chain, or an area cast with no target).
    check(CutsCastForChain(false, true), "a damage cast at Rom'ogg is cut short");
    check(!CutsCastForChain(true, true), "a heal is never cut short");
    check(!CutsCastForChain(false, false), "a damage cast at anything else goes on");

    // A rooted melee bot out of melee reach of its chain shoots it with what its class has; anyone else does not.
    check(ShootsChain(true, false, false), "rooted, melee, out of reach: it shoots the chain");
    check(!ShootsChain(true, false, true), "in reach it hits the chain in melee");
    check(!ShootsChain(true, true, false), "a ranged bot already casts at the chain");
    check(!ShootsChain(false, false, false), "a free melee bot walks to its target");
    // A bot already auto-shooting its chain does not cast Shoot again (a recast restarts the auto-shot's timer).
    check(SkipsShot("shoot", true), "auto-shooting the chain: Shoot is not cast again");
    check(!SkipsShot("shoot", false), "not auto-shooting it: Shoot is cast");
    check(!SkipsShot("heroic throw", true) && !SkipsShot("death coil", true), "any other shot still goes");

    // What each class shoots it with, in order: only actions playerbots already has (BrcActionNames checks they exist).
    // The class ids are the game's (SharedDefines), which BRCTriggers.cpp asserts against the real enum.
    check(std::uint8_t(ClassId::Warrior) == 1 && std::uint8_t(ClassId::Paladin) == 2 && std::uint8_t(ClassId::Hunter) == 3 &&
              std::uint8_t(ClassId::Rogue) == 4 && std::uint8_t(ClassId::Priest) == 5 && std::uint8_t(ClassId::DeathKnight) == 6 &&
              std::uint8_t(ClassId::Shaman) == 7 && std::uint8_t(ClassId::Mage) == 8 && std::uint8_t(ClassId::Warlock) == 9 &&
              std::uint8_t(ClassId::Druid) == 11,
          "the class ids are the game's");
    auto shots = [](ClassId playerClass, std::vector<std::string> const& want)
    {
        std::vector<char const*> const got = ChainShots(std::uint8_t(playerClass));
        if (got.size() != want.size())
            return false;
        for (std::size_t i = 0; i < got.size(); ++i)
            if (want[i] != got[i])
                return false;
        return true;
    };
    check(shots(ClassId::DeathKnight, { "death coil", "icy touch", "howling blast" }),
          "a death knight: Death Coil, Icy Touch, Howling Blast");
    check(shots(ClassId::Shaman, { "earth shock", "flame shock", "lightning bolt" }),
          "an enhancement shaman: Earth Shock, Flame Shock, Lightning Bolt");
    check(shots(ClassId::Paladin, { "judgement of wisdom", "exorcism", "hammer of wrath" }),
          "a retribution paladin: the judgement its own strategy casts, Exorcism, Hammer of Wrath");
    check(shots(ClassId::Warrior, { "heroic throw", "shoot" }), "a warrior: Heroic Throw, then its ranged weapon");
    check(shots(ClassId::Rogue, { "shoot" }), "a rogue: its ranged weapon only, the weak one");
    check(shots(ClassId::Druid, {}), "a cat druid: nothing clean, so nothing");
    check(shots(ClassId::Hunter, {}) && shots(ClassId::Mage, {}) && shots(ClassId::Warlock, {}) &&
              shots(ClassId::Priest, {}),
          "the ranged classes need nothing");
    check(ChainShots(0).empty() && ChainShots(10).empty() && ChainShots(12).empty(), "no class, no list");

    // Burst: the classes' boosts and trinkets wait, while Rom'ogg is engaged, for a chain to be up.
    std::vector<std::string> const held = { "use trinket", "bloodlust", "heroism", "elemental mastery",
                                            "feral spirit", "fire elemental totem", "icy veins", "arcane power",
                                            "combustion", "presence of mind", "mirror image", "rapid fire",
                                            "bestial wrath", "readiness", "berserk", "force of nature", "starfall",
                                            "death wish", "recklessness", "adrenaline rush", "avenging wrath",
                                            "summon gargoyle", "empower rune weapon", "hysteria", "metamorphosis",
                                            "power infusion" };
    check(ChainBurstNames().size() == held.size(), "26 names wait for the chain");
    for (std::string const& name : held)
        check(HeldForChain(name), "every boost on the list waits for the chain");
    check(HeldForChain("bloodlust") && HeldForChain("heroism"), "Bloodlust and Heroism, the biggest, wait too");
    for (char const* left : { "killing spree", "bladestorm", "army of the dead", "evocation", "summon imp",
                              "summon felguard" })
        check(!HeldForChain(left), "the ones left out never wait");
    check(!HeldForChain("shoot") && !HeldForChain("frostbolt") && !HeldForChain("") && !HeldForChain("Bloodlust"),
          "nothing else waits, and names match exactly");
    check(HoldsBurst(true, false), "Rom'ogg engaged and no chain up: the burst waits");
    check(!HoldsBurst(true, true), "a chain up: the burst goes");
    check(!HoldsBurst(false, false) && !HoldsBurst(false, true), "Rom'ogg not engaged: nothing waits");

    // Patch 0100, The Skullcracker. A free bot within 17 yd of Rom'ogg runs, so one on 16.x still goes; the old
    // step-out goes a yard past that.
    check(same(SKULLCRACKER_SAFE, 17.0f), "The Skullcracker's zone reaches 17 yd");
    check(same(SKULLCRACKER_RUN, 18.0f), "the old step-out goes a yard past it");

    // Its escape's candidates: rings of 17, 19 and 21 yd around Rom'ogg, every 22.5 degrees, nearest the bot first.
    Point const romogg{ 100.0f, 200.0f };
    Point const east{ 105.0f, 200.0f };  // 5 yd east of him
    std::vector<Point> const candidates = EscapeCandidates(romogg, east);
    check(candidates.size() == 48, "48 candidates");
    int onRing[3] = { 0, 0, 0 };
    bool nearestFirst = true;
    for (std::size_t i = 0; i < candidates.size(); ++i)
    {
        for (int ring = 0; ring < 3; ++ring)
            if (same(Distance(romogg, candidates[i]), 17.0f + 2.0f * ring))
                ++onRing[ring];
        if (i > 0 && Distance(east, candidates[i]) + 0.001f < Distance(east, candidates[i - 1]))
            nearestFirst = false;
    }
    check(onRing[0] == 16 && onRing[1] == 16 && onRing[2] == 16, "16 on each ring of 17, 19 and 21 yd");
    bool everyBearing = true;
    for (int ring = 0; ring < 3; ++ring)
        for (int k = 0; k < 16; ++k)
        {
            Point const want = Around(romogg, HALF_TURN / 8 * k, 17.0f + 2.0f * ring);
            everyBearing = everyBearing && std::any_of(candidates.begin(), candidates.end(),
                                                       [&](Point p) { return at(p, want.x, want.y); });
        }
    check(everyBearing, "a candidate every 22.5 degrees on each ring");
    check(nearestFirst, "nearest the bot first");
    check(at(candidates[0], 117.0f, 200.0f), "the nearest: 17 yd straight out on the bot's side");

    // The choice: candidates are tried in order, the search stops after 8 valid paths or all 48, and the shortest valid
    // path wins. A path is valid when the navmesh gives a whole path, it ends within 1 yd of the candidate, no point of
    // it is in lava or slime, and the candidate is on the bot's level.
    Point const first = candidates[0];
    auto isFirst = [&](Point spot) { return at(spot, first.x, first.y); };
    int tries = 0;
    EscapeChoice choice = ChooseEscape(candidates,
                                       [&](Point spot)
                                       {
                                           ++tries;
                                           return Flat(true, spot, false, Distance(east, spot));
                                       });
    check(choice.index == 0 && choice.valid == 8 && choice.tried == 8 && tries == 8,
          "every way open: the nearest, and the search stops after 8 valid paths");
    check(Distance(romogg, candidates[choice.index]) >= SKULLCRACKER_SAFE - 0.01f, "the escape is 17 yd or more out");
    choice = ChooseEscape(candidates, [&](Point spot)
                          { return Flat(!isFirst(spot), spot, false, Distance(east, spot)); });
    check(choice.index == 1, "the nearest behind a wall (no whole path): the next reachable one instead");
    choice = ChooseEscape(candidates,
                          [&](Point spot)
                          {
                              Point const end = isFirst(spot) ? Point{ spot.x - 1.5f, spot.y } : spot;
                              return Flat(true, end, false, Distance(east, end));
                          });
    check(choice.index == 1, "a path that ends 1.5 yd short does not reach");
    choice = ChooseEscape(candidates,
                          [&](Point spot)
                          {
                              Point const end = isFirst(spot) ? Point{ spot.x - 0.9f, spot.y } : spot;
                              return Flat(true, end, false, Distance(east, end));
                          });
    check(choice.index == 0, "one that ends within 1 yd does");
    choice = ChooseEscape(candidates, [&](Point spot)
                          { return Flat(true, spot, isFirst(spot), Distance(east, spot)); });
    check(choice.index == 1, "a path through lava or slime is skipped");
    choice = ChooseEscape(candidates, [&](Point spot)
                          { return Flat(true, spot, false, isFirst(spot) ? 40.0f : Distance(east, spot)); });
    check(choice.index == 1, "the shortest path wins, not the nearest spot");
    tries = 0;
    choice = ChooseEscape(candidates,
                          [&](Point spot)
                          {
                              ++tries;
                              return Flat(Distance(east, spot) > Distance(east, candidates[2]) + 0.001f, spot, false,
                                          Distance(east, spot));
                          });
    check(choice.index == 3 && choice.valid == 8 && choice.tried == 11 && tries == 11,
          "with the 3 nearest walled off, it stops after 11 tries and 8 valid paths");
    tries = 0;
    choice = ChooseEscape(candidates,
                          [&](Point spot)
                          {
                              ++tries;
                              return Flat(false, spot, false, Distance(east, spot));
                          });
    check(choice.index == -1 && choice.valid == 0 && choice.tried == 48 && tries == 48,
          "no way out: nothing chosen, after all 48");

    // On the bot's level (review M4 on #724): the floor at a candidate is read from 4 yd above the bot, so one up a
    // ramp is found; it must lie within 4 yd of the bot's height (not down a ledge or a pit), and the path must end
    // within 2 yd of it (in 3D, not on a floor above or below).
    check(same(ESCAPE_CLIMB, 4.0f) && same(ESCAPE_END_HEIGHT, 2.0f), "a 4 yd climb and a 2 yd end height");
    check(Level(53.0f, 50.0f, 50.5f), "a floor 3 yd down, the path ending on it: level");
    check(Level(53.0f, 56.5f, 56.5f), "a floor 3.5 yd up a ramp: level");
    check(!Level(53.0f, 47.0f, 47.0f), "a floor 6 yd down a ledge is not");
    check(!Level(53.0f, 57.5f, 57.5f), "nor one 4.5 yd up");
    check(!Level(53.0f, 50.0f, 47.5f), "a path ending 2.5 yd below its candidate's floor is on another level");
    check(!Level(53.0f, 50.0f, 52.5f), "and so is one ending 2.5 yd above it");
    choice = ChooseEscape(candidates,
                          [&](Point spot)
                          {
                              EscapePath way = Flat(true, spot, false, Distance(east, spot));
                              way.level = !isFirst(spot);
                              return way;
                          });
    check(choice.index == 1, "a candidate off the bot's level is skipped");
    choice = ChooseEscape(candidates,
                          [&](Point spot)
                          {
                              EscapePath way = Flat(true, spot, false, Distance(east, spot));
                              way.floor = isFirst(spot) ? 51.5f : 50.0f;
                              return way;
                          });
    check(choice.index == 0 && same(choice.floor, 51.5f), "the escape keeps its candidate's floor");

    // Searched once per bot per cast, on the cast's start or the bot's root dropping, then kept for the cast. Each
    // Rom'ogg is known by his instance and guid, since creature guids repeat across instances.
    EscapeCache cache;
    Caster const him{ 7, 1001 };
    Caster const other{ 8, 1001 };
    check(cache.Current(him) == 0, "no cast before his first");
    check(cache.Begin(him) == 1 && cache.Current(him) == 1, "his first cast is 1");
    check(cache.Current(other) == 0, "another instance's Rom'ogg counts his own casts");
    int searched = 0;
    auto search = [&]()
    {
        ++searched;
        return Escape{ true, { 117.0f, 200.0f }, 50.0f };
    };
    Escape kept = cache.For(1, him, 1, search);
    kept = cache.For(1, him, 1, search);
    check(searched == 1 && kept.found && at(kept.to, 117.0f, 200.0f) && same(kept.z, 50.0f),
          "a second event in the same cast reuses the search");
    Escape known;
    check(cache.Known(1, him, 1, known) && known.found, "a tick reads the kept escape, and searches nothing");
    check(!cache.Known(2, him, 1, known), "a bot never searched has none");
    cache.For(2, him, 1, search);
    check(searched == 2, "each bot searches for itself");
    check(cache.Begin(him) == 2 && !cache.Known(1, him, 2, known), "a new cast keeps nothing from the last");
    cache.For(1, him, 2, search);
    check(searched == 3, "and searches again");
    check(!cache.Known(1, other, 2, known), "another Rom'ogg's cast is another cast");

    // Patch 0108: whether a bot is on its way out of the blast, asked once in each of its updates. Every case is read
    // before the program fails.
    int failed = 0;
    auto const expect = [&failed](bool pass, char const* what)
    {
        if (pass)
            return;
        std::cerr << "brc rules regression (0108): " << what << "\n";
        ++failed;
    };
    expect(KILLING_SPREE == 51690 && RUN_ASTRAY == 2 && same(RUN_PROGRESS, 0.1f), "0108's numbers");
    {
        EscapeRuns runs;
        expect(runs.Astray(1, him, 1, false, 5.0f, 12.0f), "one that stands still isn't on its way: at once");
        expect(runs.Astray(1, him, 1, false, 5.0f, 12.0f), "nor at the next, if the order got it nowhere");
        expect(!runs.Astray(1, him, 1, true, 5.7f, 11.3f), "it moves and gets further from him: on its way");
        expect(!runs.Astray(1, him, 1, true, 6.4f, 10.6f), "and still");
        expect(runs.Astray(1, him, 1, false, 6.4f, 10.6f), "it stops: at once again");
    }
    {
        EscapeRuns runs;
        expect(!runs.Astray(1, him, 1, true, 5.0f, 12.0f), "moving at its first update: nothing to compare with yet");
        expect(!runs.Astray(1, him, 1, true, 5.0f, 12.0f), "it moves and gets nowhere: once is not enough");
        expect(runs.Astray(1, him, 1, true, 4.3f, 12.7f), "twice in a row is: it isn't on its way");
        expect(!runs.Astray(1, him, 1, true, 4.3f, 12.7f), "then the count starts over: never at every update");
        expect(runs.Astray(1, him, 1, true, 4.35f, 12.65f), "and less than 0.1 yd is no way made");
    }
    {
        EscapeRuns runs;
        runs.Astray(1, him, 1, true, 5.0f, 12.0f);
        runs.Astray(1, him, 1, true, 5.0f, 12.0f);
        expect(!runs.Astray(1, him, 1, true, 5.7f, 11.3f) && !runs.Astray(1, him, 1, true, 5.7f, 11.3f),
               "way made in between: the count starts over");
        expect(runs.Astray(1, him, 1, true, 5.7f, 11.3f), "until there are two again");
    }
    {
        EscapeRuns runs;
        runs.Astray(1, him, 1, true, 5.0f, 22.0f);
        expect(!runs.Astray(1, him, 1, true, 4.3f, 21.3f) && !runs.Astray(1, him, 1, true, 3.6f, 20.6f) &&
                   !runs.Astray(1, him, 1, true, 2.9f, 19.9f),
               "a way out that leads past him first is a way: it gets nearer its spot");
        runs.Astray(2, him, 1, true, 5.0f, 0.0f);
        expect(!runs.Astray(2, him, 1, true, 5.7f, 0.0f) && !runs.Astray(2, him, 1, true, 6.4f, 0.0f),
               "with no spot (the old step-out), getting further from him is enough");
    }
    {
        EscapeRuns runs;
        runs.Astray(1, him, 1, true, 5.0f, 12.0f);
        runs.Astray(1, him, 1, true, 5.0f, 12.0f);
        expect(!runs.Astray(1, him, 2, true, 5.0f, 12.0f) && !runs.Astray(1, him, 2, true, 5.0f, 12.0f),
               "a new cast starts afresh");
        expect(!runs.Astray(1, other, 2, true, 5.0f, 12.0f), "and so does another Rom'ogg's");
        expect(!runs.Astray(2, him, 2, true, 5.0f, 12.0f), "each bot has its own count");
    }
    {
        EscapeRuns runs;
        expect(runs.Ordered(1, him, 1) == 1 && runs.Ordered(1, him, 1) == 2 && runs.Ordered(1, him, 1) == 3,
               "the orders of a cast are counted");
        expect(runs.Ordered(2, him, 1) == 1, "for each bot");
        expect(runs.Ordered(1, him, 2) == 1 && runs.Ordered(1, other, 2) == 1, "and each cast of each Rom'ogg");
        expect(runs.FirstHeld(1, him, 1, 54785) && !runs.FirstHeld(1, him, 1, 54785),
               "a spell held again in the same cast isn't the first time");
        expect(runs.FirstHeld(1, him, 1, 51690), "another spell is");
        expect(runs.FirstHeld(2, him, 1, 54785) && runs.FirstHeld(1, him, 2, 54785), "and so is another bot, or cast");
    }
    {
        // All bots' roots drop together, so their searches would all come in one update of the map.
        EscapeCache shared;
        expect(SEARCH_PATHS == 32, "an update that has tried 32 paths begins no other search");
        expect(shared.MaySearch(1, him, 1, 1000), "the first search of an update may run");
        shared.Tried(him, 1000, 18);
        expect(shared.MaySearch(2, him, 1, 1000), "after 18 paths another may");
        shared.Tried(him, 1000, 14);
        expect(!shared.MaySearch(3, him, 1, 1000), "after 32 the next one waits");
        expect(shared.MaySearch(3, him, 1, 1050), "for the next update");
        shared.Tried(him, 1050, 18);
        expect(shared.MaySearch(3, him, 1, 1050), "where the count starts over");
        shared.Tried(him, 1050, 18);
        expect(!shared.MaySearch(3, him, 1, 1050), "and runs on again");
        expect(shared.MaySearch(3, other, 1, 1050), "another Rom'ogg's bots don't wait for his");
        shared.For(4, him, 1, search);
        expect(shared.MaySearch(4, him, 1, 1050), "nor does a bot that was searched already: it tries nothing");
        expect(!shared.MaySearch(4, him, 2, 1050), "in that cast alone");
    }
    check(failed == 0, "patch 0108's cases above");

    std::cout << "brc rules: ok\n";
    return 0;
}
