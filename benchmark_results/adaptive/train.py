"""Train comparable byte BPEs without including the evaluation repositories."""

import argparse
import ast
import hashlib
import json
import os
import platform
import warnings
from collections import Counter
from pathlib import Path

import tokenizers
from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers

from adaptive import validated
from benchmark_roundtrip_local import shape


ROOT = Path(__file__).resolve().parents[2]
SIZES = (16384, 32768, 65536, 131072)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def external(data):
    report = ROOT / "benchmark_results/optimization-2026-12-17/external.json"
    hashes = json.loads(report.read_text())["input_sha256"]
    for split, digest in hashes.items():
        path = data / "finetune_v1" / split / "pairs.jsonl"
        if sha(path.read_bytes()) != digest:
            raise ValueError(f"Unexpected evaluation input in {split}")
        with path.open() as rows:
            for row in rows:
                yield json.loads(row)["python"]


def holdout(repo):
    return int(sha(repo.encode()), 16) % 10 == 0


def key(source):
    return sha(shape(ast.parse(source)).encode())


def raw_forms(source):
    """Reject code unless both encodings compile to the intended normalized AST."""
    return [validated(source, False), validated(source, True)]


def prepare(data, cache):
    path = data / "finetune_csn20k_v2/train/pairs.jsonl"
    digest = sha(path.read_bytes())
    if digest != "94e7ae809a51adb97ef862be1d35048fe1bd3415251ef45d19ddcb6d11542459":
        raise ValueError("Unexpected CodeSearchNet input")
    fixed = [*external(data), (ROOT / "examples/empleados/api.py").read_text()]
    blocked = {key(src) for src in fixed}
    seen = {validated(src, True) for src in fixed}
    with path.open() as rows:
        # Give sources from held-out repositories priority in deduplication.
        records = [json.loads(line) for line in rows]
    records.sort(key=lambda r: not holdout(r["repo"]))
    stats = Counter()
    repositories = {part: set() for part in ("train", "held_out")}
    with (cache / "train.jsonl").open("w") as train, (cache / "held_out.jsonl").open("w") as test:
        for record in records:
            repo, source = record["repo"], record["python"]
            split = "held_out" if holdout(repo) else "train"
            stats["input"] += 1
            fingerprint = key(source)
            if fingerprint in blocked:
                stats["excluded_ast"] += 1
                continue
            try:
                raw, compact = raw_forms(source)
            except (SyntaxError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
                stats["invalid"] += 1
                continue
            if compact in seen:
                stats["duplicate_compact"] += 1
                continue
            seen.add(compact)
            blocked.add(fingerprint)
            repositories[split].add(repo)
            stats[split] += 1
            if split == "train":
                train.write(json.dumps(compact) + "\n")
            else:
                test.write(json.dumps([source, raw, compact]) + "\n")
    if repositories["train"] & repositories["held_out"]:
        raise ValueError("Overlapping repositories")
    return {
        "source_sha256": digest,
        "counts": stats,
        "repositories": {k: len(v) for k, v in repositories.items()},
        "python": platform.python_version(),
        "tokenizers": tokenizers.__version__,
        "hashes": {k: sha((cache / (k + ".jsonl")).read_bytes()) for k in repositories},
    }


def fit(cache, size):
    tok = Tokenizer(models.BPE(byte_fallback=True))
    tok.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False, use_regex=False)
    tok.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=size, min_frequency=2, show_progress=False, max_token_length=64,
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )
    with (cache / "train.jsonl").open() as rows:
        tok.train_from_iterator((json.loads(line) for line in rows), trainer=trainer)
    if tok.get_vocab_size() != size:
        raise ValueError(f"Requested {size}, got {tok.get_vocab_size()}")
    path = cache / f"bpe-{size}.json"
    tok.save(str(path))
    return sha(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    os.umask(0o077)
    args.cache.mkdir(exist_ok=True, parents=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        report = prepare(args.data, args.cache)
    print(report)
    report["vocabularies"] = {}
    for size in SIZES:
        digest = fit(args.cache, size)
        report["vocabularies"][str(size)] = digest
        print(size, digest)
    (args.cache / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
