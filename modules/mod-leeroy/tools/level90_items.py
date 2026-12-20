#!/usr/bin/env python3
"""Writes the items of a later dungeon as rows for this server: one batch file in, one SQL file out.

    python modules/mod-leeroy/tools/level90_items.py <batch.json> --source <folder>            write the SQL
    python modules/mod-leeroy/tools/level90_items.py <batch.json> --source <folder> --check    exit 1 if it is out of date

An item keeps its real id, name and item level. Its stats, damage and armour follow our own curve, because the source's
grow much faster than the rating tables here; 3.3.5 also has no Mastery, and Intellect gives no Spell Power. It looks
like the stock item the batch names. Whatever these rules don't know (a socket, a new stat, an effect without a spell of
ours) is refused, and so is an id that is already taken; then nothing is written.

The folder holds MoP Classic's own tables as CSV (ItemSparse, Item, ItemEffect, RandPropPoints), looks.tsv (the stock
items to copy looks from) and taken.tsv (place, id, name of every item in use). None of them belongs in this repo. The
client needs the item_dbc rows in its own Item.dbc. Never delete an item's rows once somebody owns it: stop the loot.
"""
import argparse
import csv
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SQL_DIR = os.path.join(os.path.dirname(HERE), "data", "sql", "db-world")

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
TWO_HAND, MAIN_HAND, ONE_HANDED = 17, 21, (13, 21, 22)
MAIN_STAT = {"caster": INTELLECT, "agility": AGILITY, "strength": STRENGTH, "tank": STRENGTH}
KEPT_FLAGS = 8 | 524288  # heroic and unique-equipped; the source's other flags mean something else here, or nothing
DISENCHANT = {3: (54, 325)}  # quality: our level-80 rares' DisenchantID and skill
ON_EQUIP = 1
LOOK_COLUMNS = ("displayid", "Material", "sheath", "SoundOverrideSubclass", "MaxDurability", "RangedModRange",
                "ammo_type")
STAT_SLOTS = 6  # the table has ten
TEMPLATE_COLUMNS = (
    "entry", "class", "subclass", "SoundOverrideSubclass", "name", "displayid", "Quality", "Flags", "BuyPrice",
    "SellPrice", "InventoryType", "AllowableClass", "AllowableRace", "ItemLevel", "RequiredLevel",
    *(f"stat_{part}{n}" for n in range(1, STAT_SLOTS + 1) for part in ("type", "value")), "dmg_min1", "dmg_max1",
    "dmg_type1", "armor", "delay", "ammo_type", "RangedModRange", "spellid_1", "spelltrigger_1", "bonding", "Material",
    "sheath", "block", "MaxDurability", "RequiredDisenchantSkill", "DisenchantID")
# item_dbc's column: the item_template column that must say the same
DBC_COLUMNS = {"ID": "entry", "ClassID": "class", "SubclassID": "subclass",
               "Sound_Override_Subclassid": "SoundOverrideSubclass", "Material": "Material",
               "DisplayInfoID": "displayid", "InventoryType": "InventoryType", "SheatheType": "sheath"}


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


# ---------------------------------------------------------------- a batch
def _weapon_kind(inventory_type, role):
    if inventory_type in (RANGED, RANGED_RIGHT):
        return "wand" if inventory_type == RANGED_RIGHT and role == "caster" else "ranged"
    return ("caster " if role == "caster" else "") + ("two-hand" if inventory_type == TWO_HAND else "one-hand")


def _check_entry(entry, sparse, item, look):
    """What is wrong with the batch's own choices for this item."""
    role, slot, quality = entry["role"], int(sparse["InventoryType"]), int(sparse["OverallQualityID"])
    wrong = []
    if sparse["Display_lang"] != entry["name"]:
        wrong.append(f"is called {sparse['Display_lang']} in the source")
    if role not in MAIN_STAT:
        wrong.append(f"role {role} is none of {', '.join(MAIN_STAT)}")
    elif MAIN_STAT[role] not in source_stats(sparse):
        wrong.append(f"role {role}, but it has no such main stat")
    elif slot == TRINKET and role not in TRINKET_SHARES:
        wrong.append(f"no rule for a {role}'s trinket")
    if quality not in DISENCHANT:
        wrong.append(f"quality {quality} has no disenchanting rule")
    if look is None:
        wrong.append(f"look {entry['look']} is not in looks.tsv")
    else:
        looks_like = int(look["InventoryType"])
        same_slot = looks_like == slot or {looks_like, slot} <= set(ONE_HANDED)
        if (look["class"], look["subclass"]) != (item["ClassID"], item["SubclassID"]) or not same_slot:
            wrong.append(f"look {entry['look']} is another kind of item")
    return wrong


def _template(entry, sparse, item, look, points):
    level, slot, role = int(sparse["ItemLevel"]), int(sparse["InventoryType"]), entry["role"]
    subclass, is_weapon, spell = int(item["SubclassID"]), int(item["ClassID"]) == WEAPON, entry.get("spell", 0)
    if is_weapon and role == "caster" and slot in ONE_HANDED:
        slot = MAIN_HAND  # as all of ours are, so nobody wields two
    stats = sorted(convert_stats(source_stats(sparse), level, slot, role, is_weapon, points[level]).items())
    if len(stats) > STAT_SLOTS:
        raise ValueError(f"{entry['id']} {entry['name']}: {len(stats)} stats, but only {STAT_SLOTS} columns")
    row = {"entry": entry["id"], "class": int(item["ClassID"]), "subclass": subclass, "name": entry["name"],
           "Quality": int(sparse["OverallQualityID"]), "Flags": int(sparse["Flags_0"]) & KEPT_FLAGS,
           "BuyPrice": int(sparse["BuyPrice"]), "SellPrice": int(sparse["SellPrice"]), "InventoryType": slot,
           "AllowableClass": -1, "AllowableRace": -1, "ItemLevel": level, "RequiredLevel": int(sparse["RequiredLevel"]),
           "dmg_min1": 0, "dmg_max1": 0, "dmg_type1": int(item["DamageType_0"]), "armor": 0, "block": 0,
           "delay": int(sparse["ItemDelay"]), "spellid_1": spell, "spelltrigger_1": ON_EQUIP if spell else 0,
           "bonding": int(sparse["Bonding"])}
    row.update({column: int(look[column]) for column in LOOK_COLUMNS})
    for n in range(1, STAT_SLOTS + 1):
        row[f"stat_type{n}"], row[f"stat_value{n}"] = stats[n - 1] if n <= len(stats) else (0, 0)
    if is_weapon:
        row["dmg_min1"], row["dmg_max1"] = weapon_damage(_weapon_kind(slot, role), level, row["delay"],
                                                         float(sparse["MinDamage_0"]), float(sparse["MaxDamage_0"]))
    else:
        row["armor"] = armour(subclass, slot, level)
        row["block"] = block(level) if subclass == SHIELD else 0
    row["DisenchantID"], row["RequiredDisenchantSkill"] = DISENCHANT[row["Quality"]]
    return row


def stats_of(row):
    return {row[f"stat_type{n}"]: row[f"stat_value{n}"] for n in range(1, STAT_SLOTS + 1) if row[f"stat_value{n}"]}


def entries(batch):
    return [entry for boss in batch["bosses"] for entry in boss["items"]]


def item_rows(batch, source, looks):
    """({id: item_template row}, {id: item_dbc row}), or a ValueError that lists everything wrong with the batch."""
    templates, problems = {}, []
    seen = set()
    for entry in entries(batch):
        i, title = entry["id"], f"{entry['id']} {entry['name']}"
        if i in seen:
            problems.append(f"{i} is in the batch twice")
            continue
        seen.add(i)
        if i not in source["sparse"] or i not in source["item"]:
            problems.append(f"{title}: not in the source")
            continue
        sparse, item, look = source["sparse"][i], source["item"][i], looks.get(entry["look"])
        try:
            check_source(sparse, item, source["effects"].get(i, []), entry.get("spell"))
            wrong = _check_entry(entry, sparse, item, look)
            if wrong:
                raise ValueError(f"{title}: {', '.join(wrong)}")
            templates[i] = _template(entry, sparse, item, look, source["points"])
        except ValueError as e:
            problems.append(str(e))
    if problems:
        raise ValueError("\n".join(problems))
    return templates, {i: {c: row[same] for c, same in DBC_COLUMNS.items()} for i, row in templates.items()}


def clashes(rows, taken):
    """What already uses one of these ids. Our own row, with the same name in item_template, is no clash."""
    out = []
    for place, i, name in taken:
        if i in rows and name != rows[i]["name"]:
            out.append(f"{i} {rows[i]['name']}: {place} has it" + (f" as {name}" if name else ""))
    return out


# ---------------------------------------------------------------- files
def _table(folder, name, delimiter=","):
    csv.field_size_limit(1 << 24)
    with open(os.path.join(folder, name), encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f, delimiter=delimiter,
                                  quoting=csv.QUOTE_NONE if delimiter == "\t" else csv.QUOTE_MINIMAL)


def read_source(folder, ids):
    effects = {}
    for row in _table(folder, "ItemEffect.csv"):
        if int(row["ParentItemID"]) in ids:
            effects.setdefault(int(row["ParentItemID"]), []).append(row)
    return {"sparse": {int(r["ID"]): r for r in _table(folder, "ItemSparse.csv") if int(r["ID"]) in ids},
            "item": {int(r["ID"]): r for r in _table(folder, "Item.csv") if int(r["ID"]) in ids},
            "effects": effects,
            "points": {int(r["ID"]): float(r["Epic_0"]) for r in _table(folder, "RandPropPoints.csv")}}


def _value(value):
    return "'" + value.replace("'", "''") + "'" if isinstance(value, str) else str(value)


def _replace(table, columns, rows):
    lines = [f"({', '.join(_value(row[c]) for c in columns)})" for _, row in sorted(rows.items())]
    return (f"REPLACE INTO `{table}` ({', '.join(f'`{c}`' for c in columns)}) VALUES\n" + ",\n".join(lines) + ";\n")


def write_sql(batch, batch_file, templates, dbc):
    return (f"-- The items of {batch['name']}. Written by modules/mod-leeroy/tools/level90_items.py from "
            f"{os.path.basename(batch_file)}:\n"
            "-- change those, not this file. The client needs the item_dbc rows in its own Item.dbc.\n"
            "-- Never delete these rows once somebody owns one of the items; stop the loot instead.\n\n"
            + _replace("item_dbc", DBC_COLUMNS, dbc) + "\n" + _replace("item_template", TEMPLATE_COLUMNS, templates))


def read_sql(text):
    """({id: item_template row}, {id: item_dbc row}) of write_sql's output."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for table, columns in (("item_template", TEMPLATE_COLUMNS), ("item_dbc", DBC_COLUMNS)):
        db.execute(f"CREATE TABLE `{table}` ({', '.join(f'`{c}`' for c in columns)}, PRIMARY KEY (`{next(iter(columns))}`))")
    db.executescript(text)
    out = tuple({row[0]: dict(row) for row in db.execute(f"SELECT * FROM `{table}`")}
                for table in ("item_template", "item_dbc"))
    db.close()
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("batch", help="the batch file, such as level90_items/blackrock_caverns.json")
    parser.add_argument("--source", required=True, help="the folder with the source tables, looks.tsv and taken.tsv")
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 if the SQL is out of date")
    args = parser.parse_args(argv)
    with open(args.batch, encoding="utf-8") as f:
        batch = json.load(f)
    looks = {int(r["entry"]): r for r in _table(args.source, "looks.tsv", "\t")}
    try:
        templates, dbc = item_rows(batch, read_source(args.source, {e["id"] for e in entries(batch)}), looks)
    except ValueError as e:
        print(f"{e}\nrefused: nothing was written")
        return 1
    taken = clashes(templates, ((r["place"], int(r["id"]), r["name"]) for r in _table(args.source, "taken.tsv", "\t")))
    if taken:
        print("\n".join(taken) + "\nrefused: nothing was written")
        return 1
    stem = os.path.splitext(os.path.basename(args.batch))[0]
    path = os.path.join(SQL_DIR, f"leeroy_level90_items_{stem}.sql")
    text = write_sql(batch, args.batch, templates, dbc)
    if args.check:
        current = None
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                current = f.read()
        print(("ok    " if current == text else "STALE ") + path)
        return int(current != text)
    os.makedirs(SQL_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {path} ({len(templates)} items)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
