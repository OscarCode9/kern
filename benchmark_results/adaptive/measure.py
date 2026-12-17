"""Measure target-specific selection, plus a separate native-ID experiment."""

import argparse
import json
import platform
import warnings
from collections import Counter
from pathlib import Path

import tiktoken

from adaptive import Encoding, NATIVE, ROOT, compile_kern, options
from minimum import MinimumBPE
import phrase_codec
from train import SIZES, external, raw_forms, sha


HERE = Path(__file__).resolve().parent


def benchmark(pairs, encodings, native, *, shared=False, python_file=None):
    totals = {name: Counter() for name in encodings}
    trials = i = 0
    for i, (original, raw, compact) in enumerate(pairs, 1):
        python = python_file if python_file is not None else compile_kern(raw) + "\n"
        texts = {}
        for profile, body in (("standard", raw), ("compact", compact)):
            for label, text in options(body, shared=shared, table_size=phrase_codec.FULL):
                texts.setdefault(text, (profile, label))
        trials += len(texts)
        for name, enc in encodings.items():
            sizes = {text: enc.count(text) for text in texts}
            best = min(sizes, key=sizes.get)
            strict = min(cost for text, cost in sizes.items() if texts[text][0] == "standard")
            local = min(cost for text, cost in sizes.items()
                        if not texts[text][1].startswith(("shared_", "table_")))
            previous = min(cost for text, cost in sizes.items() if not texts[text][1].startswith("table_"))
            table_only = min(cost for text, cost in sizes.items() if not texts[text][1].startswith("shared_"))
            baseline = enc.count(python)
            result = totals[name]
            result.update({
                "original_python": enc.count(original), "python": baseline,
                "standard": sizes[raw], "compact": sizes[compact],
                "reversible": strict, "local_with_compact": local, "best_with_compact": sizes[best],
                "without_dec17_table": table_only,
                "without_new_table": previous, "table_wins": int(sizes[best] < previous),
                "wins_vs_standard": int(sizes[best] < sizes[raw]),
                "losses_vs_standard": int(sizes[best] > sizes[raw]),
                "larger_than_python": int(sizes[best] > baseline),
            })
            if name in native:
                # Hold the selected text fixed to isolate the effect of segmentation.
                minimum = native[name]
                count = minimum.count(best)
                python_count = minimum.count(python)
                if count > sizes[best] or python_count > baseline:
                    raise ValueError("Minimum length exceeded original BPE length")
                result["minimum_ids_for_selected_text"] += count
                result["minimum_ids_for_python"] += python_count
                # Also re-select from all local proposals using the new cost.
                result["minimum_ids_best_local"] += min(
                    count if text == best else minimum.count(text)
                    for text, (_, label) in texts.items() if not label.startswith(("table_", "shared_"))
                )
        if i % 500 == 0:
            print(i, "programs checked", flush=True)
    return {"cases": i, "distinct_candidates": trials, "allow_dec17_table": shared, "tokens": totals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--extra", type=Path, help="Directory of optional model tokenizer JSON files")
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    manifest = json.loads((args.cache / "manifest.json").read_text())
    held = args.cache / "held_out.jsonl"
    if sha(held.read_bytes()) != manifest["hashes"]["held_out"]:
        raise ValueError("Holdout hash mismatch")
    native = {"published-16k": NATIVE}
    for size in SIZES:
        path = args.cache / f"bpe-{size}.json"
        if sha(path.read_bytes()) != manifest["vocabularies"][str(size)]:
            raise ValueError("Vocabulary hash mismatch")
        native[f"pilot-{size//1024}k"] = path
    files = dict(native)
    if args.extra:
        for path in sorted(args.extra.glob("*.json")):
            if path.stem in files or path.stem in ("o200k_base", "o200k_harmony", "cl100k_base"):
                raise ValueError(f"Duplicate tokenizer label: {path.stem}")
            files[path.stem] = path
    encodings = {name: Encoding(name) for name in ("cl100k_base", "o200k_base", "o200k_harmony")}
    encodings.update({k: Encoding(path) for k, path in files.items()})
    minimum = {k: MinimumBPE(path) for k, path in native.items()}
    report = {
        "training": manifest,
        "phrase_table_sha256": phrase_codec.DIGEST,
        "phrase_table_tokens": {name: enc.count((HERE / "phrases.json").read_text())
                                for name, enc in encodings.items()},
        "tokenizer_hashes": {k: sha(path.read_bytes()) for k, path in files.items()},
        "tiktoken": tiktoken.__version__, "python": platform.python_version(),
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (DeprecationWarning, SyntaxWarning))
        api = (ROOT / "examples/empleados/api.py").read_text()
        raw, compact = raw_forms(api)
        editable = (ROOT / "examples/empleados/api.kern").read_text()
        if compile_kern(editable) + "\n" != api:
            raise ValueError("Regenerate api.py from api.kern before measuring")
        report["employees"] = benchmark([(api, raw, compact)], encodings, minimum, shared=True, python_file=api)
        report["external"] = benchmark(((s, *raw_forms(s)) for s in external(args.data)),
                                       encodings, minimum, shared=True)
        print("External results", report["external"]["tokens"]["pilot-128k"])
        # The Dec 17 dictionary used the historical split. Never apply it to
        # this repository-level holdout, which overlaps its training data.
        with held.open() as lines:
            report["repositories"] = benchmark(map(json.loads, lines), encodings, minimum)
    if report["external"]["cases"] != 538 or report["repositories"]["cases"] != manifest["counts"]["held_out"]:
        raise ValueError("Unexpected denominator")
    for part in ("employees", "external", "repositories"):
        data = report[part]["tokens"]
        if data["o200k_base"] != data["o200k_harmony"]:
            raise ValueError("Ordinary o200k token counts changed")
        print(part, data["o200k_base"], data["pilot-128k"])
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
