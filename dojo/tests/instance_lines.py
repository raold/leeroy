"""What a dungeon's observer writes of one instance into Server.log, for the tests of the stimulus runner and of the
judges that read its lines: the bosses each stimulus engages stand here on their own, beside the judges' tables."""

from collections import Counter

OPENS = {"brc": "dojo_brc_pool instance={} pool=645001 spawned=1 limit=1 entries=39978",
         "tott": "dojo_tott_open instance={}", "tjs": "dojo_tjs_open instance={} forced=none",
         "sc": "dojo_sc_open instance={}"}
LAST = {"brc": " raz=0", "tott": "", "tjs": " home_yd=na evade=none"}  # an end line's own fields, after the shared ones
# The bosses that each stimulus engages, in order, those killed on the way and a second pull too. Blackrock's wipe pulls
# Obsidius twice, but the first for only 11 to 39 ms: the end of the one that the fixture leaves in is asked for (LEFT).
PULLED = {
    "brc": {("wipe", None): ("obsidius",),
            **{("quickkill", boss): (boss,) for boss in ("romogg", "corla", "karsh", "beauty", "obsidius")},
            ("puppy", None): (), ("restart-prep", None): (), ("restart", None): ("obsidius",)},
    "tott": {("wipe", None): ("ozumat", "ozumat"),
             **{("quickkill", boss): (boss,) for boss in ("nazjar", "ulthok", "ghursha", "ozumat")},
             ("restart-prep", None): (), ("restart", None): ("ulthok",), ("sentries-prep", None): (),
             ("sentries", None): (), ("elevator", None): ()},
    "tjs": {("wipe", None): ("liu", "liu"), ("quickkill", "mari"): ("mari",),
            ("quickkill", "lorewalker"): ("lorewalker",), ("quickkill", "liu"): ("liu",),
            ("quickkill", "sha"): ("liu", "sha"),
            **{("lorewalker-wipe", case): ("lorewalker", "lorewalker")
               for case in ("suns2", "strife6", "peril-dead", "scroll-decay")},
            ("s7", "a"): ("lorewalker",), ("s7", "b"): ("liu", "sha"),
            ("restart-prep", None): ("mari", "lorewalker"), ("restart", None): (), ("figments", None): ("liu", "sha"),
            ("entrance", None): ()}}
LEFT = {"brc": {"wipe": "obsidius"}}  # the pull that the fixture leaves in ends as lost, and only that one


def end_line(key, instance, boss, pull=1, result="lost"):
    return (f"dojo_{key}_end instance={instance} pull={pull} boss={boss} result={result} ms=1001 boss_pct=na alive=na"
            + LAST[key])


def opened(key, instance, *bosses):
    """An instance's first line and its pulls' end lines, as the runner hands them to the judge."""
    number, lines = Counter(), [OPENS[key].format(instance)]
    for boss in bosses:
        number[boss] += 1
        lines.append(end_line(key, instance, boss, number[boss]))
    return lines


def whole(key, instance, *bosses, inside=()):
    """All that Server.log holds of an instance, its mech line last."""
    return [*opened(key, instance, *bosses), *inside, f"dojo_{key}_mech instance={instance}"]


def pulls_of(key):
    """By stimulus, what the runner hands the judge where it read every instance's log and each shows its pulls' ends."""
    out = {}
    for instance, ((name, _), bosses) in enumerate(PULLED[key].items(), 1):
        out.setdefault(name, []).extend(opened(key, instance, *bosses))
    return out


def told(key, stimuli, pulls=None):
    """These stimuli's lines with their instances' (pulls_of) behind them."""
    pulls = pulls_of(key) if pulls is None else pulls
    return {name: [*stimuli.get(name, ()), *pulls.get(name, ())] for name in {**stimuli, **pulls}}


def boot_log(key, entered):
    """One boot's Server.log over its stimuli: (name, argument, instance) each. A restart's argument is its instance."""
    lines = ["World initialized"]
    for name, arg, instance in entered:
        bosses = PULLED.get(key, {}).get((name, None if name in ("restart", "sentries") else arg), ())
        lines += whole(key, instance, *bosses)
    return lines
