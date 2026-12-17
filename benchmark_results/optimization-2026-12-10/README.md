# Kern optimization experiments — December 10, 2026

These prototypes measure token density on re-encoded Python programs from a
local CodeSearchNet snapshot. Each candidate uses `cl100k_base` and
`o200k_base`. The compiler and emitter used in the runs are available as a
[snapshot patch](compiler-snapshot.patch) against the August public revision.

## Results

| Experiment | Baseline | `cl100k_base` tokens saved | `o200k_base` tokens saved |
|---|---|---:|---:|
| Contextual block separators | Reversible Kern | 10,485 | 11,895 |
| Contextual block separators and local aliases | Compact Kern | 21,744 | 23,286 |
| First reversible symbol table | Reversible Kern | 54,009 | 55,604 |
| Improved reversible symbol table | Reversible Kern | 88,720 | 92,305 |
| Grammar shorthand selected per program | Reversible Kern | 7,347 | 7,167 |
| Terminal-flow rewrites selected per program | Compact Kern | 1,268 | 1,651 |

All experiments processed 19,000 training and 1,000 validation pairs. The
symbol-table savings are reported on the 19,422 cases whose original Kern
round-trip matched the normalized reversible AST. This is a **4.72% / 4.83%**
reduction for the improved table on that subset. The packed form recovered the
exact original Kern text on all 20,000 pairs, including the cases with
pre-existing AST differences. The compact-flow study selected only programs
whose baseline passed its AST and Python compilation checks. Each row was
measured separately. The corpus checks used AST comparison. The compact-flow
experiment also checked Python compilation and executed 11 synthetic tests.

- [Adaptive separators and aliases](kern-adaptive-results.json)
- [First symbol table](kern-symbol-results.json)
- [Candidate spellings and structural results](kern-candidate-results.json)
- [Improved symbol table protocol and results](round2/symbols/README.md)
- [Grammar shorthand protocol and results](round2/grammar/README.md)
- [Compact control flow protocol and results](round2/compact/README.md)

## Matched revision history

We re-encoded the same 20,000 input programs with four Kern compiler revisions.
The comparison uses the 18,384 programs that compiled and matched the
normalized original Python AST in all four revisions. The reference is the
verbatim Python source from those same programs, including its comments and
docstrings. The Dec 10 and Dec 11 prototypes encode the October output and recover
the exact Kern text. The integrated row uses the public grammar. The Dec 17
prototypes use that same public grammar with a separate encoding step.

| Version or checkpoint | `cl100k_base` tokens | Fewer vs. Python | `o200k_base` tokens | Fewer vs. Python |
|---|---:|---:|---:|---:|
| **Original Python (reference)** | **3,482,433** | **0%** | **3,495,977** | **0%** |
| Mar 3 · Kern v0.2 | 1,814,312 | 47.90% | 1,842,301 | 47.30% |
| Jul 23 · Kern v0.4 | 1,697,219 | 51.26% | 1,728,425 | 50.56% |
| Aug 1 · Public build | 1,696,189 | 51.29% | 1,727,381 | 50.59% |
| Oct 5 · Kern v0.5 snapshot | 1,696,183 | 51.29% | 1,727,375 | 50.59% |
| Dec 10 · Symbol-table prototype | 1,620,598 | 53.46% | 1,648,509 | 52.85% |
| Dec 11 · Repeat-compression prototype | 1,572,536 | 54.84% | 1,598,270 | 54.28% |
| Dec 11 · Integrated Kern (`packed=True`) | 1,572,542 | 54.84% | 1,598,276 | 54.28% |
| Dec 17 · Local prototype | 1,445,388 | 58.49% | 1,468,537 | 57.99% |
| Dec 17 · Prototype with shared dictionary | 1,320,304 | 62.09% | 1,334,390 | 61.83% |

The [benchmark JSON](../kern-token-savings-history.json) records revisions,
totals and input hashes through Dec 11. The [Dec 17 benchmark](../optimization-2026-12-17/README.md)
supplies the last two rows and the generated Python baseline. The shared
dictionary was trained on 17,467 of these programs and is installed in the decoder.
To rerun it, use a full Git checkout and the same local input pairs at the
repository root. The plot script reads both JSON reports and requires Matplotlib.

```sh
python3 benchmark_results/benchmark_kern_history.py \
  data/finetune_csn20k_v2/valid/pairs.jsonl data/finetune_csn20k_v2/train/pairs.jsonl
python3 benchmark_results/plot_kern_token_savings.py
```

## Reproduce

The December runs used Python 3.14.6 and `tiktoken` 0.14.0. The commands below
start from this repository's root and reconstruct the exact compiler snapshot
in a temporary directory. The `pairs.jsonl` files are local benchmark inputs.
Their SHA-256 values are in the reports. The repository includes the
[CodeSearchNet export script](../../prepare_finetune_dataset_csn.py) for
building new pairs. Verify the input hashes before comparing exact totals.

```sh
kern_evidence="$PWD/benchmark_results/optimization-2026-12-10"
kern_snapshot=$(mktemp -d)
git archive db95a7507255e33991cac7ad59d4900c874898be -- \
  kern_compiler.py kern_transpiler.py kern_compact.py | tar -xf - -C "$kern_snapshot"
(cd "$kern_snapshot" && git apply --unidiff-zero "$kern_evidence/compiler-snapshot.patch")
export PYTHONPATH="$kern_snapshot:$kern_evidence:$PWD"

python3 "$kern_evidence/benchmark_kern_adaptive.py" \
  --output /tmp/kern-adaptive-results.json
python3 "$kern_evidence/benchmark_kern_symbols.py" \
  --output /tmp/kern-symbol-results.json
python3 "$kern_evidence/round2/symbols/benchmark_symbol_tables.py" \
  data/finetune_csn20k_v2/valid/pairs.jsonl data/finetune_csn20k_v2/train/pairs.jsonl \
  --output /tmp/kern-improved-symbol-results.json
python3 "$kern_evidence/round2/grammar/benchmark_reversible_grammar.py" \
  data/finetune_csn20k_v2/valid/pairs.jsonl data/finetune_csn20k_v2/train/pairs.jsonl \
  --output /tmp/kern-grammar-results.json
python3 "$kern_evidence/round2/compact/test_compact_flow.py"
python3 "$kern_evidence/round2/compact/benchmark_compact_flow.py" \
  data/finetune_csn20k_v2/valid/pairs.jsonl data/finetune_csn20k_v2/train/pairs.jsonl \
  --output /tmp/kern-compact-flow-results.json
```
