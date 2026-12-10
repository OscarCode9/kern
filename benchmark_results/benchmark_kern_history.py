"""Compare Kern revisions on the intersection of their valid Python round trips."""

import argparse
import ast
import hashlib
import importlib.util
import json
import platform
import subprocess
import sys
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import tiktoken


RESULTS = Path(__file__).resolve().parent
ROOT = RESULTS.parent
EXPERIMENT = RESULTS / "optimization-2026-12-10"
TOKENIZERS = ("cl100k_base", "o200k_base")
REVISIONS = (
    ("Mar 03", "v0.2", "8be212355d1672525854f2f863ce0be92da0fb79"),
    ("Jul 23", "v0.4", "b6fe3bd3f1463c19a84274a1f8a22b856bd25db4"),
    ("Aug 01", "Public build", "db95a7507255e33991cac7ad59d4900c874898be"),
)
PATCH = EXPERIMENT / "compiler-snapshot.patch"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def materialize(path, revision, files):
    path.mkdir()
    for file in files:
        content = subprocess.check_output(["git", "show", f"{revision}:{file}"], cwd=ROOT)
        (path / file).write_bytes(content)


def load_revisions(directory):
    codecs = []
    stages = []
    for date, label, revision in REVISIONS:
        path = directory / revision[:7]
        materialize(path, revision, ("kern_transpiler.py", "kern_compiler.py"))
        codecs.append((
            load_module(f"transpiler_{revision[:7]}", path / "kern_transpiler.py").transpile,
            load_module(f"compiler_{revision[:7]}", path / "kern_compiler.py").compile_kern,
        ))
        stages.append({"date": date, "label": label, "revision": revision})

    snapshot = directory / "snapshot"
    materialize(snapshot, REVISIONS[-1][2], ("kern_transpiler.py", "kern_compiler.py", "kern_compact.py"))
    subprocess.run(["git", "apply", "--unidiff-zero", PATCH], cwd=snapshot, check=True)
    sys.path[:0] = [str(snapshot), str(EXPERIMENT), str(ROOT)]
    symbol_table = load_module("history_symbols", EXPERIMENT / "round2" / "symbols" / "benchmark_symbol_tables.py")
    codecs.append((symbol_table.kern_transpiler.transpile, symbol_table.kern_compiler.compile_kern))
    stages.append({
        "date": "Oct 05", "label": "v0.5 snapshot", "revision": REVISIONS[-1][2],
        "snapshot_patch_sha256": hashlib.sha256(PATCH.read_bytes()).hexdigest(),
    })
    return codecs, stages, symbol_table


def matching_output(codec, source, expected, shape):
    transpile, compile_kern = codec
    try:
        encoded = transpile(source)
        tree = ast.parse(compile_kern(encoded))
        compile(tree, "<decoded>", "exec")
    except (SyntaxError, ValueError, TypeError, AttributeError, IndexError, KeyError, RecursionError):
        return None
    return encoded if shape(tree) == expected else None


def measure(paths, codecs, stages, symbol_table, counts):
    inputs = []
    matched = [0] * len(codecs)
    python_tokens = Counter()
    totals = [Counter() for _ in range(len(codecs) + 1)]
    for path in paths:
        digest = hashlib.sha256()
        common = seen = 0
        with path.open("rb") as rows:
            for seen, line in enumerate(rows, 1):
                digest.update(line)
                source = json.loads(line)["python"]
                expected = symbol_table.shape(ast.parse(source))
                candidates = [matching_output(codec, source, expected, symbol_table.shape) for codec in codecs]
                for index, output in enumerate(candidates):
                    if output is not None:
                        matched[index] += 1
                if all(output is not None for output in candidates):
                    common += 1
                    python_tokens.update(dict(zip(TOKENIZERS, counts(source), strict=True)))
                    raw, variants, status = symbol_table.evaluate(source, False, counts, alias_width=4)
                    if status != "ast_equal" or raw != candidates[-1]:
                        raise ValueError("Symbol-table input differs from the matched October output")
                    candidates.append(variants["selected"][0])
                    for total, output in zip(totals, candidates, strict=True):
                        total.update(dict(zip(TOKENIZERS, counts(output), strict=True)))
                if seen % 1000 == 0:
                    print(f"{path}: {seen} input programs, {common} match all revisions", flush=True)
        inputs.append({"path": str(path), "sha256": digest.hexdigest(), "input_cases": seen, "common_cases": common})

    stages.append({"date": "Dec 10", "label": "Symbol table", "prototype": True, "based_on": "v0.5 snapshot"})
    matched.append(matched[-1])
    for stage, total, matches in zip(stages, totals, matched, strict=True):
        stage["ast_matches_on_all_inputs"] = matches
        stage["tokens_on_common_cases"] = dict(total)
    return inputs, dict(python_tokens)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=RESULTS / "kern-token-savings-history.json")
    args = parser.parse_args()
    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]

    @lru_cache(maxsize=32768)
    def counts(text):
        return tuple(len(encoding.encode_ordinary(text)) for encoding in encodings)

    with TemporaryDirectory(prefix="kern-history-") as temp, warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        codecs, stages, symbols = load_revisions(Path(temp))
        inputs, python_tokens = measure(args.inputs, codecs, stages, symbols, counts)
    report = {
        "year": 2026,
        "python_version": platform.python_version(),
        "tiktoken_version": tiktoken.__version__,
        "protocol": "A program contributes to every total only when all four Kern revisions reconstruct the same normalized Python AST and the decoded code compiles. The Python reference is the verbatim source field, including comments and docstrings. Corpus code is never executed. December packs the October output and counts the entire header; its decoder must recover the original Kern text exactly on each selected program.",
        "inputs": inputs,
        "input_cases": sum(row["input_cases"] for row in inputs),
        "common_cases": sum(row["common_cases"] for row in inputs),
        "python_original_tokens_on_common_cases": python_tokens,
        "stages": stages,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
