"""Experimental reversible Kern grammar. All expansions precede the stock parser."""

from __future__ import annotations

import ast
import re

from kern_compiler import Parser, Token, _TOK
from kern_transpiler import CMPOP, KernEmitter


_OPEN = frozenset({"(", "[", "{"})
_CLOSE = frozenset({")", "]", "}"})
_COMPARISON_MARKERS = {"<>": ("not", "in"), "><": ("is", "not")}
_OPERATORS = {ast.NotIn: "<>", ast.IsNot: "><"}
_EXPERIMENTAL_TOKENS = re.compile(
    _TOK.pattern.replace("(?P<OP>    &&", "(?P<OP>    =>|<>|><|&&"),
    _TOK.flags,
)


class Comprehensions(KernEmitter):
    """Delimiter-scoped E=>T:I and the identity shorthand =>T:I."""

    omit_identity = True

    def _support(self, generators):
        return not self._fstring_depth and not any(gen.is_async for gen in generators)

    def _comprehensions(self, generators):
        if not self._support(generators):
            return super()._comprehensions(generators)
        clauses = []
        for gen in generators:
            clauses.append(
                "=>" + self._expr_tuple_bare(gen.target) + ":" + self._expr(gen.iter)
            )
            clauses.extend(" if " + self._expr(condition) for condition in gen.ifs)
        return "".join(clauses)

    def _identity(self, elt, generators):
        target = generators[0].target
        return (
            isinstance(elt, ast.Name)
            and isinstance(target, ast.Name)
            and elt.id == target.id
            and self._expr(target).isascii()
            and self._expr(target).isidentifier()
        )

    def _join(self, element, generators):
        clauses = self._comprehensions(generators)
        # Preserve postfix ! as one token before => and avoid lexing !=.
        separator = " " if element.endswith("!") and clauses.startswith("=>") else ""
        return element + separator + clauses

    def _element(self, node):
        if (
            self.omit_identity
            and self._support(node.generators)
            and self._identity(node.elt, node.generators)
        ):
            return ""
        return self._expr(node.elt)

    def _expr_ListComp(self, node):
        return "[" + self._join(self._element(node), node.generators) + "]"

    def _expr_SetComp(self, node):
        return "{" + self._join(self._element(node), node.generators) + "}"

    def _expr_DictComp(self, node):
        target = node.generators[0].target
        if (
            self.omit_identity
            and self._support(node.generators)
            and isinstance(target, ast.Tuple)
            and len(target.elts) == 2
            and isinstance(node.key, ast.Name)
            and isinstance(node.value, ast.Name)
            and all(
                isinstance(elt, ast.Name)
                and self._expr(elt).isascii()
                and self._expr(elt).isidentifier()
                for elt in target.elts
            )
            and (node.key.id, node.value.id) == tuple(elt.id for elt in target.elts)
        ):
            element = ""
        else:
            element = self._expr(node.key) + ":" + self._expr(node.value)
        return "{" + self._join(element, node.generators) + "}"

    def _expr_generator_inner(self, node):
        return self._join(self._element(node), node.generators)


class GeneralComprehensions(Comprehensions):
    """Keep the element explicit, isolating the effect of clause punctuation."""

    omit_identity = False

def _range_arg(node):
    if isinstance(node, ast.Name):
        return True
    return (
        isinstance(node, ast.Constant) and type(node.value) is int
        or isinstance(node, ast.UnaryOp)
        and isinstance(node.op, (ast.UAdd, ast.USub))
        and isinstance(node.operand, ast.Constant)
        and type(node.operand.value) is int
    )


class ForHeader(KernEmitter):
    """Use for T:I, and for T=A,B for direct range calls with simple arguments."""

    range_shorthand = False

    def _emit_for(self, node, prefix):
        target = self._expr_tuple_bare(node.target)
        iterator = node.iter
        if (
            self.range_shorthand
            and isinstance(iterator, ast.Call)
            and isinstance(iterator.func, ast.Name)
            and iterator.func.id == "range"
            and 1 <= len(iterator.args) <= 3
            and not iterator.keywords
            and all(
                _range_arg(arg)
                and (not isinstance(arg, ast.Name) or self._expr(arg).isidentifier())
                for arg in iterator.args
            )
        ):
            header = target + "=" + ",".join(self._expr(arg) for arg in iterator.args)
        else:
            header = target + ":" + self._header_expr(iterator)
        body = self._suite(node.body, has_continuation=bool(node.orelse))
        tail = "else" + self._suite(node.orelse) if node.orelse else ""
        return prefix + header + body + tail

    def _stmt_For(self, node):
        return self._emit_for(node, "for ")

    def _stmt_AsyncFor(self, node):
        return self._emit_for(node, "async for ")


class ForRange(ForHeader):
    range_shorthand = True


class CompactComparisons(KernEmitter):
    """Use <> for 'not in' and >< for 'is not', retaining null checks."""

    def _expr_Compare(self, node):
        if self._fstring_depth:
            return super()._expr_Compare(node)
        parts = [self._compare_operand(node.left)]
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(comparator, ast.Constant) and comparator.value is None:
                if isinstance(op, (ast.Is, ast.IsNot)):
                    parts.append("?" if isinstance(op, ast.Is) else "!")
                    continue
            parts.append(_OPERATORS.get(type(op), CMPOP[type(op)]))
            parts.append(self._compare_operand(comparator))
        return "".join(parts)


class Combined(Comprehensions, ForRange, CompactComparisons):
    pass


def _lex(source):
    for match in _EXPERIMENTAL_TOKENS.finditer(source):
        kind, value = match.lastgroup, match.group()
        if kind == "SELF_FN":
            yield Token("SELF_FN", "fn")
        elif kind in {"NL", "NUM", "NAME"}:
            yield Token(kind, value)
        elif kind in {"OP", "SPEC"}:
            yield Token("OP", value)
        elif kind in {"STR", "FSTR"}:
            yield Token("STR", value)
    yield Token("EOF", "")


def _target_end(tokens, pos, stops):
    """Find the first delimiter at target depth, skipping target subscripts."""
    depth = 0
    while tokens[pos].t not in {"EOF", "NL"}:
        token = tokens[pos]
        if depth == 0 and token.t != "STR" and token.v in stops:
            return pos
        if token.t == "OP" and token.v in _OPEN:
            depth += 1
        elif token.t == "OP" and token.v in _CLOSE:
            if depth == 0:
                break
            depth -= 1
        pos += 1
    raise SyntaxError("Expected loop target separator")


def _identity_element(opener, target):
    if len(target) == 1 and target[0].t == "NAME":
        return target
    if (
        opener == "{"
        and len(target) == 3
        and target[0].t == "NAME"
        and target[1].v == ","
        and target[2].t == "NAME"
    ):
        return [target[0], Token("OP", ":"), target[2]]
    raise SyntaxError("Invalid identity comprehension target")


def _range_args_end(tokens, pos):
    for _ in range(3):
        if tokens[pos].v in {"+", "-"}:
            pos += 1
            if tokens[pos].t != "NUM":
                raise SyntaxError("Expected integer range argument")
        if tokens[pos].t not in {"NAME", "NUM"}:
            raise SyntaxError("Expected simple range argument")
        pos += 1
        if tokens[pos].v in {"{", ":"}:
            return pos
        if tokens[pos].v != ",":
            break
        pos += 1
    raise SyntaxError("Expected range header suite")


def expand_tokens(source):
    tokens = list(_lex(source))
    result = []
    pos = 0
    while pos < len(tokens):
        token = tokens[pos]
        if token.t == "OP" and token.v in _COMPARISON_MARKERS:
            result.extend(Token("NAME", name) for name in _COMPARISON_MARKERS[token.v])
        elif token.t == "OP" and token.v == "=>":
            end = _target_end(tokens, pos + 1, {":"})
            target = tokens[pos + 1 : end]
            if pos and tokens[pos - 1].t == "OP" and tokens[pos - 1].v in _OPEN:
                result.extend(_identity_element(tokens[pos - 1].v, target))
            result.append(Token("NAME", "for"))
            tokens[end] = Token("NAME", "in")
        elif token.t == "NAME" and token.v == "for":
            end = _target_end(tokens, pos + 1, {"in", ":", "="})
            result.append(token)
            if tokens[end].v == "=":
                args_end = _range_args_end(tokens, end + 1)
                tokens.insert(args_end, Token("OP", ")"))
                tokens[end + 1 : end + 1] = [Token("NAME", "range"), Token("OP", "(")]
            tokens[end] = Token("NAME", "in")
        else:
            result.append(token)
        pos += 1
    return result


def compile_experimental(source):
    return Parser(expand_tokens(source)).compile()
