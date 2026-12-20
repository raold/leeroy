#!/usr/bin/env python3
"""Turns a later expansion's items into ours: the rules for stats, weapons and armour above item level 284.

An item keeps its real id, name and item level. Its stats follow our own curve, because the source's grow much faster
than the rating tables here: 3.3.5 has no Mastery, and Intellect gives no Spell Power.
"""

AGILITY, STRENGTH, INTELLECT, SPIRIT, STAMINA = 3, 4, 5, 6, 7
DEFENSE, DODGE, PARRY, HIT, CRIT, HASTE, EXPERTISE = 12, 13, 14, 31, 32, 36, 37
ATTACK_POWER, SPELL_POWER = 38, 45
MASTERY = 49  # only in the source
SOURCE_STATS = {AGILITY, STRENGTH, INTELLECT, SPIRIT, STAMINA, DODGE, PARRY, HIT, CRIT, HASTE, EXPERTISE, SPELL_POWER,
                MASTERY}

# What a point costs on our own level-80 epics; every other stat here costs 1
WEIGHT = {STAMINA: 2 / 3, ATTACK_POWER: 0.5, SPELL_POWER: 0.855}
# How our own level-80 epics split main stat, Stamina and power (shares of the weighted total)
SHARES = {"caster": {SPELL_POWER: 0.414, STAMINA: 0.234, INTELLECT: 0.352},
          "agility": {AGILITY: 0.440, STAMINA: 0.295, ATTACK_POWER: 0.265},
          "strength": {STRENGTH: 0.575, STAMINA: 0.425},
          "tank": {STRENGTH: 0.515, STAMINA: 0.485}}
CASTER_WEAPON_SHARES = {INTELLECT: 0.6, STAMINA: 0.4}
TRINKET_SHARES = {"caster": {SPELL_POWER: 1}, "agility": {ATTACK_POWER: 1}}

# Inventory types, and the part of the head, chest, legs and two-hand budget that each slot has
TRINKET, RANGED, RANGED_RIGHT = 12, 15, 26  # RANGED_RIGHT: wands, guns and crossbows
SLOT_SHARE = {**dict.fromkeys((1, 5, 7, 17, 20), 1), **dict.fromkeys((3, 6, 8, 10, TRINKET), 0.743),
              **dict.fromkeys((2, 9, 11, 14, 16, 23), 0.557), **dict.fromkeys((13, 21, 22), 0.428),
              **dict.fromkeys((RANGED, RANGED_RIGHT), 0.314)}
SPENT = 1.88  # the weighted stat total of our own epics, in slot budgets (median of 717)

# Our own values at item level 284. Armour there is 1.0232 times the item level 277 values listed here
WEAPON_DPS = {"one-hand": 264.7, "two-hand": 344.2, "caster one-hand": 168.9, "caster two-hand": 248.3,
              "ranged": 309.0, "wand": 485.9}
WEAPON_SPELL_POWER = 893
ARMOUR_STEP = 1.0232
ARMOUR_SLOTS = (1, 3, 5, 6, 7, 8, 9, 10)  # head, shoulder, chest, waist, legs, feet, wrist, hands
CLOTH, SHIELD = 1, 6
ARMOUR = {(subclass, slot): value for subclass, values in {
    CLOTH: (300, 277, 369, 208, 323, 254, 162, 231), 2: (564, 521, 694, 391, 608, 477, 304, 434),
    3: (1253, 1157, 1542, 867, 1349, 1060, 675, 964), 4: (2239, 2067, 2756, 1550, 2412, 1895, 1206, 1723),
}.items() for slot, value in zip(ARMOUR_SLOTS, values)}
ARMOUR.update({(CLOTH, 16): 185, (SHIELD, 14): 9262})
ARMOUR.update({(subclass, 20): ARMOUR[subclass, 5] for subclass in (CLOTH, 2, 3, 4)})  # robes
BLOCK = 259

WEAPON, ARMOR = 2, 4  # item classes


def _round(value):
    return int(value + 0.5)


def budget(level):
    """Our stat budget for a head, chest or leg item: it grows 62% from item level 284 to 463 and then stops."""
    return 371 * (600 / 371) ** ((min(max(level, 284), 463) - 284) / 179)


def _growth(level):
    return budget(level) / budget(284)


def weighted(stats):
    return sum(value * WEIGHT.get(stat, 1) for stat, value in stats.items())


def stat_limit(level, inventory_type):
    """The most an item may spend: what our own epics spend on that slot, grown to its item level."""
    return SPENT * budget(level) * SLOT_SHARE[inventory_type]


def _slot_correction(inventory_type, role):
    """The source gives bows and guns a two-hander's budget and wands a one-hander's; here they are a small extra."""
    if inventory_type == RANGED_RIGHT and role == "caster":
        return SLOT_SHARE[RANGED_RIGHT] / SLOT_SHARE[13]
    return SLOT_SHARE[inventory_type] if inventory_type in (RANGED, RANGED_RIGHT) else 1


def _mastery_becomes(stats, role):
    if role == "tank":
        return DEFENSE
    wanted = (HASTE, CRIT) if role == "caster" else (CRIT, HASTE)
    return next((stat for stat in wanted if stat not in stats), wanted[0])


def convert_stats(source, level, inventory_type, role, is_weapon, points):
    """{stat: value} here for the source's {stat: value}. points: the source's budget for a head item at that level."""
    scale = min(1, budget(level) / points) * _slot_correction(inventory_type, role)
    stats = {stat: value * scale for stat, value in source.items() if stat != SPELL_POWER}
    if MASTERY in stats:
        mastery = stats.pop(MASTERY)
        stat = _mastery_becomes(stats, role)
        stats[stat] = stats.get(stat, 0) + mastery
    pool = weighted({stat: stats.pop(stat) for stat in (AGILITY, STRENGTH, INTELLECT, STAMINA) if stat in stats})
    spell_weapon = is_weapon and role == "caster" and inventory_type != RANGED_RIGHT
    shares = (TRINKET_SHARES if inventory_type == TRINKET else SHARES)[role]
    for stat, share in (CASTER_WEAPON_SHARES if spell_weapon else shares).items():
        stats[stat] = pool * share / WEIGHT.get(stat, 1)
    if spell_weapon:
        stats[SPELL_POWER] = WEAPON_SPELL_POWER * _growth(level)
    return {stat: _round(value) for stat, value in stats.items()}


def weapon_damage(kind, level, delay, low, high):
    """(minimum, maximum): our damage per second, with the source's speed and spread."""
    average = WEAPON_DPS[kind] * _growth(level) * delay / 1000
    spread = low / ((low + high) / 2)
    return _round(average * spread), _round(average * (2 - spread))


def armour(subclass, inventory_type, level):
    """0 for what has no armour: rings, necks, trinkets and off-hands."""
    return _round(ARMOUR[subclass, inventory_type] * ARMOUR_STEP * _growth(level)) if subclass else 0


def block(level):
    return _round(BLOCK * ARMOUR_STEP * _growth(level))


def source_stats(sparse):
    pairs = ((int(sparse[f"StatModifier_bonusStat_{n}"]), int(sparse[f"StatModifier_bonusAmount_{n}"]))
             for n in range(10))
    return {stat: value for stat, value in pairs if stat > 0 and value}


def check_source(sparse, item, effects, spell):
    """Raises ValueError for anything these rules would lose or get wrong, rather than dropping it without a word.

    sparse, item and effects are the item's rows of ItemSparse, Item and ItemEffect; spell is the one we give it.
    """
    wrong = []
    if int(item["ClassID"]) not in (WEAPON, ARMOR):
        wrong.append(f"class {item['ClassID']}")
    if int(sparse["InventoryType"]) not in SLOT_SHARE:
        wrong.append(f"inventory type {sparse['InventoryType']}")
    if any(int(sparse[f"SocketType_{n}"]) for n in range(3)):
        wrong.append("a socket")
    wrong += [f"stat {stat}" for stat in source_stats(sparse) if stat not in SOURCE_STATS]
    if int(item["ItemRandomSuffixGroupID"]):
        wrong.append("random stats")
    if int(sparse["RequiredSkill"]):
        wrong.append(f"required skill {sparse['RequiredSkill']}")
    if bool(effects) != bool(spell):
        wrong.append("an effect but no spell of ours" if effects else f"spell {spell} but no effect in the source")
    if wrong:
        raise ValueError(f"{sparse['ID']} {sparse['Display_lang']}: {', '.join(wrong)}")
