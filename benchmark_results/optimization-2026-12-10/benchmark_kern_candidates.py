"""Measure experimental Kern spellings against the working-tree compiler.

Run from the Kern checkout with tiktoken and cached cl100k/o200k encodings:
    PYTHONPATH=. python /path/to/benchmark_kern_candidates.py --output /tmp/result.json
Only the ASTs of corpus programs are inspected. Corpus code is never executed.
"""

import argparse
import ast
import hashlib
import inspect
import json
import platform
import textwrap
import warnings
from collections import Counter
from pathlib import Path

import tiktoken

import kern_compact
import kern_compiler
import kern_transpiler
from benchmark_roundtrip_local import shape

TOKENIZERS = ("cl100k_base", "o200k_base")
DEFAULT_CORPUS = (
    "data/finetune_csn20k_v2/train/pairs.jsonl",
    "data/finetune_csn20k_v2/valid/pairs.jsonl",
)


class DoubleQuotes(kern_transpiler.KernEmitter):
    def _expr_Constant(self, node):
        original = super()._expr_Constant(node)
        if self._fstring_depth or type(node.value) is not str:
            return original
        # The generic JSON escape rules do not cover every Python string.
        alternative = json.dumps(node.value, ensure_ascii=False)
        try:
            if ast.literal_eval(alternative) == node.value:
                return alternative
        except (SyntaxError, ValueError, UnicodeError):
            pass
        return original


class BraceSuites(kern_transpiler.KernEmitter):
    def _suite(self, stmts, has_continuation=False):
        return self._block(stmts)


class NewlineSeparators(kern_transpiler.KernEmitter):
    pass


def use_newline_separators():
    source = textwrap.dedent(inspect.getsource(kern_transpiler.KernEmitter._stmts))
    old = 'out.append(";")'
    if source.count(old) != 1:
        raise RuntimeError("Could not find the block separator in this Kern revision")
    namespace = dict(vars(kern_transpiler))
    exec(source.replace(old, 'out.append("\\n")'), namespace)
    NewlineSeparators._stmts = namespace["_stmts"]


class ExistingRange(kern_transpiler.KernEmitter):
    def _compact_call(self, node):
        if not self._compact_mode and not self._fstring_depth:
            return self._compact_range(node)
        return super()._compact_call(node)


class BoundarySafeRange(kern_transpiler.KernEmitter):
    def _header_expr(self, node):
        rendered = super()._header_expr(node)
        if self._compact_mode and "!" in rendered:
            # A suite's colon can be consumed as another range argument.
            # Parentheses terminate the header without changing its Python AST.
            return "(" + rendered + ")"
        return rendered


class DictKeys(kern_transpiler.KernEmitter):
    def _expr_Dict(self, node):
        if self._fstring_depth:
            return super()._expr_Dict(node)
        entries = []
        for key, value in zip(node.keys, node.values):
            if key is None:
                entries.append("**" + self._expr(value))
            elif (
                isinstance(key, ast.Constant)
                and type(key.value) is str
                and key.value.isascii()
                and key.value.isidentifier()
            ):
                same = isinstance(value, ast.Name) and value.id == key.value
                entries.append("$" + key.value + ("" if same else "=" + self._expr(value)))
            else:
                entries.append(self._expr(key) + ":" + self._expr(value))
        return "{" + ",".join(entries) + "}"


class LenName(kern_transpiler.KernEmitter):
    def _expr_Call(self, node):
        if (
            not self._fstring_depth
            and isinstance(node.func, ast.Name)
            and node.func.id == "len"
            and len(node.args) == 1
            and not node.keywords
            and isinstance(node.args[0], ast.Name)
        ):
            name = self._expr(node.args[0])
            if name.isidentifier() and name.isascii():
                return "#" + name
        return super()._expr_Call(node)


class FromImport(kern_transpiler.KernEmitter):
    def _stmt_ImportFrom(self, node):
        module = "." * node.level + (node.module or "")
        names = ",".join(
            alias.name + (" as " + alias.asname if alias.asname else "")
            for alias in node.names
        )
        return f"imp {module}:{names}"


class ExperimentalParser(kern_compiler.Parser):
    def _compact_digit_vector(self):
        if self.peek().t == "NAME":
            self.eat("#")
            return "len(" + self.eat().v + ")"
        return super()._compact_digit_vector()

    def _next_tok(self):
        if self.cur.v != "$" or self.peek().t != "NAME":
            return super()._next_tok()
        self.eat("$")
        name = self.eat().v
        if self.match("="):
            return repr(name) + ":"
        return repr(name) + ":" + name

    def _import(self):
        start = self.pos
        self.eat("imp")
        prefix = []
        while self.cur.v == "." or self.cur.t == "NAME":
            prefix.append(self.eat().v)
        if self.match(":"):
            names = self.eat("*").v if self.cur.v == "*" else self._csv_names()
            return "from " + "".join(prefix) + " import " + names
        self.pos = start
        return super()._import()


def compile_experimental(source):
    return ExperimentalParser(kern_compiler._lex(source)).compile()


CANDIDATES = {
    "double_quotes": (DoubleQuotes, kern_compiler.compile_kern),
    "brace_suites": (BraceSuites, kern_compiler.compile_kern),
    "newline_separators": (NewlineSeparators, kern_compiler.compile_kern),
    "existing_range": (ExistingRange, kern_compiler.compile_kern),
    "boundary_safe_range": (BoundarySafeRange, kern_compiler.compile_kern),
    "dict_keys": (DictKeys, compile_experimental),
    "len_name": (LenName, compile_experimental),
    "from_import": (FromImport, compile_experimental),
}


def outcome(source, compiler, expected):
    try:
        rebuilt = ast.parse(compiler(source))
    except (SyntaxError, ValueError, RecursionError):
        return "parse_failed"
    return "ast_equal" if shape(rebuilt) == expected else "ast_different"


def compare(row, compact, encodings, totals):
    source = row["python"]
    tree = ast.parse(source)
    if compact:
        tree = kern_compact.compact_tree(tree)
    expected = shape(tree)
    baseline = kern_transpiler.transpile(source, compact=compact)
    base_state = outcome(baseline, kern_compiler.compile_kern, expected)
    base_counts = tuple(len(e.encode_ordinary(baseline)) for e in encodings)
    totals["baseline"][base_state] += 1
    for tokenizer, count in zip(TOKENIZERS, base_counts):
        totals["baseline"][tokenizer] += count

    best_rank = (0, 0)
    best_difference = (0, 0)
    best_name = None
    for name, (emitter, compiler) in CANDIDATES.items():
        if (name == "existing_range" and compact) or (name == "boundary_safe_range" and not compact):
            continue
        stats = totals[name]
        stats["cases"] += 1
        try:
            prospect = emitter().transpile(source, compact=compact)
        except (SyntaxError, ValueError, RecursionError):
            stats["transform_failed"] += 1
            continue
        if prospect == baseline:
            continue
        stats["changed"] += 1
        state = outcome(prospect, compiler, expected)
        stats[state] += 1
        if base_state != "ast_equal" and state == "ast_equal":
            stats["fixed"] += 1
        if base_state == "ast_equal" and state != "ast_equal":
            stats["regressed"] += 1
        counts = tuple(len(e.encode_ordinary(prospect)) for e in encodings)
        difference = tuple(b - c for b, c in zip(base_counts, counts))
        for tokenizer, change in zip(TOKENIZERS, difference):
            stats[f"forced_saved_{tokenizer}"] += change
        if state != "ast_equal" or base_state != "ast_equal":
            continue
        if min(difference) < 0 or max(difference) == 0:
            continue
        stats["selected"] += 1
        for tokenizer, change in zip(TOKENIZERS, difference):
            stats[f"selected_saved_{tokenizer}"] += change
        rank = (sum(difference), min(difference))
        if rank > best_rank:
            best_rank, best_difference, best_name = rank, difference, name

    if best_name:
        totals["best_single_alternative"]["selected"] += 1
        totals["best_single_alternative"][f"selected_{best_name}"] += 1
        for tokenizer, change in zip(TOKENIZERS, best_difference):
            totals["best_single_alternative"][f"saved_{tokenizer}"] += change


def measure(path, encodings, limit):
    digest = hashlib.sha256()
    stats = {
        mode: {name: Counter() for name in ("baseline", *CANDIDATES, "best_single_alternative")}
        for mode in ("reversible", "compact")
    }
    cases = 0
    with Path(path).open("rb") as rows:
        for line in rows:
            digest.update(line)
            if limit is not None and cases >= limit:
                continue
            row = json.loads(line)
            for mode in stats:
                compare(row, mode == "compact", encodings, stats[mode])
            cases += 1
            if cases % 1000 == 0:
                print(f"{path}: {cases}", flush=True)
    return {"cases": cases, "input_file_sha256": digest.hexdigest(), "modes": stats}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", default=DEFAULT_CORPUS)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    use_newline_separators()
    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]
    sources = {
        Path(module.__file__).name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
        for module in (kern_compiler, kern_transpiler, kern_compact)
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        results = {path: measure(path, encodings, args.limit) for path in args.paths}
    report = {
        "python": platform.python_version(),
        "tiktoken": tiktoken.__version__,
        "kernel_sources_sha256": sources,
        "selection": "One whole-program alternative per case. Both ASTs must match the same reference. No tokenizer can gain tokens and at least one must save tokens. No benefits from multiple alternatives are added.",
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
