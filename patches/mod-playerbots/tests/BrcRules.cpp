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
    check(KarshStep(0, 0, false) == LavaStep::Enter, "enters at 0 stacks");
    check(KarshStep(3, 16000, false) == LavaStep::Enter, "stays in while heating");
    check(KarshStep(5, 17000, false) == LavaStep::Hold, "holds at 5 stacks");
    check(KarshStep(5, 4999, false) == LavaStep::Enter, "enters again at 4,999 ms");
    check(KarshStep(5, 5000, false) == LavaStep::Hold, "holds at 5,000 ms");
    check(KarshStep(8, 4999, false) == LavaStep::Enter, "8 stacks still get a refresh");
    // Patch 0125: from 9 stacks on the armour has to run out first. Heroic keeps the old rule.
    check(KarshStep(9, 4999, false) == LavaStep::Hold, "9 stacks get none");
    check(KarshStep(10, 1, false) == LavaStep::Hold, "nor do 10 in their last moment");
    check(KarshStep(9, 4999, true) == LavaStep::Enter, "on heroic more stacks still get a refresh");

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
                                            "death wish", "recklessness", "adrenaline rush", "summon gargoyle",
                                            "empower rune weapon", "hysteria", "metamorphosis", "power infusion" };
    check(ChainBurstNames().size() == held.size(), "25 names wait for the chain");
    for (std::string const& name : held)
        check(HeldForChain(name), "every boost on the list waits for the chain");
    check(HeldForChain("bloodlust") && HeldForChain("heroism"), "Bloodlust and Heroism, the biggest, wait too");
    for (char const* left : { "killing spree", "bladestorm", "army of the dead", "evocation", "summon imp",
                              "summon felguard" })
        check(!HeldForChain(left), "the ones left out never wait");
    // Since patch 0115: its marker (61987, 30 s) keeps Divine Shield, Divine Protection and Hand of Protection off the
    // paladin, and the blow lands within 15 s of a chain. Cast at the pull it is over in time.
    check(!HeldForChain("avenging wrath"), "nor does Avenging Wrath, which would lock a paladin's own shields");
    check(!HeldForChain("shoot") && !HeldForChain("frostbolt") && !HeldForChain("") && !HeldForChain("Bloodlust"),
          "nothing else waits, and names match exactly");
    check(HoldsBurst(true, false), "Rom'ogg engaged and no chain up: the burst waits");
    check(!HoldsBurst(true, true), "a chain up: the burst goes");
    check(!HoldsBurst(false, false) && !HoldsBurst(false, true), "Rom'ogg not engaged: nothing waits");

    // Patch 0100, The Skullcracker. A free bot within 13 yd of Rom'ogg runs (17 until 0109): the blow reaches 12. The
    // old step-out goes a yard past that.
    check(same(SKULLCRACKER_RUN, SKULLCRACKER_SAFE + 1.0f), "the old step-out goes a yard past the zone");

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
    check(Distance(romogg, candidates[choice.index]) >= 16.99f, "the escape is 17 yd or more out");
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

    // Patch 0109: the way with the least time in the blast, not the shortest one.
    auto const quick = [&failed](bool pass, char const* what)
    {
        if (pass)
            return;
        std::cerr << "brc rules regression (0109): " << what << "\n";
        ++failed;
    };
    quick(same(SKULLCRACKER_SAFE, 13.0f) && same(SKULLCRACKER_REACH, 12.0f), "the zone is 13 yd, the blow reaches 12");
    quick(same(ESCAPE_CLOSE_RING, 14.0f) && same(ESCAPE_TIE, 0.5f), "a close ring of 14 yd; half a yard is no less");
    quick(ESCAPE_CLOSE_RING - SPOT_SLACK >= SKULLCRACKER_SAFE, "a bot at a close spot is out of the zone");

    // A way's yards in the blast: from its start until it is out of the blow's 12 yd for good.
    quick(same(YardsInBlast(romogg, { east, { 117.0f, 200.0f } }), 7.0f), "straight out from 5 yd: 7 yd");
    quick(same(YardsInBlast(romogg, { { 109.6f, 200.0f }, { 83.0f, 200.0f } }), 21.6f), "across him from 9.6: 21.6 yd");
    quick(same(YardsInBlast(romogg, { { 112.5f, 200.0f }, { 117.0f, 200.0f } }), 0.0f), "from outside, outwards: none");
    quick(same(YardsInBlast(romogg, { { 113.0f, 200.0f }, { 87.0f, 200.0f } }), 25.0f),
          "from outside, through it: until it is out on the far side");
    quick(same(YardsInBlast(romogg, { east, { 105.0f, 205.0f }, { 120.0f, 205.0f } }), 10.909f), "round a corner");
    quick(same(YardsInBlast(romogg, { { 110.0f, 200.0f }, { 114.0f, 200.0f }, { 110.0f, 200.0f }, { 110.0f, 220.0f } }),
               14.633f),
          "out and in again: until the last time it leaves");
    quick(same(YardsInBlast(romogg, { east, { 108.0f, 200.0f } }), 3.0f), "one that never leaves: all of it");
    quick(same(YardsInBlast(romogg, { { 109.61f, 200.0f }, { 118.5f, 206.5f }, Around(romogg, HALF_TURN / 8, 17.0f) }),
               2.817f),
          "a stretch outside that points back at him, but ends before it reaches the blast, isn't in it");
    quick(same(YardsInBlast(romogg, { { 120.0f, 200.0f }, { 113.0f, 200.0f } }), 0.0f), "nor is one straight at him");
    quick(same(YardsInBlast(romogg, { { 120.0f, 200.0f }, { 110.0f, 200.0f } }), 10.0f),
          "one that ends inside is, the yards before it enters as well");
    quick(same(YardsInBlast(romogg, { east }), 0.0f) && same(YardsInBlast(romogg, {}), 0.0f), "no way: none");

    // The close ring: 16 spots at 14 yd, nearest the bot first.
    std::vector<Point> const close = EscapeCloseCandidates(romogg, east);
    bool closeRing = close.size() == 16;
    for (std::size_t i = 0; i < close.size(); ++i)
        closeRing = closeRing && same(Distance(romogg, close[i]), 14.0f) &&
                    (i == 0 || Distance(east, close[i]) + 0.001f >= Distance(east, close[i - 1]));
    quick(closeRing && at(close[0], 114.0f, 200.0f), "16 spots at 14 yd, nearest the bot first");

    // The choice, each way told by its spot's place in the list: 0 to 47 on the rings of 17, 19 and 21 yd, 48 to 63 on
    // the close one.
    auto const listFor = [&](Point from)
    {
        std::vector<Point> list = EscapeCandidates(romogg, from);
        std::vector<Point> const more = EscapeCloseCandidates(romogg, from);
        list.insert(list.end(), more.begin(), more.end());
        return list;
    };
    auto const choose = [&](Point from, auto wayTo)
    {
        std::vector<Point> const list = listFor(from);
        auto const place = [&list](Point spot)
        {
            auto const it = std::find_if(list.begin(), list.end(),
                                         [spot](Point one) { return one.x == spot.x && one.y == spot.y; });
            return static_cast<std::size_t>(it - list.begin());
        };
        return ChooseQuickEscape(list, 48, SKULLCRACKER_REACH - Distance(romogg, from),
                                 [&](Point spot) { return wayTo(place(spot), spot); });
    };
    auto const way = [](Point spot, float length, float blast)
    {
        EscapePath path = Flat(true, spot, false, length);
        path.blast = blast;
        return path;
    };
    auto const wall = [](Point spot) { return Flat(false, spot, false, 0.0f); };

    choice = choose(east, [&](std::size_t, Point spot) { return way(spot, Distance(east, spot), 7.0f); });
    quick(choice.index == 0 && choice.tried == 8 && choice.valid == 8 && choice.shortest == 0,
          "every way open: the nearest, after 8 valid ways, as before");
    choice = choose(east, [&](std::size_t i, Point spot) { return way(spot, 12.0f + i, i == 3 ? 7.0f : 11.0f); });
    quick(choice.index == 3 && choice.tried == 8 && same(choice.blast, 7.0f) && same(choice.length, 15.0f),
          "the least time in the blast wins, not the shortest way");
    quick(choice.shortest == 0 && same(choice.shortestBlast, 11.0f), "and the shortest one's is told beside it");
    choice = choose(east, [&](std::size_t i, Point spot) { return way(spot, 12.0f + i, i == 20 ? 7.2f : 15.0f); });
    quick(choice.index == 20 && choice.tried == 37 && choice.valid == 37 && choice.shortest == 0,
          "8 valid ways that all take longer, and so do the 16 close ones: on through the farther ones until one is as "
          "quick as a way can be");
    choice = choose(east, [&](std::size_t i, Point spot)
                    { return i < 48 ? way(spot, 12.0f + i, i == 20 ? 7.0f : 15.0f) : way(spot, 9.0f, 7.0f); });
    quick(choice.index == 48 && choice.tried == 9 && choice.valid == 9 && choice.shortest == 0,
          "but the close ones come first: the 9th try finds one");
    choice = choose(east, [&](std::size_t i, Point spot) { return way(spot, 12.0f + i, i == 30 ? 17.0f : 20.0f); });
    quick(choice.index == 30 && choice.tried == 64 && choice.valid == 64,
          "none is quick: still the one with the least time, once all 64 are tried");
    choice = choose(east,
                    [&](std::size_t i, Point spot)
                    { return i == 40 ? way(spot, 30.0f, 21.6f) : i < 48 ? wall(spot) : way(spot, 9.0f, 7.0f); });
    quick(choice.index == 48 && choice.tried == 49 && choice.valid == 2 && choice.shortest == 40,
          "the farther rings leave only a way across him: the close ring");
    choice = choose(east, [&](std::size_t i, Point spot)
                    { return i < 48 ? way(spot, 20.0f, 9.0f) : way(spot, 10.0f, 8.6f); });
    quick(choice.index == 0 && choice.tried == 64, "the same time but for half a yard: the farther spot");
    choice = choose(east, [&](std::size_t i, Point spot)
                    { return i < 48 ? way(spot, 20.0f, 9.0f) : way(spot, 10.0f, 8.4f); });
    quick(choice.index == 48, "more than half a yard less: the close one");
    choice = choose(east, [&](std::size_t i, Point spot)
                    { return i == 5 ? way(spot, 14.0f, 7.0f) : way(spot, 12.0f + 0.1f * i, 7.4f); });
    quick(choice.index == 0, "the same time among the farther ones: the shortest way");
    choice = choose(east, [&](std::size_t i, Point spot) { return way(spot, i == 2 ? 12.0f : 14.0f, 7.0f); });
    quick(choice.index == 2 && choice.shortest == 2, "also when it isn't the first of them");

    choice = choose(east,
                    [&](std::size_t i, Point spot)
                    {
                        EscapePath path = way(spot, 20.0f, 15.0f);
                        path.normal = i >= 3;
                        path.hazard = i < 5;
                        path.level = i < 5 || i >= 9;
                        if (i == 9)
                            path.end.x -= 1.5f;
                        return path;
                    });
    quick(choice.noPath == 3 && choice.lava == 2 && choice.offLevel == 4 && choice.cutShort == 1 &&
              choice.valid == 54 && choice.tried == 64,
          "each refused way is counted once, under its first reason");
    choice = choose(east, [&](std::size_t, Point spot) { return wall(spot); });
    quick(choice.index == -1 && choice.shortest == -1 && choice.tried == 64 && choice.valid == 0 && choice.noPath == 64,
          "no way out at all: nothing chosen");

    // Seed 5's second Skullcracker, 2026-12-24: a healer 9.61 yd from him, free 3 s before the blow. The ten nearest
    // spots were refused, the next eight valid, and the shortest way of those led past him at 0.8 yd. It died.
    Point const healer{ 109.61f, 200.0f };
    std::vector<Point> const spots = listFor(healer);
    auto const nearestToHim = [&](std::vector<Point> const& points)
    {
        float least = Distance(romogg, points.front());
        for (std::size_t i = 1; i < points.size(); ++i)
            for (int step = 0; step <= 100; ++step)
            {
                float const part = step / 100.0f;
                Point const passed{ points[i - 1].x + (points[i].x - points[i - 1].x) * part,
                                    points[i - 1].y + (points[i].y - points[i - 1].y) * part };
                least = (std::min)(least, Distance(romogg, passed));
            }
        return least;
    };
    auto const past = [&](Point spot) { return std::vector<Point>{ healer, { 100.8f, 200.0f }, spot }; };
    auto const round = [&](Point spot) { return std::vector<Point>{ healer, { 109.61f, 212.0f }, spot }; };
    auto const outward = [&](Point spot) { return std::vector<Point>{ healer, spot }; };
    auto const along = [&](std::vector<Point> const& points)
    {
        float length = 0.0f;
        for (std::size_t i = 1; i < points.size(); ++i)
            length += Distance(points[i - 1], points[i]);
        return way(points.back(), length, YardsInBlast(romogg, points));
    };
    // The way the choice takes, by the same rule its ways were made with.
    auto const chosenWay = [&](auto pointsTo)
    {
        choice = choose(healer,
                        [&](std::size_t i, Point spot)
                        {
                            std::vector<Point> const points = pointsTo(i, spot);
                            return points.empty() ? wall(spot) : along(points);
                        });
        return choice.index < 0 ? std::vector<Point>{ romogg }
                                : pointsTo(static_cast<std::size_t>(choice.index), spots[choice.index]);
    };
    std::vector<Point> const none;
    std::vector<Point> taken = chosenWay(
        [&](std::size_t i, Point spot)
        { return i < 10 || i >= 48 ? none : i >= 18 && spot.y > 212.0f ? round(spot) : past(spot); });
    quick(nearestToHim(taken) >= 9.6f, "seed 5's healer: a way round, found later in the list, not the one past him");
    quick(choice.shortest >= 10 && choice.shortest < 18 && nearestToHim(past(spots[choice.shortest])) < 0.81f,
          "where the shortest of the first 8 valid ways led past him");
    taken = chosenWay([&](std::size_t i, Point spot) { return i < 10 ? none : i < 48 ? past(spot) : outward(spot); });
    quick(nearestToHim(taken) >= 9.6f && choice.index >= 48,
          "every farther way leads past him: a close spot on its side");
    quick(choice.tried == 19 && choice.valid == 9, "found at the 19th try, not after all 48 farther ones");
    taken = chosenWay([&](std::size_t i, Point spot) { return i < 10 ? none : past(spot); });
    quick(choice.index >= 10 && nearestToHim(taken) < 0.81f, "every way leads past him: it takes one all the same");
    check(failed == 0, "patch 0109's cases above");

    std::cout << "brc rules: ok\n";
    return 0;
}
