"""Measure extra token savings over the full December 10 selector, per program."""
import argparse
import ast
import hashlib
import json
import platform
import sys
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path

import tiktoken

from repeats import expand, initials, pack_copies, wrap

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRIOR = HERE.parent / "optimization-2026-12-10" / "round2" / "symbols"
sys.path[:0] = [str(ROOT), str(PRIOR)]
import benchmark_symbol_tables as symbols

TOKENIZERS = symbols.TOKENIZERS


def choose(baseline, candidates, counts):
    before = counts(baseline)
    best = baseline
    for candidate in candidates:
        after = counts(candidate)
        if all(a <= b for a, b in zip(after, before)) and sum(after) < sum(counts(best)):
            best = candidate
    return best


def candidates_for(source, counts):
    raw, prior, status = symbols.evaluate(source, False, counts, alias_width=4)
    table = prior["selected"][0]
    names = []
    copies = []
    combined = []
    for base in dict.fromkeys((raw, table)):
        local_names = []
        for mode in ("w", "p"):
            body = initials(base, mode)
            if body is not None and body != base:
                local_names.append(wrap(mode, body))
        names.extend(local_names)
        best_names = choose(base, local_names, counts)
        for input_text in dict.fromkeys((base, best_names)):
            body = pack_copies(input_text, counts)
            if body is not None:
                target = copies if input_text == base else combined
                target.append(wrap("r", body))
    for encoded in names + copies + combined:
        if symbols.unpack(expand(encoded)) != raw:
            raise AssertionError("A candidate did not restore the original Kern text")
    if status == "ast_equal":
        try:
            compile(symbols.kern_compiler.compile_kern(raw), "<kern>", "exec")
        except (SyntaxError, ValueError):
            status = "compile_failed"
    return status, {
        "kern": raw, "previous": table,
        "initials": choose(table, names, counts),
        "copies": choose(table, copies, counts),
        "selected": choose(table, names + copies + combined, counts),
    }


def measure(path, counts):
    digest = hashlib.sha256()
    status_counts = Counter()
    totals = {}
    better = Counter()
    regressions = Counter()
    with path.open("rb") as rows:
        for line_number, line in enumerate(rows, 1):
            digest.update(line)
            source = json.loads(line)["python"]
            status, versions = candidates_for(source, counts)
            status_counts[status] += 1
            if status != "ast_equal":
                continue
            before = counts(versions["previous"])
            for version, text in versions.items():
                cost = counts(text)
                totals.setdefault(version, Counter()).update(dict(zip(TOKENIZERS, cost)))
                better[version] += sum(cost) < sum(before)
                regressions[version] += any(a > b for a, b in zip(cost, before))
    return {
        "input": str(path), "sha256": digest.hexdigest(), "cases": sum(status_counts.values()),
        "roundtrip": status_counts, "tokens_on_matching_programs": totals,
        "fewer_than_previous": better, "worse_on_either_tokenizer": regressions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]

    @lru_cache(maxsize=32768)
    def counts(text):
        return tuple(len(enc.encode_ordinary(text)) for enc in encodings)

    results = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for path in args.paths:
            results.append(measure(path, counts))
            print(path, results[-1]["roundtrip"], flush=True)
    report = {
        "python": platform.python_version(), "tiktoken": tiktoken.__version__,
        "code_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            HERE / "repeats.py", Path(__file__), ROOT / "kern_transpiler.py",
            ROOT / "kern_compiler.py", PRIOR / "benchmark_symbol_tables.py")},
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
