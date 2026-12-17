"""Compare o200k table prefixes with no shared dictionary on identical inputs."""

import argparse
import json
import warnings
from collections import Counter
from itertools import islice
from pathlib import Path

from adaptive import HERE, ROOT, Encoding, options, unpack
from phrase_codec import FULL, SIZES, encode, vocabulary
from train import external, raw_forms, sha


def costs(pairs, enc):
    totals = Counter()
    for raw, compact in pairs:
        messages = {msg: body for body in (raw, compact) for _, msg in options(body)}
        local = min(map(enc.count, messages))
        totals[0] += local
        for size in SIZES[1:]:
            best = local
            for msg, original in messages.items():
                candidate = encode(msg, size)
                if candidate:
                    if unpack(candidate) != original:
                        raise ValueError("Table prefix did not recover Kern")
                    best = min(best, enc.count(candidate))
            totals[size] += best
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, default=HERE / "table_cost.json")
    args = parser.parse_args()
    enc = Encoding("o200k_base")
    report = json.loads((HERE / "results.json").read_text())
    held = args.cache / "held_out.jsonl"
    if sha(held.read_bytes()) != report["training"]["hashes"]["held_out"]:
        raise ValueError("Holdout hash mismatch")
    data = {"table_tokens": {0: 0}}
    for size in SIZES[1:]:
        table = dict(islice(vocabulary().items(), size))
        text = json.dumps(table, ensure_ascii=False, separators=(",", ":")) + "\n"
        data["table_tokens"][size] = enc.count(text)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (DeprecationWarning, SyntaxWarning))
        data["employees"] = costs([raw_forms((ROOT / "examples/empleados/api.py").read_text())], enc)
        data["external"] = costs((raw_forms(src) for src in external(args.data)), enc)
        with held.open() as rows:
            data["repositories"] = costs((json.loads(line)[1:] for line in rows), enc)
    for group in ("employees", "external", "repositories"):
        totals = data[group]
        reference = report[group]["tokens"]["o200k_base"]
        if totals[0] != reference["local_with_compact"] or totals[FULL] != reference["without_dec17_table"]:
            raise ValueError("Costs differ from the full comparison")
        print(group, totals)
    args.output.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
