"""Protect expression grouping through both Python/Kern round-trip modes."""

import ast
import asyncio
import unittest

from kern_compact import compact_tree
from kern_compiler import compile_kern
from kern_transpiler import transpile


class ExpressionPrecedenceTests(unittest.TestCase):
    def assert_expression_roundtrip(self, expression):
        definition = "async def" if "await " in expression else "def"
        source = f"{definition} probe(a, b, c, flag):\n    return {expression}\n"
        for compact in (False, True):
            with self.subTest(expression=expression, compact=compact):
                expected = ast.parse(source)
                if compact:
                    expected = compact_tree(expected)
                rebuilt = ast.parse(compile_kern(transpile(source, compact=compact)))
                compile(rebuilt, "<roundtrip>", "exec")
                self.assertEqual(ast.dump(expected), ast.dump(rebuilt))

    def test_primary_receivers_keep_grouping(self):
        for receiver in (
            "a + b", "a * b", "a ** b", "-a", "not a",
            "a and b", "a < b", "a if flag else b", "lambda: a", "await a",
        ):
            for suffix in (".real", "[0]", "(c)"):
                self.assert_expression_roundtrip(f"({receiver}){suffix}")

    def test_integer_attribute_receiver_is_lexically_separated(self):
        self.assert_expression_roundtrip("(1).bit_length()")

    def test_binary_operator_associativity(self):
        operators = ("+", "-", "*", "/", "//", "%", "**", "<<", ">>", "&", "|", "^", "@")
        for parent in operators:
            for child in operators:
                self.assert_expression_roundtrip(f"(a {child} b) {parent} c")
                self.assert_expression_roundtrip(f"a {parent} (b {child} c)")

    def test_not_has_lower_precedence_than_comparison(self):
        for expression in ("(not a) == b", "a == (not b)", "(not a) + b", "not (a and b)"):
            self.assert_expression_roundtrip(expression)

    def test_negated_set_arithmetic_keeps_suite_boundary(self):
        source = "def probe(a):\n    if not (set(a) - {1, 2}):\n        return True\n    return False\n"
        for compact in (False, True):
            with self.subTest(compact=compact):
                rebuilt = compile_kern(transpile(source, compact=compact))
                self.assertEqual(ast.dump(ast.parse(source)), ast.dump(ast.parse(rebuilt)))

    def test_power_unary_operands_need_no_extra_parentheses(self):
        for operator in ("-", "+", "~"):
            expression = f"a ** ({operator}b)"
            self.assert_expression_roundtrip(expression)
            kern = transpile(f"def probe(a,b):\n    return {expression}")
            self.assertEqual(kern, f"probe(a,b)=a**{operator}b")

    def test_await_binds_more_tightly_than_power(self):
        for expression in ("(await a) ** b", "await (a ** b)", "a ** (await b)"):
            self.assert_expression_roundtrip(expression)
        kern = transpile("async def probe(a,b):\n    return (await a) ** b")
        self.assertEqual(kern, "async probe(a,b)=await a**b")

    def test_async_power_executes_after_await(self):
        async def ready():
            return 3

        source = "async def probe(a,b):\n    return (await a) ** b"
        for compact in (False, True):
            namespace = {}
            exec(compile_kern(transpile(source, compact=compact)), namespace)
            self.assertEqual(asyncio.run(namespace["probe"](ready(), 2)), 9)

    def test_safe_group_elision_reduces_tokens(self):
        try:
            import tiktoken
        except ImportError:
            self.skipTest("Token density check requires tiktoken")
        for tokenizer in ("cl100k_base", "o200k_base"):
            encoding = tiktoken.get_encoding(tokenizer)
            for operator in ("-", "+", "~"):
                source = f"def probe(a,b):\n    return a ** ({operator}b)"
                before = f"probe(a,b)=a**({operator}b)"
                after = transpile(source)
                with self.subTest(tokenizer=tokenizer, operator=operator):
                    self.assertLess(len(encoding.encode(after)), len(encoding.encode(before)))

    def test_nested_conditional_and_lambda_grouping(self):
        for expression in (
            "(a if b else c) if flag else a",
            "a if (b if flag else c) else b",
            "a if flag else (b if c else a)",
            "(lambda: a) if flag else b",
            "a if flag else (lambda: b)",
            "(lambda: a) + b",
        ):
            self.assert_expression_roundtrip(expression)

    def test_executable_regressions(self):
        cases = (
            ("(a + b).real", (2, 3, 0, True), 5),
            ("(a + b)[0]", ([2], [3], 0, True), 2),
            ("(a if flag else b)(c)", (lambda n: n + 1, lambda n: n - 1, 4, True), 5),
            ("(a ** b) ** c", (2, 3, 2, True), 64),
            ("(a if b else c) if flag else b", (1, True, 3, False), True),
            ("(not a) == b", (1, False, 0, True), True),
            ("(1).bit_length()", (0, 0, 0, True), 1),
        )
        for expression, arguments, expected in cases:
            source = f"def probe(a, b, c, flag):\n    return {expression}\n"
            for compact in (False, True):
                with self.subTest(expression=expression, compact=compact):
                    namespace = {}
                    exec(compile_kern(transpile(source, compact=compact)), namespace)
                    self.assertEqual(namespace["probe"](*arguments), expected)


if __name__ == "__main__":
    unittest.main()
