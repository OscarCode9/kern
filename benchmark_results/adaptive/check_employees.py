"""Check real employee requests against each selected Kern representation."""

import argparse
import ast
import json
from pathlib import Path

from adaptive import HERE, ROOT, Encoding, choose, compile_kern, compact_tree, unpack
from employees import check_http
from phrase_codec import FULL


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, help="Directory containing trained bpe-*.json files")
    parser.add_argument("--extra", type=Path, help="Directory of optional tokenizer files")
    args = parser.parse_args()
    api = (ROOT / "examples/empleados/api.py").read_text()
    editable = (ROOT / "examples/empleados/api.kern").read_text()
    if compile_kern(editable) + "\n" != api:
        raise ValueError("api.py differs from compiled api.kern")
    totals = json.loads((HERE / "results.json").read_text())["employees"]["tokens"]
    targets = {name: name for name in ("cl100k_base", "o200k_base", "o200k_harmony")}
    if args.models:
        targets["published-16k"] = "kern-16k"
        for size in (16, 32, 64, 128):
            targets[f"pilot-{size}k"] = args.models / f"bpe-{size * 1024}.json"
    if args.extra:
        for path in sorted(args.extra.glob("*.json")):
            targets[path.stem] = path
    for name, tokenizer in targets.items():
        enc = Encoding(tokenizer)
        for metric, compact, shared in (("reversible", False, True),
                                        ("local_with_compact", True, False),
                                        ("best_with_compact", True, True)):
            cost, label, text = choose(api, enc, compact=compact, shared=shared,
                                       table_size=FULL if shared else 0)
            print(name, metric, label, cost, flush=True)
            if cost != totals[name][metric]:
                raise ValueError("Reported and recomputed employee counts differ")
            expected = ast.parse(api)
            if label.startswith("compact/"):
                expected = compact_tree(expected)
            generated = compile_kern(unpack(text))
            if ast.dump(ast.parse(generated)) != ast.dump(expected):
                raise ValueError("Unexpected employee AST")
            check_http(generated)


if __name__ == "__main__":
    main()
