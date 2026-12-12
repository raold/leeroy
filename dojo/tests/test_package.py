import ast
import sys
import tomllib
import unittest
from pathlib import Path

import leeroy_dojo

PACKAGE = Path(leeroy_dojo.__file__).resolve().parent
PROJECT = PACKAGE.parent

# The optional `prefs` extra: imported only inside function bodies, and only by these two modules.
OPTIONAL = {"optuna", "optuna_dashboard", "torch", "gpytorch", "botorch", "numpy"}
OPTIONAL_HOMES = {("prefs", "study.py"), ("prefs", "posterior.py")}


def imports_of(source: str, filename: str = "<src>"):
    """[(top-level package, inside a function body)] for every import in the source."""
    found = []

    def walk(node, in_function):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Import):
                found.extend((alias.name.split(".")[0], in_function) for alias in child.names)
            elif isinstance(child, ast.ImportFrom) and child.level == 0 and child.module:
                found.append((child.module.split(".")[0], in_function))
            walk(child, in_function or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)))

    walk(ast.parse(source, filename=filename), False)
    return found


def violations(source: str, may_use_optional: bool) -> list[str]:
    """Imports that are neither the standard library nor leeroy_dojo, nor (for the two homes) an optional package
    inside a function body."""
    allowed = set(sys.stdlib_module_names) | {"leeroy_dojo"}
    bad = []
    for name, in_function in imports_of(source):
        if name in allowed:
            continue
        if may_use_optional and name in OPTIONAL and in_function:
            continue
        bad.append(f"{name} ({'in a function' if in_function else 'at module level'})")
    return bad


class PackageTest(unittest.TestCase):
    def test_version_matches_pyproject(self):
        meta = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(meta["project"]["version"], leeroy_dojo.__version__)

    def test_imports_only_the_standard_library(self):
        for path in sorted(PACKAGE.rglob("*.py")):
            home = (path.parent.name, path.name) in OPTIONAL_HOMES
            self.assertEqual(violations(path.read_text(encoding="utf-8"), home), [], path.name)

    def test_the_gate_rejects_what_it_must(self):
        self.assertEqual(violations("import json\nfrom pathlib import Path\nimport leeroy_dojo.x", False), [])
        self.assertTrue(violations("import optuna\n", True))  # module level, even in a home
        self.assertTrue(violations("from optuna_dashboard import preferential\n", True))
        self.assertTrue(violations("def f():\n    import optuna\n", False))  # function level in any other module
        self.assertTrue(violations("import requests\n", True))  # not in the optional set at all
        self.assertTrue(violations("def f():\n    import requests\n", True))
        self.assertTrue(violations("class A:\n    import torch\n", True))  # class level is not a function body
        self.assertEqual(violations("def f():\n    import optuna\n    from torch import nn\n", True), [])
        self.assertEqual(violations("class A:\n    def m(self):\n        import numpy as np\n", True), [])


if __name__ == "__main__":
    unittest.main()
