"""Compare normalized ASTs using both a trusted baseline and current compiler."""

import argparse
import ast
import importlib.util
import json
import platform
import warnings
from collections import Counter
from pathlib import Path

from adaptive import HERE, ROOT, compile_kern, compact_tree, shape, transpile
from kern_packing import pack_kern, unpack_kern
from train import sha


def load(path):
    spec = importlib.util.spec_from_file_location("reference_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(source, expected, compact, emit, rebuild, *, packed=False):
    try:
        text = emit(source, compact=compact)
        if packed:
            message = pack_kern(text)
            if unpack_kern(message) != text:
                return "unpack_mismatch"
            text = message
        tree = ast.parse(rebuild(text))
        compile(tree, "<roundtrip>", "exec")
        return "match" if expected == shape(tree) else "different"
    except (SyntaxError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        return "failed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="Directory with a trusted reference compiler")
    parser.add_argument("--packed", action="store_true", help="Also verify the current public packed format")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output is None:
        args.output = HERE / ("roundtrip.json" if args.packed else "audit.json")
    old = load(args.reference / "kern_transpiler.py").transpile
    rebuild = load(args.reference / "kern_compiler.py").compile_kern
    report = {
        "compiler_sha256": {tag: {f: sha((base / f).read_bytes())
                                 for f in ("kern_transpiler.py", "kern_compiler.py", "kern_compact.py")}
                            for tag, base in (("baseline", args.reference), ("current", ROOT))},
        "input_sha256": {},
    }
    if args.packed:
        import tiktoken
        report["python"] = platform.python_version()
        report["tiktoken"] = tiktoken.__version__
        report["compiler_sha256"]["current"]["kern_packing.py"] = sha((ROOT / "kern_packing.py").read_bytes())
    if report["compiler_sha256"]["baseline"]["kern_compact.py"] != report["compiler_sha256"]["current"]["kern_compact.py"]:
        raise ValueError("This comparison requires a common compact transformation")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for group in ("finetune_v1", "finetune_csn20k_v2", "root"):
            results = {mode: {"baseline": Counter(), "current": Counter(), "fixed": 0, "regressed": 0}
                       for mode in ("standard", "compact")}
            if args.packed:
                for metrics in results.values():
                    metrics["packed"] = Counter()
            if group == "root":
                paths = sorted(ROOT.glob("*.py"))
            else:
                paths = [args.data / group / split / "pairs.jsonl" for split in ("valid", "train")]
            for path in paths:
                key = path.name if group == "root" else str(path.relative_to(args.data))
                report["input_sha256"][key] = sha(path.read_bytes())
                with path.open() as rows:
                    sources = [rows.read()] if group == "root" else (json.loads(row)["python"] for row in rows)
                    for source in sources:
                        for mode, metrics in results.items():
                            compact = mode == "compact"
                            tree = ast.parse(source)
                            expected = shape(compact_tree(tree) if compact else tree)
                            before = check(source, expected, compact, old, rebuild)
                            after = check(source, expected, compact, transpile, compile_kern)
                            metrics["baseline"][before] += 1
                            metrics["current"][after] += 1
                            if args.packed:
                                packed = check(source, expected, compact, transpile, compile_kern, packed=True)
                                metrics["packed"][packed] += 1
                            metrics["fixed"] += before != "match" and after == "match"
                            metrics["regressed"] += before == "match" and after != "match"
            print(group, results, flush=True)
            report[group] = results
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if args.packed:
        for group in ("finetune_v1", "finetune_csn20k_v2", "root"):
            for mode, counts in report[group].items():
                for key in ("current", "packed"):
                    if counts[key]["match"] != sum(counts["baseline"].values()):
                        raise SystemExit(f"Round-trip mismatch in {group} {mode} {key}")


if __name__ == "__main__":
    main()
