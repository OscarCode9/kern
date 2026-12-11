"""Round-trip and compatibility checks at Kern's public packing entry points."""
import ast
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import tiktoken

from kern_compiler import compile_kern
from kern_packing import unpack_kern
from kern_transpiler import transpile


ROOT = Path(__file__).resolve().parent
PATHS = """def summary(frames):
    return frames.completed_count, frames.failed_count, frames.completed_count, frames.failed_count
"""
COPIES = """def publish(sink, event):
    sink.write(serialize(event, pretty=True, ensure_ascii=False))
    sink.flush()
    sink.write(serialize(event, pretty=True, ensure_ascii=False))
"""


class PackingTests(unittest.TestCase):
    def test_public_round_trip_and_cost(self):
        for source, prefix in ((PATHS, "`!p\n"), (COPIES, "`!r\n")):
            raw = transpile(source)
            packed = transpile(source, packed=True)
            self.assertTrue(packed.startswith(prefix), packed)
            self.assertEqual(unpack_kern(packed), raw)
            self.assertEqual(ast.dump(ast.parse(compile_kern(packed))), ast.dump(ast.parse(source)))
            for name in ("cl100k_base", "o200k_base"):
                encode = tiktoken.get_encoding(name).encode_ordinary
                self.assertLess(len(encode(packed)), len(encode(raw)))

    def test_plain_fallback_and_compact(self):
        for compact in (False, True):
            for source in ("", "def f(x): return x + 1", PATHS):
                with self.subTest(source=source, compact=compact):
                    raw = transpile(source, compact=compact)
                    packed = transpile(source, compact=compact, packed=True)
                    self.assertEqual(unpack_kern(packed), raw)
                    self.assertEqual(compile_kern(packed), compile_kern(raw))
                    if source != PATHS:
                        self.assertEqual(packed, raw)

    def test_legacy_tables_and_literal_aliases(self):
        for header in ("`a=long_identifier", "`a long_identifier"):
            raw = 'f(long_identifier)=(long_identifier,"a",f"a")'
            packed = header + '\nf(a)=(a,"a",f"a")'
            self.assertEqual(unpack_kern(packed), raw)
            self.assertEqual(compile_kern(packed), compile_kern(raw))

    def test_packed_files_with_windows_newlines(self):
        source = "print(my_extraordinarily_long_counter)\n" * 5
        packed = transpile(source, packed=True)
        self.assertTrue(packed.startswith("`"))
        self.assertEqual(unpack_kern(packed.replace("\n", "\r\n")), transpile(source))
        raw = "x=1\ny=2\nx=1\ny=2"
        encoded = "`!r\nx=1\ny=2\n`8:7`"
        self.assertEqual(unpack_kern(encoded.replace("\n", "\r\n")), raw)

    def test_stacked_layers_and_literal_backticks(self):
        # Copy layer, then word aliases, then a symbol table.
        wrapped = "`!r\n``!w\n``a long_name\nf(a)=(a,'héllo H ``',a)"
        self.assertEqual(unpack_kern(wrapped), "f(long_name)=(long_name,'héllo héllo `',long_name)")
        self.assertEqual(unpack_kern("`!r\nñ😀`2:2`"), "ñ😀ñ😀")

    def test_malformed_headers_do_not_reach_parser(self):
        for packed in ("`!q\nf()=1", "`!w\n`!p\nx", "`a\nx", "`a=x,a=y\na",
                       "`a a+b\na", "`!r\nabc`5:2`"):
            with self.subTest(packed=packed), self.assertRaises(ValueError):
                compile_kern(packed)

    def test_each_expansion_respects_the_limit(self):
        for source in ("`!r\nabcdefghijklmno`15:15`",
                       "`!w\nlong_identifier L L L L",
                       "`x long_identifier\nx x x x x"):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "limit"):
                compile_kern(source, max_packed_chars=len(source))

    def test_tokenizer_optional_for_decoding_and_plain_emission(self):
        with patch.dict(sys.modules, {"tiktoken": None}):
            self.assertEqual(compile_kern("`!p\nf(data)=(data.value,V)"),
                             compile_kern("f(data)=(data.value,data.value)"))
            self.assertEqual(transpile("x = 1"), "x=1")
            with self.assertRaisesRegex(ImportError, "pip install tiktoken"):
                transpile(COPIES, packed=True)

    def test_cli_pipe(self):
        packed = subprocess.check_output([sys.executable, ROOT / "kern_transpiler.py", "--packed"],
                                         input=COPIES, text=True)
        self.assertTrue(packed.startswith("`!r\n"))
        decoded = subprocess.check_output([sys.executable, "-S", ROOT / "kern_compiler.py"],
                                          input=packed, text=True)
        self.assertEqual(ast.dump(ast.parse(decoded)), ast.dump(ast.parse(COPIES)))


if __name__ == "__main__":
    unittest.main()
