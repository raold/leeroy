"""Provision a training realm: staged binaries, training configs, synthetic accounts and the realm row."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import string
import time
from pathlib import Path

from . import conf, mysql, srp6
from .layout import Layout, LayoutError, live_endpoints, norm, read_conf, same, under

RULES = "scripts/dojo/training-rules.json"
# E-cores 16-23 of the 14900KS (Windows lists P-core threads first): the training worker stays off the cores the
# owner's game runs on. A bitmask that also fits AzerothCore's int32 UseProcessors.
DEFAULT_AFFINITY = 0x00FF0000
ACCOUNT_RE = re.compile(r"^[A-Z0-9]{3,16}$")
RA_ACCOUNT = "DOJOADMIN"
DRIVER_ACCOUNT = "DOJODRIVER"  # dungeon-clear's test-run driver (DungeonClear.TestRun.DriverAccount)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def rules_path(layout: Layout) -> Path:
    return Path(layout.roots["source"]) / RULES


def staged_files(layout: Layout) -> dict[str, Path]:
    """What the instance's bin/ needs: the dojo build's worldserver and the DLLs it and libmysql load."""
    mysql_base = Path(layout.server.basedir)
    openssl = Path(layout.toolchain.get("openssl", "C:/Program Files/OpenSSL-Win64"))
    return {
        "worldserver.exe": layout.build_bin / "worldserver.exe",
        "worldserver.pdb": layout.build_bin / "worldserver.pdb",
        "libmysql.dll": mysql_base / "lib" / "libmysql.dll",
        "libcrypto-3-x64.dll": mysql_base / "bin" / "libcrypto-3-x64.dll",
        "libssl-3-x64.dll": mysql_base / "bin" / "libssl-3-x64.dll",
        "libcrypto-4-x64.dll": openssl / "bin" / "libcrypto-4-x64.dll",
        "libssl-4-x64.dll": openssl / "bin" / "libssl-4-x64.dll",
        "legacy.dll": openssl / "bin" / "legacy.dll",
    }


def stage_binaries(layout: Layout, log=print) -> dict:
    """Copies the build's worldserver and its DLLs into the instance's bin/ (never the live bin) with a receipt."""
    live_bin = norm(Path(layout.production["build"]) / "bin")
    layout.bin.mkdir(parents=True, exist_ok=True)
    receipt = {"kind": "leeroy-dojo-staged", "format": 1, "staged_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                                      time.gmtime()), "files": {}}
    for name, source in staged_files(layout).items():
        if under(norm(source), live_bin):
            raise LayoutError(f"refusing to stage {name} from the live build {source}")
        if not source.is_file():
            raise LayoutError(f"missing {source}")
        target = layout.bin / name
        shutil.copy2(source, target)
        receipt["files"][name] = {"source": norm(source), "bytes": target.stat().st_size,
                                  "sha256": sha256_file(target)}
    (layout.bin / "staged.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    log(f"staged {len(receipt['files'])} files into {norm(layout.bin)}")
    return receipt


def link_exe_configs(layout: Layout, log=print) -> str:
    """Core #28351 (36f812e9e) reads module configs on Windows from <exe dir>/configs/ instead of configs/ beside the
    working directory. The staged exe is in bin/ and the worldserver runs from the instance, so bin/configs becomes a
    link (a junction on Windows) to the instance's configs/: the new core finds them there, an older core still reads
    configs/ from the instance, and both read the one copy the preflight checks. Idempotent; refuses anything else at
    bin/configs and a configs folder in the live install. Returns 'linked' or 'kept'."""
    target = layout.configs
    if not target.is_dir():
        raise LayoutError(f"no {norm(target)}; run realm provision first")
    resolved = norm(os.path.realpath(target))
    for key in ("configs", "build"):  # as the preflight's config target check
        area = layout.production.get(key)
        if isinstance(area, str) and area and under(resolved, norm(os.path.realpath(area))):
            raise LayoutError(f"refusing to link {norm(layout.bin / 'configs')} to {resolved}, inside the live {key}")
    link = layout.bin / "configs"
    if link.is_symlink() or link.is_junction() or link.exists():
        if (link.is_symlink() or link.is_junction()) and same(norm(os.path.realpath(link)), resolved):
            return "kept"
        raise LayoutError(f"{norm(link)} exists and is not a link to {norm(target)}; move it away, then provision")
    layout.bin.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    log(f"linked {norm(link)} -> {norm(target)} (module configs beside the exe, core #28351)")
    return "linked"


def db_info(layout: Layout, kind: str, password: str) -> str:
    return f"{layout.host};{layout.db_port};{layout.db_user};{password};{layout.schemas[kind]}"


def isolation_values(layout: Layout, manifest: tuple[Path, str] | None) -> dict[str, dict[str, str]]:
    dojo_pw = mysql.read_client_cnf(layout.server.dojo_cnf)["password"]
    world = {
        "LoginDatabaseInfo": db_info(layout, "auth", dojo_pw),
        "WorldDatabaseInfo": db_info(layout, "world", dojo_pw),
        "CharacterDatabaseInfo": db_info(layout, "characters", dojo_pw),
        "WorldServerPort": str(layout.ports["world"]),
        "Ra.Port": str(layout.ports["ra"]),
        "DataDir": norm(layout.assets),
        "LogsDir": norm(layout.logs),
        "TempDir": norm(layout.tmp),
        "SourceDirectory": layout.roots["core"],
        "MySQLExecutable": layout.server.client("mysql"),
        "PidFile": norm(layout.run_dir / "worldserver.pid"),
        "UseProcessors": str(DEFAULT_AFFINITY),
    }
    dojo = {"Dojo.Instance": layout.instance, "Dojo.Scenario.Manifest": "", "Dojo.Scenario.Sha256": ""}
    if manifest:
        dojo["Dojo.Scenario.Manifest"] = norm(manifest[0])
        dojo["Dojo.Scenario.Sha256"] = manifest[1]
    return {"worldserver.conf": world,
            "modules/playerbots.conf": {"PlayerbotsDatabaseInfo": db_info(layout, "playerbots", dojo_pw)},
            "modules/mod_dojo.conf": dojo}


def fixture_identity(layout: Layout) -> dict[str, str]:
    """The synthetic guild's human and guild as the dojo's own schemas have them, by fixture name: the only values an
    overlay's fill takes."""
    client = mysql.Client(layout, layout.server.root_cnf)
    mysql.verify_identity(layout, client)
    accounts = client.query(f"SELECT id FROM account WHERE username = {mysql.sql_literal('DOJORAID')};",
                            database=layout.schemas["auth"])
    if len(accounts) != 1:
        raise LayoutError("the dojo has no single DOJORAID account; prepare the synthetic guild first")
    owners = client.query(f"SELECT guid, account FROM characters WHERE name = {mysql.sql_literal('Dojomaster')};",
                          database=layout.schemas["characters"])
    if len(owners) != 1 or not str(owners[0][0]).isdigit() or int(owners[0][0]) <= 0:
        raise LayoutError("the dojo has no single Dojomaster; prepare the synthetic guild first")
    if str(owners[0][1]) != str(accounts[0][0]):
        raise LayoutError("Dojomaster is not on DOJORAID")
    guilds = client.query(f"SELECT guildid, leaderguid FROM guild WHERE name = {mysql.sql_literal('Dojo Acceptance')};",
                          database=layout.schemas["characters"])
    if len(guilds) != 1 or not str(guilds[0][0]).isdigit() or int(guilds[0][0]) <= 0:
        raise LayoutError("the dojo has no single Dojo Acceptance guild; prepare the synthetic guild first")
    if str(guilds[0][1]) != str(owners[0][0]):
        raise LayoutError("Dojo Acceptance's leader is not Dojomaster")
    return {"fixture-owner": str(int(owners[0][0])), "fixture-guild": str(int(guilds[0][0]))}


def refuse_live_identity(layout: Layout, identity: dict[str, str]) -> None:
    """Refuses a synthetic identity equal to the live install's, read only from its mod_leeroy.conf."""
    configs = layout.production.get("configs")
    path = Path(configs) / "modules" / "mod_leeroy.conf" if isinstance(configs, str) else None
    if path is None or not path.is_file():
        raise LayoutError("cannot read the live mod_leeroy.conf, so the live install's identity cannot be ruled out")
    live = read_conf(path)
    for key, marker in (("Leeroy.HumanGuid", "fixture-owner"), ("Leeroy.GuildId", "fixture-guild")):
        value = live.get(key, "").strip()
        if value.isdigit() and int(value) == int(identity[marker]):
            raise LayoutError(f"the synthetic guild's {marker} is the live install's {key.split('.')[-1]} ({key}); "
                              "change the fixture")


def bridge_refusal(layout: Layout, values: dict[str, str]) -> str | None:
    """Why a mod_leeroy.conf that leaves mod-leeroy on may not run here: its bridge must be on loopback, on the
    dojo's own ports.leeroy, which is no live port. None when it is off or safe."""
    if values.get("Leeroy.Enable", "1") == "0":
        return None
    port = layout.ports.get("leeroy")
    if not port:
        return "mod-leeroy on needs the layout's own ports.leeroy"
    live_ports, _ = live_endpoints(layout.production)
    if port == 7878 or port in live_ports:
        return "ports.leeroy is a live port"
    if values.get("Leeroy.Bridge.Host") != "127.0.0.1":
        return "mod-leeroy on with its bridge off loopback"
    if values.get("Leeroy.Bridge.Port") != str(port):
        return "mod-leeroy on with its bridge off ports.leeroy"
    return None


def live_reader(layout: Layout):
    """Reads one key of the live install's own configs, for the like-live overlay alone: the keys of conf.LIVE_KEYS and
    no others. A key that does not stand there exactly once is refused: the core takes the first of two lines and a
    compiled-in default for none, and neither is known here."""
    def read(name: str, key: str) -> str:
        if key not in conf.LIVE_KEYS.get(name, ()):
            raise LayoutError(f"{key} in {name} is not read from live")
        configs = layout.production.get("configs")
        path = Path(configs) / name if isinstance(configs, str) else None
        if path is None or not path.is_file():
            raise LayoutError(f"cannot read the live install's {name}, where the {conf.LIKE_LIVE} overlay takes {key}")
        found = [m.group(4) for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                 if not line.lstrip().startswith("#") and (m := conf.KEY_LINE.match(line)) and m.group(2) == key]
        if len(found) != 1:
            raise LayoutError(f"the live install's {name} has {key} {len(found)} times, so live's value is not known")
        return conf.unquote(found[0])
    return read


def stock_values(name: str, dist: Path) -> dict[str, str]:
    """The module's own values of the keys that every provision puts back (conf.EXTRA_FILES): these files are rendered
    from the realm's own copy, where a value would outlive the overlay or the run that wrote it."""
    keys = conf.EXTRA_FILES.get(name, {}).get("stock", ())
    values = conf.parse(dist.read_text(encoding="utf-8")) if keys else {}
    if missing := sorted(set(keys) - set(values)):
        raise LayoutError(f"{dist.name} has no {', '.join(missing)}, so its stock value is not known")
    return {key: values[key] for key in keys}


def write_configs(layout: Layout, manifest: tuple[Path, str] | None = None, only: set[str] | None = None,
                  log=print) -> list[str]:
    """Writes the instance's training configs from the dojo build's .dist files and checks each against the rules."""
    if "world" not in layout.ports or "ra" not in layout.ports:
        raise LayoutError("the layout needs ports.world and ports.ra")
    rules = conf.load_rules(rules_path(layout), layout.rules_overlay, live_reader(layout))
    values = isolation_values(layout, manifest)
    dist_dir = layout.build_bin / "configs"
    written = []
    for name, file_rules in rules.items():
        if only is not None and name not in only:
            continue
        dist_path = dist_dir / file_rules.dist
        if not dist_path.is_file():
            raise LayoutError(f"no {dist_path}; build the dojo core first")
        dist_text = dist_path.read_text(encoding="utf-8")
        if name == "worldserver.conf":
            # Module loggers and the slow ticks' appender are valid core logging
            # registrations, but not in the core .dist. Add only these reviewed slots;
            # conf.render still refuses every other missing override.
            present = conf.parse(dist_text)
            for key in ("Appender.DungeonClear", "Logger.playerbots.dungeonclear",
                        "Logger.playerbots.dungeonclear.pull", "Appender.WormRoute",
                        "Logger.playerbots.toc_worm", "Appender.Ticks"):
                if key not in present and key in file_rules.training:
                    dist_text = dist_text.rstrip() + f'\n{key} = ""\n'
        overrides = dict(file_rules.training)
        overrides.update(values[name])
        text = conf.render(dist_text, overrides)
        problems = conf.check(file_rules, conf.parse(text), conf.parse(dist_text))
        if problems:
            raise LayoutError(f"{name} would break the training rules: " + "; ".join(problems[:5]))
        target = layout.configs / name
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
        written.append(norm(target))
    for d in (layout.logs, layout.tmp, layout.run_dir, layout.secrets):
        d.mkdir(parents=True, exist_ok=True)
    configure = Path(layout.roots["build"]) / "dojo-configure.json"
    if configure.is_file() and json.loads(configure.read_text(encoding="utf-8")).get("raid_acceptance"):
        name = "modules/mod_leeroy.conf"
        if only is None or name in only:
            dist = dist_dir / (name + ".dist")
            text = conf.render(dist.read_text(encoding="utf-8"),
                               {"Leeroy.Enable": "0", "Leeroy.HumanGuid": "0", "Leeroy.GuildId": "0"})
            target = layout.configs / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            written.append(norm(target))
    if configure.is_file() and json.loads(configure.read_text(encoding="utf-8")).get("offline_acceptance"):
        port = layout.ports.get("leeroy")
        if not port:
            raise LayoutError("offline acceptance requires a separate ports.leeroy endpoint")
        extras = {
            "modules/mod_dungeon_clear.conf": {
                "DungeonClear.TestRun.DriverCharacter": "Dojodriver",
                "DungeonClear.TestRun.DriverAccount": DRIVER_ACCOUNT,
                "DungeonClear.OfflineValithria": "0",
                "Appender.DungeonClear": rules["worldserver.conf"].training["Appender.DungeonClear"]},
            "modules/mod_leeroy.conf": {
                "Leeroy.Enable": "0", "Leeroy.GuildId": "0", "Leeroy.HumanGuid": "0",
                "Leeroy.Bridge.Host": "127.0.0.1", "Leeroy.Bridge.Port": str(port)}}
        for name, overrides in extras.items():
            if only is not None and name not in only:
                continue
            target, dist = layout.configs / name, dist_dir / (name + ".dist")
            template = target if target.exists() else dist
            text = conf.render(template.read_text(encoding="utf-8"), {**stock_values(name, dist), **overrides})
            target.write_text(text, encoding="utf-8")
            if norm(target) not in written:
                written.append(norm(target))
    for name, entries in conf.overlay_extras(rules_path(layout), layout.rules_overlay,
                                               live_reader(layout)).items():
        if only is not None and name not in only:
            continue
        if not (configure.is_file() and json.loads(configure.read_text(encoding="utf-8")).get("offline_acceptance")):
            raise LayoutError(f"overlay {layout.rules_overlay!r} sets {name}, which needs the OfflineAcceptance build "
                              "and its ports.leeroy bridge")
        identity = {}
        if any(isinstance(v, conf.Fill) for v in entries.values()):  # a gate's realm has no synthetic guild
            identity = fixture_identity(layout)
            refuse_live_identity(layout, identity)
        values = {key: identity[v.marker] if isinstance(v, conf.Fill) else v for key, v in entries.items()}
        target = layout.configs / name
        text = conf.render(target.read_text(encoding="utf-8"), values)
        refusal = bridge_refusal(layout, conf.parse(text)) if name == "modules/mod_leeroy.conf" else None
        if refusal:
            raise LayoutError(f"{name}: {refusal}")
        tmp = target.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
    mysql.restrict_to_owner(layout.secrets)
    mysql.restrict_to_owner(layout.tmp)
    note = mysql.restrict_to_owner(layout.configs)
    log(f"wrote {len(written)} training configs into {norm(layout.configs)} ({note})")
    link_exe_configs(layout, log=log)
    return written


def ra_credentials(layout: Layout) -> tuple[str, str]:
    path = layout.secrets / "ra.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["user"], data["password"]


def new_account_password() -> str:
    # AzerothCore upper-cases account passwords and caps them at 16 characters.
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(16))


def ensure_accounts(layout: Layout, fixture_account: str, log=print) -> dict[str, int]:
    """The RA admin (gm level 3 on all realms) and the fixture account, whose password is thrown away."""
    for name in (RA_ACCOUNT, fixture_account):
        if not ACCOUNT_RE.match(name):
            raise LayoutError(f"account name {name!r} must be 3-16 of A-Z 0-9")
    root = mysql.Client(layout, layout.server.root_cnf)
    mysql.verify_identity(layout, root)
    auth = layout.schemas["auth"]
    ids = {}
    ra_path = layout.secrets / "ra.json"
    for name, gm in ((RA_ACCOUNT, 3), (fixture_account, 0)):
        rows = root.query(f"SELECT id FROM account WHERE username = {mysql.sql_literal(name)};", database=auth)
        if rows:
            ids[name] = int(rows[0][0])
            if name == RA_ACCOUNT and not ra_path.is_file():
                raise mysql.MysqlError(f"{name} exists but {ra_path} is missing; recreate the auth schema")
            continue
        password = new_account_password()
        salt, verifier = srp6.make(name, password)
        root.query(f"INSERT INTO account (username, salt, verifier, expansion, email, reg_mail) VALUES "
                   f"({mysql.sql_literal(name)}, 0x{salt.hex()}, 0x{verifier.hex()}, 2, '', '');", database=auth)
        ids[name] = int(root.query(f"SELECT id FROM account WHERE username = {mysql.sql_literal(name)};",
                                   database=auth)[0][0])
        if gm:
            root.query(f"INSERT INTO account_access (id, gmlevel, RealmID, comment) VALUES "
                       f"({ids[name]}, {gm}, -1, 'dojo RA admin');", database=auth)
            ra_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = ra_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"user": name, "password": password}) + "\n", encoding="utf-8")
            os.replace(tmp, ra_path)
        log(f"created account {name} (id {ids[name]}){' with RA access' if gm else ', password discarded'}")
    return ids


def set_realm(layout: Layout, log=print) -> None:
    root = mysql.Client(layout, layout.server.root_cnf)
    mysql.verify_identity(layout, root)
    name = mysql.sql_literal(f"Dojo {layout.instance}")
    root.query(f"UPDATE realmlist SET name = {name}, address = '127.0.0.1', localAddress = '127.0.0.1', "
               f"port = {layout.ports['world']} WHERE id = 1;", database=layout.schemas["auth"])
    log(f"realm 1 is now {name[1:-1]} on 127.0.0.1:{layout.ports['world']}")


LIVE_SCHEMA_REF = re.compile(r"`?acore_\w*`?\s*\.", re.IGNORECASE)
CLIENT_COMMANDS = {"connect", "source", "system", "tee", "delimiter", "charset"}


def sql_code(text: str) -> str:
    """The text as MySQL runs it: comments blanked, string contents emptied, an executable comment's body kept as
    code. An unterminated quote or comment raises, so the guards never scan a text they misread."""
    out, i, n, executable = [], 0, len(text), False
    while i < n:
        c, two = text[i], text[i:i + 2]
        if text.startswith("/*!", i):
            i += 3
            while i < n and text[i].isdigit():
                i += 1
            executable = True
            out.append(" ")
        elif two == "/*":
            end = text.find("*/", i + 2)
            if end < 0:
                raise mysql.MysqlError("unterminated comment")
            out.append(" ")
            i = end + 2
        elif two == "*/" and executable:
            executable = False
            out.append(" ")
            i += 2
        elif c == "#" or (two == "--" and (i + 2 == n or text[i + 2] in " \t\r\n")):
            end = text.find("\n", i)
            out.append("\n")
            i = n if end < 0 else end + 1
        elif c in "'\"`":
            j = i + 1
            while True:
                if j >= n:
                    raise mysql.MysqlError("unterminated quote")
                if text[j] == "\\" and c != "`":
                    j += 2
                elif text[j] == c:
                    break
                else:
                    j += 1
            out.append(text[i:j + 1] if c == "`" else c + c)
            i = j + 1
        else:
            out.append(c)
            i += 1
    if executable:
        raise mysql.MysqlError("unterminated comment")
    return "".join(out)


def sql_refusal(text: str, own: str, others: list[str]) -> str | None:
    """Why the text could leave its own schema, if it could: a USE, a mysql client command (`connect`, `source`, a
    backslash command), or a name in another dojo schema. Names in strings and comments are not read; failing closed
    is fine."""
    try:
        code = sql_code(text)
    except mysql.MysqlError as e:
        return f"has an {e}"
    if "\\" in code:
        return "has a mysql client command (a backslash outside a string)"
    for statement in code.split(";"):
        head = re.match(r"\s*([A-Za-z_]+)", statement)
        word = head.group(1).lower() if head else ""
        if word == "use":
            return f"switches schema with USE; it loads into {own} only"
        if word in CLIENT_COMMANDS:
            return f"runs the mysql client command {word}"
    for other in others:
        if re.search(rf"`?\b{re.escape(other)}\b`?\s*\.", code, re.IGNORECASE):
            return f"names another dojo schema, {other}; it loads into {own} only"
    return None


def load_sql(layout: Layout, path: Path, schema: str = "world", log=print) -> None:
    """Loads one .sql file into one dojo schema as the restricted dojo user, once the server on the dojo port has
    shown it is the dojo instance. A file that names a live schema, switches schema (USE or a client command) or
    names another dojo schema is refused unread by MySQL."""
    path = Path(path)
    if not path.is_file():
        raise mysql.MysqlError(f"no file {norm(path)}")
    if path.suffix.lower() != ".sql":
        raise mysql.MysqlError(f"{path.name} is not a .sql file")
    if schema not in layout.schemas:
        raise mysql.MysqlError(f"{schema!r} is not a dojo schema kind ({', '.join(sorted(layout.schemas))})")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise mysql.MysqlError(f"{path.name} is empty")
    if LIVE_SCHEMA_REF.search(text):
        raise mysql.MysqlError(f"{path.name} names a live acore_ schema")
    own = layout.schemas[schema]
    refusal = sql_refusal(text, own, [name for name in layout.schemas.values() if name != own])
    if refusal:
        raise mysql.MysqlError(f"{path.name} {refusal}")
    client = mysql.Client(layout, layout.server.dojo_cnf)
    mysql.verify_identity(layout, client)
    client.query(text, database=layout.schemas[schema], timeout=1800)
    log(f"loaded {path.name} ({len(text.encode('utf-8'))} bytes) into {layout.schemas[schema]}")

