"""Compare lossless symbol tables on re-emitted Kern. The corpus is never executed."""
import argparse
import ast
import hashlib
import json
import sys
import warnings
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import kern_compact
import kern_compiler
import kern_transpiler
import tiktoken
from benchmark_kern_candidates import TOKENIZERS, outcome
from benchmark_kern_symbols import ALPHABET, pack as pack_original, rewrite_names
from benchmark_kern_symbols import unpack as unpack_original
from benchmark_roundtrip_local import shape

MARKER = chr(96)


def improves(before, after):
    return before != after and all(old >= new for old, new in zip(before, after))


def original_pack(source, matches, frequencies, available, counts):
    scores = []
    for name, occurrences in frequencies.items():
        if occurrences < 3 or len(name) < 3 or not name.isidentifier():
            continue
        parts = max(*counts(name), *counts(" " + name))
        score = occurrences * (parts - 1) - parts
        if score >= 2:
            scores.append((score, name))

    mapping = {}
    encoded = source
    current = counts(source)
    for _, name in sorted(scores, reverse=True)[:16]:
        if len(mapping) == len(available):
            break
        alias = available[len(mapping)]
        candidate = pack_original(source, {**mapping, name: alias}, matches)
        candidate_counts = counts(candidate)
        if improves(current, candidate_counts):
            mapping[name] = alias
            encoded = candidate
            current = candidate_counts
    return encoded, current, mapping


def gather_spans(source, matches):
    """Record identifier spans and contiguous dotted paths of two to four names."""
    spans = defaultdict(list)
    chain = []
    for match in matches:
        if match.lastgroup != "NAME":
            continue
        start, end = match.span()
        name = match.group()
        if not chain or source[chain[-1][1]:start] != ".":
            chain = []
        chain.append((start, end))
        if len(chain) > 4:
            chain.pop(0)
        spans[name].append((start, end))
        for offset in range(2, len(chain) + 1):
            beginning = chain[-offset][0]
            spans[source[beginning:end]].append((beginning, end))
    return spans


def pack_space(source, mapping, spans):
    if not mapping:
        return source
    occurrences = sorted(
        (start, -end, alias)
        for name, alias in mapping.items()
        for start, end in spans[name]
    )
    pieces = []
    last = 0
    for start, negative_end, alias in occurrences:
        if start >= last:
            pieces.extend((source[last:start], alias))
            last = -negative_end
    header = " ".join(f"{alias} {name}" for name, alias in mapping.items())
    return MARKER + header + "\n" + "".join((*pieces, source[last:]))


def unpack(source):
    if not source.startswith(MARKER):
        return source
    header, body = source[1:].split("\n", 1)
    if "=" in header:
        return unpack_original(source)
    words = header.split(" ")
    mapping = dict(zip(words[::2], words[1::2], strict=True))
    return rewrite_names(body, mapping)


def rank(spans, counts, allow_paths):
    scores = []
    for term, positions in spans.items():
        if len(positions) < 2 or len(term) < 3:
            continue
        path = "." in term
        if path and not allow_paths:
            continue
        if not all(part.isidentifier() for part in term.split(".")):
            continue
        parts = max(*counts(term), *counts(" " + term), *counts("." + term))
        score = len(positions) * (parts - 1) - parts
        if score >= 1:
            scores.append((score, term))
    return sorted(scores, reverse=True)[:20]


def search_space(source, spans, ranked, available, counts, alias_width, initial=None):
    mapping = dict(initial or {})
    encoded = pack_space(source, mapping, spans)
    current = counts(encoded)
    for _, term in ranked:
        if term in mapping:
            continue
        unused = (alias for alias in available if alias not in mapping.values())
        trials = []
        for _, alias in zip(range(alias_width), unused):
            candidate = pack_space(source, {**mapping, term: alias}, spans)
            candidate_counts = counts(candidate)
            if improves(current, candidate_counts):
                trials.append((sum(candidate_counts), candidate_counts, alias, candidate))
        if trials:
            _, current, alias, encoded = min(trials)
            mapping[term] = alias
    return encoded, current, mapping


def update(tally, raw_totals, original_totals, encoding, source):
    packed, totals, mapping = encoding
    tally["changed_from_raw"] += packed != source
    tally["symbols"] += len(mapping)
    tally["attribute_paths"] += sum("." in term for term in mapping)
    tally["beats_original"] += improves(original_totals, totals)
    for tokenizer, raw, original, after in zip(TOKENIZERS, raw_totals, original_totals, totals):
        tally[tokenizer + "_total"] += after
        tally[tokenizer + "_saved_vs_raw"] += raw - after
        tally[tokenizer + "_saved_vs_original"] += original - after
        tally[tokenizer + "_worse_vs_raw"] += after > raw
        tally[tokenizer + "_worse_vs_original"] += after > original


def roundtrip_check(source, compact, raw, variants):
    for name, (encoded, _, _) in variants.items():
        if unpack(encoded) != raw:
            raise AssertionError(f"{name} failed exact text recovery")
    tree = ast.parse(source)
    expected = shape(kern_compact.compact_tree(tree) if compact else tree)
    return outcome(raw, kern_compiler.compile_kern, expected)


def evaluate(source, compact, counts, alias_width, selected_only=False):
    raw = kern_transpiler.transpile(source, compact=compact)
    matches = list(kern_compiler._TOK.finditer(raw))
    frequencies = Counter(match.group() for match in matches if match.lastgroup == "NAME")
    available = [alias for alias in ALPHABET if alias not in frequencies]
    original = original_pack(raw, matches, frequencies, available, counts)
    spans = gather_spans(raw, matches)
    path_ranked = rank(spans, counts, allow_paths=True)
    candidates = {"original": original}
    if not selected_only:
        identifier_ranked = rank(spans, counts, allow_paths=False)
        candidates["space_header"] = search_space(raw, spans, identifier_ranked, available, counts, 1)
        candidates["contextual"] = search_space(raw, spans, identifier_ranked, available, counts, alias_width)
    candidates["attribute_paths"] = search_space(raw, spans, path_ranked, available, counts, alias_width)

    seeded = search_space(raw, spans, path_ranked, available, counts, alias_width, original[2])
    candidates["seeded"] = seeded
    choices = [
        (sum(candidate[1]), candidate[1], name, candidate)
        for name, candidate in candidates.items()
        if improves(original[1], candidate[1])
    ]
    candidates["selected"] = min(choices)[-1] if choices else original
    status = roundtrip_check(source, compact, raw, candidates)
    del candidates["seeded"]
    return raw, candidates, status


def measure(path, counts, modes, alias_width, selected_only=False):
    mode_stats = {
        mode: {
            "ast": Counter(),
            "raw_tokens_all": Counter(),
            "raw_tokens_ast_equal": Counter(),
            "variants_all": defaultdict(Counter),
            "variants_ast_equal": defaultdict(Counter),
        }
        for mode in modes
    }
    cases = 0
    digest = hashlib.sha256()
    with path.open("rb") as rows:
        for cases, row in enumerate(rows, 1):
            digest.update(row)
            source = json.loads(row)["python"]
            for mode in modes:
                try:
                    raw, variants, status = evaluate(source, mode == "compact", counts, alias_width, selected_only)
                except AssertionError as error:
                    raise AssertionError(f"{path}:{cases} ({mode}): {error}") from error
                stats = mode_stats[mode]
                stats["ast"][status] += 1
                raw_counts = counts(raw)
                stats["raw_tokens_all"].update(dict(zip(TOKENIZERS, raw_counts)))
                if status == "ast_equal":
                    stats["raw_tokens_ast_equal"].update(dict(zip(TOKENIZERS, raw_counts)))
                for name, result in variants.items():
                    update(stats["variants_all"][name], raw_counts, variants["original"][1], result, raw)
                    if status == "ast_equal":
                        update(stats["variants_ast_equal"][name], raw_counts, variants["original"][1], result, raw)
            if cases % 1000 == 0:
                print(f"{path}: {cases} pairs verified", flush=True)
    return {"cases": cases, "sha256": digest.hexdigest(), **mode_stats}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--modes", nargs="+", choices=("reversible", "compact"), default=("reversible", "compact"))
    parser.add_argument("--alias-width", type=int, default=4)
    parser.add_argument("--selected-only", action="store_true", help="skip space-header and contextual ablations")
    args = parser.parse_args()
    encodings = tuple(tiktoken.get_encoding(name) for name in TOKENIZERS)

    @lru_cache(maxsize=32768)
    def counts(code):
        return tuple(len(encoding.encode_ordinary(code)) for encoding in encodings)

    results = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", (SyntaxWarning, DeprecationWarning))
        for path in args.paths:
            results[str(path)] = measure(path, counts, args.modes, args.alias_width, args.selected_only)
            args.output.write_text(json.dumps({
                "alias_width": args.alias_width,
                "selected_only": args.selected_only,
                "results": results,
            }, indent=2) + "\n")


if __name__ == "__main__":
    main()
