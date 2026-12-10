"""Probe local separator selection and per-file compact alias order."""
import argparse
import ast
import hashlib
import inspect
import json
import textwrap
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path

import kern_compact
import kern_compiler
import kern_transpiler
import tiktoken
from benchmark_kern_candidates import DEFAULT_CORPUS, TOKENIZERS, outcome, shape
ALIAS_PREFIXES = ("ijkxy", "axyis", "xyznt", "k_vsa")
SEPARATOR_MARKER = "\x01"
Emitter = kern_transpiler.KernEmitter


class MarkSeparators(Emitter):
    pass


def setup_markers():
    original = textwrap.dedent(inspect.getsource(Emitter._stmts))
    old = 'out.append(";")'
    if original.count(old) != 1:
        raise RuntimeError("Could not find the separator in this Kern revision")
    namespace = dict(vars(kern_transpiler))
    exec(original.replace(old, f"out.append({SEPARATOR_MARKER!r})"), namespace)
    MarkSeparators._stmts = namespace["_stmts"]


def compare(baseline_counts, candidate_counts):
    savings = tuple(before - after for before, after in zip(baseline_counts, candidate_counts))
    if min(savings) < 0 or max(savings) == 0:
        return (0, 0)
    return savings


def collect(totals, counts):
    if counts != (0, 0):
        totals["programs_with_savings"] += 1
        for name, count in zip(TOKENIZERS, counts):
            totals[name + "_saved"] += count


def measure(path):
    setup_markers()
    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]

    @lru_cache(maxsize=32768)
    def counts(code):
        return tuple(len(enc.encode_ordinary(code)) for enc in encodings)

    def separators(text):
        parts = text.split(SEPARATOR_MARKER)
        result = [parts[0]]
        for left, right in zip(parts, parts[1:]):
            context_left = left[-24:]
            context_right = right[:24]
            semicolon = context_left + ";" + context_right
            newline = context_left + "\n" + context_right
            result.extend(("\n" if compare(counts(semicolon), counts(newline)) != (0, 0) else ";", right))
        return "".join(result)

    original_order = kern_compact._ALIAS_BASE
    alternatives = {
        prefix: tuple(dict.fromkeys(tuple(prefix) + original_order))
        for prefix in ALIAS_PREFIXES
    }
    result = {
        "cases": 0,
        "reversible_baseline": Counter(),
        "compact_baseline": Counter(),
        "reversible_separators": Counter(),
        "compact_separators": Counter(),
        "compact_aliases": Counter(),
        "compact_combined": Counter(),
        "compact_static_aliases": {prefix: Counter() for prefix in alternatives},
    }
    with path.open("rb") as rows, warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for line in rows:
            source = json.loads(line)["python"]
            result["cases"] += 1
            for mode in ("reversible", "compact"):
                compact = mode == "compact"
                expected = shape(kern_compact.compact_tree(ast.parse(source)) if compact else ast.parse(source))
                marked = MarkSeparators().transpile(source, compact=compact)
                baseline = marked.replace(SEPARATOR_MARKER, ";")
                count = counts(baseline)
                base_stats = result[f"{mode}_baseline"]
                for name, value in zip(TOKENIZERS, count):
                    base_stats[name] += value
                if outcome(baseline, kern_compiler.compile_kern, expected) != "ast_equal":
                    continue
                base_stats["ast_equal"] += 1
                separator_savings = (0, 0)
                alternate = separators(marked)
                if alternate != baseline:
                    section = result[f"{mode}_separators"]
                    section["changed"] += 1
                    if outcome(alternate, kern_compiler.compile_kern, expected) == "ast_equal":
                        separator_savings = compare(count, counts(alternate))
                        collect(section, separator_savings)
                    else:
                        section["ast_rejected"] += 1
                if not compact:
                    continue

                alias_savings = [(0, 0)]
                combined_savings = [separator_savings]
                for prefix, order in alternatives.items():
                    section = result["compact_static_aliases"][prefix]
                    try:
                        kern_compact._ALIAS_BASE = order
                        renamed = MarkSeparators().transpile(source, compact=True)
                        candidate = renamed.replace(SEPARATOR_MARKER, ";")
                        if candidate == baseline:
                            continue
                        section["changed"] += 1
                        candidate_counts = counts(candidate)
                        expected = shape(kern_compact.compact_tree(ast.parse(source)))
                        if outcome(candidate, kern_compiler.compile_kern, expected) != "ast_equal":
                            section["ast_rejected"] += 1
                            continue
                        for name, before, after in zip(TOKENIZERS, count, candidate_counts):
                            section[name + "_forced_saved"] += before - after
                        savings = compare(count, candidate_counts)
                        collect(section, savings)
                        alias_savings.append(savings)
                        edited = separators(renamed)
                        if edited != candidate:
                            combined = compare(count, counts(edited))
                            if combined != (0, 0) and outcome(edited, kern_compiler.compile_kern, expected) == "ast_equal":
                                combined_savings.append(combined)
                    finally:
                        kern_compact._ALIAS_BASE = original_order
                best_alias = max(alias_savings, key=lambda diff: (sum(diff), min(diff)))
                collect(result["compact_aliases"], best_alias)
                collect(
                    result["compact_combined"],
                    max((*alias_savings, *combined_savings), key=lambda diff: (sum(diff), min(diff))),
                )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", default=DEFAULT_CORPUS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = {}
    for corpus in map(Path, args.paths):
        measurement = measure(corpus)
        measurement["corpus_sha256"] = hashlib.sha256(corpus.read_bytes()).hexdigest()
        results[str(corpus)] = measurement
        print(f"{corpus}: {measurement['cases']}", flush=True)
    args.output.write_text(json.dumps(results, indent=2) + "\n")
