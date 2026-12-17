"""Reconstruct the historical intersection. Keep the local cache outside git."""

import argparse
import ast
import hashlib
import json
import os
import sys
import warnings
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import tiktoken


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=("valid", "train"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("--repo", type=Path, default=HERE.parents[1])
    parser.add_argument("--data", type=Path, default=HERE.parents[1] / "data/finetune_csn20k_v2")
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path[:0] = [str(repo), str(repo / "benchmark_results")]
    import benchmark_kern_history as history

    published = json.loads((repo / "benchmark_results/kern-token-savings-history.json").read_text())
    for name, digest in published["stages"][-1]["code_sha256"].items():
        if hashlib.sha256((repo / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} differs from the reference version")
    path = args.data / args.split / "pairs.jsonl"
    reference = next(row for row in published["inputs"] if f"/{args.split}/" in row["path"])
    if hashlib.sha256(path.read_bytes()).hexdigest() != reference["sha256"]:
        raise ValueError(f"Unexpected corpus digest for {args.split}")
    encodings = [tiktoken.get_encoding(name) for name in history.TOKENIZERS]
    os.umask(0o077)
    args.cache.mkdir(parents=True, exist_ok=True)
    dest = args.cache / f"{args.split}.jsonl"
    with TemporaryDirectory() as temp, warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        with patch.dict(sys.modules), patch.object(sys, "path", sys.path.copy()):
            codecs, _, repeats = history.load_revisions(Path(temp))
        from kern_transpiler import transpile
        from kern_compiler import compile_kern
        from kern_packing import unpack_kern

        shape = repeats.symbols.shape
        integrated = (partial(transpile, packed=True), compile_kern)
        common = 0
        with path.open() as rows, dest.with_suffix(".tmp").open("w") as out:
            for i, line in enumerate(rows, 1):
                source = json.loads(line)["python"]
                expected = shape(ast.parse(source))
                if all(history.matching_output(codec, source, expected, shape) is not None
                       for codec in codecs):
                    raw = transpile(source)
                    baseline = history.matching_output(integrated, source, expected, shape)
                    if baseline is None or unpack_kern(baseline) != raw:
                        raise ValueError(f"Public codec failed at {args.split} row {i}")
                    python = [len(enc.encode_ordinary(source)) for enc in encodings]
                    out.write(json.dumps([python, raw, baseline]) + "\n")
                    common += 1
                if i % 1000 == 0:
                    print(args.split, i, common, flush=True)
        if i != reference["input_cases"] or common != reference["common_cases"]:
            raise ValueError("Historical intersection changed")
        dest.with_suffix(".tmp").replace(dest)


if __name__ == "__main__":
    main()
