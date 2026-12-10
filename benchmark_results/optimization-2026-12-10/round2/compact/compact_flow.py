"""Experimental terminal-flow rewrites over the existing compact AST."""
from __future__ import annotations

import ast
import copy

VARIANTS = {
    "implicit_none": {"implicit_none"},
    "conditional_return": {"conditional_return"},
    "boolean_return": {"boolean_return"},
    "merge_guards": {"merge_guards"},
    "combined": {"implicit_none", "conditional_return", "boolean_return", "merge_guards"},
}


def return_value(statement):
    if statement.value is None:
        return ast.copy_location(ast.Constant(value=None), statement)
    return statement.value


def bare_return(node):
    return isinstance(node, ast.Return) and node.value is None


def single_guard_return(node):
    return (
        isinstance(node, ast.If)
        and len(node.body) == 1
        and isinstance(node.body[0], ast.Return)
        and not node.orelse
    )


def same_return_singleton(left, right):
    left, right = return_value(left), return_value(right)
    return (
        isinstance(left, ast.Constant)
        and isinstance(right, ast.Constant)
        and left.value is right.value
        and any(left.value is singleton for singleton in (None, False, True))
    )


def is_value_and_jump_equivalent(test):
    # With overloaded truth tests, bool ops, ternaries and comparison chains
    # can invoke __bool__ differently when first evaluated as a value. A
    # top-level "not" can conceal one of those conditions underneath it.
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return is_value_and_jump_equivalent(test.operand)
    if isinstance(test, ast.Compare):
        return len(test.ops) == 1
    return not isinstance(test, (ast.BoolOp, ast.IfExp))


def bool_return(test, yes, no):
    if not (
        isinstance(yes, ast.Constant)
        and isinstance(no, ast.Constant)
        and type(yes.value) is bool
        and type(no.value) is bool
        and yes.value is not no.value
        and is_value_and_jump_equivalent(test)
    ):
        return None

    negated = not yes.value
    while isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        negated = not negated
        test = test.operand

    if isinstance(test, ast.Compare) and isinstance(
        test.ops[0], (ast.Is, ast.IsNot, ast.In, ast.NotIn)
    ):
        inverse_ops = {
            ast.Is: ast.IsNot,
            ast.IsNot: ast.Is,
            ast.In: ast.NotIn,
            ast.NotIn: ast.In,
        }
        if negated:
            test = ast.copy_location(
                ast.Compare(
                    left=test.left,
                    ops=[inverse_ops[type(test.ops[0])]()],
                    comparators=test.comparators,
                ),
                test,
            )
        return test
    value = ast.UnaryOp(op=ast.Not(), operand=test)
    if not negated:
        value = ast.UnaryOp(op=ast.Not(), operand=value)
    return ast.copy_location(value, test)


class TerminalFlow(ast.NodeTransformer):
    def __init__(self, features):
        self.features = features
        self.inside_function = False
        self.can_return_value = False
        self.rewrites = 0

    def visit_FunctionDef(self, node):
        previous = self.inside_function, self.can_return_value
        self.inside_function = True
        # A valued return is invalid in an async generator. A nested yield can
        # conservatively suppress folding in the containing async function.
        self.can_return_value = not (
            isinstance(node, ast.AsyncFunctionDef)
            and any(isinstance(child, ast.Yield) for child in ast.walk(node))
        )
        self.generic_visit(node)
        self.inside_function, self.can_return_value = previous
        # A function-body tail reaches exactly the same implicit return. Avoid
        # hoisting out of suites or changing observable context-manager cleanup.
        if "implicit_none" in self.features:
            if node.body and bare_return(node.body[-1]):
                node.body.pop()
                self.rewrites += 1
                if all(
                    isinstance(statement, ast.Expr)
                    and isinstance(statement.value, ast.Constant)
                    and isinstance(statement.value.value, str)
                    for statement in node.body
                ):
                    node.body.append(ast.copy_location(ast.Pass(), node))
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        previous = self.inside_function
        self.inside_function = False
        self.generic_visit(node)
        self.inside_function = previous
        return node

    def generic_visit(self, node):
        super().generic_visit(node)
        if self.inside_function:
            for field, value in ast.iter_fields(node):
                if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
                    setattr(node, field, self.rewrite_suite(value))
        return node

    def rewrite_suite(self, statements):
        rewritten = []
        for statement in reversed(self.merge_guards(statements)):
            adjacent_return = rewritten and isinstance(rewritten[-1], ast.Return)
            if self.can_return_value and adjacent_return and single_guard_return(statement):
                folded = self.fold_returns(statement, rewritten[-1])
                if folded is not None:
                    self.rewrites += 1
                    rewritten[-1] = folded
                    continue
            rewritten.append(statement)
        return list(reversed(rewritten))

    def fold_returns(self, guard, fallback):
        yes, no = return_value(guard.body[0]), return_value(fallback)
        value = None
        if "boolean_return" in self.features:
            value = bool_return(guard.test, yes, no)
        if value is None and "conditional_return" in self.features:
            value = ast.copy_location(
                ast.IfExp(test=guard.test, body=yes, orelse=no), guard.test
            )
        if value is None:
            return None
        return ast.copy_location(ast.Return(value=value), guard)

    def merge_guards(self, statements):
        if "merge_guards" not in self.features:
            return statements
        merged = []
        for node in statements:
            if (
                merged
                and single_guard_return(node)
                and single_guard_return(merged[-1])
                and same_return_singleton(merged[-1].body[0], node.body[0])
            ):
                left = merged[-1].test
                tests = [
                    part
                    for test in (left, node.test)
                    for part in (
                        test.values
                        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or)
                        else [test]
                    )
                ]
                merged[-1].test = ast.copy_location(ast.BoolOp(op=ast.Or(), values=tests), left)
                self.rewrites += 1
            else:
                merged.append(node)
        return merged


def rewrite(tree, variant):
    transform = TerminalFlow(VARIANTS[variant])
    candidate = transform.visit(copy.deepcopy(tree))
    return ast.fix_missing_locations(candidate), transform.rewrites
