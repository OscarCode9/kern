"""Audit local Python/Kern pairs without downloading or executing corpus code."""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import warnings
from pathlib import Path

from kern_compact import compact_tree
from kern_compiler import compile_kern
from kern_transpiler import transpile


class Normalize(ast.NodeTransformer):
    def visit_Expr(self, node):
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return None
        return self.generic_visit(node)


def shape(tree):
    return ast.dump(Normalize().visit(tree), include_attributes=False)


def evaluate(source, emitter, compact, expected, encodings):
    encoded = emitter(source, compact=compact)
    tokens = {name: len(enc.encode(encoded)) for name, enc in encodings.items()}
    try:
        rebuilt = ast.parse(compile_kern(encoded))
    except (SyntaxError, ValueError):
        return "parse_failed", tokens
    return ("ast_equal" if shape(rebuilt) == expected else "ast_different"), tokens


def audit(paths, baseline_path=None):
    import tiktoken

    emitters = {"current": transpile}
    if baseline_path:
        spec = importlib.util.spec_from_file_location("kern_baseline", baseline_path)
        baseline = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(baseline)
        emitters = {"baseline": baseline.transpile, **emitters}
    encodings = {name: tiktoken.get_encoding(name) for name in ("cl100k_base", "o200k_base")}
    totals = {
        label: {
            mode: {
                "cases": 0, "ast_equal": 0, "ast_different": 0,
                "parse_failed": 0, "transform_failed": 0,
                "tokens": {name: 0 for name in encodings},
            }
            for mode in ("reversible", "compact")
        }
        for label in emitters
    }
    changes = {mode: {"fixed": [], "regressed": []} for mode in ("reversible", "compact")}
    source_tokens = {name: 0 for name in encodings}
    corpus = []
    for path in paths:
        digest = hashlib.sha256()
        count = 0
        with path.open("rb") as rows:
            for line in rows:
                digest.update(line)
                row = json.loads(line)
                source = row["python"]
                count += 1
                for name, enc in encodings.items():
                    source_tokens[name] += len(enc.encode(source))
                for mode in ("reversible", "compact"):
                    compact = mode == "compact"
                    tree = ast.parse(source)
                    if compact:
                        tree = compact_tree(tree)
                    expected = shape(tree)
                    outcomes = {}
                    for label, emitter in emitters.items():
                        summary = totals[label][mode]
                        summary["cases"] += 1
                        try:
                            outcome, tokens = evaluate(source, emitter, compact, expected, encodings)
                        except Exception:
                            outcome, tokens = "transform_failed", {}
                        summary[outcome] += 1
                        for name, n in tokens.items():
                            summary["tokens"][name] += n
                        outcomes[label] = outcome
                    if "baseline" in outcomes:
                        old, new = outcomes["baseline"], outcomes["current"]
                        case_id = row.get("id", row.get("task_id", f"{path}:{count}"))
                        if old != "ast_equal" and new == "ast_equal":
                            changes[mode]["fixed"].append(case_id)
                        elif old == "ast_equal" and new != "ast_equal":
                            changes[mode]["regressed"].append(case_id)
        corpus.append({"path": str(path), "sha256": digest.hexdigest(), "cases": count})
    return {
        "protocol": "Local pairs; normalized AST preservation, no corpus execution. Compact mode compares against compact_tree. Token counts cover all successfully emitted cases, including correctness failures.",
        "corpus": corpus,
        "source_tokens": source_tokens,
        "transpiler_sha256": hashlib.sha256(Path(__file__).with_name("kern_transpiler.py").read_bytes()).hexdigest(),
        "baseline_sha256": hashlib.sha256(baseline_path.read_bytes()).hexdigest() if baseline_path else None,
        "results": totals,
        "changes": changes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairs", nargs="+", type=Path)
    parser.add_argument("--baseline-transpiler", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        report = audit(args.pairs, args.baseline_transpiler)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["results"], indent=2))
    print(json.dumps({mode: {k: len(v) for k, v in values.items()} for mode, values in report["changes"].items()}, indent=2))


if __name__ == "__main__":
    main()
