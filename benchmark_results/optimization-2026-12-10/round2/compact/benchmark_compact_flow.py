"""Benchmark compact flow on the original Python fields, without executing corpus code."""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import warnings
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import tiktoken

import kern_compact
from benchmark_roundtrip_local import shape
from compact_flow import VARIANTS, rewrite
from kern_compiler import compile_kern
from kern_transpiler import transpile

TOKENIZERS = ("cl100k_base", "o200k_base")


def render(source, tree):
    with patch.object(kern_compact, "compact_tree", return_value=tree):
        return transpile(source, compact=True)


def outcome(text, expected):
    try:
        rebuilt = ast.parse(compile_kern(text))
        compile(rebuilt, "<decoded>", "exec")
    except (ValueError, SyntaxError, TypeError, OverflowError):
        return "parse_or_compile_failed"
    return "ast_equal" if shape(rebuilt) == expected else "ast_different"


def add_numbers(totals, field, numbers):
    for name, n in zip(TOKENIZERS, numbers):
        totals[f"{field}_{name}"] += n


def measure(path, counts):
    base = Counter()
    sections = {variant: Counter() for variant in VARIANTS}
    best = Counter()
    digest = hashlib.sha256()
    with path.open("rb") as rows:
        for raw in rows:
            digest.update(raw)
            base["cases"] += 1
            source = json.loads(raw)["python"]
            baseline = kern_compact.compact_tree(ast.parse(source))
            try:
                original = render(source, baseline)
            except (AttributeError, KeyError, ValueError, TypeError, SyntaxError):
                base["emit_failed"] += 1
                continue

            original_counts = counts(original)
            add_numbers(base, "tokens", original_counts)
            status = outcome(original, shape(copy.deepcopy(baseline)))
            base[status] += 1
            if status != "ast_equal":
                continue

            eligible_variants = []
            for variant, section in sections.items():
                candidate, rewrites = rewrite(baseline, variant)
                if not rewrites:
                    continue
                section["changed"] += 1
                section["rewrite_steps"] += rewrites
                try:
                    text = render(source, candidate)
                except (AttributeError, KeyError, ValueError, TypeError, SyntaxError):
                    section["emit_failed"] += 1
                    continue
                status = outcome(text, shape(candidate))
                section[status] += 1
                if status != "ast_equal":
                    continue
                delta = tuple(before - after for before, after in zip(original_counts, counts(text)))
                add_numbers(section, "forced_saved", delta)
                if min(delta) < 0:
                    section["regressed_one_or_both_tokenizers"] += 1
                elif max(delta) > 0:
                    section["selected"] += 1
                    add_numbers(section, "selected_saved", delta)
                    eligible_variants.append((delta, variant))
                else:
                    section["tied"] += 1

            if eligible_variants:
                winner, variant = max(
                    eligible_variants, key=lambda item: (sum(item[0]), *item[0])
                )
                best["selected"] += 1
                best[f"picked_{variant}"] += 1
                add_numbers(best, "selected_saved", winner)
    return {
        "path": str(path),
        "sha256": digest.hexdigest(),
        "baseline": base,
        "variants": sections,
        "best_of_variants": best,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]

    def counts(text):
        return tuple(len(encoding.encode_ordinary(text)) for encoding in encodings)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        splits = [measure(path, counts) for path in args.pairs]
    report = {
        "protocol": (
            "Retranspile Python fields with current compact AST and emitter. Check normalized "
            "decoded AST and validity as a Python code object, without executing corpus code. "
            "Variants are evaluated on baseline AST matches. Forced savings account for "
            "verified rewrites regardless of token cost. Selected savings keep only variants "
            "which improve one or both tokenizers without increasing either. Best-of-variants "
            "uses a per-program choice, maximizing the sum of savings and breaking ties in "
            "favor of cl100k_base, then first variant listed."
        ),
        "splits": splits,
        "total": {
            "baseline": sum((s["baseline"] for s in splits), Counter()),
            "variants": {
                variant: sum((s["variants"][variant] for s in splits), Counter())
                for variant in VARIANTS
            },
            "best_of_variants": sum((s["best_of_variants"] for s in splits), Counter()),
        },
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["total"], indent=2))


if __name__ == "__main__":
    main()
