"""Choose reversible Kern representations for a named tokenizer, per file."""

import argparse
import ast
import json
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NATIVE = ROOT / "benchmark_results/native-tokenizer/kern-16k-tokenizer.json"
sys.path[:0] = [str(ROOT), str(HERE.parent / "optimization-2026-12-17")]

import dense_packing as dense
import phrase_codec
from benchmark_roundtrip_local import shape
from kern_compact import compact_tree
from kern_compiler import compile_kern
from kern_packing import pack_kern
from kern_transpiler import transpile


class Encoding:
    """Count plain code without conversation wrappers or automatic special tokens."""

    def __init__(self, name):
        self.name = str(name)
        if self.name in ("o200k_base", "cl100k_base", "o200k_harmony"):
            import tiktoken
            enc = tiktoken.get_encoding(self.name)
            self.encode = enc.encode_ordinary
            self.decode = enc.decode
        else:
            from tokenizers import Tokenizer
            path = NATIVE if self.name == "kern-16k" else Path(name)
            tok = Tokenizer.from_file(str(path))
            tok.no_truncation()
            tok.no_padding()
            self.encode = lambda text: tok.encode(text, add_special_tokens=False).ids
            self.decode = lambda ids: tok.decode(ids, skip_special_tokens=False)

    def count(self, text):
        ids = self.encode(text)
        if self.decode(ids) != text:
            raise ValueError(f"{self.name} failed to recover the encoded text")
        return len(ids)


def unpack(message):
    return dense.unpack_dense(phrase_codec.expand(message, dense.DEFAULT_MAX_PACKED_CHARS))


def _base_options(raw, shared):
    """Yield only candidates whose public or experimental decoder recovers raw."""
    seen = set()
    for name, text in (("plain", raw), ("packed", pack_kern(raw))):
        if text not in seen and dense.unpack_dense(text) == raw:
            seen.add(text)
            yield name, text
    for name, text in dense.candidates(raw, shared=shared):
        if text not in seen and dense.unpack_dense(text) == raw:
            seen.add(text)
            yield name, text


def options(raw, shared=False, table_size=0):
    """Apply at most one shared dictionary to a local representation."""
    for name, message in _base_options(raw, shared):
        yield name, message
        if table_size and not name.startswith("shared_"):
            encoded = phrase_codec.encode(message, table_size)
            if encoded and unpack(encoded) == raw:
                yield "table_" + name, encoded


def validated(source, compact):
    text = transpile(source, compact=compact)
    tree = ast.parse(source)
    original = compact_tree(tree) if compact else tree
    restored = ast.parse(compile_kern(text))
    compile(restored, "<restored>", "exec")
    if shape(restored) != shape(original):
        raise ValueError("Decoded Python differs from the expected normalized AST")
    return text


def choose(source, encoding, *, compact=False, shared=False, table_size=0):
    """Return (cost, label, text). Only allow local renaming with explicit opt-in."""
    raw = validated(source, False)
    alternatives = [("standard", raw)]
    if compact:
        try:
            shorter = validated(source, True)
        except (SyntaxError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            shorter = None
        if shorter and shorter != raw:
            alternatives.append(("compact", shorter))
    best = None
    for profile, text in alternatives:
        for label, message in options(text, shared=shared, table_size=table_size):
            try:
                cost = encoding.count(message)
            except ValueError:
                # Normalizing tokenizers can discard e.g. indentation or Unicode.
                continue
            if best is None or cost < best[0]:
                best = cost, f"{profile}/{label}", message
    if best is None:
        raise ValueError("The tokenizer changed every proposed representation")
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="Python source, or Kern with --decode")
    parser.add_argument("--tokenizer", default="o200k_base",
                        help="o200k_base, o200k_harmony, cl100k_base, kern-16k, or tokenizer.json path")
    parser.add_argument("--shared", action="store_true", help="Allow the Dec 17 dictionary")
    parser.add_argument("--table-size", type=int, choices=phrase_codec.SIZES, default=0,
                        help="Use up to this many entries from the o200k phrase table")
    parser.add_argument("--compact", action="store_true", help="Allow compact AST transformations")
    parser.add_argument("--native-ids", action="store_true",
                        help="Read or write minimum-length ID arrays for a native byte BPE")
    parser.add_argument("--decode", action="store_true", help="Recover Python from a Kern message")
    args = parser.parse_args()
    if args.native_ids:
        from minimum import MinimumBPE
        if args.tokenizer in ("o200k_base", "cl100k_base", "o200k_harmony"):
            parser.error("--native-ids requires --tokenizer kern-16k or a native tokenizer.json")
        encoding = MinimumBPE(NATIVE if args.tokenizer == "kern-16k" else args.tokenizer)
    elif not args.decode:
        encoding = Encoding(args.tokenizer)
    text = (args.source.read_bytes() if args.source else sys.stdin.buffer.read()).decode()
    if args.decode:
        if args.native_ids:
            text = encoding.decode(json.loads(text))
        result = compile_kern(unpack(text)) + "\n"
    else:
        cost, label, result = choose(text, encoding,
                                     compact=args.compact, shared=args.shared, table_size=args.table_size)
        if args.native_ids:
            result = json.dumps(encoding.encode(result), separators=(",", ":"))
        unit = "native IDs" if args.native_ids else "tokens"
        print(f"{label}  {cost} {unit}", file=sys.stderr)
    sys.stdout.buffer.write(result.encode())


if __name__ == "__main__":
    main()
