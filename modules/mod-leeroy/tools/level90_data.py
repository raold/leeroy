#!/usr/bin/env python3
"""Writes the level data for 81-90: XP, class, pet and creature stats, spirit regen and melee crit.

    python modules/mod-leeroy/tools/level90_data.py            write both SQL files
    python modules/mod-leeroy/tools/level90_data.py --check    exit 1 if a file is not what this writes

It never opens a database. level90_seeds.json holds the rows it grows from and the old values the rollback
restores, read from acore_world with SELECT. The server applies every .sql under data/sql/ by itself, so the
rollback lives outside it and is run by hand.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
SEEDS_FILE = os.path.join(HERE, "level90_seeds.json")
SQL_FILE = os.path.join(DATA, "sql", "db-world", "leeroy_level90_data.sql")
ROLLBACK_FILE = os.path.join(DATA, "rollback", "leeroy_level90_data_rollback.sql")

LEVELS = range(81, 91)
CREATURE_LEVELS = range(84, 94)  # a boss is three levels above the player
REGEN_CLASSES = (2, 3, 5, 7, 8, 9, 11)  # their rate drops 62-fold, or to 0, at 84
CRIT_CLASSES = (3, 5, 7, 9, 11)  # their rate jumps up at 81
WARRIOR = 1

XP_79, XP_GROWTH = 1670800, 1.01
CLASS_HP_GROWTH, CLASS_MANA_GROWTH = 1.06, 1.033
CREATURE_HP_GROWTH, CREATURE_DAMAGE_GROWTH = 1.08, 1.07

# Pets whose row at 80 holds a one-off jump (the ghoul's stamina goes 92, 92, 361). Continuing that step would
# give the ghoul 3051 stamina at 90, so these columns continue the 78-to-79 step.
PET_JUMPS = {510: ("armor", "inte"), 37994: ("armor", "inte"),
             26125: ("str", "agi", "sta"), 30230: ("str", "agi", "sta")}


def load_seeds():
    with open(SEEDS_FILE, encoding="utf-8") as f:
        return json.load(f)


def _rows(seeds, table):
    return [dict(zip(seeds[table]["columns"], row)) for row in seeds[table]["rows"]]


def _gt_id(cls, level):
    return (cls - 1) * 100 + level - 1


def _decimal(value, places):
    return f"{value:.{places}f}".rstrip("0").rstrip(".")


def _xp():
    return [{"Level": level, "Experience": round(XP_79 * XP_GROWTH ** (level - 79) / 100) * 100} for level in range(80, 90)]


def _classes(seeds):
    by = {(r["Class"], r["Level"]): r for r in _rows(seeds, "player_class_stats")}
    out = []
    for cls in sorted({c for c, _ in by}):
        before, top = by[cls, 79], by[cls, 80]
        for level in LEVELS:
            steps = level - 80
            row = {k: v + steps * (v - before[k]) for k, v in top.items()}
            row.update(Class=cls, Level=level, BaseHP=round(top["BaseHP"] * CLASS_HP_GROWTH ** steps),
                       BaseMana=round(top["BaseMana"] * CLASS_MANA_GROWTH ** steps))
            out.append(row)
    return out


def _pets(seeds):
    by = {(r["creature_entry"], r["level"]): r for r in _rows(seeds, "pet_levelstats")}
    out = []
    for pet in sorted({p for p, _ in by}):
        older, before, top = by[pet, 78], by[pet, 79], by[pet, 80]
        for level in LEVELS:
            row = {"creature_entry": pet, "level": level}
            for k in list(top)[2:]:
                step = before[k] - older[k] if k in PET_JUMPS.get(pet, ()) else top[k] - before[k]
                row[k] = top[k] + (level - 80) * step
            out.append(row)
    return out


def _armour_constant(level):
    """The divisor in Unit::CalcArmorReducedDamage for an attacker three levels lower."""
    attacker = level - 3
    return 8.5 * (attacker + 4.5 * (attacker - 59)) + 40


def _creatures(seeds):
    by = {(r["class"], r["level"]): r for r in _rows(seeds, "creature_classlevelstats")}
    out = []
    for cls in sorted({c for c, _ in by}):
        before, top = by[cls, 82], by[cls, 83]
        # A health of 1 is a hole; the core fills it from the expansion below (LoadCreatureClassLevelStats).
        health = [top["basehp0"], top["basehp1"], top["basehp2"]]
        for i in (1, 2):
            if health[i] <= 1:
                health[i] = health[i - 1]
        for level in CREATURE_LEVELS:
            steps = level - 83
            row = dict(top, level=level)
            for i in range(3):
                row[f"basehp{i}"] = round(health[i] * CREATURE_HP_GROWTH ** steps)
            for k in ("basemana", "attackpower", "rangedattackpower"):
                row[k] = top[k] + steps * (top[k] - before[k])
            for k in ("damage_base", "damage_exp1", "damage_exp2"):
                row[k] = _decimal(float(top[k]) * CREATURE_DAMAGE_GROWTH ** steps, 3)
            row["basearmor"] = round(top["basearmor"] * _armour_constant(level) / _armour_constant(83))
            out.append(row)
    return out


def _regen(seeds):
    rate = {r["ID"]: r["Data"] for r in _rows(seeds, "gtregenmpperspt_dbc")}
    return [{"ID": _gt_id(cls, level), "Data": rate[_gt_id(cls, 83)]} for cls in REGEN_CLASSES for level in range(84, 91)]


def _crit(seeds):
    rate = {r["ID"]: float(r["Data"]) for r in _rows(seeds, "gtchancetomeleecrit_dbc")}
    return [{"ID": _gt_id(cls, level),
             "Data": _decimal(rate[_gt_id(cls, 80)] * rate[_gt_id(WARRIOR, level)] / rate[_gt_id(WARRIOR, 80)], 8)}
            for cls in CRIT_CLASSES for level in LEVELS]


def build(seeds=None):
    """The new rows by table, each a dict of column to value; a FLOAT is its decimal text."""
    seeds = seeds or load_seeds()
    return {
        "player_xp_for_level": _xp(),
        "player_class_stats": _classes(seeds),
        "pet_levelstats": _pets(seeds),
        "creature_classlevelstats": _creatures(seeds),
        "gtregenmpperspt_dbc": _regen(seeds),
        "gtchancetomeleecrit_dbc": _crit(seeds),
    }


def _replace(table, rows):
    columns = ", ".join(f"`{c}`" for c in rows[0])
    values = ",\n".join("(" + ", ".join("NULL" if v is None else str(v) for v in r.values()) + ")" for r in rows)
    return f"REPLACE INTO `{table}` ({columns}) VALUES\n{values};\n"


def apply_sql():
    parts = ["-- Level data for 81-90. Written by modules/mod-leeroy/tools/level90_data.py: change that, not this file.\n"
             "-- Undo: data/rollback/leeroy_level90_data_rollback.sql\n"]
    parts += [f"-- {table}: {len(rows)} rows\n" + _replace(table, rows) for table, rows in build().items()]
    return "\n".join(parts)


def rollback_sql():
    seeds = load_seeds()
    new = build(seeds)
    parts = ["-- Undoes leeroy_level90_data.sql: deletes its new rows and restores the old values of the rows it replaced.\n"
             "-- Written by modules/mod-leeroy/tools/level90_data.py. Run it by hand with the worldserver stopped, after\n"
             "-- removing leeroy_level90_data.sql from data/sql/db-world/, or a later start may apply that file again.\n",
             "DELETE FROM `player_xp_for_level` WHERE `Level` BETWEEN 80 AND 89;\n",
             "DELETE FROM `player_class_stats` WHERE `Level` BETWEEN 81 AND 90;\n",
             "DELETE FROM `pet_levelstats` WHERE `level` BETWEEN 81 AND 90;\n"]
    for table, keys in (("creature_classlevelstats", ("level", "class")), ("gtregenmpperspt_dbc", ("ID",)),
                        ("gtchancetomeleecrit_dbc", ("ID",))):
        replaced = {tuple(r[k] for k in keys) for r in new[table]}
        parts.append(_replace(table, [r for r in _rows(seeds, table) if tuple(r[k] for k in keys) in replaced]))
    return "\n".join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 if a file is out of date")
    args = parser.parse_args(argv)
    stale = 0
    for path, text in ((SQL_FILE, apply_sql()), (ROLLBACK_FILE, rollback_sql())):
        if args.check:
            current = None
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    current = f.read()
            stale += current != text
            print(("ok    " if current == text else "STALE ") + path)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("wrote " + path)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
