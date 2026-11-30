#!/usr/bin/env python3
"""Write the AuraBrowser addon's catalog of helpful auras from the server's Spell.dbc.

Writes <out>/AuraData.lua (the global AuraBrowserData) for the AuraBrowser addon: every spell whose effects all
apply helpful stat auras (damage, spell power, crit, haste, stats, mana, hit, survival, speed, ratings), with a
one-line summary, its duration and whether arena entry keeps it, plus every spell the addon's Picks.lua names.
Standard library only. Nothing is written outside --out, and nothing derived from game data belongs in the
repository, so --out may not be the addon's source folder.
"""

import argparse
import os
import re
import shutil
import struct
import sys

DEFAULT_ROOT = "F:/azerothcore/build/bin/RelWithDebInfo"
ADDON_FILES = ("AuraBrowser.toc", "Picks.lua", "Core.lua", "AuraBrowser.lua", "Bindings.xml")

SPELL_FIELDS = 234  # 3.3.5a (build 12340) Spell.dbc
F_ATTR, F_ATTR_EX4, F_ATTR_EX5 = 4, 8, 9
F_AURA_INTERRUPT, F_DURATION = 32, 40
F_EFFECT, F_DIE, F_BASE, F_AURA, F_MISC = 71, 74, 80, 95, 110
F_NAME, F_RANK = 136, 153

ATTR0_PASSIVE = 0x40
ATTR4_ALLOW_ENTERING_ARENA = 0x00200000
ATTR5_REMOVE_ENTERING_ARENA = 0x4

# AuraInterruptFlags that end an aura in ordinary play: hit by a spell, damage, casting, moving, turning, jumping,
# attacking, standing up, entering PvP combat, direct damage (drinks, food, mine carts). Such a buff is useless here.
BREAKS = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x1000 | 0x2000 | 0x40000 | 0x800000 | 0x1000000

APPLY_AURA = 6
AREA_AURAS = {35, 65, 119, 128, 143}  # party, raid, pet, friend, owner (never 129, enemy)

FLAG_ARENA = 1   # arena entry keeps it (passive or allowed in arena, and not forced off)
FLAG_HIDDEN = 2  # passive and not an area aura: the server never shows it to the client, and never saves it

# Category keys, in the addon's order (Core.CATEGORIES carries the labels).
CATEGORIES = ("damage", "power", "crit", "haste", "stats", "mana", "hit", "survival", "speed", "ratings")

STATS = {-1: "all stats", 0: "strength", 1: "agility", 2: "stamina", 3: "intellect", 4: "spirit"}
POWERS = {0: "mana", 1: "rage", 3: "energy", 6: "runic power"}
SCHOOLS = ((1, "physical"), (2, "holy"), (4, "fire"), (8, "nature"), (16, "frost"), (32, "shadow"), (64, "arcane"))
RATING_GROUPS = (  # CombatRating bits, grouped the way a player names them
    ((5, 6, 7), "hit"), ((8, 9, 10), "crit"), ((17, 18, 19), "haste"), ((1,), "defense"), ((2,), "dodge"),
    ((3,), "parry"), ((4,), "block"), ((14, 15, 16), "resilience"), ((23,), "expertise"), ((24,), "armor pen"),
)

# aura type -> (category, label, percent, sign): sign -1 means a negative amount is the helpful one.
AURAS = {
    79: ("damage", "damage", True, 1),
    13: ("power", "spell power", False, 1),
    135: ("power", "healing power", False, 1),
    174: ("power", "spell power from {stat}", True, 1),
    57: ("crit", "spell crit", True, 1),
    71: ("crit", "spell crit", True, 1),
    290: ("crit", "crit", True, 1),
    163: ("crit", "crit damage", True, 1),
    193: ("haste", "haste", True, 1),
    216: ("haste", "spell haste", True, 1),
    65: ("haste", "cast speed", True, 1),
    138: ("haste", "melee haste", True, 1),
    192: ("haste", "melee and ranged haste", True, 1),
    29: ("stats", "{stat}", False, 1),
    80: ("stats", "{stat}", True, 1),
    137: ("stats", "{stat}", True, 1),
    85: ("mana", "{power} per 5 s", False, 1),
    110: ("mana", "{power} regen", True, 1),
    134: ("mana", "regen while casting", True, 1),
    35: ("mana", "max {power}", False, 1),
    132: ("mana", "max {power}", True, 1),
    72: ("mana", "mana cost", True, -1),
    73: ("mana", "mana cost", False, -1),
    54: ("hit", "hit", True, 1),
    55: ("hit", "spell hit", True, 1),
    123: ("hit", "enemy resistance", False, -1),
    34: ("survival", "health", False, 1),
    250: ("survival", "health", False, 1),
    133: ("survival", "max health", True, 1),
    87: ("survival", "damage taken", True, -1),
    22: ("survival", "{resist}", False, 1),
    31: ("speed", "run speed", True, 1),
    129: ("speed", "run speed", True, 1),
    171: ("speed", "run speed", True, 1),
    32: ("speed", "mounted speed", True, 1),
    172: ("speed", "mounted speed", True, 1),
    207: ("speed", "flying speed", True, 1),
    189: ("ratings", "{rating}", False, 1),
}


def read_dbc(data):
    """Generic WDBC: (rows of uint32 fields, field count, string reader)."""
    if data[:4] != b"WDBC":
        raise ValueError("not a WDBC file")
    rc, fc, rs, _ss = struct.unpack_from("<4I", data, 4)
    rows = [struct.unpack_from("<%dI" % fc, data, 20 + i * rs) for i in range(rc)]
    sblock = 20 + rc * rs

    def string(off):
        end = data.index(b"\x00", sblock + off)
        return data[sblock + off:end].decode("utf-8", "replace")
    return rows, fc, string


def signed(v):
    return v - (1 << 32) if v >= 1 << 31 else v


def schools(mask):
    """School-mask suffix: '' for all magic or everything, else ' (fire)', ' (fire, frost)'."""
    mask &= 127
    if mask in (0, 126, 127):
        return ""
    return " (%s)" % ", ".join(name for bit, name in SCHOOLS if mask & bit)


def resist_label(mask):
    mask &= 127
    if mask == 1:
        return "armor"
    if mask == 126:
        return "all resistances"
    if mask == 127:
        return "armor and resistances"
    names = [name for bit, name in SCHOOLS if mask & bit and bit != 1]
    label = "%s resistance" % ", ".join(names)
    return ("armor, " + label) if mask & 1 else label


def rating_label(mask):
    names = [name for bits, name in RATING_GROUPS if any(mask & (1 << b) for b in bits)]
    if not names:
        return "rating"
    if len(names) > 4:
        return "all ratings"
    return " and ".join(names) + " rating"


def effect_amount(row, i):
    die = signed(row[F_DIE + i])
    return signed(row[F_BASE + i]) + (die if die > 0 else 0)


def describe_effect(aura, amount, misc):
    """(category, text, strength) for a helpful effect, or None when this effect is not one."""
    spec = AURAS.get(aura)
    if spec is None:
        return None
    cat, label, percent, sign = spec
    if amount * sign <= 0:
        return None
    if aura in (29, 80, 137, 174):
        if misc not in STATS:
            return None
        label = label.format(stat=STATS[misc])
    elif aura in (85, 110, 35, 132):
        if misc not in POWERS:
            return None
        label = label.format(power=POWERS[misc])
    elif aura == 22:
        if not misc & 127:
            return None
        label = resist_label(misc)
    elif aura == 189:
        label = rating_label(misc)
    elif aura == 13:
        mask = misc & 127
        if mask == 1:
            label = "physical damage"
        elif mask not in (126, 127):
            label = "spell power" + schools(mask)
    elif aura in (79, 71, 72, 73, 87, 123):
        if aura == 79 and (misc & 127) == 127:
            label += " (all)"
        else:
            label += schools(misc)
    text = "%+d%s %s" % (amount, "%" if percent else "", label)
    return cat, text, abs(amount)


def describe_spell(row):
    """(effects, kept): effects is [(category, text, strength)]; kept is False when any effect is not a helpful
    stat aura, the spell applies none, or the aura ends on moving, casting or the like (BREAKS)."""
    if row[F_AURA_INTERRUPT] & BREAKS:
        return [], False
    effects = []
    for i in range(3):
        effect = row[F_EFFECT + i]
        if not effect:
            continue
        if effect != APPLY_AURA and effect not in AREA_AURAS:
            return [], False
        got = describe_effect(row[F_AURA + i], effect_amount(row, i), signed(row[F_MISC + i]))
        if got is None:
            return [], False
        effects.append(got)
    return effects, bool(effects)


def partial_summary(row):
    """Summary of whichever effects are helpful stat auras, for a pick the catalog's rule leaves out."""
    texts = []
    for i in range(3):
        effect = row[F_EFFECT + i]
        if effect == APPLY_AURA or effect in AREA_AURAS:
            got = describe_effect(row[F_AURA + i], effect_amount(row, i), signed(row[F_MISC + i]))
            if got:
                texts.append(got[1])
    return "; ".join(texts)


def spell_flags(row):
    passive = bool(row[F_ATTR] & ATTR0_PASSIVE)
    area = any(row[F_EFFECT + i] in AREA_AURAS for i in range(3))
    arena = (passive or bool(row[F_ATTR_EX4] & ATTR4_ALLOW_ENTERING_ARENA)) \
        and not row[F_ATTR_EX5] & ATTR5_REMOVE_ENTERING_ARENA
    return (FLAG_ARENA if arena else 0) | (FLAG_HIDDEN if passive and not area else 0)


def durations(rows):
    """SpellDuration id -> seconds, -1 for permanent."""
    out = {}
    for r in rows:
        ms = signed(r[1])
        out[r[0]] = -1 if ms < 0 else ms // 1000
    return out


def read_pick_ids(path):
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [int(m) for m in re.findall(r"\bid\s*=\s*(\d+)", f.read())]


def build_catalog(spell_rows, string, durs, pick_ids=()):
    """{"spells": {id: (name, rank, summary, seconds, flags)}, "order": {category: [id, ...]}}, strongest first."""
    spells, seen = {}, set()
    ranked = {c: [] for c in CATEGORIES}
    for row in spell_rows:
        effects, kept = describe_spell(row)
        if not kept:
            continue
        name = string(row[F_NAME])
        if not name:
            continue
        summary = "; ".join(text for _c, text, _s in effects)
        if (name, summary) in seen:
            continue
        seen.add((name, summary))
        spells[row[0]] = (name, string(row[F_RANK]), summary, durs.get(row[F_DURATION], -1), spell_flags(row))
        best = {}
        for cat, _text, strength in effects:
            best[cat] = max(best.get(cat, 0), strength)
        for cat, strength in best.items():
            ranked[cat].append((-strength, name.lower(), row[0]))
    order = {c: [sid for _s, _n, sid in sorted(ranked[c])] for c in CATEGORIES}
    by_id = {r[0]: r for r in spell_rows}
    for sid in pick_ids:
        row = by_id.get(sid)
        if row is None or sid in spells:
            continue
        spells[sid] = (string(row[F_NAME]), string(row[F_RANK]), partial_summary(row),
                       durs.get(row[F_DURATION], -1), spell_flags(row))
    return {"spells": spells, "order": order}


def lua_str(s):
    out = ['"']
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 32:
            out.append("\\%03d" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def render_lua(catalog):
    lines = ["-- generated by modules/mod-leeroy/tools/aura_catalog.py; do not edit",
             "-- spells[id] = { name, rank, summary, seconds (-1 permanent), flags (1 arena keeps it, 2 hidden) }",
             "AuraBrowserData = {", "  spells = {"]
    for sid in sorted(catalog["spells"]):
        name, rank, summary, secs, flags = catalog["spells"][sid]
        lines.append("    [%d] = { %s, %s, %s, %d, %d }," % (sid, lua_str(name), lua_str(rank), lua_str(summary),
                                                             secs, flags))
    lines.append("  },")
    lines.append("  order = {")
    for cat in CATEGORIES:
        ids = catalog["order"].get(cat, [])
        lines.append("    %s = {" % cat)
        for i in range(0, len(ids), 16):
            lines.append("      " + ", ".join(str(x) for x in ids[i:i + 16]) + ",")
        lines.append("    },")
    lines.append("  },")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main(argv=None, print_fn=print):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=DEFAULT_ROOT + "/Data", help="server Data directory (reads dbc/Spell.dbc)")
    ap.add_argument("--out", required=True, help="output directory (the addon folder in the client)")
    ap.add_argument("--install", help="addon source directory whose files are copied into --out")
    args = ap.parse_args(argv)

    out = os.path.abspath(args.out)
    if args.install and os.path.abspath(args.install) == out:
        print_fn("refused: --out is the addon's source folder; AuraData.lua is game data and stays out of the repo")
        return 2
    with open(os.path.join(args.data, "dbc", "Spell.dbc"), "rb") as f:
        spell_rows, fields, string = read_dbc(f.read())
    if fields != SPELL_FIELDS:
        print_fn("refused: Spell.dbc has %d fields, expected %d (3.3.5a)" % (fields, SPELL_FIELDS))
        return 2
    with open(os.path.join(args.data, "dbc", "SpellDuration.dbc"), "rb") as f:
        dur_rows, _fc, _s = read_dbc(f.read())

    os.makedirs(out, exist_ok=True)
    picks = []
    if args.install and os.path.isdir(args.install):
        for n in ADDON_FILES:
            src = os.path.join(args.install, n)
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(out, n))
        picks = read_pick_ids(os.path.join(args.install, "Picks.lua"))

    catalog = build_catalog(spell_rows, string, durations(dur_rows), picks)
    with open(os.path.join(out, "AuraData.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_lua(catalog))
    counts = ", ".join("%s %d" % (c, len(catalog["order"][c])) for c in CATEGORIES)
    print_fn("auras %d (%s); picks %d" % (len(catalog["spells"]), counts, len(picks)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
