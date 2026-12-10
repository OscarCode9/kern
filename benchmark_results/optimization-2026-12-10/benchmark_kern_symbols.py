"""Probe per-program identifier tables with the header included in token costs."""
import argparse
import ast
import hashlib
import json
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path

import kern_compact
import kern_compiler
import kern_transpiler
import tiktoken
from benchmark_kern_candidates import DEFAULT_CORPUS, TOKENIZERS, outcome, shape

ALPHABET = "xyzikqvjmnstuabcdefghlorwpABCDEFGHIJKLMNOPQRSTUVWXYZ"


def rewrite_names(text, mapping, matches=None):
    if not mapping:
        return text
    if matches is None:
        matches = kern_compiler._TOK.finditer(text)
    parts = []
    last = 0
    for match in matches:
        if match.lastgroup == "NAME" and match.group() in mapping:
            parts.extend((text[last:match.start()], mapping[match.group()]))
            last = match.end()
    return "".join((*parts, text[last:]))


def pack(text, mapping, matches):
    if not mapping:
        return text
    header = ",".join(short + "=" + long for long, short in mapping.items())
    return "`" + header + "\n" + rewrite_names(text, mapping, matches)


def unpack(text):
    if not text.startswith("`"):
        return text
    header, body = text[1:].split("\n", 1)
    mapping = dict(pair.split("=", 1) for pair in header.split(","))
    return rewrite_names(body, mapping)


def measure(path, counts):
    stats = {"cases": 0, "reversible": Counter(), "compact": Counter()}
    with path.open("rb") as rows, warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for line in rows:
            source = json.loads(line)["python"]
            stats["cases"] += 1
            for mode in ("reversible", "compact"):
                tally = stats[mode]
                compact = mode == "compact"
                baseline = kern_transpiler.transpile(source, compact=compact)
                matches = list(kern_compiler._TOK.finditer(baseline))
                frequencies = Counter(m.group() for m in matches if m.lastgroup == "NAME")
                available = [letter for letter in ALPHABET if letter not in frequencies]
                if not available:
                    continue
                scores = []
                for name, occurrences in frequencies.items():
                    if occurrences < 3 or len(name) < 3 or not name.isidentifier():
                        continue
                    parts = max(max(counts(name)), max(counts(" " + name)))
                    score = occurrences * (parts - 1) - parts
                    if score >= 2:
                        scores.append((score, name))
                if not scores:
                    continue
                mapping = {}
                baseline_counts = current_counts = counts(baseline)
                encoded = baseline
                for _, name in sorted(scores, reverse=True)[:16]:
                    if len(mapping) >= len(available):
                        break
                    short = available[len(mapping)]
                    candidate = pack(baseline, {**mapping, name: short}, matches)
                    candidate_counts = counts(candidate)
                    if all(a >= b for a, b in zip(current_counts, candidate_counts)) and current_counts != candidate_counts:
                        mapping[name] = short
                        encoded = candidate
                        current_counts = candidate_counts
                if not mapping:
                    continue
                if unpack(encoded) != baseline:
                    raise AssertionError("The identifier table corrupted the raw Kern text")
                expected_tree = kern_compact.compact_tree(ast.parse(source)) if compact else ast.parse(source)
                if outcome(baseline, kern_compiler.compile_kern, shape(expected_tree)) != "ast_equal":
                    tally["excluded_baseline_ast"] += 1
                    continue
                tally["programs_with_savings"] += 1
                tally["symbols"] += len(mapping)
                tally["max_saved_cl100k_base"] = max(
                    tally["max_saved_cl100k_base"], baseline_counts[0] - current_counts[0]
                )
                for name, before, after in zip(TOKENIZERS, baseline_counts, current_counts):
                    tally[name + "_saved"] += before - after
    stats["corpus_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", default=DEFAULT_CORPUS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]

    @lru_cache(maxsize=32768)
    def counts(code):
        return tuple(len(encoding.encode_ordinary(code)) for encoding in encodings)

    result = {}
    for path in map(Path, args.paths):
        stats = measure(path, counts)
        result[str(path)] = stats
        print(f"{path}: {stats['cases']}", flush=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
