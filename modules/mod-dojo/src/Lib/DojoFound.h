// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_FOUND_H
#define MOD_DOJO_FOUND_H

#include <algorithm>
#include <cstdint>
#include <string>
#include <vector>

// The level 90 foundation stimuli's lines (dojo/leeroy_dojo/realm/found.py holds the contract and the bars) and their
// before and after comparisons. Training builds only use them; nothing here touches the game.
namespace Dojo::Found
{
// A non-negative decimal with six places; anything not finite, below zero or above 1e12 is "invalid", so the judge
// reads no data rather than a wrong number.
std::string Decimal6(double value);

// The same elements, in any order, each as often.
template <typename T>
bool SameSet(std::vector<T> a, std::vector<T> b)
{
    std::sort(a.begin(), a.end());
    std::sort(b.begin(), b.end());
    return a == b;
}

struct LiftSnapshot
{
    uint32_t level;
    std::vector<uint64_t> items;    // equipped item guids
    std::vector<uint32_t> talents;  // talent spells
    uint32_t guild;
    uint32_t map;
    double x, y, z;
};

struct RegearSnapshot
{
    std::vector<uint64_t> items;  // equipped item guids
    std::vector<uint32_t> mail;   // mail ids
};

// regen and interrupted are the core's mana regen fields; interruptPct is the share of the Spirit-based part that goes
// on in combat (SPELL_AURA_MOD_MANA_REGEN_INTERRUPT, at most 100), which separates it from mp5.
std::string FormatRegen(uint32_t guid, uint32_t playerClass, uint32_t level, double spirit, double intellect,
                        double regen, double interrupted, uint32_t interruptPct);
std::string FormatEquip(uint32_t guid, uint32_t level, uint32_t item, uint32_t required, uint32_t error, bool equipped);
std::string FormatLift(uint32_t guid, bool journal, LiftSnapshot const& before, LiftSnapshot const& after);
std::string FormatRegear(uint32_t guid, uint32_t level, RegearSnapshot const& before, RegearSnapshot const& after);
std::string FormatArena(uint32_t level, uint32_t arenaType, bool queued, uint32_t bracket);

// F10: one arena charter packet. bot: queued on a bot's session for playerbots to run, not handled the way a client's
// packet is. level: the level the handler checks. cap: MaxPlayerLevel read right after the handler.
enum class CharterStep : uint8_t { Buy, Sign, Offer, Invite };
std::string FormatCharter(CharterStep step, bool bot, uint32_t level, bool effect, bool tooLow, uint32_t cap);

// The client packets the stimuli hand to the core's handlers, as the bytes after the opcode, field for field in the
// order each handler reads them (core Handlers/PetitionsHandler.cpp, ArenaTeamHandler.cpp, BattleGroundHandler.cpp):
// integers little-endian, a guid as its raw uint64, a string with its NUL.
using Bytes = std::vector<uint8_t>;
Bytes PetitionBuy(uint64_t npc, std::string const& name, uint32_t clientIndex);
Bytes PetitionSign(uint64_t charter);
Bytes OfferPetition(uint64_t charter, uint64_t player);
// An arena charter's turn-in, with the five emblem fields (all 0) the handler reads after it destroys the charter.
Bytes TurnInArenaPetition(uint64_t charter);
Bytes ArenaTeamInvite(uint32_t team, std::string const& name);
// Alone and unrated.
Bytes JoinArena(uint64_t battlemaster, uint8_t slot);
}  // namespace Dojo::Found

#endif
