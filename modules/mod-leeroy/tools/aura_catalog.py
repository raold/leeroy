#!/usr/bin/env python3
"""Write the AuraBrowser addon's catalog of helpful auras from the server's Spell.dbc.

Writes <out>/AuraData.lua (the global AuraBrowserData) for the AuraBrowser addon: every spell whose effects all
apply helpful stat auras (damage, spell power, crit, haste, stats, mana, hit, survival, speed, ratings), with a
one-line summary, its duration and whether arena entry keeps it, plus every spell the addon's Picks.lua names.
It also lists every class's and race's own buffs, shields and cooldowns (CLASS RULE below) and which auras do not
stack with each other (EXCLUSIVITY below).

CLASS RULE. A spell is a class buff or cooldown when SkillLineAbility.dbc puts it on a class's spell line (or a
race's racial line, SkillRaceClassInfo.dbc telling which), it is not passive or kept out of the spellbook, a
player casts it (global cooldown, a cooldown or a cost; a talent's proc aura has none), no other spell triggers
it, it is not channelled, it does not end on moving or casting, its aura lasts, and every effect is an aura on the
caster or a friend (a dummy or trigger effect may come with it: .aura applies only a spell's auras) whose type is
not one that locks him out (stun, silence, pacify), changes his form, model or action bar (shapeshift, stealth,
mount), heals over time, hurts, or tracks. Summons are left out.
A spell with a cooldown of at least COOLDOWN_RECOVERY seconds whose aura lasts at most COOLDOWN_DURATION, or
until its charges are used, is a cooldown; the rest are class buffs.

EXCLUSIVITY. AuraData.lua names groups of auras that cannot stay on one unit together, the way the server decides
it (Aura::CanStackWith): the spell specific (mage armor, shaman shield, seal, paladin aura, aspect, presence, ...)
from the spell's family flags; the spell's rank chain (spell_ranks); and the spell_group stack rules that make
auras exclusive (exclusive, exclusive from the same caster, exclusive highest). .aura makes the unit its own aura's
caster, so per-caster rules always apply. spell_ranks and spell_group come from the world database (read only,
credentials from worldserver.conf); without it (--no-db, or a failed query) a class spell's ranks are grouped by
name and the database's groups are left out.

Standard library only. Nothing is written outside --out, and nothing derived from game data belongs in the
repository, so --out may not be the addon's source folder.
"""

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys

DEFAULT_ROOT = "F:/azerothcore/build/bin/RelWithDebInfo"
MYSQL_EXE = r"C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"
ADDON_FILES = ("AuraBrowser.toc", "Picks.lua", "Core.lua", "AuraBrowser.lua", "Bindings.xml")

SPELL_FIELDS = 234  # 3.3.5a (build 12340) Spell.dbc
F_DISPEL, F_ATTR, F_ATTR_EX, F_ATTR_EX4, F_ATTR_EX5 = 2, 4, 5, 8, 9
F_RECOVERY, F_CATEGORY_RECOVERY = 29, 30
F_AURA_INTERRUPT, F_PROC_CHARGES, F_DURATION, F_MANA_COST = 32, 36, 40, 42
F_EFFECT, F_DIE, F_BASE, F_TARGET_A, F_TARGET_B, F_AURA, F_MISC, F_TRIGGER = 71, 74, 80, 86, 89, 95, 110, 116
F_NAME, F_RANK = 136, 153
F_MANA_COST_PCT, F_START_RECOVERY_CATEGORY = 204, 205
F_FAMILY, F_FAMILY_FLAGS = 208, 209

ATTR0_PASSIVE = 0x40
ATTR0_DO_NOT_DISPLAY = 0x80  # kept out of the spellbook: an ability's inner part
ATTR1_CHANNELED = 0x4 | 0x40
ATTR1_NO_THREAT = 0x400
ATTR4_ALLOW_ENTERING_ARENA = 0x00200000
ATTR5_REMOVE_ENTERING_ARENA = 0x4

# AuraInterruptFlags that end an aura in ordinary play: hit by a spell, damage, casting, moving, turning, jumping,
# attacking, standing up, entering PvP combat, direct damage (drinks, food, mine carts). Such a buff is useless here.
BREAKS = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x1000 | 0x2000 | 0x40000 | 0x800000 | 0x1000000

APPLY_AURA = 6
AREA_AURAS = {35, 65, 119, 128, 143}  # party, raid, pet, friend, owner (never 129, enemy)
TRIGGER_SPELL = 64

FLAG_ARENA = 1     # arena entry keeps it (passive or allowed in arena, and not forced off)
FLAG_HIDDEN = 2    # passive and not an area aura: the server never shows it to the client, and never saves it
FLAG_CONSUMED = 4  # charges or an absorb: casting, crits or the damage it soaks use it up
FLAG_DRAWBACK = 8  # one of its effects hurts (mana cost, damage taken, less damage)

# Category keys, in the addon's order (Core.CATEGORIES carries the labels).
CATEGORIES = ("damage", "power", "crit", "haste", "stats", "mana", "hit", "survival", "speed", "ratings")
CLASS_CATEGORIES = ("class", "cooldowns")

# ---------------------------------------------------------------- the class rule

CLASS_TOKENS = {1: "WARRIOR", 2: "PALADIN", 3: "HUNTER", 4: "ROGUE", 5: "PRIEST", 6: "DEATHKNIGHT", 7: "SHAMAN",
                8: "MAGE", 9: "WARLOCK", 11: "DRUID"}  # ChrClasses id -> the client's class token
RACIAL = "RACIAL"
SKILL_CLASS, SKILL_SECONDARY = 7, 9  # SkillLine categories: a class's spell lines; secondary skills (racials)
SRCI_CLASS_LINE = 0x400              # SkillRaceClassInfo flag on a class's own spell lines (not pets, lockpicking)
GCD_CATEGORY = 133                   # StartRecoveryCategory of spells on the global cooldown

FRIENDLY_TARGETS = {0, 1, 5, 20, 21, 30, 31, 56, 57, 61}  # caster, pet, party, ally, raid, raid class
SOURCE_TARGETS = {18, 22}                                  # the caster as source or destination: target B says who
HARMLESS_EFFECTS = {3, TRIGGER_SPELL}                      # dummy, trigger spell: .aura applies only the auras
SUMMON_EFFECTS = {28, 56}                                  # summon, summon pet
# Aura types a class spell may not have: they lock him out (possess, confuse, charm, fear, stun, pacify, root,
# silence, abilities only), change his form or model or action bar (stealth, invisibility, shapeshift,
# transform, mount), heal over time, hurt, or track.
EXCLUDED_AURAS = {2, 3, 5, 6, 7, 8, 12, 16, 18, 25, 26, 27, 36, 44, 45, 56, 60, 78, 151, 263}
COOLDOWN_RECOVERY = 45   # seconds of cooldown from which a class spell is a cooldown, when its aura lasts at
COOLDOWN_DURATION = 120  # most this long or until its charges are used (Presence of Mind, Combustion)

# ---------------------------------------------------------------- exclusivity

SPECIFIC_LABELS = {  # SpellSpecific (SpellInfo::LoadSpellSpecific) -> why two of them do not stack
    "mage_armor": "one mage armor at a time",
    "arcane_brilliance": "Arcane Intellect and Arcane Brilliance do not stack",
    "warlock_armor": "one warlock armor at a time",
    "divine_spirit": "Divine Spirit and Prayer of Spirit do not stack",
    "aspect": "one aspect at a time",
    "seal": "one seal at a time",
    "hand": "one hand at a time",
    "paladin_aura": "one paladin aura at a time",
    "elemental_shield": "one shaman shield at a time",
    "presence": "one presence at a time",
}
EXCLUSIVE_RULES = {1, 2, 4}  # spell_group_stack_rules: exclusive, exclusive from same caster, exclusive highest
DISPEL_CURSE, DISPEL_POISON = 2, 4
PRESENCES = {48263, 48265, 48266}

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


def stat_label(aura, misc):
    """(category, label, percent, sign) for a stat aura type with this misc value, or None."""
    spec = AURAS.get(aura)
    if spec is None:
        return None
    cat, label, percent, sign = spec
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
    return cat, label, percent, sign


def describe_effect(aura, amount, misc):
    """(category, text, strength) for a helpful effect, or None when this effect is not one."""
    spec = stat_label(aura, misc)
    if spec is None:
        return None
    cat, label, percent, sign = spec
    if amount * sign <= 0:
        return None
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


def is_aura_effect(effect):
    return effect == APPLY_AURA or effect in AREA_AURAS


def consumed(row):
    """Charges, or an absorb: casting, crits or the damage it soaks use the aura up."""
    return row[F_PROC_CHARGES] > 0 or any(is_aura_effect(row[F_EFFECT + i]) and row[F_AURA + i] in (69, 97)
                                          for i in range(3))


def spell_flags(row):
    passive = bool(row[F_ATTR] & ATTR0_PASSIVE)
    area = any(row[F_EFFECT + i] in AREA_AURAS for i in range(3))
    arena = (passive or bool(row[F_ATTR_EX4] & ATTR4_ALLOW_ENTERING_ARENA)) \
        and not row[F_ATTR_EX5] & ATTR5_REMOVE_ENTERING_ARENA
    return (FLAG_ARENA if arena else 0) | (FLAG_HIDDEN if passive and not area else 0) \
        | (FLAG_CONSUMED if consumed(row) else 0)


# ---------------------------------------------------------------- class buffs and cooldowns

SPELLMODS = {  # SpellModOp -> (label, sign): sign -1 means less is the helpful direction
    0: ("spell damage and healing", 1),
    7: ("crit chance", 1),
    10: ("cast time", -1),
    14: ("mana cost", -1),
    15: ("crit damage", 1),
    22: ("periodic damage", 1),
}
MECHANICS = {1: "charm", 2: "disorient", 5: "fear", 7: "root", 9: "silence", 10: "sleep", 11: "snare", 12: "stun",
             13: "freeze", 14: "incapacitate", 17: "polymorph", 24: "horror", 30: "sap"}
SIGNED_AURAS = {  # aura type -> (label, percent, sign) for a class spell's other effects
    14: ("damage taken{schools}", False, -1),
    99: ("attack power", False, 1),
    115: ("healing taken", False, 1),
    118: ("healing taken", True, 1),
    124: ("ranged attack power", False, 1),
    136: ("healing done", True, 1),
    140: ("ranged haste", True, 1),
    166: ("attack power", True, 1),
    167: ("ranged attack power", True, 1),
    49: ("dodge", True, 1),
    197: ("chance to be crit", True, -1),
    101: ("{resist}", True, 1),
    142: ("{resist}", True, 1),
    143: ("{resist}", False, 1),
}


def class_effect_text(aura, amount, misc):
    """(text, harmful) for one aura effect of a class spell, or None when it is not worth a word."""
    spec = stat_label(aura, misc)
    if spec is not None:
        _cat, label, percent, sign = spec
    elif aura in SIGNED_AURAS:
        label, percent, sign = SIGNED_AURAS[aura]
        if "{resist}" in label:
            if not misc & 127:
                return None
            label = resist_label(misc)
        label = label.format(schools=schools(misc))
    elif aura == 108 and misc in SPELLMODS or aura == 107 and misc == 7:
        label, sign = SPELLMODS[misc]
        if misc == 10 and amount <= -100:
            return "instant casts", False
        percent = True
    elif aura == 69:
        return "absorbs %d damage%s" % (amount, schools(misc)), False
    elif aura == 97:
        return "absorbs %d damage for mana" % amount, False
    elif aura == 15:
        return "%d damage to attackers" % amount, False
    elif aura == 39:
        mask = misc & 127
        return ("immune to all damage" if mask == 127 else "immune to magic" if mask == 126
                else "immune to damage" + schools(mask)), False
    elif aura == 77:
        return "immune to " + MECHANICS.get(misc, "some effects"), False
    elif aura == 74:
        if amount <= 0:
            return None
        return "reflects %d%% of spells%s" % (amount, schools(misc)), False
    elif aura == 28:
        return "reflects spells", False
    elif aura in (20, 21, 24):
        if amount <= 0:
            return None
        return "restores " + ("health" if aura == 20 else POWERS.get(misc, "mana") if aura == 24 else "mana"), False
    else:
        return None
    if amount == 0:
        return None
    return "%+d%s %s" % (amount, "%" if percent else "", label), amount * sign < 0


def class_summary(row):
    """(summary, drawback): every effect worth a word, the harmful ones last after "drawback:", and the charges."""
    good, bad = [], []
    for i in range(3):
        if is_aura_effect(row[F_EFFECT + i]):
            got = class_effect_text(row[F_AURA + i], effect_amount(row, i), signed(row[F_MISC + i]))
            if got and got[0] not in good + bad:
                (bad if got[1] else good).append(got[0])
    charges = row[F_PROC_CHARGES]
    if charges:
        good.append("%d charge%s" % (charges, "" if charges == 1 else "s"))
    if bad:
        good.append("drawback: " + ", ".join(bad))
    return "; ".join(good), bool(bad)


def single_bit(mask):
    return mask > 0 and not mask & (mask - 1)


def skill_owners(skill_rows, srci_rows):
    """SkillLine id -> class token for a class's own spell lines, RACIAL for a race's racial line."""
    category = {r[0]: r[1] for r in skill_rows}
    entries = {}
    for r in srci_rows:  # ID, SkillID, RaceMask, ClassMask, Flags, ...
        entries.setdefault(r[1], []).append(r)
    owners = {}
    for skill, rows in entries.items():
        cat = category.get(skill)
        if cat == SKILL_CLASS:
            for r in rows:
                if r[4] & SRCI_CLASS_LINE and single_bit(r[3]) and r[3].bit_length() in CLASS_TOKENS:
                    owners[skill] = CLASS_TOKENS[r[3].bit_length()]
                    break
        elif cat == SKILL_SECONDARY and all(single_bit(r[2]) for r in rows):
            owners[skill] = RACIAL
    return owners


def spell_owners(sla_rows, owners):
    """Spell id -> class token (or RACIAL) from SkillLineAbility; a class line wins over a racial one."""
    out = {}
    for r in sla_rows:  # ID, SkillLine, Spell, ...
        token = owners.get(r[1])
        if token and out.get(r[2], RACIAL) == RACIAL:
            out[r[2]] = token
    return out


def triggered_ids(spell_rows):
    """Spells another spell triggers (a trigger effect, a proc or periodic trigger aura, or a passive's effect):
    talents' proc auras and the inner parts of abilities, never cast by a player."""
    out = set()
    for r in spell_rows:
        passive = r[F_ATTR] & ATTR0_PASSIVE
        for i in range(3):
            t = r[F_TRIGGER + i]
            if t and (passive or r[F_EFFECT + i] == TRIGGER_SPELL or r[F_AURA + i] in (23, 42, 231)):
                out.add(t)
    return out


def summons(by_id, sid, depth=3):
    """Does this spell (or one it triggers) summon something?"""
    row = by_id.get(sid)
    if row is None or depth <= 0:
        return False
    for i in range(3):
        effect = row[F_EFFECT + i]
        if effect in SUMMON_EFFECTS:
            return True
        if effect == TRIGGER_SPELL and summons(by_id, row[F_TRIGGER + i], depth - 1):
            return True
    return False


def castable(row):
    return (row[F_START_RECOVERY_CATEGORY] == GCD_CATEGORY or row[F_RECOVERY] > 0 or row[F_CATEGORY_RECOVERY] > 0
            or row[F_MANA_COST] > 0 or row[F_MANA_COST_PCT] > 0)


def class_effects_ok(row, by_id):
    """Every effect an allowed aura on the caster or a friend (or a harmless dummy or trigger); one aura at least."""
    auras = 0
    for i in range(3):
        effect = row[F_EFFECT + i]
        if not effect:
            continue
        if is_aura_effect(effect):
            target = row[F_TARGET_A + i]
            if target in SOURCE_TARGETS:
                target = row[F_TARGET_B + i]
            if target not in FRIENDLY_TARGETS or row[F_AURA + i] in EXCLUDED_AURAS:
                return False
            auras += 1
        elif effect not in HARMLESS_EFFECTS:
            return False
        elif effect == TRIGGER_SPELL and summons(by_id, row[F_TRIGGER + i]):
            return False
    return auras > 0


def class_kind(row, owner, triggered, by_id, seconds):
    """"class" or "cooldowns" for a class or racial buff, shield or cooldown (the CLASS RULE), else None."""
    if owner is None or row[F_ATTR] & (ATTR0_PASSIVE | ATTR0_DO_NOT_DISPLAY) or not castable(row):
        return None
    if row[0] in triggered:
        return None
    if row[F_ATTR_EX] & ATTR1_CHANNELED or row[F_AURA_INTERRUPT] & BREAKS or seconds == 0:
        return None
    if not class_effects_ok(row, by_id):
        return None
    recovery = max(row[F_RECOVERY], row[F_CATEGORY_RECOVERY]) // 1000
    until_used = seconds < 0 and row[F_PROC_CHARGES] > 0
    if recovery >= COOLDOWN_RECOVERY and (0 < seconds <= COOLDOWN_DURATION or until_used):
        return "cooldowns"
    return "class"


def rank_number(rank):
    m = re.search(r"(\d+)", rank or "")
    return int(m.group(1)) if m else 0


# ---------------------------------------------------------------- exclusivity

def spell_specific(row):
    """The SpellSpecific key (SpellInfo::LoadSpellSpecific) of a buff that allows one of its kind, or None."""
    fam, sid, dispel = row[F_FAMILY], row[0], row[F_DISPEL]
    f0, f1, f2 = row[F_FAMILY_FLAGS], row[F_FAMILY_FLAGS + 1], row[F_FAMILY_FLAGS + 2]
    if fam == 3:
        if f0 & 0x12040000:
            return "mage_armor"
        if f0 & 0x400:
            return "arcane_brilliance"
    elif fam == 5:
        if dispel != DISPEL_CURSE and (f1 & 0x20000020 or f2 & 0x10):
            return "warlock_armor"
    elif fam == 6:
        if f0 & 0x20:
            return "divine_spirit"
    elif fam == 9:
        if dispel != DISPEL_POISON and (f0 & 0x00380000 or f1 & 0x00440000 or f2 & 0x00001010):
            return "aspect"
    elif fam == 10:
        if f1 & 0x26000C00 or f0 & 0x0A000000 or sid in (41459, 41469):
            return "seal"
        if f0 & 0x00002190:
            return "hand"
        if sid not in (20184, 20185, 20186) and f2 & 0x20:
            return "paladin_aura"
    elif fam == 11:
        if f1 & 0x420 or (f0 & 0x400 and row[F_ATTR_EX] & ATTR1_NO_THREAT) or sid == 23552:
            return "elemental_shield"
    elif fam == 15:
        if sid in PRESENCES:
            return "presence"
    return None


def group_members(spell_groups, gid, seen=None):
    """First-rank spell ids in a spell_group, nested groups (negative ids) included."""
    seen = set() if seen is None else seen
    if gid in seen or gid not in spell_groups:
        return set()
    seen.add(gid)
    out = set()
    for m in spell_groups[gid]["members"]:
        if m < 0:
            out |= group_members(spell_groups, -m, seen)
        else:
            out.add(m)
    return out


def exclusive_groups(ids, by_id, string, owners=None, ranks=None, spell_groups=None):
    """({spell id: [group keys]}, {group key: label}) for the listed spells: only groups two of them share.

    ranks: {spell id: first rank id} from spell_ranks, or None to group a class spell's ranks by name.
    spell_groups: {group id: {"rule", "desc", "members"}} from spell_group and spell_group_stack_rules, or None."""
    owners = owners or {}
    keys, labels = {}, {}

    def add(sid, key, label=None):
        keys.setdefault(sid, set()).add(key)
        if label:
            labels[key] = label
    if ranks is None:
        first_by_name = {}
        for sid in sorted(ids):
            if sid in owners:
                name = string(by_id[sid][F_NAME])
                first = first_by_name.setdefault((owners[sid], name), sid)
                add(sid, "r%d" % first)
    else:
        for sid in ids:
            if sid in ranks:
                add(sid, "r%d" % ranks[sid])
    for sid in ids:
        spec = spell_specific(by_id[sid])
        if spec:
            add(sid, "s:" + spec, SPECIFIC_LABELS[spec])
    if spell_groups:
        member_of = {}
        for gid, g in spell_groups.items():
            if g["rule"] in EXCLUSIVE_RULES:
                for first in group_members(spell_groups, gid):
                    member_of.setdefault(first, []).append(gid)
        for sid in ids:
            first = (ranks or {}).get(sid, sid)
            for gid in member_of.get(first, ()):
                desc = spell_groups[gid]["desc"]
                add(sid, "g%d" % gid, "the server's %s group" % desc if desc else None)
    count = {}
    for ks in keys.values():
        for k in ks:
            count[k] = count.get(k, 0) + 1
    out = {}
    for sid, ks in keys.items():  # the most telling reason first: spell specific, spell group, rank
        shared = sorted((k for k in ks if count[k] > 1), key=lambda k: ("sgr".index(k[0]), k))
        if shared:
            out[sid] = shared
    used = {k for ks in out.values() for k in ks}
    return out, {k: v for k, v in labels.items() if k in used}


# ---------------------------------------------------------------- the world database (read only)

def read_world_db(conf_path):
    """Parse WorldDatabaseInfo from worldserver.conf. The password is only ever handed to mysql."""
    with open(conf_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r'\s*WorldDatabaseInfo\s*=\s*"([^"]*)"', line)
            if m:
                parts = m.group(1).split(";")
                if len(parts) >= 5:
                    return {"host": parts[0], "port": parts[1], "user": parts[2],
                            "password": parts[3], "db": parts[4]}
    raise ValueError("WorldDatabaseInfo not found")


def mysql_runner(conf_path, exe=None):
    info = read_world_db(conf_path)
    exe = exe or (MYSQL_EXE if os.path.isfile(MYSQL_EXE) else "mysql")

    def run(sql):
        env = dict(os.environ, MYSQL_PWD=info["password"])
        p = subprocess.run([exe, "-h", info["host"], "-P", info["port"], "-u", info["user"], "-N", "-B",
                            "-D", info["db"], "-e", sql], env=env, capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
        if p.returncode != 0:
            raise RuntimeError("mysql exit %d" % p.returncode)
        return p.stdout
    return run


def fetch_ranks(run):
    """{spell id: first rank id} from spell_ranks."""
    out = {}
    for line in run("SELECT first_spell_id, spell_id FROM spell_ranks").splitlines():
        f = line.split("\t")
        if len(f) >= 2:
            out[int(f[1])] = int(f[0])
    return out


def fetch_spell_groups(run):
    """{group id: {"rule", "desc", "members"}} from spell_group and spell_group_stack_rules."""
    out = {}
    sql = ("SELECT g.id, g.spell_id, IFNULL(r.stack_rule, 0), IFNULL(r.description, '') FROM spell_group g "
           "LEFT JOIN spell_group_stack_rules r ON r.group_id = g.id")
    for line in run(sql).splitlines():
        f = line.split("\t")
        if len(f) >= 4:
            g = out.setdefault(int(f[0]), {"rule": int(f[2]), "desc": f[3], "members": []})
            g["members"].append(int(f[1]))
    return out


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


def build_catalog(spell_rows, string, durs, pick_ids=(), owners=None, ranks=None, spell_groups=None):
    """{"spells": {id: (name, rank, summary, seconds, flags[, class])}, "order": {category: [id, ...]},
    "ex": {id: [group key, ...]}, "groups": {group key: label}}. Stat categories list the strongest first; the
    class categories list by class, name, then the highest rank first.

    owners: {spell id: class token or RACIAL} (spell_owners), or None for no class categories.
    ranks, spell_groups: from the world database, or None (see exclusive_groups)."""
    owners = owners or {}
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

    triggered = triggered_ids(spell_rows) if owners else set()
    listed = {c: [] for c in CLASS_CATEGORIES}
    class_seen = set()
    for row in spell_rows:
        owner = owners.get(row[0])
        if owner is None:
            continue
        name = string(row[F_NAME])
        seconds = durs.get(row[F_DURATION], -1)
        kind = name and class_kind(row, owner, triggered, by_id, seconds)
        if not kind:
            continue
        rank = string(row[F_RANK])
        summary, drawback = class_summary(row)
        if (owner, name, rank, summary) in class_seen:
            continue
        class_seen.add((owner, name, rank, summary))
        flags = spell_flags(row) | (FLAG_DRAWBACK if drawback else 0)
        spells[row[0]] = (name, rank, summary, seconds, flags, owner)
        listed[kind].append((owner, name.lower(), -rank_number(rank), -row[0], row[0]))
    for kind in CLASS_CATEGORIES:
        order[kind] = [sid for *_k, sid in sorted(listed[kind])]

    for sid in pick_ids:
        row = by_id.get(sid)
        if row is None or sid in spells:
            continue
        spells[sid] = (string(row[F_NAME]), string(row[F_RANK]), partial_summary(row),
                       durs.get(row[F_DURATION], -1), spell_flags(row))
    ex, groups = exclusive_groups(spells, by_id, string, {s: owners[s] for s in spells if s in owners},
                                  ranks, spell_groups)
    return {"spells": spells, "order": order, "ex": ex, "groups": groups}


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
             "-- spells[id] = { name, rank, summary, seconds (-1 permanent), flags (1 arena keeps it, 2 hidden,",
             "--   4 used up by charges or an absorb, 8 has a drawback), class token (class buffs and cooldowns) }",
             "-- ex[id] = the exclusivity groups it belongs to, space-separated: two auras sharing one never stay",
             "--   on one unit together; groups[key] says why",
             "AuraBrowserData = {", "  spells = {"]
    for sid in sorted(catalog["spells"]):
        entry = catalog["spells"][sid]
        name, rank, summary, secs, flags = entry[:5]
        extra = (", %s" % lua_str(entry[5])) if len(entry) > 5 else ""
        lines.append("    [%d] = { %s, %s, %s, %d, %d%s }," % (sid, lua_str(name), lua_str(rank), lua_str(summary),
                                                               secs, flags, extra))
    lines.append("  },")
    lines.append("  order = {")
    for cat in CATEGORIES + CLASS_CATEGORIES:
        ids = catalog["order"].get(cat, [])
        lines.append("    %s = {" % cat)
        for i in range(0, len(ids), 16):
            lines.append("      " + ", ".join(str(x) for x in ids[i:i + 16]) + ",")
        lines.append("    },")
    lines.append("  },")
    lines.append("  ex = {")
    for sid in sorted(catalog.get("ex", {})):
        lines.append("    [%d] = %s," % (sid, lua_str(" ".join(catalog["ex"][sid]))))
    lines.append("  },")
    lines.append("  groups = {")
    for key in sorted(catalog.get("groups", {})):
        lines.append("    [%s] = %s," % (lua_str(key), lua_str(catalog["groups"][key])))
    lines.append("  },")
    lines.append("}")
    return "\n".join(lines) + "\n"


def read_owners(dbc_dir):
    """{spell id: class token or RACIAL}, or None when a skill DBC is missing."""
    rows = {}
    for n in ("SkillLine.dbc", "SkillLineAbility.dbc", "SkillRaceClassInfo.dbc"):
        path = os.path.join(dbc_dir, n)
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            rows[n], _fc, _s = read_dbc(f.read())
    return spell_owners(rows["SkillLineAbility.dbc"],
                        skill_owners(rows["SkillLine.dbc"], rows["SkillRaceClassInfo.dbc"]))


def main(argv=None, print_fn=print, runner=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=DEFAULT_ROOT + "/Data", help="server Data directory (reads dbc/Spell.dbc)")
    ap.add_argument("--out", required=True, help="output directory (the addon folder in the client)")
    ap.add_argument("--install", help="addon source directory whose files are copied into --out")
    ap.add_argument("--no-db", action="store_true",
                    help="no database: ranks of a class spell grouped by name, no spell_group exclusivity")
    ap.add_argument("--conf", default=DEFAULT_ROOT + "/configs/worldserver.conf")
    args = ap.parse_args(argv)

    out = os.path.abspath(args.out)
    if args.install and os.path.abspath(args.install) == out:
        print_fn("refused: --out is the addon's source folder; AuraData.lua is game data and stays out of the repo")
        return 2
    dbc = os.path.join(args.data, "dbc")
    with open(os.path.join(dbc, "Spell.dbc"), "rb") as f:
        spell_rows, fields, string = read_dbc(f.read())
    if fields != SPELL_FIELDS:
        print_fn("refused: Spell.dbc has %d fields, expected %d (3.3.5a)" % (fields, SPELL_FIELDS))
        return 2
    with open(os.path.join(dbc, "SpellDuration.dbc"), "rb") as f:
        dur_rows, _fc, _s = read_dbc(f.read())
    owners = read_owners(dbc)

    ranks = spell_groups = None
    db_note = "no database (--no-db)"
    if not args.no_db:
        try:
            run = runner or mysql_runner(args.conf)
            ranks, spell_groups = fetch_ranks(run), fetch_spell_groups(run)
            db_note = "database: %d ranks, %d spell groups" % (len(ranks), len(spell_groups))
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
            ranks = spell_groups = None
            db_note = "database: query failed (%s); ranks by name, no spell groups" % type(e).__name__

    os.makedirs(out, exist_ok=True)
    picks = []
    if args.install and os.path.isdir(args.install):
        for n in ADDON_FILES:
            src = os.path.join(args.install, n)
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(out, n))
        picks = read_pick_ids(os.path.join(args.install, "Picks.lua"))

    catalog = build_catalog(spell_rows, string, durations(dur_rows), picks, owners, ranks, spell_groups)
    with open(os.path.join(out, "AuraData.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_lua(catalog))
    counts = ", ".join("%s %d" % (c, len(catalog["order"][c])) for c in CATEGORIES + CLASS_CATEGORIES)
    print_fn("auras %d (%s); picks %d" % (len(catalog["spells"]), counts, len(picks)))
    print_fn("exclusive: %d auras in %d groups; %s%s" % (
        len(catalog["ex"]), len({k for ks in catalog["ex"].values() for k in ks}), db_note,
        "" if owners is not None else "; no skill DBCs, so no class buffs or cooldowns"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
