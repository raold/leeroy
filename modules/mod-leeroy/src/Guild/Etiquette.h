// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_GUILD_ETIQUETTE_H
#define MOD_LEEROY_GUILD_ETIQUETTE_H

#include <cstdint>

namespace Leeroy::Guild
{
// Leeroy.Etiquette.* (Enable, Marks, PullTimer, ReadyCheck), on .reload config.
void ReloadEtiquette();
// The playerbots ready check hook and the dungeon-clear pull gate, when the build has them. Once, at start.
void InstallEtiquetteHooks();
// World tick: his bar running out, the bot leaders' rituals, the paced answers, the marks.
void TickEtiquette(std::uint32_t diffMs);
// His DBM bar and raid lines, his ready checks, answers and marks.
void AddEtiquetteScripts();
}

#endif
