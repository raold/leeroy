import ast
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

import leeroy_dojo

PACKAGE = Path(leeroy_dojo.__file__).resolve().parent
PROJECT = PACKAGE.parent
STDLIB = set(sys.stdlib_module_names) | {"leeroy_dojo"}

# The optional `prefs` extra: imported only inside function bodies, and only by these two modules.
OPTIONAL = {"optuna", "optuna_dashboard", "torch", "gpytorch", "botorch", "numpy"}
OPTIONAL_HOMES = {("prefs", "study.py"), ("prefs", "posterior.py")}

# The micro-sim (leeroy_dojo/microsim/, the optional `microsim` extra) is the one place numpy may be imported at
# module level, and torch only in its trainer modules. Its package, entry point, extraction and process helpers stay
# standard library, so `extract` and the CLI work without the extra. Nothing outside it may import it in any form.
MICROSIM = "leeroy_dojo.microsim"
MICROSIM_STDLIB = {"__init__", "__main__", "data", "proc"}
MICROSIM_TORCH = {"torch_env", "ppo"}
DYNAMIC = "<dynamic import>"


def module_of(path: Path, root: Path = PACKAGE) -> str:
    """The dotted module name of a file in the package (a package's __init__ is the package itself)."""
    parts = ["leeroy_dojo", *path.relative_to(root).with_suffix("").parts]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports_of(source: str, module: str = "leeroy_dojo.x", is_package: bool = False, filename: str = "<src>"):
    """[(absolute dotted name, inside a function body)] for every import in the source.

    `import a.b` gives a.b; `from m import n` gives m and m.n, relative ones resolved against `module`;
    importlib.import_module("x") and __import__("x") give x, and DYNAMIC when the name is not a literal.
    """
    package = module.split(".") if is_package else module.split(".")[:-1]
    found = []

    def call_name(node):
        f = node.func
        if isinstance(f, ast.Name) and f.id in ("__import__", "import_module"):
            return True
        return isinstance(f, ast.Attribute) and f.attr in ("import_module", "__import__")

    def walk(node, in_function):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Import):
                found.extend((alias.name, in_function) for alias in child.names)
            elif isinstance(child, ast.ImportFrom):
                if child.level:
                    base = package[:len(package) - (child.level - 1)] if child.level > 1 else list(package)
                    parent = ".".join(base + ([child.module] if child.module else []))
                else:
                    parent = child.module or ""
                found.append((parent, in_function))
                found.extend((f"{parent}.{alias.name}", in_function) for alias in child.names if alias.name != "*")
            elif isinstance(child, ast.Call) and call_name(child):
                arg = child.args[0] if child.args else None
                literal = isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                found.append((arg.value if literal else DYNAMIC, in_function))
            walk(child, in_function or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)))

    walk(ast.parse(source, filename=filename), False)
    return found


def _is_microsim(name: str) -> bool:
    return name == MICROSIM or name.startswith(MICROSIM + ".")


def violations(source: str, module: str = "leeroy_dojo.x", is_package: bool = False) -> list[str]:
    """Imports the dependency gate refuses for one module (see OPTIONAL_HOMES and the MICROSIM sets)."""
    parts = module.split(".")
    inside = _is_microsim(module)
    leaf = "__init__" if is_package else parts[-1]
    home = (len(parts) >= 2 and (parts[-2], parts[-1] + ".py") in OPTIONAL_HOMES) and not is_package
    bad = []
    for name, in_function in imports_of(source, module, is_package):
        where = "in a function" if in_function else "at module level"
        top = name.split(".")[0]
        if name == DYNAMIC:
            bad.append(f"an import by a computed name ({where})")
            continue
        if not inside:
            if _is_microsim(name):
                bad.append(f"{name}: only the micro-sim may import the micro-sim ({where})")
            elif top in STDLIB:
                continue
            elif home and top in OPTIONAL and in_function:
                continue
            else:
                bad.append(f"{name} ({where})")
            continue
        # inside the micro-sim
        if _is_microsim(name):
            sub = name[len(MICROSIM) + 1:].split(".")[0] if name != MICROSIM else "__init__"
            if not in_function and leaf in MICROSIM_STDLIB and sub not in MICROSIM_STDLIB:
                bad.append(f"{name}: a standard-library module of the micro-sim imports a numpy one ({where})")
            elif not in_function and leaf not in MICROSIM_TORCH and sub in MICROSIM_TORCH:
                bad.append(f"{name}: only the trainer modules may load torch ({where})")
            continue
        if top in STDLIB:
            continue
        if top == "numpy" and leaf not in MICROSIM_STDLIB:
            continue
        if top == "torch" and leaf in MICROSIM_TORCH:
            continue
        bad.append(f"{name} ({where})")
    return bad


class PackageTest(unittest.TestCase):
    def test_version_matches_pyproject(self):
        meta = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(meta["project"]["version"], leeroy_dojo.__version__)

    def test_imports_only_the_standard_library(self):
        for path in sorted(PACKAGE.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            found = violations(source, module_of(path), path.name == "__init__.py")
            self.assertEqual(found, [], str(path.relative_to(PACKAGE)))

    def test_the_gate_rejects_what_it_must(self):
        self.assertEqual(violations("import json\nfrom pathlib import Path\nimport leeroy_dojo.x", "leeroy_dojo.a"), [])
        prefs = "leeroy_dojo.prefs.study"
        self.assertTrue(violations("import optuna\n", prefs))  # module level, even in a home
        self.assertTrue(violations("from optuna_dashboard import preferential\n", prefs))
        self.assertTrue(violations("def f():\n    import optuna\n", "leeroy_dojo.prefs.cli"))  # not a home
        self.assertTrue(violations("import requests\n", prefs))  # not in the optional set at all
        self.assertTrue(violations("def f():\n    import requests\n", prefs))
        self.assertTrue(violations("class A:\n    import torch\n", prefs))  # class level is not a function body
        self.assertEqual(violations("def f():\n    import optuna\n    from torch import nn\n", prefs), [])
        self.assertEqual(violations("class A:\n    def m(self):\n        import numpy as np\n", prefs), [])

    def test_nothing_outside_the_microsim_imports_it(self):
        for module, is_pkg in (("leeroy_dojo.realm.cli", False), ("leeroy_dojo", True), ("leeroy_dojo.smoke", False)):
            for source in ("import leeroy_dojo.microsim\n", "import leeroy_dojo.microsim.arena as a\n",
                           "from leeroy_dojo import microsim\n", "from leeroy_dojo.microsim import arena\n",
                           "def f():\n    from leeroy_dojo.microsim.rules import evaluate\n",
                           "import importlib\nimportlib.import_module('leeroy_dojo.microsim')\n",
                           "from importlib import import_module\nimport_module('leeroy_dojo.microsim.ppo')\n",
                           "__import__('leeroy_dojo.microsim')\n"):
                self.assertTrue(violations(source, module, is_pkg), (module, source))
        self.assertTrue(violations("from . import microsim\n", "leeroy_dojo", True))
        self.assertTrue(violations("from .microsim import arena\n", "leeroy_dojo", True))
        self.assertTrue(violations("from . import microsim\n", "leeroy_dojo.smoke"))
        self.assertTrue(violations("from .microsim.arena import inside\n", "leeroy_dojo.smoke"))
        self.assertTrue(violations("from .. import microsim\n", "leeroy_dojo.realm.cli"))
        self.assertTrue(violations("from ..microsim import rules\n", "leeroy_dojo.realm.cli"))
        self.assertTrue(violations("import importlib\nname = 'numpy'\nimportlib.import_module(name)\n",
                                   "leeroy_dojo.smoke"))
        self.assertTrue(violations("import importlib\nimportlib.import_module('numpy')\n", "leeroy_dojo.smoke"))
        self.assertTrue(violations("import numpy\n", "leeroy_dojo.realm.cli"))
        self.assertTrue(violations("def f():\n    import numpy\n", "leeroy_dojo.realm.cli"))
        self.assertEqual(violations("from . import smoke\nfrom .realm import cli\n", "leeroy_dojo", True), [])

    def test_inside_the_microsim_numpy_and_torch_stay_where_they_belong(self):
        ok = [("import numpy as np\n", "leeroy_dojo.microsim.arena", False),
              ("import numpy as np\nimport torch\nfrom torch import nn\n", "leeroy_dojo.microsim.ppo", False),
              ("from . import arena as A\nfrom . import rules\n", "leeroy_dojo.microsim.compare", False),
              ("from .torch_env import TorchEnv\n", "leeroy_dojo.microsim.ppo", False),
              ("def main():\n    from .sweep import run_sweep\n    from .ppo import train\n",
               "leeroy_dojo.microsim.__main__", False),
              ("from .proc import be_polite\n", "leeroy_dojo.microsim.__main__", False)]
        for source, module, is_pkg in ok:
            self.assertEqual(violations(source, module, is_pkg), [], (module, source))
        bad = [("import numpy\n", "leeroy_dojo.microsim", True),            # the package itself
               ("import numpy\n", "leeroy_dojo.microsim.data", False),      # extraction stays stdlib
               ("import numpy\n", "leeroy_dojo.microsim.__main__", False),  # the CLI's module level
               ("def f():\n    import numpy\n", "leeroy_dojo.microsim.data", False),
               ("import torch\n", "leeroy_dojo.microsim.arena", False),     # torch outside the trainer
               ("from . import ppo\n", "leeroy_dojo.microsim.compare", False),  # torch through the back door
               ("from .torch_env import TorchEnv\n", "leeroy_dojo.microsim.rules", False),
               ("from . import arena\n", "leeroy_dojo.microsim.data", False),  # numpy into a stdlib module
               ("from .rules import CurrentRule\n", "leeroy_dojo.microsim.__main__", False),
               ("import scipy\n", "leeroy_dojo.microsim.arena", False),
               ("import importlib\nimportlib.import_module('torch')\n", "leeroy_dojo.microsim.arena", False)]
        for source, module, is_pkg in bad:
            self.assertTrue(violations(source, module, is_pkg), (module, source))

    def test_every_module_imports_without_the_extras(self):
        """Runtime check of the same rule, transitive and dynamic imports included: with numpy and torch made
        unimportable, every module outside the micro-sim, and the micro-sim's package, CLI and extraction, import."""
        code = (
            "import importlib, pkgutil, sys\n"
            "for name in ('numpy', 'torch', 'optuna', 'optuna_dashboard', 'gpytorch', 'botorch'):\n"
            "    sys.modules[name] = None\n"
            "import leeroy_dojo\n"
            "stdlib = {'leeroy_dojo.microsim', 'leeroy_dojo.microsim.data', 'leeroy_dojo.microsim.proc'}\n"
            "n = 0\n"
            "for m in pkgutil.walk_packages(leeroy_dojo.__path__, 'leeroy_dojo.'):\n"
            "    if m.name.endswith('.__main__') or (m.name.startswith('leeroy_dojo.microsim.')"
            " and m.name not in stdlib):\n"
            "        continue\n"
            "    importlib.import_module(m.name)\n"
            "    n += 1\n"
            "importlib.import_module('leeroy_dojo.microsim.__main__')\n"
            "importlib.import_module('leeroy_dojo.__main__')\n"
            "print(n)\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=PROJECT, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertGreater(int(done.stdout.strip()), 20)


if __name__ == "__main__":
    unittest.main()
