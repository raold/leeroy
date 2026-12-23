// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTjsRun.h"

namespace Dojo::Tjs
{
std::optional<Boss> HitBoss(uint32_t)
{
    return std::nullopt;
}

FloorBand BandOf(float, float, bool)
{
    return FloorBand::Dry;
}

std::optional<Door> DoorOf(uint32_t)
{
    return std::nullopt;
}

Run::Run(uint32_t instance, uint64_t) : instance(instance) { }

std::vector<std::string> Run::Tick(std::array<uint8_t, BossCount> const&, Sample const&, uint64_t)
{
    return {};
}

void Run::TankDamage(uint32_t, uint32_t, uint32_t) { }

void Run::Prepared(uint32_t, uint32_t, uint64_t) { }

void Run::Cast(uint32_t, uint32_t, uint64_t) { }

void Run::SpellHit(Who, uint32_t, HitInfo const&, uint64_t) { }

std::optional<std::string> Run::Lost(Who, uint64_t, uint32_t, uint64_t)
{
    return std::nullopt;
}

void Run::Heal(uint32_t, uint32_t, uint32_t) { }

void Run::Damage(Who, bool, Who, uint32_t, uint64_t) { }

void Run::AuraApplied(Who, uint32_t, uint32_t, uint32_t, uint64_t) { }

void Run::AuraRemoved(Who, uint32_t, AuraEnd, uint64_t) { }

void Run::Created(Who, uint64_t) { }

void Run::Died(Who, Death const&, uint64_t) { }

void Run::Credited(uint32_t, bool) { }

void Run::DoorChanged(uint32_t, bool, std::array<uint8_t, BossCount> const&, uint64_t) { }

void Run::Entered(uint64_t, uint32_t, uint32_t) { }

void Run::KillRate(uint64_t, double) { }

void Run::XpGained(uint64_t, uint32_t) { }

std::vector<std::string> Run::Close(uint64_t)
{
    return {};
}

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const&, Sample const&, uint64_t)
{
    return {};
}

std::string_view RunSetup::Force(Variant)
{
    return {};
}

void RunSetup::Clear() { }

Variant RunSetup::Consume(uint32_t)
{
    return Variant::None;
}

std::optional<Variant> RunSetup::ForcedOf(uint32_t) const
{
    return std::nullopt;
}

bool RunSetup::ZeroXp(uint32_t, uint64_t)
{
    return false;
}
}  // namespace Dojo::Tjs
