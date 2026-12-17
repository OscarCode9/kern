"""Compare dense encoding strategies against verified public Kern outputs."""

import argparse
import hashlib
import json
import platform
from collections import Counter
from pathlib import Path

import tiktoken

from dense_packing import TOKENIZERS, candidates, counts, phrases, select, unpack_dense
from kern_compiler import compile_kern


HERE = Path(__file__).resolve().parent
LANES = {
    "names": lambda name: name == "names",
    "copies": lambda name: name == "copies",
    "local_exact": lambda name: not name.startswith("shared_") and not name.endswith("_edit"),
    "local_edits": lambda name: not name.startswith("shared_"),
    "shared_only": lambda name: name == "shared_raw",
    "shared_exact": lambda name: not name.endswith("_edit"),
    "all": lambda name: True,
}


def measure(rows):
    metrics = {key: Counter() for key in ("python", "generated_python", "kern", "public", *LANES)}
    winners = Counter()
    verified = 0
    for i, line in enumerate(rows, 1):
        python, raw, public = json.loads(line)
        if unpack_dense(public) != raw:
            raise ValueError(f"Failed to restore public input in row {i}")
        metrics["python"].update(dict(zip(TOKENIZERS, python)))
        # Match the CLI's print(compile_kern(source)) for every file, including
        # the final newline, just as in examples/empleados/api.py.
        generated = compile_kern(raw) + "\n"
        metrics["generated_python"].update(dict(zip(TOKENIZERS, counts(generated))))
        metrics["kern"].update(dict(zip(TOKENIZERS, counts(raw))))
        base = counts(public)
        metrics["public"].update(dict(zip(TOKENIZERS, base)))
        proposals = list(candidates(raw))
        for name, candidate in proposals:
            if unpack_dense(candidate) != raw:
                raise ValueError(f"Failed to restore {name} in row {i}")
            verified += 1
        for lane, include in LANES.items():
            family, best = select(raw, public, ((k, v) for k, v in proposals if include(k)))
            cost = counts(best)
            if any(a > b for a, b in zip(cost, base)):
                raise ValueError(f"Regression in {lane} in row {i}")
            metrics[lane].update(dict(zip(TOKENIZERS, cost)))
            metrics[lane]["improved_programs"] += int(cost != base)
            if lane == "all":
                winners[family] += 1
        if i % 2000 == 0:
            print(i, metrics["all"], flush=True)
    return {"cases": i, "verified_candidates": verified, "totals": metrics, "winners": winners}


def aggregate(reports):
    return {
        "cases": sum(row["cases"] for row in reports),
        "verified_candidates": sum(row["verified_candidates"] for row in reports),
        "totals": {key: sum((row["totals"][key] for row in reports), Counter())
                   for key in reports[0]["totals"]},
        "winners": sum((row["winners"] for row in reports), Counter()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    reports = {}
    for split in ("valid", "train"):
        with (args.cache / f"{split}.jsonl").open() as rows:
            reports[split] = measure(rows)
        print(split, reports[split]["totals"], flush=True)
    total = aggregate(list(reports.values()))
    if (total["cases"] != 18384 or
            total["totals"]["python"] != dict(zip(TOKENIZERS, [3482433, 3495977])) or
            total["totals"]["kern"] != dict(zip(TOKENIZERS, [1696189, 1727381])) or
            total["totals"]["public"] != dict(zip(TOKENIZERS, [1572542, 1598276]))):
        raise ValueError("Counts differ from the published Dec 11 benchmark")
    table = json.dumps(phrases(), ensure_ascii=False, separators=(",", ":"))
    result = {
        "reference": "de94a9bcafb740af2807c0f2d7df4d0ca7a72ac0",
        "python": platform.python_version(),
        "tiktoken": tiktoken.__version__,
        "generated_python": "compile_kern(raw) plus one LF per file, using the reference compiler",
        "sha256": {file: hashlib.sha256((HERE / file).read_bytes()).hexdigest()
                   for file in ("dense_packing.py", "learn.py", "phrases.json", "prepare.py", "measure.py")},
        "dictionary": {
            "source": "train", "entries": len(phrases()),
            "compact_json_tokens": dict(zip(TOKENIZERS, counts(table))),
            "file_tokens": dict(zip(TOKENIZERS, counts((HERE / "phrases.json").read_text()))),
        },
        "splits": reports,
        "combined": total,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
