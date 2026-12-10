"""Compare experimental reversible Kern grammar on static local Python/Kern pairs."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import warnings
from collections import Counter
from pathlib import Path

import tiktoken

import kern_compiler
import kern_transpiler
from benchmark_roundtrip_local import shape
from reversible_grammar import (
    Combined,
    CompactComparisons,
    Comprehensions,
    ForHeader,
    ForRange,
    GeneralComprehensions,
    compile_experimental,
    expand_tokens,
)

NAMES = ("cl100k_base", "o200k_base")
CANDIDATES = {
    "comprehension_explicit_element": GeneralComprehensions,
    "comprehension_identity": Comprehensions,
    "for_colon": ForHeader,
    "for_colon_and_range": ForRange,
    "negated_comparisons": CompactComparisons,
    "combined": Combined,
}
CASES = {
    "list and filters": "v = [x * 2 for x in xs if x and x > 0 if x < 5]",
    "postfix null check before marker": "v = [x is not None for x in xs]",
    "several clauses": "v = [x + y for x in xs for y in ys if y not in x]",
    "nested comprehensions": "v = [[y for y in x] for x in xs]",
    "set identity": "v = {x for x in xs if x}",
    "dict identity": "v = {k: v for k, v in pairs}",
    "dict nonidentity": "v = {v: k for k, v in pairs}",
    "generator call": "v = tuple(x for x in xs)",
    "generator expression": "v = (x for x in xs)",
    "tuple target and loop else": "for x, y in items:\n    a(x, y)\nelse:\n    b()",
    "nested target": "for obj[[f(y) for y in ys][0]] in xs:\n    f(obj)",
    "range variant": "for x in range(-1, stop, +2):\n    b(x)",
    "range negatives": "for x in ns.range(n):\n    a(x)\nfor x in range(*xs):\n    b(x)",
    "nested loops": "for x in range(10):\n    for y in ys:\n        b(x, y)",
    "set header": "for x in {a, b}:\n    b(x)",
    "async for": "async def f(xs):\n    async for x in xs:\n        b(x)",
    "comparison chain": "ok = a is not b not in c is None < d",
    "comparison precedence": "ok = (x not in a) is not (y in b)",
    "literal markers": "v = ['=> <> >< : for x=3', \"for x:xs\"]",
    "operators and slices": "v = ([1, 2][:1], a > -b, a << b, a <= b, x @ y, a is not None < b)",
    "f-string": 'v = f"{x not in xs} <> => ><"',
    "loop inside method": "class C:\n    def f(self):\n        for x in range(self):\n            call(x)",
}


def token_shape(tokens):
    return [(token.t, token.v) for token in tokens]


def correctness(code, compiler, expected):
    try:
        actual = shape(ast.parse(compiler(code)))
    except (SyntaxError, ValueError, RecursionError):
        return "parse_failed"
    return "ast_equal" if actual == expected else "ast_different"


def self_check():
    for name, source in CASES.items():
        expected = shape(ast.parse(source))
        baseline = kern_transpiler.transpile(source)
        baseline_tokens = token_shape(kern_compiler._lex(baseline))
        assert token_shape(expand_tokens(baseline)) == baseline_tokens, name
        for label, emitter in CANDIDATES.items():
            prospect = emitter().transpile(source)
            assert token_shape(expand_tokens(prospect)) == baseline_tokens, (name, label, prospect)
            assert correctness(prospect, compile_experimental, expected) == "ast_equal", (
                name, label, prospect, compile_experimental(prospect),
            )
    legacy = (
        "fn f(xs){ret [x for x in xs]}",
        "fn f(xs){for x in xs{ret x}}",
        "for x in !1:5{print(x)}",
        "f(x){if x!:>x;else:>0}",
    )
    for source in legacy:
        assert compile_experimental(source) == kern_compiler.compile_kern(source), source
    return {"python_source_cases": len(CASES), "legacy_kern_cases": len(legacy)}


def count(code, encodings):
    return tuple(len(enc.encode_ordinary(code)) for enc in encodings)


def update(stats, prefix, values):
    for name, value in zip(NAMES, values):
        stats[f"{prefix}_{name}"] += value


def measure(paths):
    fixtures = self_check()
    encodings = [tiktoken.get_encoding(name) for name in NAMES]
    baseline_stats = Counter()
    totals = {label: Counter() for label in CANDIDATES}
    outcomes = {label: [] for label in CANDIDATES}
    best_stats = Counter()
    files = []
    for path in paths:
        digest = hashlib.sha256()
        index = 0
        with path.open("rb") as rows:
            for index, line in enumerate(rows, start=1):
                digest.update(line)
                row = json.loads(line)
                source = row["python"]
                expected = shape(ast.parse(source))
                baseline = kern_transpiler.transpile(source)
                baseline_tokens = token_shape(kern_compiler._lex(baseline))
                base_counts = count(baseline, encodings)
                base_state = correctness(baseline, kern_compiler.compile_kern, expected)
                baseline_stats[base_state] += 1
                baseline_stats["cases"] += 1
                update(baseline_stats, "tokens", base_counts)
                if token_shape(expand_tokens(baseline)) != baseline_tokens:
                    baseline_stats["legacy_token_differences"] += 1

                best_rank, best = (0, 0), None
                for label, emitter in CANDIDATES.items():
                    stats = totals[label]
                    stats["cases"] += 1
                    try:
                        prospect = emitter().transpile(source)
                    except (SyntaxError, ValueError, RecursionError):
                        stats["emit_failed"] += 1
                        continue
                    if prospect == baseline:
                        stats[base_state] += 1
                        continue
                    stats["changed"] += 1
                    changed_state = correctness(prospect, compile_experimental, expected)
                    stats[changed_state] += 1
                    stats[f"changed_{changed_state}"] += 1
                    try:
                        identical = token_shape(expand_tokens(prospect)) == baseline_tokens
                    except SyntaxError:
                        identical = False
                    stats["exact_token_expansions" if identical else "different_token_expansions"] += 1
                    if not identical or changed_state != base_state:
                        outcomes[label].append({
                            "path": str(path),
                            "line": index,
                            "baseline_state": base_state,
                            "experimental_state": changed_state,
                            "exact_expansion": identical,
                        })
                    if base_state == "ast_equal" and changed_state != "ast_equal":
                        stats["regressed"] += 1
                    elif base_state != "ast_equal" and changed_state == "ast_equal":
                        stats["fixed"] += 1
                    savings = tuple(a - b for a, b in zip(base_counts, count(prospect, encodings)))
                    update(stats, "forced_saved", savings)
                    stats["larger_on_either_tokenizer"] += min(savings) < 0
                    if (
                        base_state == changed_state == "ast_equal"
                        and identical
                        and min(savings) >= 0
                        and max(savings) > 0
                    ):
                        stats["selected"] += 1
                        update(stats, "selected_saved", savings)
                        rank = sum(savings), min(savings)
                        if rank > best_rank:
                            best_rank, best = rank, (label, savings)

                if best:
                    label, savings = best
                    best_stats["selected"] += 1
                    best_stats[f"selected_{label}"] += 1
                    update(best_stats, "selected_saved", savings)

        files.append({"path": str(path), "cases": index, "sha256": digest.hexdigest()})

    return {
        "scope": "Static analysis only. Original Python emitted anew in reversible mode.",
        "protocol": "Forced variants apply throughout each program. Adaptive selection requires an exact expansion to stock Kern tokens, an equal normalized Python AST against source, no tokenization increase, and a strict gain on one tokenizer.",
        "synthetic_cases": fixtures,
        "corpus": files,
        "baseline": baseline_stats,
        "variants": totals,
        "best_variant_per_program": best_stats,
        "token_or_ast_differences": outcomes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairs", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        report = measure(args.pairs)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in ("baseline", "variants", "best_variant_per_program")}, indent=2))
