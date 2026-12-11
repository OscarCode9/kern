"""Compare Kern revisions on the intersection of their valid Python round trips."""

import argparse
import ast
import hashlib
import importlib
import importlib.util
import json
import platform
import subprocess
import sys
import warnings
from collections import Counter
from functools import lru_cache, partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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
    sys.path[:0] = [
        str(snapshot), str(EXPERIMENT), str(EXPERIMENT / "round2" / "symbols"),
        str(RESULTS / "optimization-2026-12-11"), str(ROOT),
    ]
    # Load the symbol selector against the reconstructed compiler first.
    symbols = importlib.import_module("benchmark_symbol_tables")
    repeats = importlib.import_module("benchmark_repeats")
    codecs.append((symbols.kern_transpiler.transpile, symbols.kern_compiler.compile_kern))
    stages.append({
        "date": "Oct 05", "label": "v0.5 snapshot", "revision": REVISIONS[-1][2],
        "snapshot_patch_sha256": hashlib.sha256(PATCH.read_bytes()).hexdigest(),
    })
    return codecs, stages, repeats


def matching_output(codec, source, expected, shape):
    transpile, compile_kern = codec
    try:
        encoded = transpile(source)
        tree = ast.parse(compile_kern(encoded))
        compile(tree, "<decoded>", "exec")
    except (SyntaxError, ValueError, TypeError, AttributeError, IndexError, KeyError, RecursionError):
        return None
    return encoded if shape(tree) == expected else None


def measure(paths, codecs, stages, repeats, integrated_codec, counts):
    shape = repeats.symbols.shape
    inputs = []
    matched = [0] * len(codecs)
    python_tokens = Counter()
    totals = [Counter() for _ in range(len(codecs) + 3)]
    integrated_matches = 0
    verified_prototypes = 0
    for path in paths:
        digest = hashlib.sha256()
        common = seen = 0
        with path.open("rb") as rows:
            for seen, line in enumerate(rows, 1):
                digest.update(line)
                source = json.loads(line)["python"]
                expected = shape(ast.parse(source))
                candidates = [matching_output(codec, source, expected, shape) for codec in codecs]
                for index, output in enumerate(candidates):
                    if output is not None:
                        matched[index] += 1
                if candidates[-1] is not None:
                    status, versions = repeats.candidates_for(source, counts)
                    if status != "ast_equal" or versions["kern"] != candidates[-1]:
                        raise ValueError("Prototype input differs from the matched October output")
                    candidates.extend((versions["previous"], versions["selected"]))
                    verified_prototypes += 1
                packed = matching_output(integrated_codec, source, expected, shape)
                integrated_matches += packed is not None
                if all(output is not None for output in candidates):
                    if packed is None:
                        raise ValueError("Integrated packed mode failed on a historical common case")
                    candidates.append(packed)
                    common += 1
                    python_tokens.update(dict(zip(TOKENIZERS, counts(source), strict=True)))
                    for total, output in zip(totals, candidates, strict=True):
                        total.update(dict(zip(TOKENIZERS, counts(output), strict=True)))
                if seen % 1000 == 0:
                    print(f"{path}: {seen} input programs, {common} match all revisions", flush=True)
        inputs.append({"path": str(path), "sha256": digest.hexdigest(), "input_cases": seen, "common_cases": common})

    stages.append({"date": "Dec 10", "label": "Symbol table", "prototype": True, "based_on": "v0.5 snapshot"})
    stages.append({"date": "Dec 11", "label": "Repeat packing", "prototype": True, "based_on": "v0.5 snapshot and symbol table"})
    stages.append({
        "date": "Dec 11", "label": "Packed mode", "based_on": "public compiler",
        "code_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                        for name in ("kern_compiler.py", "kern_transpiler.py", "kern_packing.py")},
    })
    matched.extend((verified_prototypes, verified_prototypes, integrated_matches))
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
        # Historical snapshots use the same module names as the installed toolchain.
        # Keep their module references for measurement, then restore normal imports.
        with patch.dict(sys.modules), patch.object(sys, "path", sys.path.copy()):
            codecs, stages, repeats = load_revisions(Path(temp))
        sys.path.insert(0, str(ROOT))
        from kern_transpiler import transpile
        from kern_compiler import compile_kern

        integrated = (partial(transpile, packed=True), compile_kern)
        inputs, python_tokens = measure(args.inputs, codecs, stages, repeats, integrated, counts)
    report = {
        "year": 2026,
        "python_version": platform.python_version(),
        "tiktoken_version": tiktoken.__version__,
        "protocol": "A program contributes to every total only when all four Kern revisions reconstruct the same normalized Python AST and the decoded code compiles. The Python reference is the verbatim source field, including comments and docstrings. Corpus code is never executed. Both December prototypes pack the October output. Counts include all headers and references. Each selected prototype encoding must recover the exact October Kern text. The integrated row calls the public transpile(packed=True) and compile_kern() on the same common programs.",
        "inputs": inputs,
        "input_cases": sum(row["input_cases"] for row in inputs),
        "common_cases": sum(row["common_cases"] for row in inputs),
        "python_original_tokens_on_common_cases": python_tokens,
        "stages": stages,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
