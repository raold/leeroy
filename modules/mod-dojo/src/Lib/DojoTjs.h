// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent's dojo lines: the observer's run lines (Task 10's contract, as the PM ruled it on
// 2026-12-22) and the stimuli's (DojoTjsStim.h; src/Runtime/DojoTjsStimulus.cpp). What the gate's judge
// (dojo/leeroy_dojo/realm/tjs.py) reads, each line with tjs.py's fields in order.

#ifndef MOD_DOJO_TJS_H
#define MOD_DOJO_TJS_H

#include "DojoDungeon.h"

#include <array>
#include <bitset>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::Tjs
{
// The bosses, in the instance's encounter order (mod-leeroy's TempleOfTheJadeSerpent.h: Wise Mari 0 to the Sha of
// Doubt 3).
enum class Boss : uint8_t
{
    Mari,
    Lorewalker,
    Liu,
    Sha
};
inline constexpr std::size_t BossCount = 4;
char const* BossName(Boss boss);  // mari, lorewalker, liu, sha
std::optional<Boss> BossFromName(std::string_view name);

// S4's Lorewalker wipes: the three registered cases, then the Scroll's slow return (C1, as amended).
enum class LorewalkerCase : uint8_t
{
    Suns2,
    Strife6,
    PerilDead,
    ScrollDecay
};
inline constexpr std::size_t LorewalkerCaseCount = 4;
char const* LorewalkerCaseName(LorewalkerCase lorewalkerCase);  // suns2, strife6, peril-dead, scroll-decay
std::optional<LorewalkerCase> LorewalkerCaseFromName(std::string_view name);

// How the Scroll came back after a wipe: mod-leeroy's tjs_scroll_back path, or none seen.
enum class ScrollPath : uint8_t
{
    None,
    Object,
    SpawnId
};
char const* ScrollPathName(ScrollPath path);  // none, object, spawn_id

// Lorewalker's story, as GetData(DATA_LOREWALKER_VARIANT) gives it: 0 none, 1 suns, 2 trial.
enum class Variant : uint8_t
{
    None,
    Suns,
    Trial
};
char const* VariantName(Variant variant);  // none, suns, trial
std::optional<Variant> VariantFromName(std::string_view name);

enum class Role : uint8_t
{
    Tank,
    Healer,
    Dps
};
char const* RoleName(Role role);  // tank, healer, dps

// The floor under a hit's victim, from Map::GetHeight at its x, y (C6), never from its z.
enum class FloorBand : uint8_t
{
    Wading,
    Lower,
    Dry,
    Unknown  // no floor under the victim (GetHeight found none): never dry (C6 reads it as no data)
};
char const* FloorBandName(FloorBand band);  // wading, lower, dry, unknown

using FightLine = Dungeon::FightLine<Boss>;
// One boss pull; the variant is Lorewalker's story, none for the other bosses.
std::string FormatFight(FightLine const& line, Variant variant);

// Each pull's last line (PM 2026-12-24), which no gate reads: how it ended, the boss's health and distance from home as
// he last fought, and who was still alive.
enum class PullEnd : uint8_t
{
    Kill,
    Wipe,    // the whole party died in it
    Reset,   // the boss left the fight with members alive
    Lost,    // the party left
    Unknown  // no kill, and nobody read who was alive
};
struct EndLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    Boss boss = Boss::Mari;
    PullEnd result = PullEnd::Unknown;
    uint64_t ms = 0;
    std::optional<double> bossPct;  // the last reading while he fought; Lorewalker's is his foes'
    std::optional<uint32_t> alive;
    std::optional<double> homeYards;  // where he left the fight, else the last reading; none for Lorewalker
    std::optional<uint8_t> evade;     // the core's EvadeReason, when the boss himself evaded
};
std::string FormatEnd(EndLine const& line);

// One hit of a spell C7 reports (spell 0 is the Sha's melee), as a share of the victim's maximum health in percent.
struct Hit
{
    uint32_t spell = 0;
    uint32_t victim = 0;  // the member's number, from 1
    Role role = Role::Dps;
    uint32_t src = 0;  // the caster's entry
    uint32_t ms = 0;   // from the pull
    FloorBand band = FloorBand::Dry;
    double pct = 0.0;
};
std::string FormatHit(Hit const& hit);

// One member at the run's close (G10).
struct XpLine
{
    uint32_t member = 0;  // the member's number, from 1
    uint32_t level = 0;
    uint32_t gained = 0;  // OnPlayerGiveXP's kill amounts, before rest
    uint32_t needed = 0;
    uint32_t libElitesKilled = 0;
    Variant variant = Variant::None;
    uint32_t gained5 = 0;    // each kill's Gained5, summed, then rounded
    uint32_t deadKills = 0;  // paying kills the member was dead for
    uint32_t payingKills = 0;
};
std::string FormatXp(XpLine const& line);

// Five living members of one level are paid xp_in_group_rate(5) x L / 5L = 1.4 / 5 of a kill (KillRewarder.cpp:226,
// 261). Gained5 is a kill's amount scaled back to that share from the rate the core paid it at
// (OnPlayerRewardKillRewarder); none for a rate that cannot scale it (zero, negative, not finite).
inline constexpr double FiveMemberRate = 0.28;
std::optional<double> Gained5(uint32_t amount, double xpRate);

// The judge's MECH fields, in its order. Three are rates (IsRate) and one a code (the variant); the rest are counts
// and flags.
enum class MechId : std::size_t
{
    DoneMask,
    Waters,
    Burst,
    BubbleDmg,
    Phase1Ms,
    HydroVolleys,
    HydroPairs,
    HydroMembersMax,
    WashSeen,
    WashTicks,
    WashHitsMax,
    Variant,
    SunsDead,
    ZaoCorrupted,
    IntensityMax59051,
    IntensityMax59726,
    UltimateCasts,
    EssencePct,
    YulonPct,
    JadeFirePuddles,
    JadeFireStreakSMax,
    BoundsCasts,
    BoundsByFigments,
    BoundsExpired,
    GatheringDoubtSeen,
    ReleaseHeals,
    TouchDispels,
    SunsSelectable,
    SunMsMax,
    ShasReleased,
    ShaMsMax,
    ShasMeleeHit,
    DoorMariWrong,
    DoorMariSamples,  // her door loaded in her own fight; 0 leaves door_mari_wrong unread
    TwinOpened,
    TwinAfterMs,
    ExitsOpened,
    ExitsAfterMs,
    DoorsEarly,
    DoorShaWrong,
    DoorShaSamples,
    Kill17Ms,
    LiuSummoned,
    LiuAfterMs,
    MariLoot,
    MariCredit,
    LiuLoot,
    LiuCredit,
    LoreCredit,
    LoreHolder,
    LoreLoot,
    FirstLootEmpty,
    FigmentsExpected,
    FigmentsMade,
    FigmentsWrong,
    Water4ToBurstMs,
    BurstEndToBubbleGoneMs,
    BubbleStuckPulls,
    BubbleGoneSeen,
    LethalToBreathMs,
    LethalSeen,
    BreathToDoneMs,
    WatersTicks,
    WatersHits,
    WatersHitsDry,
    MariReach,
    WatersHitsWading,
    WatersHitsUnknown,
    TouchApplications,
    TouchHoldersMax,
    NothingnessPulses,
    NothingnessHits,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "done_mask", "waters", "burst", "bubble_dmg", "phase1_ms", "hydro_volleys", "hydro_pairs", "hydro_members_max",
    "wash_seen", "wash_ticks", "wash_hits_max", "variant", "suns_dead", "zao_corrupted", "intensity_max_59051",
    "intensity_max_59726", "ultimate_casts", "essence_pct", "yulon_pct", "jade_fire_puddles", "jade_fire_streak_s_max",
    "bounds_casts", "bounds_by_figments", "bounds_expired", "gathering_doubt_seen", "release_heals", "touch_dispels",
    "suns_selectable", "sun_ms_max", "shas_released", "sha_ms_max", "shas_melee_hit", "door_mari_wrong",
    "door_mari_samples", "twin_opened", "twin_after_ms", "exits_opened", "exits_after_ms", "doors_early",
    "door_sha_wrong", "door_sha_samples", "kill17_ms", "liu_summoned", "liu_after_ms", "mari_loot", "mari_credit",
    "liu_loot", "liu_credit", "lore_credit", "lore_holder", "lore_loot", "first_loot_empty",
    "figments_expected", "figments_made", "figments_wrong", "water4_to_burst_ms",
    "burst_end_to_bubble_gone_ms", "bubble_stuck_pulls", "bubble_gone_seen", "lethal_to_breath_ms", "lethal_seen",
    "breath_to_done_ms", "waters_ticks", "waters_hits", "waters_hits_dry", "mari_reach", "waters_hits_wading",
    "waters_hits_unknown", "touch_applications", "touch_holders_max", "nothingness_pulses", "nothingness_hits"
};
static_assert(
    [] {
        for (char const* name : MechNames)
            if (!name)
                return false;
        return true;
    }(),
    "every mech field has a name");

constexpr bool IsRate(MechId id)
{
    return id == MechId::EssencePct || id == MechId::YulonPct || id == MechId::MariReach;
}

// The fields a boss's kill pull writes (PM 2026-12-23): FormatMech prints one that nothing wrote as na, so a run
// without that kill never reads as a measured 0. Run::Close writes seven of them from the last pull without a kill
// (Mari's waters, burst and her two chain times, A12 and A20; Liu's chain and lethal_seen, A10 and Q17), so those are
// na only for a boss never pulled.
constexpr bool KillOnly(MechId id)
{
    switch (id)
    {
        case MechId::Waters: case MechId::Burst: case MechId::BubbleDmg: case MechId::Phase1Ms:
        case MechId::HydroVolleys: case MechId::HydroPairs: case MechId::HydroMembersMax: case MechId::WashSeen:
        case MechId::WashTicks: case MechId::WashHitsMax: case MechId::MariReach: case MechId::MariLoot:
        case MechId::MariCredit: case MechId::Water4ToBurstMs: case MechId::BurstEndToBubbleGoneMs:
        case MechId::SunsDead: case MechId::ZaoCorrupted: case MechId::IntensityMax59051:
        case MechId::IntensityMax59726: case MechId::UltimateCasts: case MechId::SunsSelectable: case MechId::SunMsMax:
        case MechId::ShasReleased: case MechId::ShaMsMax: case MechId::ShasMeleeHit: case MechId::LoreCredit:
        case MechId::LoreHolder: case MechId::LoreLoot: case MechId::FirstLootEmpty:
        case MechId::EssencePct: case MechId::YulonPct: case MechId::JadeFirePuddles: case MechId::JadeFireStreakSMax:
        case MechId::LiuLoot: case MechId::LiuCredit: case MechId::LethalToBreathMs: case MechId::LethalSeen:
        case MechId::BreathToDoneMs:
        case MechId::BoundsCasts: case MechId::BoundsByFigments: case MechId::BoundsExpired:
        case MechId::GatheringDoubtSeen: case MechId::ReleaseHeals: case MechId::TouchDispels:
        case MechId::FigmentsExpected: case MechId::FigmentsMade: case MechId::FigmentsWrong:
            return true;
        default:
            return false;
    }
}

struct Mech
{
    std::array<uint32_t, std::size_t(MechId::Count)> values{};  // a rate's slot and the variant's stay 0
    std::array<double, std::size_t(MechId::Count)> rates{};
    std::bitset<std::size_t(MechId::Count)> written;  // every accepted write marks its field (KillOnly's na)
    Variant variant = Variant::None;

    // FormatMech reads a rate field's rate slot and every other field's count slot: a value for the wrong slot, or a
    // count for the variant (SetVariant's), is refused (#710 review r1 M9, r2 A22). A Raise below the slot's value is
    // accepted and keeps the higher one.
    static bool CountSlot(MechId id) { return !IsRate(id) && id != MechId::Variant; }
    bool Add(MechId id, uint32_t n = 1)
    {
        if (!CountSlot(id))
            return false;
        values[std::size_t(id)] += n;
        written.set(std::size_t(id));
        return true;
    }
    bool Raise(MechId id, uint32_t value)
    {
        if (!CountSlot(id))
            return false;
        if (value > values[std::size_t(id)])
            values[std::size_t(id)] = value;
        written.set(std::size_t(id));
        return true;
    }
    bool Set(MechId id, uint32_t value)
    {
        if (!CountSlot(id))
            return false;
        values[std::size_t(id)] = value;
        written.set(std::size_t(id));
        return true;
    }
    bool Flag(MechId id, bool on)
    {
        if (!CountSlot(id))
            return false;
        values[std::size_t(id)] = on ? 1 : 0;
        written.set(std::size_t(id));
        return true;
    }
    bool SetRate(MechId id, double value)
    {
        if (!IsRate(id))
            return false;
        rates[std::size_t(id)] = value;
        written.set(std::size_t(id));
        return true;
    }
    void SetVariant(Variant value) { variant = value; }
};

// The open line starts a run's span, at its first player in, and the mech line closes it; both name the instance,
// which the sets runner pairs with the dc record (the judge reads neither instance). The open line also carries the
// force the training build's hook applied, which the judge reads for A9 and the per-variant bars (A21 Q2). A rate
// below zero, not finite or too large is written "invalid", which the judge reads as no data.
std::string FormatOpen(uint32_t instance, Variant forced);
std::string FormatMech(uint32_t instance, Mech const& mech);

// S4's reading. The Scroll's slow case adds its corpse's wait, its unlooted gold and the story's new start.
struct LorewalkerWipe
{
    LorewalkerCase lorewalkerCase = LorewalkerCase::Suns2;
    bool trial = false;  // the variant read back: the trial, else the suns
    uint32_t scrollBackMs = 0;
    ScrollPath scrollPath = ScrollPath::None;
    uint32_t scrollBacks = 0;  // tjs_scroll_back lines seen after the wipe
    uint32_t foesLeft = 0;    // at the reading
    uint32_t foesGoneMs = 0;  // from the wipe to the first sample with none left, read long
    uint32_t sunsNext = 0;
    uint32_t doneAtDeath = 0;
    bool nextDone = false;
    uint32_t scrollDeadS = 0;
    bool scrollLooted = false;
    bool storyAgain = false;
};

std::string FormatWipeStim(bool phase3, uint32_t summonsLeft, uint32_t liuBackMs, bool phase2Again);
// The auras the fixture still holds one second after the kill, each with its caster's entry (0 for a player).
std::string FormatQuickKillStim(Boss boss, uint32_t killMs, std::vector<uint32_t> const& aurasLeft,
                                std::vector<uint32_t> const& casters);
std::string FormatLorewalkerWipeStim(LorewalkerWipe const& wipe);
// ultimateAura: Ultimate Power's aura was seen on Strife. intensityOn: Intensity's own aura was on him one second after
// the first blow that landed; none when that second never came. blowsLanded: the fixture's, on Strife in his fight;
// sinceBlowMs: from the first of them to this line, none without one.
std::string FormatS7aStim(uint32_t stack10Ms, uint32_t ultimateMs, uint32_t intensityAfter, uint32_t ultimateCasts,
                          bool ultimateAura, std::optional<bool> intensityOn, uint32_t blowsLanded,
                          std::optional<uint32_t> sinceBlowMs);
std::string FormatS7bStim(uint32_t releaseHeals, uint32_t figmentDeadMs);
std::string FormatRestartStim(uint32_t killsSaved, bool twinOpen, bool exitsOpen, uint32_t liuMs);
// S5's first Bounds (A30): backMs from its last figment's death, fightsMs from his return; none when it didn't get there.
// reason: what ended it (ReasonName), na while it still holds.
std::string FormatBoundsStim(uint32_t living, uint32_t figmentsMade, bool held, std::optional<uint32_t> backMs,
                             std::optional<uint32_t> fightsMs, std::string_view reason);
std::string FormatFigmentsStim(uint32_t living, uint32_t figmentsMade, uint32_t killedBeforeMs,
                               uint32_t touchApplications, uint32_t touchHoldersMax);
// Yards with two decimals (Dungeon::Rate).
std::string FormatEntranceStim(bool arrived, float arrivalDist, uint32_t bots, uint32_t botsMsMax, float exitDist,
                               bool refused79);
}  // namespace Dojo::Tjs

#endif
