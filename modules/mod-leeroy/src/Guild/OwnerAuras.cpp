// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "OwnerAuras.h"
#include "GuildPorts.h"
#include "LeeroyOwnerAuras.h"
#include "LeeroyOwnerBolts.h"
#include "LeeroyOwnerPet.h"
#include "LeeroySwitch.h"
#include "CharmInfo.h"
#include "Config.h"
#include "Creature.h"
#include "DBCStores.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "Pet.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "Spell.h"
#include "SpellAuraDefines.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#if __has_include("SpellHistory.h")
#include "SpellHistory.h"
#endif
#include <algorithm>
#include <atomic>
#include <chrono>
#include <functional>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace Leeroy::Guild
{
namespace
{
std::uint64_t NowMs()
{
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

OwnerAuraSpell LookupSpell(std::uint32_t spell)
{
    SpellInfo const* info = sSpellMgr->GetSpellInfo(spell);
    if (!info)
        return OwnerAuraSpell::Unknown;
    for (std::uint8_t i = 0; i < MAX_SPELL_EFFECTS; ++i)
        if (info->Effects[i].IsUnitOwnedAuraEffect() && info->Effects[i].ApplyAuraName != SPELL_AURA_NONE)
            return OwnerAuraSpell::Ok;
    return OwnerAuraSpell::NotAnAura;
}

// The instant-bolts carrier listed is skipped with owner_aura_invalid reason=reserved, once per config load.
OwnerAuraSpell Lookup(std::uint32_t spell)
{
    return ReserveInstantBoltsCarrier(spell, LookupSpell(spell));
}

// One configured list: his own auras (Leeroy.OwnerAuras) or his pets' (Leeroy.OwnerPetAuras). The world
// thread loads it, checks it against the spell store on the first tick after a load (at startup the config
// loads before the spells do) and runs the passes; the hooks (map threads) read the checked list, note how a
// listed aura came off and wake the next pass, under the lock.
class Keeper
{
public:
    Keeper(char const* key, char const* name, char const* invalid) : _key(key), _name(name), _invalid(invalid) { }

    // World thread, at each config load.
    void Reload()
    {
        OwnerAuraList const list = ParseOwnerAuras(sConfigMgr->GetOption<std::string>(_key, ""));
        for (std::string const& entry : list.rejected)
            LOG_WARN("module.leeroy", "{} entry=\"{}\" reason=not_a_spell_id", _invalid, entry);
        _configured = list.spells;
        _checked = false;
    }

    // World thread: the checked list when a pass is due, else nothing.
    std::vector<std::uint32_t> Due(std::uint32_t diffMs)
    {
        if (!_checked)
            Check();
        if (!_any.load() || !GuildEnabled() || !_pass.Due(diffMs, _woken.exchange(false)))
            return {};
        std::lock_guard<std::mutex> guard(_lock);
        return _spells;
    }

    // Any thread.
    bool Any() const { return _any.load(std::memory_order_relaxed); }
    void Wake() { _woken.store(true); }
    void Note(std::uint32_t spell, OwnerAuraWhy why)
    {
        {
            std::lock_guard<std::mutex> guard(_lock);
            if (std::find(_spells.begin(), _spells.end(), spell) == _spells.end())
                return;
            _reasons.Note(spell, why);
        }
        _woken.store(true);
    }

    // World thread, in a pass.
    OwnerAuraWhy Why(std::uint32_t spell)
    {
        std::lock_guard<std::mutex> guard(_lock);
        return _reasons.Peek(spell);
    }
    void Restored(std::uint32_t spell)
    {
        std::lock_guard<std::mutex> guard(_lock);
        _reasons.Forget(spell);
    }

private:
    void Check()
    {
        _checked = true;
        OwnerAuraChecked const result = CheckOwnerAuras(_configured, Lookup);
        for (auto const& [spell, why] : result.invalid)
            LOG_WARN("module.leeroy", "{} spell={} reason={}", _invalid, spell, OwnerAuraSpellName(why));
        {
            std::lock_guard<std::mutex> guard(_lock);
            _spells = result.spells;
            _reasons.Clear();
        }
        _any.store(!result.spells.empty());
        if (!result.spells.empty())
        {
            std::string list;
            for (std::uint32_t spell : result.spells)
                list += (list.empty() ? "" : ",") + std::to_string(spell);
            LOG_INFO("module.leeroy", "{} spells={}", _name, list);
        }
        else if (_wasOn)
            LOG_INFO("module.leeroy", "{} off", _name);
        _wasOn = !result.spells.empty();
    }

    char const* _key;
    char const* _name;
    char const* _invalid;
    std::vector<std::uint32_t> _configured;
    bool _checked = true;
    bool _wasOn = false;
    OwnerAuraPass _pass;

    std::mutex _lock;
    std::vector<std::uint32_t> _spells;
    OwnerAuraReasons _reasons;
    std::atomic<bool> _any{false};
    std::atomic<bool> _woken{false};
};

Keeper own("Leeroy.OwnerAuras", "owner_auras", "owner_aura_invalid");
Keeper pets("Leeroy.OwnerPetAuras", "owner_pet_auras", "owner_pet_aura_invalid");
// World thread: his controlled pet and his guardians log apart, each once a minute per spell and outcome.
OwnerAuraLogGate ownGate;
OwnerAuraLogGate petGate;
OwnerAuraLogGate guardianGate;

bool IsHis(ObjectGuid owner)
{
    return owner.IsPlayer() && owner.GetCounter() == HumanGuid();
}

OwnerAuraWhy WhyOf(AuraRemoveMode mode)
{
    switch (mode)
    {
        case AURA_REMOVE_BY_ENEMY_SPELL: return OwnerAuraWhy::Dispelled;
        case AURA_REMOVE_BY_DEATH: return OwnerAuraWhy::Death;
        case AURA_REMOVE_BY_EXPIRE: return OwnerAuraWhy::Expired;
        case AURA_REMOVE_BY_CANCEL: return OwnerAuraWhy::Cancelled;
        default: return OwnerAuraWhy::Unknown;
    }
}

OwnerAuraState StateOf(Player* player)
{
    OwnerAuraState state;
    if (!player)
        return state;
    state.online = true;
    state.bot = GET_PLAYERBOT_AI(player) && !IsSelfBot(player);
    state.alive = player->IsAlive();
    state.ghost = player->HasPlayerFlag(PLAYER_FLAGS_GHOST);
    state.taxi = player->IsInFlight();
    state.vehicle = player->GetVehicle() != nullptr;
    state.battleground = player->InBattleground() || player->InArena()
        || (player->GetMap() && player->GetMap()->IsBattlegroundOrArena());
    state.teleporting = player->IsBeingTeleported();
    return state;
}

OwnerPetState PetStateOf(Player* player, Creature* pet)
{
    OwnerPetState state;
    if (!pet || !pet->IsInWorld() || pet->IsDuringRemoveFromWorld())
        return state;
    state.present = true;
    state.his = pet->GetOwnerGUID() == player->GetGUID();
    state.alive = pet->IsAlive();
    state.charmed = !pet->GetCharmerGUID().IsEmpty() && pet->GetCharmerGUID() != player->GetGUID();
    return state;
}

// His controlled pet, then the guardians he summoned (Mirror Image, a ghoul, treants): never a totem, a
// companion or a unit he charms, which are not guardians.
std::vector<ObjectGuid> PetsOf(Player* player)
{
    std::vector<std::uint64_t> guardians;
    for (Unit* unit : player->m_Controlled)
        if (unit && unit->IsGuardian())
            guardians.push_back(unit->GetGUID().GetRawValue());
    Pet* pet = player->GetPet();
    std::vector<ObjectGuid> found;
    for (std::uint64_t raw : OwnerPetTargets(pet ? pet->GetGUID().GetRawValue() : 0, guardians))
        found.emplace_back(raw);
    return found;
}

// Cast by the unit on itself, as a GM aura is; true when it stayed on. A finite aura is made permanent (and the
// client told), so a short proc is not re-added and re-announced on a timer.
bool Put(Unit* unit, std::uint32_t spell)
{
    Aura* aura = unit->AddAura(spell, unit);
    if (aura && !aura->IsRemoved() && OwnerAuraMakePermanent(aura->GetMaxDuration()))
    {
        aura->SetMaxDuration(-1);
        aura->SetDuration(-1);   // also flags the client update
    }
    return aura && !aura->IsRemoved() && unit->HasAura(spell);
}

void TickOwn(std::uint32_t diffMs)
{
    std::vector<std::uint32_t> const listed = own.Due(diffMs);
    if (listed.empty())
        return;
    Player* player = FindOnline(HumanGuid());
    std::vector<std::uint32_t> const missing = OwnerAurasToApply(listed, StateOf(player),
        [player](std::uint32_t spell) { return player->HasAura(spell); });
    if (missing.empty())
        return;

    std::uint64_t const now = NowMs();
    for (std::uint32_t spell : missing)
    {
        OwnerAuraWhy const why = own.Why(spell);
        bool const on = Put(player, spell);
        if (on)
            own.Restored(spell);
        if (ownGate.Allow(spell, !on, now))
        {
            if (on)
                LOG_INFO("module.leeroy", "owner_aura_reapplied spell={} why={}", spell, OwnerAuraWhyName(why));
            else
                LOG_INFO("module.leeroy", "owner_aura_refused spell={} why={}", spell, OwnerAuraWhyName(why));
        }
    }
}

void TickPets(std::uint32_t diffMs)
{
    std::vector<std::uint32_t> const listed = pets.Due(diffMs);
    if (listed.empty())
        return;
    Player* player = FindOnline(HumanGuid());
    OwnerAuraState const owner = StateOf(player);
    if (!OwnerAuraBlock(owner).empty())
        return;

    std::uint64_t const now = NowMs();
    ObjectGuid const controlled = player->GetPetGUID();
    for (ObjectGuid const& guid : PetsOf(player))
    {
        // Looked up again for each unit: a pass never holds a pointer across an AddAura.
        Creature* pet = ObjectAccessor::GetCreatureOrPetOrVehicle(*player, guid);
        std::vector<std::uint32_t> const missing = OwnerPetAurasToApply(listed, owner, PetStateOf(player, pet),
            [pet](std::uint32_t spell) { return pet->HasAura(spell); });
        OwnerAuraLogGate& gate = guid == controlled ? petGate : guardianGate;
        for (std::uint32_t spell : missing)
        {
            OwnerAuraWhy const why = pets.Why(spell);
            bool const on = Put(pet, spell);
            if (on)
                pets.Restored(spell);
            if (gate.Allow(spell, !on, now))
            {
                if (on)
                    LOG_INFO("module.leeroy", "owner_pet_aura_reapplied spell={} pet_entry={} why={}", spell,
                        pet->GetEntry(), OwnerAuraWhyName(why));
                else
                    LOG_INFO("module.leeroy", "owner_pet_aura_refused spell={} pet_entry={} why={}", spell,
                        pet->GetEntry(), OwnerAuraWhyName(why));
            }
        }
    }
}

// His instant bolts (Leeroy.Owner.InstantBolts; pure policy: LeeroyOwnerBolts).
//
// The carrier: world thread at startup only, inside SpellMgr::LoadSpellInfoCustomAttributes. Rewritten whatever the
// switch says, so turning it on later needs no restart: the spell is unused, and only he ever carries it.
struct BoltsCarrier
{
    CarrierFacts facts;
    bool ready = false;         // its effect is the casting-time modifier
    std::uint32_t bolts = 0;    // bolt ranks the modifier reaches
};
BoltsCarrier boltsCarrier;

void BoltsSpellLoaded(SpellInfo* spell)
{
    SpellFamilyFlags const flags{spell->SpellFamilyFlags[0], spell->SpellFamilyFlags[1], spell->SpellFamilyFlags[2]};
    if (IsInstantBolt(spell->Id) && InstantBoltsReach(spell->SpellFamilyName, flags))
        ++boltsCarrier.bolts;
    if (spell->Id != kInstantBoltsCarrier)
        return;
    CarrierFacts& facts = boltsCarrier.facts;
    facts.found = true;
    facts.passive = spell->IsPassive();
    facts.permanent = !spell->DurationEntry || spell->GetMaxDuration() == -1;
    facts.family = spell->SpellFamilyName;
    for (SpellEffectInfo const& effect : spell->Effects)
        if (effect.Effect)
            ++facts.effects;
    SpellEffectInfo& modifier = spell->Effects[EFFECT_0];
    facts.effect = modifier.Effect;
    facts.aura = modifier.ApplyAuraName;
    facts.target = modifier.TargetA.GetTarget();
    facts.procFlags = spell->ProcFlags;
    facts.charges = spell->ProcCharges;
    if (!InstantBoltsCarrierProblem(facts).empty())
        return;
    // AuraEffect::CalculateSpellMod builds the modifier from these: op, amount and the family bits it reaches.
    modifier.MiscValue = kSpellModCastingTime;
    modifier.BasePoints = kInstantBoltsBasePoints;
    modifier.DieSides = kInstantBoltsDieSides;
    modifier.RealPointsPerLevel = 0.0f;
    modifier.SpellClassMask = flag96(kInstantBoltsMask[0], kInstantBoltsMask[1], kInstantBoltsMask[2]);
    boltsCarrier.ready = true;
}

// The switch: read at each config load (world thread). The pass runs on the world tick; the aura hooks (map threads)
// wake it when the carrier comes off him, and queue any other player that gets the carrier.
bool boltsOn = false;
bool boltsSweep = false;   // turned off: the next pass takes the carrier off him
OwnerAuraPass boltsPass;
std::atomic<bool> boltsWoken{false};
OwnerAuraLogGate boltsGate;   // applied/refused, and removed per reason
enum BoltsLog : std::uint32_t { BoltsApplied, BoltsRemovedOff, BoltsRemovedNotMage, BoltsRemovedNotHis };
std::mutex boltsStrayLock;
std::vector<ObjectGuid> boltsStrays;
std::atomic<bool> boltsStrayQueued{false};

// A boolean switch: unset is `def`, and a value the core cannot read as a boolean is off, where GetOption<bool> would
// take `def` for it. A config value never holds a line break, so one stands for an unset key.
SwitchValue BoolSwitch(char const* key, bool def)
{
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    return ReadSwitch(raw == unset ? std::nullopt : std::optional<std::string_view>(raw), def);
}

void ReloadInstantBolts()
{
    SwitchValue const value = BoolSwitch("Leeroy.Owner.InstantBolts", true);
    bool const on = value.on;
    if (value.invalid)
        LOG_WARN("module.leeroy", "owner_instant_bolts_invalid reason=switch_not_boolean");
    if (boltsOn && !on)
        boltsSweep = true;
    if (on)
        LOG_INFO("module.leeroy", "owner_instant_bolts on spell={}", kInstantBoltsCarrier);
    else if (boltsOn)
        LOG_INFO("module.leeroy", "owner_instant_bolts off");
    boltsOn = on;
    boltsWoken.store(true);
}

bool IsHisCharacter(Unit const* unit)
{
    return IsOwnerCharacter(unit->IsPlayer(), unit->GetGUID().GetCounter(), HumanGuid());
}

void QueueBoltStray(ObjectGuid guid)
{
    {
        std::lock_guard<std::mutex> guard(boltsStrayLock);
        if (std::find(boltsStrays.begin(), boltsStrays.end(), guid) == boltsStrays.end())
            boltsStrays.push_back(guid);
    }
    boltsStrayQueued.store(true);
}

// Map threads: only he carries it. Any other player that gets it (a GM's .aura or .learn) loses it on the next world
// tick it is in the world (it stays queued through a loading screen), never inside the application, while the core
// is still working on that player's aura lists. A creature takes no spell modifier at all (Player::AddSpellMod), so
// one never casts faster for it.
void BoltsAuraApplied(Unit* unit, Aura* aura)
{
    if (!aura || aura->GetId() != kInstantBoltsCarrier || !unit || !unit->IsPlayer() || IsHisCharacter(unit))
        return;
    QueueBoltStray(unit->GetGUID());
}

void SweepBoltStrays(std::uint64_t now)
{
    std::vector<ObjectGuid> strays;
    {
        std::lock_guard<std::mutex> guard(boltsStrayLock);
        strays.swap(boltsStrays);
    }
    for (ObjectGuid const& guid : strays)
    {
        // A loading screen takes a player out of the world but keeps the character; a logout deletes it.
        Player* player = ObjectAccessor::FindConnectedPlayer(guid);
        bool const inWorld = player && player->IsInWorld() && !player->IsDuringRemoveFromWorld();
        switch (InstantBoltsStrayStep(player != nullptr, inWorld, player && IsHisCharacter(player),
            inWorld && player->HasAura(kInstantBoltsCarrier)))
        {
            case InstantBoltsStray::Drop:
                break;
            case InstantBoltsStray::Wait:
                QueueBoltStray(guid);
                break;
            case InstantBoltsStray::Remove:
                player->RemoveAurasDueToSpell(kInstantBoltsCarrier);
                if (boltsGate.Allow(BoltsRemovedNotHis, false, now))
                    LOG_INFO("module.leeroy", "owner_instant_bolts_removed spell={} reason=not_his guid={}",
                        kInstantBoltsCarrier, guid.GetCounter());
                break;
        }
    }
}

void TickInstantBolts(std::uint32_t diffMs)
{
    if (boltsStrayQueued.exchange(false))
        SweepBoltStrays(NowMs());
    if ((!boltsOn && !boltsSweep) || !GuildEnabled() || !boltsPass.Due(diffMs, boltsWoken.exchange(false)))
        return;
    Player* player = FindOnline(HumanGuid());
    // On a loading screen he is out of the world yet still carries it: a switch-off sweep waits for the next pass.
    bool const connected = player
        || ObjectAccessor::FindConnectedPlayer(ObjectGuid::Create<HighGuid::Player>(HumanGuid()));
    InstantBoltsPlan const plan = InstantBoltsNext(boltsOn && boltsCarrier.ready, StateOf(player), connected,
        player && player->getClass() == CLASS_MAGE, player && player->HasAura(kInstantBoltsCarrier));
    if (plan.settled)
        boltsSweep = false;
    if (plan.step == InstantBoltsStep::None)
        return;

    std::uint64_t const now = NowMs();
    if (plan.step == InstantBoltsStep::Remove)
    {
        player->RemoveAurasDueToSpell(kInstantBoltsCarrier);
        if (boltsGate.Allow(plan.reason == "off" ? BoltsRemovedOff : BoltsRemovedNotMage, false, now))
            LOG_INFO("module.leeroy", "owner_instant_bolts_removed spell={} reason={} guid={}", kInstantBoltsCarrier,
                plan.reason, HumanGuid());
        return;
    }
    bool const on = Put(player, kInstantBoltsCarrier);
    if (boltsGate.Allow(BoltsApplied, !on, now))
    {
        if (on)
            LOG_INFO("module.leeroy", "owner_instant_bolts_applied spell={}", kInstantBoltsCarrier);
        else
            LOG_INFO("module.leeroy", "owner_instant_bolts_refused spell={}", kInstantBoltsCarrier);
    }
}

// His Water Elemental (Leeroy.WaterElemental.*; pure policy: LeeroyOwnerPet).
//
// Range: world thread at startup only, inside SpellMgr::LoadSpellInfoCustomAttributes (the module configs and the
// DBC stores are loaded by then). Spell data is shared, so it is every Water Elemental's range.
struct WaterboltRange
{
    bool resolved = false;
    std::uint32_t yards = 0;
    SpellRangeEntry const* entry = nullptr;
    std::vector<std::uint32_t> spells;
};
WaterboltRange waterboltRange;

SpellRangeEntry const* FindSpellRange(std::uint32_t yards)
{
    std::vector<SpellRangeRow> rows;
    for (std::uint32_t i = 0; i < sSpellRangeStore.GetNumRows(); ++i)
        if (SpellRangeEntry const* range = sSpellRangeStore.LookupEntry(i))
            rows.push_back({range->ID, range->RangeMin[0], range->RangeMin[1], range->RangeMax[0], range->RangeMax[1]});
    std::uint32_t const id = PickSpellRange(rows, yards);
    return id ? sSpellRangeStore.LookupEntry(id) : nullptr;
}

void SpellLoaded(SpellInfo* spell)
{
    if (!spell)
        return;
    BoltsSpellLoaded(spell);
    if (!IsWaterbolt(spell->Id))
        return;
    WaterboltRange& range = waterboltRange;
    if (!range.resolved)
    {
        range.resolved = true;
        range.yards = sConfigMgr->GetOption<std::uint32_t>("Leeroy.WaterElemental.Range", kWaterElementalRangeDefault);
        if (range.yards && GuildEnabled())
        {
            range.entry = FindSpellRange(range.yards);
            if (!range.entry)
                LOG_WARN("module.leeroy", "water_elemental_range_invalid yards={}", range.yards);
        }
    }
    if (!range.entry)
        return;
    spell->RangeEntry = range.entry;
    range.spells.push_back(spell->Id);
}

// Spell power and haste: read at each config load (world thread). The carriers are kept on his controlled Water
// Elemental by a pass of their own on the world tick; the GCD hook (map threads) reads the haste scale.
float spellPowerScale = 0.0f;
std::atomic<float> hasteScale{0.0f};
bool scaleSweep = false;   // a scale was turned off: its carrier comes off his pet on the next pass
OwnerAuraPass scalePass;
std::atomic<bool> scaleWoken{false};
OwnerAuraLogGate scaleGate;   // applied (spell 0), removed (the carrier) and refused (the carrier)

void ReloadScales()
{
    float const sp = sConfigMgr->GetOption<float>("Leeroy.WaterElemental.OwnerSpellPowerScale", kPetScaleDefault);
    float const haste = sConfigMgr->GetOption<float>("Leeroy.WaterElemental.OwnerHasteScale", kPetScaleDefault);
    bool const wasOn = PetScaleOn(spellPowerScale) || PetScaleOn(hasteScale.load());
    if ((PetScaleOn(spellPowerScale) && !PetScaleOn(sp)) || (PetScaleOn(hasteScale.load()) && !PetScaleOn(haste)))
        scaleSweep = true;
    spellPowerScale = sp;
    hasteScale.store(haste);
    scaleWoken.store(true);
    if (PetScaleOn(sp) || PetScaleOn(haste))
        LOG_INFO("module.leeroy", "owner_pet_scale sp_scale={} haste_scale={}", sp, haste);
    else if (wasOn)
        LOG_INFO("module.leeroy", "owner_pet_scale off");
}

std::int32_t CarrierAmount(Unit* pet, std::uint32_t spell)
{
    AuraEffect const* effect = pet->GetAuraEffect(spell, EFFECT_0);
    return effect ? effect->GetAmount() : 0;
}

// Puts the carrier on his pet when it lacks it, then sets its amount to what `want` gives for the current one:
// true when this pass put it on or changed it.
bool Carry(Creature* pet, std::uint32_t spell, std::uint64_t now, std::function<std::int32_t(std::int32_t)> const& want)
{
    bool put = false;
    AuraEffect* effect = pet->GetAuraEffect(spell, EFFECT_0);
    if (!effect)
    {
        put = Put(pet, spell);
        effect = put ? pet->GetAuraEffect(spell, EFFECT_0) : nullptr;
        if (!effect)
        {
            if (scaleGate.Allow(spell, true, now))
                LOG_INFO("module.leeroy", "owner_pet_scale_refused spell={} entry={}", spell, pet->GetEntry());
            return false;
        }
    }
    std::int32_t const amount = want(effect->GetAmount());
    if (amount == effect->GetAmount())
        return put;
    effect->ChangeAmount(amount);
    return true;
}

void TakeOff(Creature* pet, std::uint32_t spell, std::uint64_t now)
{
    if (!pet->HasAura(spell))
        return;
    pet->RemoveAurasDueToSpell(spell);
    if (scaleGate.Allow(spell, false, now))
        LOG_INFO("module.leeroy", "owner_pet_scale_removed spell={} entry={}", spell, pet->GetEntry());
}

void TickScales(std::uint32_t diffMs)
{
    float const spScale = spellPowerScale;
    float const haste = hasteScale.load();
    bool const spOn = PetScaleOn(spScale);
    bool const hasteOn = PetScaleOn(haste);
    if ((!spOn && !hasteOn && !scaleSweep) || !GuildEnabled() || !scalePass.Due(diffMs, scaleWoken.exchange(false)))
        return;
    bool const sweep = std::exchange(scaleSweep, false);
    Player* player = FindOnline(HumanGuid());
    // His controlled pet by its slot, not GetPet(): the summoned 510 is a controllable guardian, never a Pet.
    Creature* pet = player ? ObjectAccessor::GetCreatureOrPetOrVehicle(*player, player->GetPetGUID()) : nullptr;
    if (!pet || !IsWaterElemental(pet->GetEntry()))
        return;
    OwnerPetState const petState = PetStateOf(player, pet);
    std::uint64_t const now = NowMs();
    // Taking a carrier off never waits for him: a passive aura is not saved with the pet, so a pet that is not in
    // the world now comes back without it.
    if (sweep && petState.present && petState.his)
    {
        if (!spOn)
            TakeOff(pet, kPetSpellPowerCarrier, now);
        if (!hasteOn)
            TakeOff(pet, kPetHasteCarrier, now);
    }
    if ((!spOn && !hasteOn) || !OwnerPetAuraBlock(StateOf(player), petState).empty())
        return;

    bool changed = false;
    if (spOn && Carry(pet, kPetSpellPowerCarrier, now, [pet, spScale](std::int32_t carrierNow) {
            return PetSpellPowerCarrier(pet->SpellBaseDamageBonusDone(SPELL_SCHOOL_MASK_FROST), carrierNow, spScale);
        }))
        changed = true;
    if (hasteOn && Carry(pet, kPetHasteCarrier, now, [haste](std::int32_t) { return PetHasteCarrier(haste); }))
        changed = true;
    if (changed && scaleGate.Allow(0, false, now))
        LOG_INFO("module.leeroy", "owner_pet_scale_applied entry={} sp={} haste_pct={}", pet->GetEntry(),
            CarrierAmount(pet, kPetSpellPowerCarrier), CarrierAmount(pet, kPetHasteCarrier));
}

// Map thread, right after Spell::prepare gave the caster its GCD: his Water Elemental's GCD follows its cast speed
// below the core's 1 s minimum, down to kPetGcdFloorMs. Only ever shortens a GCD that is running.
void PetSpellPrepared(Spell* spell, Unit* caster, SpellInfo const* info)
{
    if (!spell || !caster || !info || !info->StartRecoveryTime || !PetScaleOn(hasteScale.load())
        || !caster->IsCreature() || !IsWaterElemental(caster->GetEntry()) || !IsHis(caster->GetOwnerGUID())
        || spell->HasTriggeredCastFlag(TRIGGERED_IGNORE_GCD) || !GuildEnabled())
        return;
    ObjectGuid const charmer = caster->GetCharmerGUID();
    if (!charmer.IsEmpty() && charmer != caster->GetOwnerGUID())
        return;
    CharmInfo* charm = caster->GetCharmInfo();
    if (!charm)
        return;
#if __has_include("SpellHistory.h")
    // A core with SpellHistory keeps a controlled unit's GCD there, not in its CharmInfo.
    SpellHistory& gcds = *caster->GetSpellHistory();
    std::uint32_t const left = gcds.HasGlobalCooldown(info) ? gcds.GetRemainingGlobalCooldown(info) : 0;
#else
    GlobalCooldownMgr& gcds = charm->GetGlobalCooldownMgr();
    std::uint32_t const left = gcds.HasGlobalCooldown(info) ? gcds.GetGlobalCooldown(info) : 0;
#endif
    std::uint32_t const gcd = PetGcdToSet(info->StartRecoveryTime, caster->GetFloatValue(UNIT_MOD_CAST_SPEED), left);
    if (gcd)
        gcds.AddGlobalCooldown(info, gcd);
}

// Map thread (or world thread): never re-applies inside a removal, only notes it and wakes the next tick.
void AuraRemoved(Unit* unit, AuraApplication* app, AuraRemoveMode mode)
{
    if (!unit || !app || !app->GetBase())
        return;
    if (app->GetBase()->GetId() == kInstantBoltsCarrier && IsHisCharacter(unit))
        boltsWoken.store(true);
    if ((!own.Any() && !pets.Any()) || !unit->IsInWorld() || unit->IsDuringRemoveFromWorld())
        return;
    if (Player* player = unit->ToPlayer())
    {
        if (own.Any() && player->GetGUID().GetCounter() == HumanGuid())
            own.Note(app->GetBase()->GetId(), WhyOf(mode));
        return;
    }
    if (pets.Any() && unit->IsGuardian() && IsHis(unit->GetOwnerGUID()))
        pets.Note(app->GetBase()->GetId(), WhyOf(mode));
}

// Map thread: a pet or guardian of his just summoned, resummoned or loaded after a teleport.
void PetArrived(Unit* pet)
{
    if (!pet || !IsHis(pet->GetOwnerGUID()))
        return;
    if (pets.Any())
        pets.Wake();
    if (IsWaterElemental(pet->GetEntry()))
        scaleWoken.store(true);
}

class OwnerAuraUnitScript : public UnitScript
{
public:
    OwnerAuraUnitScript() : UnitScript("LeeroyOwnerAuraUnitScript", true,
        {UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_AURA_REMOVE}) { }

    void OnAuraApply(Unit* unit, Aura* aura) override { BoltsAuraApplied(unit, aura); }
    void OnAuraRemove(Unit* unit, AuraApplication* app, AuraRemoveMode mode) override { AuraRemoved(unit, app, mode); }
};

class OwnerPetAuraScript : public PetScript
{
public:
    OwnerPetAuraScript() : PetScript("LeeroyOwnerPetAuraScript",
        {PETHOOK_ON_INIT_STATS_FOR_LEVEL, PETHOOK_ON_PET_ADD_TO_WORLD}) { }

    void OnInitStatsForLevel(Guardian* guardian, uint8 /*petlevel*/) override { PetArrived(guardian); }
    void OnPetAddToWorld(Pet* pet) override { PetArrived(pet); }
};

class OwnerSpellLoadScript : public GlobalScript
{
public:
    OwnerSpellLoadScript() : GlobalScript("LeeroyOwnerSpellLoad", {GLOBALHOOK_ON_LOAD_SPELL_CUSTOM_ATTR}) { }

    void OnLoadSpellCustomAttr(SpellInfo* spell) override { SpellLoaded(spell); }
};

class OwnerPetSpellScript : public AllSpellScript
{
public:
    OwnerPetSpellScript() : AllSpellScript("LeeroyOwnerPetSpell", {ALLSPELLHOOK_ON_PREPARE}) { }

    void OnSpellPrepare(Spell* spell, Unit* caster, SpellInfo const* info) override
    {
        PetSpellPrepared(spell, caster, info);
    }
};
}

void ReloadOwnerAuras()
{
    own.Reload();
    pets.Reload();
    ReloadScales();
    ReloadInstantBolts();
}

void TickOwnerAuras(std::uint32_t diffMs)
{
    TickOwn(diffMs);
    TickPets(diffMs);
    TickScales(diffMs);
    TickInstantBolts(diffMs);
}

void ReportInstantBolts()
{
    if (boltsCarrier.ready)
        LOG_INFO("module.leeroy", "owner_instant_bolts_carrier spell={} bolts={}", kInstantBoltsCarrier,
            boltsCarrier.bolts);
    else
        LOG_WARN("module.leeroy", "owner_instant_bolts_invalid spell={} reason={}", kInstantBoltsCarrier,
            InstantBoltsCarrierProblem(boltsCarrier.facts));
}

void ReportWaterElementalRange()
{
    if (waterboltRange.spells.empty())
        return;
    std::string list;
    for (std::uint32_t spell : waterboltRange.spells)
        list += (list.empty() ? "" : ",") + std::to_string(spell);
    LOG_INFO("module.leeroy", "water_elemental_range yards={} spells={}", waterboltRange.yards, list);
}

void AddOwnerAuraScripts()
{
    new OwnerAuraUnitScript();
    new OwnerPetAuraScript();
    new OwnerSpellLoadScript();
    new OwnerPetSpellScript();
}
}
