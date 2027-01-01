"""`realm beside`: the running-world cases for a dead bot raised beside its owner (Leeroy.GroupRez.RaiseBesideOwner)."""

ORDER = ("5", "1a", "1b", "2", "3", "4")


def judge(case, status, lines):
    return dict(verdict="stub", why="stub")


def own_lines(log, token):
    return ["stub"]


def play_all(cases, play):
    return dict(ok=None, stopped="stub", runs=[])


def settings_before(configs):
    return {}


def settings_for(case, fixture):
    return dict.fromkeys(("Leeroy.Enable", "Leeroy.GuildId", "Leeroy.HumanGuid", "Leeroy.GroupRez.Enable",
                          "Leeroy.GroupRez.ReleaseSeconds", "Leeroy.GroupRez.RaiseBesideOwner"), "stub")


def parse_status(said):
    return dict(state="stub")
