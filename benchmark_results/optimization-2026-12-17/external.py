"""Cross-check the frozen codec on independent HumanEval and MBPP examples."""

import argparse
import ast
import hashlib
import json
import warnings
from collections import defaultdict
from pathlib import Path

from dense_packing import counts, pack_dense, unpack_dense
from measure import HERE, aggregate, measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--data", type=Path, default=HERE.parents[1] / "data/finetune_v1")
    parser.add_argument("--output", type=Path, default=HERE / "external.json")
    args = parser.parse_args()
    from kern_transpiler import transpile
    from kern_compiler import compile_kern
    from benchmark_roundtrip_local import shape

    historical = set()
    for split in ("train", "valid"):
        with (args.cache / f"{split}.jsonl").open() as rows:
            historical.update(json.loads(line)[1] for line in rows)
    groups = defaultdict(list)
    excluded = defaultdict(int)
    inputs = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for split in ("valid", "train"):
            path = args.data / split / "pairs.jsonl"
            inputs[split] = hashlib.sha256(path.read_bytes()).hexdigest()
            with path.open() as rows:
                for line in rows:
                    row = json.loads(line)
                    source = row["python"]
                    expected = shape(ast.parse(source))
                    try:
                        raw = transpile(source)
                        base = transpile(source, packed=True)
                        tree = ast.parse(compile_kern(base))
                        compile(tree, "<public>", "exec")
                    except (SyntaxError, ValueError, TypeError, IndexError, KeyError, AttributeError):
                        excluded["public_error"] += 1
                        continue
                    if shape(tree) != expected:
                        excluded["public_ast_mismatch"] += 1
                        continue
                    if raw in historical:
                        excluded["overlap"] += 1
                        continue
                    encoded = pack_dense(raw)
                    restored = unpack_dense(encoded)
                    if restored != raw:
                        raise ValueError("Dense round trip failed")
                    tree = ast.parse(compile_kern(restored))
                    compile(tree, "<dense>", "exec")
                    if shape(tree) != expected:
                        raise ValueError("Dense AST mismatch")
                    groups[row["dataset"]].append(json.dumps([counts(source), raw, base]))
    metrics = {name: measure(rows) for name, rows in groups.items()}
    result = {
        "input_sha256": inputs,
        "excluded": dict(excluded),
        "datasets": metrics,
        "combined": aggregate(list(metrics.values())),
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["excluded"], result["combined"])


if __name__ == "__main__":
    main()
