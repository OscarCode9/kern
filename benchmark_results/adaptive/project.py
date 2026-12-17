"""Measure entire Python modules from the Kern root, including every test file."""

import argparse
import json
import warnings
from collections import Counter
from pathlib import Path

from measure import benchmark
from adaptive import HERE, ROOT, Encoding
from train import raw_forms, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "project.json")
    args = parser.parse_args()
    hashes = json.loads((HERE / "audit.json").read_text())["input_sha256"]
    paths = sorted(ROOT.glob("*.py"))
    if {p.name: sha(p.read_bytes()) for p in paths} != {k: v for k, v in hashes.items() if k.endswith(".py")}:
        raise ValueError("Files in the root changed since audit.py ran")
    encodings = {name: Encoding(name) for name in ("cl100k_base", "o200k_base")}
    encodings["pilot-128k"] = Encoding(args.models / "bpe-131072.json")
    totals = {name: Counter() for name in encodings}
    modules = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for path in paths:
            src = path.read_text()
            row = benchmark([(src, *raw_forms(src))], encodings, {})
            for name, counts in row["tokens"].items():
                totals[name].update(counts)
            modules[path.name] = {name: counts["best_with_compact"] for name, counts in row["tokens"].items()}
    print(len(paths), "files", totals)
    result = {"cases": len(paths), "tokens": totals, "best_with_compact": modules,
              "pilot_sha256": sha((args.models / "bpe-131072.json").read_bytes())}
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
