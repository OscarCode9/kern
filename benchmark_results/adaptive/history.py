"""Score the same 18,384 frozen Kern messages as the historical comparison."""

import argparse
import json
import warnings
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from adaptive import Encoding, HERE, compile_kern, options, unpack, validated
from phrase_codec import FULL
from train import sha


NAMES = ("cl100k_base", "o200k_base")
METRICS = ("python", "generated_python", "kern", "public", "adaptive", "with_compact")


@lru_cache(maxsize=2)
def tokenizer(name):
    return Encoding(name)


def score(row):
    original, raw, public = json.loads(row)
    if unpack(public) != raw:
        raise ValueError("Historical message failed to round-trip")
    generated = compile_kern(raw) + "\n"
    compile(generated, "<reference>", "exec")
    strict = {msg for _, msg in options(raw, shared=True, table_size=FULL)}
    strict.add(public)
    try:
        compact = validated(generated, True)
    except (SyntaxError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        compact = None
    extra = set()
    if compact and compact != raw:
        extra = {msg for _, msg in options(compact, shared=True, table_size=FULL)} - strict
    out = Counter(cases=1, proposals=len(strict) + len(extra), compact_rejected=int(compact is None))
    for name, source_count in zip(NAMES, original, strict=True):
        enc = tokenizer(name)
        reversible = min(map(enc.count, strict))
        combined = min(reversible, min(map(enc.count, extra), default=reversible))
        counts = (source_count, enc.count(generated), enc.count(raw), enc.count(public), reversible, combined)
        for metric, value in zip(METRICS, counts, strict=True):
            out[metric, name] = value
    return out


def summarize(stats):
    return {
        "cases": stats["cases"], "proposals": stats["proposals"],
        "compact_rejected": stats["compact_rejected"],
        "totals": {metric: {name: stats[metric, name] for name in NAMES} for metric in METRICS},
    }


def setup():
    warnings.simplefilter("ignore", (DeprecationWarning, SyntaxWarning))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history_cache", type=Path, help="Output directory of the Dec 17 prepare.py")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--output", type=Path, default=HERE / "history.json")
    args = parser.parse_args()
    prior = json.loads((HERE.parent / "optimization-2026-12-17/results.json").read_text())
    report = {"reference": prior["reference"], "cache_sha256": {}}
    combined = Counter()
    with ProcessPoolExecutor(max_workers=args.workers, initializer=setup) as pool:
        for split in ("valid", "train"):
            cache = args.history_cache / (split + ".jsonl")
            report["cache_sha256"][split] = sha(cache.read_bytes())
            stats = Counter()
            with cache.open() as rows:
                for i, item in enumerate(pool.map(score, rows, chunksize=32), 1):
                    stats.update(item)
                    if i % 2000 == 0:
                        print(split, i, flush=True)
            summary = summarize(stats)
            previous = prior["splits"][split]
            if (summary["cases"] != previous["cases"] or
                    any(summary["totals"][k] != previous["totals"][k] for k in METRICS[:4])):
                raise ValueError(f"Reference totals changed for {split}: {summary}")
            report[split] = summary
            combined.update(stats)
            print(split, summary, flush=True)
    report["combined"] = summarize(combined)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
