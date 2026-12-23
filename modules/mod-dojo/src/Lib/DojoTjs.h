// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent's dojo lines, the stimuli's for now (DojoTjsStim.h; src/Runtime/DojoTjsStimulus.cpp):
// what the gate's judge (dojo/leeroy_dojo/realm/tjs.py) reads, each line with tjs.py's STIM fields in order.

#ifndef MOD_DOJO_TJS_H
#define MOD_DOJO_TJS_H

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
std::string FormatS7aStim(uint32_t stack10Ms, uint32_t ultimateMs, uint32_t intensityAfter, uint32_t ultimateCasts);
std::string FormatS7bStim(uint32_t releaseHeals, uint32_t figmentDeadMs);
std::string FormatRestartStim(uint32_t killsSaved, bool twinOpen, bool exitsOpen, uint32_t liuMs);
std::string FormatFigmentsStim(uint32_t living, uint32_t figmentsMade, uint32_t killedBeforeMs,
                               uint32_t touchApplications, uint32_t touchHoldersMax);
// Yards with two decimals (Dungeon::Rate).
std::string FormatEntranceStim(bool arrived, float arrivalDist, uint32_t bots, uint32_t botsMsMax, float exitDist,
                               bool refused79);
}  // namespace Dojo::Tjs

#endif
