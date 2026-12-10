"""Equivalence and negative tests using authored snippets only."""
from __future__ import annotations

import ast
import asyncio
import textwrap
import unittest

from benchmark_compact_flow import outcome, render
from benchmark_roundtrip_local import shape
from compact_flow import rewrite
from kern_compact import compact_tree
from kern_compiler import compile_kern


class Truth:
    def __init__(self, trace, name, value):
        self.trace = trace
        self.name = name
        self.value = value

    def __bool__(self):
        self.trace.append(self.name)
        return self.value


class Comparison:
    def __init__(self, result):
        self.result = result

    def __eq__(self, other):
        return self.result


class CompactFlowTests(unittest.TestCase):
    def pair(self, source, variant, rewrites):
        source = textwrap.dedent(source)
        compacted = compact_tree(ast.parse(source))
        candidate, count = rewrite(compacted, variant)
        self.assertEqual(count, rewrites)
        code = render(source, candidate)
        self.assertEqual(outcome(code, shape(candidate)), "ast_equal", code)
        functions = []
        for python in (source, compile_kern(code)):
            namespace = {}
            exec(compile(python, "<synthetic>", "exec"), namespace)
            functions.append(namespace["f"])
        return functions

    def trace_both(self, functions, run):
        results = []
        for f in functions:
            trace = []
            value = run(f, trace)
            results.append((value, trace))
        self.assertEqual(*results)
        return results[0]

    def test_implicit_return(self):
        functions = self.pair(
            """
            def f(callback):
                callback(1)
                return None
            """,
            "implicit_none",
            1,
        )
        self.assertEqual(
            self.trace_both(functions, lambda f, trace: f(trace.append)), (None, [1])
        )

    def test_implicit_return_with_doc_only(self):
        functions = self.pair(
            """
            def f():
                "A docstring"
                return
            """,
            "implicit_none",
            1,
        )
        self.assertTrue(all(f() is None for f in functions))

    def test_keep_return_inside_nonterminal_suite(self):
        functions = self.pair(
            """
            def f(callback, gate):
                if gate:
                    return
                callback(1)
            """,
            "implicit_none",
            0,
        )
        for gate, expected in ((True, []), (False, [1])):
            self.assertEqual(
                self.trace_both(functions, lambda f, trace: f(trace.append, gate)),
                (None, expected),
            )

    def test_conditional_return_keeps_branch_effects(self):
        functions = self.pair(
            """
            def f(gate, callback):
                if gate:
                    return callback(1)
                return callback(2)
            """,
            "conditional_return",
            1,
        )
        for gate, expected in ((True, 1), (False, 2)):
            self.assertEqual(
                self.trace_both(
                    functions, lambda f, trace: f(Truth(trace, "test", gate), trace.append)
                ),
                (None, ["test", expected]),
            )

    def test_conditional_return_keeps_finally_and_short_circuit(self):
        functions = self.pair(
            """
            def f(a, b, callback):
                try:
                    if a or b:
                        return callback(1)
                    return callback(2)
                finally:
                    callback(3)
            """,
            "conditional_return",
            1,
        )
        for a, b, expected in (
            (True, True, ["a", 1, 3]),
            (False, True, ["a", "b", 1, 3]),
            (False, False, ["a", "b", 2, 3]),
        ):
            self.assertEqual(
                self.trace_both(
                    functions,
                    lambda f, trace: f(
                        Truth(trace, "a", a), Truth(trace, "b", b), trace.append
                    ),
                ),
                (None, expected),
            )

    def test_boolean_return_coerces_custom_comparison_once(self):
        functions = self.pair(
            """
            def f(a, b):
                if a == b:
                    return True
                return False
            """,
            "boolean_return",
            1,
        )
        for gate in (True, False):
            value, trace = self.trace_both(
                functions,
                lambda f, trace: f(Comparison(Truth(trace, "equality", gate)), 1),
            )
            self.assertIs(value, gate)
            self.assertEqual(trace, ["equality"])

    def test_boolean_return_identity_inversion(self):
        functions = self.pair(
            """
            def f(a, b):
                if a is b:
                    return False
                return True
            """,
            "boolean_return",
            1,
        )
        a, b = object(), object()
        for f in functions:
            self.assertIs(f(a, a), False)
            self.assertIs(f(a, b), True)

    def test_boolean_return_rejects_jump_context_cases(self):
        for condition in ("a or b", "not (a or b)", "a and b", "a if b else c", "a < b < c"):
            with self.subTest(condition=condition):
                self.pair(
                    f"def f(a,b,c):\n    if {condition}:\n        return True\n    return False\n",
                    "boolean_return",
                    0,
                )

    def test_merge_guards_keeps_truthiness_order(self):
        functions = self.pair(
            """
            def f(a, b, c):
                if a or b:
                    return False
                if c:
                    return False
                return True
            """,
            "merge_guards",
            1,
        )
        for values, expected in (
            ((True, True, True), (False, ["a"])),
            ((False, True, True), (False, ["a", "b"])),
            ((False, False, False), (True, ["a", "b", "c"])),
        ):
            self.assertEqual(
                self.trace_both(
                    functions,
                    lambda f, trace: f(
                        *(Truth(trace, name, value) for name, value in zip("abc", values))
                    ),
                ),
                expected,
            )

    def test_merge_guards_rejects_distinct_values_and_effectful_calls(self):
        for first, second in (("True", "False"), ("callback()", "callback()")):
            with self.subTest(first=first, second=second):
                self.pair(
                    f"def f(a,b,callback):\n    if a:\n        return {first}\n"
                    f"    if b:\n        return {second}\n    return True\n",
                    "merge_guards",
                    0,
                )

    def test_async_generator_rejects_valued_return(self):
        functions = self.pair(
            """
            async def f(a):
                yield 1
                if a:
                    return
                return
            """,
            "combined",
            1,
        )

        async def consume(f, gate):
            return [item async for item in f(gate)]

        for f in functions:
            for gate in (True, False):
                self.assertEqual(asyncio.run(consume(f, gate)), [1])


if __name__ == "__main__":
    unittest.main()
