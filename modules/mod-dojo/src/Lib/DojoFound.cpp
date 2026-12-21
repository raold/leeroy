// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFound.h"

#include <cmath>
#include <cstdio>

namespace Dojo::Found
{
std::string Decimal6(double value)
{
    if (!std::isfinite(value) || value < 0 || value > 1e12)
        return "invalid";
    long long const scaled = std::llround(value * 1e6);
    char out[48];
    std::snprintf(out, sizeof(out), "%lld.%06lld", scaled / 1000000, scaled % 1000000);
    return out;
}

std::string FormatRegen(uint32_t guid, uint32_t playerClass, uint32_t level, double spirit, double intellect,
                        double regen, double interrupted, uint32_t interruptPct)
{
    return "dojo_found_regen guid=" + std::to_string(guid) + " class=" + std::to_string(playerClass) +
           " level=" + std::to_string(level) +
           " spirit=" + Decimal6(spirit) + " intellect=" + Decimal6(intellect) + " regen=" + Decimal6(regen) +
           " interrupted=" + Decimal6(interrupted) + " interrupt_pct=" + std::to_string(interruptPct);
}

std::string FormatEquip(uint32_t guid, uint32_t level, uint32_t item, uint32_t required, uint32_t error, bool equipped)
{
    return "dojo_found_equip guid=" + std::to_string(guid) + " level=" + std::to_string(level) +
           " item=" + std::to_string(item) +
           " required=" + std::to_string(required) + " error=" + std::to_string(error) +
           " equipped=" + (equipped ? "1" : "0");
}

std::string FormatLift(uint32_t guid, bool journal, LiftSnapshot const& before, LiftSnapshot const& after)
{
    double const dx = after.x - before.x, dy = after.y - before.y, dz = after.z - before.z;
    auto flag = [](bool same) { return same ? "1" : "0"; };
    return "dojo_found_lift guid=" + std::to_string(guid) + " from=" + std::to_string(before.level) +
           " to=" + std::to_string(after.level) + " journal=" + flag(journal) +
           " items=" + std::to_string(before.items.size()) + " items_same=" + flag(SameSet(before.items, after.items)) +
           " talents=" + std::to_string(before.talents.size()) +
           " talents_same=" + flag(SameSet(before.talents, after.talents)) +
           " guild_same=" + flag(before.guild == after.guild) + " map_same=" + flag(before.map == after.map) +
           " moved=" + Decimal6(std::sqrt(dx * dx + dy * dy + dz * dz));
}

std::string FormatRegear(uint32_t guid, uint32_t level, RegearSnapshot const& before, RegearSnapshot const& after)
{
    return "dojo_found_regear guid=" + std::to_string(guid) + " level=" + std::to_string(level) +
           " items_same=" + (SameSet(before.items, after.items) ? "1" : "0") +
           " mail_same=" + (SameSet(before.mail, after.mail) ? "1" : "0");
}

std::string FormatArena(uint32_t level, uint32_t arenaType, bool queued, uint32_t bracket)
{
    return "dojo_found_arena level=" + std::to_string(level) + " type=" + std::to_string(arenaType) +
           " queued=" + (queued ? "1" : "0") + " bracket=" + std::to_string(bracket);
}

std::string FormatCharter(CharterStep step, bool bot, uint32_t level, bool effect, bool tooLow, uint32_t cap)
{
    char const* const name = step == CharterStep::Buy ? "buy" : step == CharterStep::Sign ? "sign"
        : step == CharterStep::Offer ? "offer" : "invite";
    return std::string("dojo_found_charter step=") + name + " path=" + (bot ? "bot" : "client") +
           " level=" + std::to_string(level) + " effect=" + (effect ? "1" : "0") + " too_low=" + (tooLow ? "1" : "0") +
           " cap=" + std::to_string(cap);
}

namespace
{
void Int(Bytes& out, uint64_t value, std::size_t size)
{
    for (std::size_t i = 0; i < size; ++i)
        out.push_back(uint8_t(value >> (8 * i)));
}

void Str(Bytes& out, std::string const& value)
{
    out.insert(out.end(), value.begin(), value.end());
    out.push_back(0);
}
}  // namespace

Bytes PetitionBuy(uint64_t npc, std::string const& name, uint32_t clientIndex)
{
    Bytes out;
    Int(out, npc, 8);
    Int(out, 0, 4);
    Int(out, 0, 8);
    Str(out, name);
    Str(out, std::string());
    for (int i = 0; i < 7; ++i)
        Int(out, 0, 4);
    Int(out, 0, 2);
    for (int i = 0; i < 3; ++i)
        Int(out, 0, 4);
    for (int i = 0; i < 10; ++i)
        Str(out, std::string());
    Int(out, clientIndex, 4);
    Int(out, 0, 4);
    return out;
}

Bytes PetitionSign(uint64_t charter)
{
    Bytes out;
    Int(out, charter, 8);
    Int(out, 0, 1);
    return out;
}

Bytes OfferPetition(uint64_t charter, uint64_t player)
{
    Bytes out;
    Int(out, 0, 4);
    Int(out, charter, 8);
    Int(out, player, 8);
    return out;
}

Bytes TurnInArenaPetition(uint64_t charter)
{
    Bytes out;
    Int(out, charter, 8);
    for (int i = 0; i < 5; ++i)
        Int(out, 0, 4);
    return out;
}

Bytes ArenaTeamInvite(uint32_t team, std::string const& name)
{
    Bytes out;
    Int(out, team, 4);
    Str(out, name);
    return out;
}

Bytes JoinArena(uint64_t battlemaster, uint8_t slot)
{
    Bytes out;
    Int(out, battlemaster, 8);
    Int(out, slot, 1);
    Int(out, 0, 1);
    Int(out, 0, 1);
    return out;
}
}  // namespace Dojo::Found
