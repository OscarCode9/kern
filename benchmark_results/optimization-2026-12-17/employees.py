"""Reproduce the employee API token table and run the HTTP suite on each build."""

import ast
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from dense_packing import TOKENIZERS, counts, pack_dense, unpack_dense


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import test_empleados
from kern_compact import compact_tree
from kern_compiler import compile_kern
from kern_transpiler import transpile


def check_http(source):
    # Only the checked-in example is compiled and executed here.
    api = ModuleType("employee_example")
    api.__file__ = test_empleados.api.__file__
    exec(compile(source, api.__file__, "exec"), api.__dict__)
    case = test_empleados.EmployeeTests
    methods = unittest.defaultTestLoader.getTestCaseNames(case)
    # The file comparison belongs to the original source, not to each build.
    suite = unittest.TestSuite(case(m) for m in methods if m != "test_generated_source_and_roundtrip")
    with patch.object(test_empleados, "api", api):
        result = unittest.TextTestRunner().run(suite)
    if not result.wasSuccessful() or not result.testsRun:
        raise SystemExit("Employee HTTP tests failed")


def main():
    path = ROOT / "examples" / "empleados"
    python = (path / "api.py").read_text(encoding="utf-8")
    editable = (path / "api.kern").read_text(encoding="utf-8")
    if compile_kern(editable) + "\n" != python:
        raise ValueError("Regenerate api.py from api.kern before measuring")
    raw = transpile(python)
    versions = {
        "Python": python,
        "Editable": editable,
        "Transpiled": raw,
        "Compact": transpile(python, compact=True),
        "Packed": transpile(python, packed=True),
        "Local": pack_dense(raw, shared=False),
        "Shared": pack_dense(raw, shared=True),
    }
    reference = counts(python)
    print("Format", *TOKENIZERS)
    for name, text in versions.items():
        cost = counts(text)
        print(name, *(f"{n} ({1 - n / base:.2%} saved)"
                      for n, base in zip(cost, reference, strict=True)), flush=True)
        if name == "Python":
            continue
        restored = unpack_dense(text)
        if name in ("Packed", "Local", "Shared") and restored != raw:
            raise ValueError(f"{name} did not recover the original Kern")
        rebuilt = compile_kern(restored)
        expected = ast.parse(python)
        if name == "Compact":
            expected = compact_tree(expected)
        if ast.dump(ast.parse(rebuilt)) != ast.dump(expected):
            raise ValueError(f"{name} changed the expected Python AST")
        check_http(rebuilt)


if __name__ == "__main__":
    main()
