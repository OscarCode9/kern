# Expression precedence audit — October 5, 2026

The emitter now preserves grouping for attributes, subscripts, calls, nested
conditionals, lambdas, and left-nested exponentiation. It distinguishes `not`
from arithmetic unary operators and places `await` above exponentiation.
Arithmetic unary operands on the right of exponentiation no longer require
parentheses. No grammar extension is needed.

Examples of corrected conversions:

| Python expression | Previous Kern | Current Kern |
|---|---|---|
| `(a+b)[0]` | `a+b[0]` | `(a+b)[0]` |
| `(a+b).real` | `a+b.real` | `(a+b).real` |
| `(a**b)**c` | `a**b**c` | `(a**b)**c` |
| `(a if flag else b)(c)` | `a if flag else b(c)` | `(a if flag else b)(c)` |
| `a**(-b)` | `a**(-b)` | `a**-b` |

## Protocol

Compare the working-tree emitter at the beginning of this change with the
updated emitter, using the same compiler and compact transform for both.
The corpus is the existing local CodeSearchNet `finetune_csn20k_v2` pairs:
19,000 training examples and 1,000 validation examples. Each Python source is
transpiled anew in reversible and compact modes. No corpus programs are executed.

Compare normalized ASTs after removing no-op string statements. Compact mode
compares against `compact_tree` rather than the original identifiers. Report all
20,000 cases, including failed cases, and count tokens for every emitted source.
The raw corpus includes docstrings; these numbers are a before/after audit of
the emitter and should not be combined with the code-only modern benchmark.

## Results

| Mode | AST equal before | AST equal after | Fixed | Newly failing | Parse failures after |
|---|---:|---:|---:|---:|---:|
| Reversible | 19,271/20,000 | 19,422/20,000 | 151 | 0 | 0 |
| Compact | 19,256/20,000 | 19,407/20,000 | 151 | 0 | 14 |

| Mode | Tokenizer | Tokens before | Tokens after | Change |
|---|---|---:|---:|---:|
| Reversible | cl100k_base | 1,961,652 | 1,961,858 | +206 (+0.0105%) |
| Reversible | o200k_base | 1,996,952 | 1,997,145 | +193 (+0.0097%) |
| Compact | cl100k_base | 1,809,993 | 1,810,199 | +206 (+0.0114%) |
| Compact | o200k_base | 1,842,519 | 1,842,717 | +198 (+0.0107%) |

Necessary grouping slightly increases total tokens. The targeted safe elision
reduces each unary-power probe from 9 to 8 tokens with both tokenizers.
See [token-probes.json](token-probes.json) for exact before/after strings.

There are still 578 reversible AST differences, and 579 compact AST differences
plus 14 compact parse failures. This audit measures structural preservation;
it does not establish functional correctness for the entire corpus or trained
model quality. Focused regression tests additionally execute synchronous and
asynchronous examples and check a matrix of binary operator combinations.

## Reproduce

Python 3.12.11 and tiktoken 0.13.0 were used for the final corpus run.
The data files are local ignored artifacts; their SHA-256 hashes and the emitter
hashes are recorded in [local-roundtrip-summary.json](local-roundtrip-summary.json).

From the repository root, follow the [snapshot setup](../optimization-2026-12-10/README.md#reproduce)
through the `PYTHONPATH` export. Reconstruct the earlier emitter from the
supplied reverse patch and run the audit with the snapshot modules.

```sh
cp "$kern_snapshot/kern_transpiler.py" "$kern_snapshot/kern-precedence-before.py"
patch "$kern_snapshot/kern-precedence-before.py" < benchmark_results/precedence/baseline-transpiler.patch
cp benchmark_roundtrip_local.py "$kern_snapshot/benchmark_roundtrip_local.py"
python "$kern_snapshot/benchmark_roundtrip_local.py" \
  data/finetune_csn20k_v2/train/pairs.jsonl \
  data/finetune_csn20k_v2/valid/pairs.jsonl \
  --baseline-transpiler "$kern_snapshot/kern-precedence-before.py" \
  --output /tmp/kern-roundtrip-audit.json
```

The [focused expression tests](test_expression_precedence.py) can run against
the same snapshot with `python benchmark_results/precedence/test_expression_precedence.py`.
