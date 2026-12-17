# Kern

Kern is a compact, reversible representation of Python designed for LLM workflows.

Use `transpile(source, packed=True)` or `python3 kern_transpiler.py --packed input.py` to compress repeated names, paths and text. Encoding requires `tiktoken`. The compiler recognizes packed input automatically. [Packed output guide](web/docs/04-toolchain/transpiler.md#packed-output)

[Employee CRUD API](#employee-crud-api) · [Results vs. generated Python](#generated-python-as-the-reference) · [Adaptive Kern and native tokenizers](benchmark_results/adaptive/README.md)

**Compiler verification** · All **20,000 CodeSearchNet programs** now compile
back to the expected normalized Python AST in standard and compact modes,
with or without public packing. The same checks passed on 538 HumanEval and
MBPP programs. [Audit and reproduction](benchmark_results/adaptive/README.md#corrección-y-cobertura)

## Progress from the first version

### Original Python as the reference

Every row uses the same 18,384 CodeSearchNet programs. The original Python
counts include comments and docstrings from the benchmark inputs.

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
| Dec 17 · Adaptive, original Kern preserved | 1,319,938 | 62.10% | 1,309,910 | 62.53% |
| Dec 17 · Adaptive with optional compact mode | **1,264,187** | **63.70%** | **1,194,642** | **65.83%** |

With `o200k_base`, adaptive Kern with compact mode saves **65.83%** against
original Python and **39.70%** against generated Python. The compiler already
removes comments and docstrings and changes formatting. The adaptive prototype
assumes preinstalled dictionaries and can rename local variables with `--compact`.
The historical sample overlaps dictionary training. [See the separate evaluation on 83 held-out repositories.](benchmark_results/adaptive/README.md)

![Kern savings with o200k_base over 11 checkpoints. The final experimental profile saves 65.83% against original Python and 39.70% against generated Python.](benchmark_results/kern-token-savings-history.png)

### Generated Python as the reference

This comparison uses the same 18,384 programs and the same Kern token counts.
The reference is now the Python emitted by the Dec 11 compiler, including one
final newline per file. The employee API below uses this same convention.

| Representation | `cl100k_base` tokens | Fewer vs. generated Python | `o200k_base` tokens | Fewer vs. generated Python |
|---|---:|---:|---:|---:|
| **Generated Python (reference)** | **1,959,248** | **0%** | **1,981,150** | **0%** |
| Standard Kern | 1,696,189 | 13.43% | 1,727,381 | 12.81% |
| Integrated Kern (`packed=True`) | 1,572,542 | 19.74% | 1,598,276 | 19.33% |
| Dec 17 · Local prototype | 1,445,388 | 26.23% | 1,468,537 | 25.87% |
| Dec 17 · Prototype with shared dictionary | 1,320,304 | 32.61% | 1,334,390 | 32.65% |
| Dec 17 · Adaptive, original Kern preserved | 1,319,938 | 32.63% | 1,309,910 | 33.88% |
| Dec 17 · Adaptive with optional compact mode | **1,264,187** | **35.48%** | **1,194,642** | **39.70%** |

The local prototype uses only the current file. The shared prototype requires a
512-entry dictionary installed in the decoder. Its training set includes 17,467 of
these programs. On the other 917, it saved **16.05% / 16.54%** over `packed=True`.
The adaptive prototype selects a message for each file and tokenizer, with a
second dictionary of 2,304 entries. It verified 584,761 candidates and discarded
seven invalid compact conversions while retaining all files. The prototypes run
separately from the public compiler. Direct model comprehension remains untested.

[Historical measurements](benchmark_results/optimization-2026-12-10/README.md#matched-revision-history) · [Shared compression](benchmark_results/optimization-2026-12-17/README.md) · [Adaptive results](benchmark_results/adaptive/history.json) · [Reproduction and dictionary costs](benchmark_results/adaptive/README.md)

### Which tokenizer used the fewest tokens?

Each column counts the selected Kern text in its own tokenizer, with compact mode
allowed. The native 128K tokenizer was trained on Kern and requires a compatible
model. Existing text APIs apply their own tokenizer.

| Evaluation | `cl100k_base` | `o200k_base` | Native Kern 128K |
|---|---:|---:|---:|
| HumanEval + MBPP, 538 programs | 18,029 | 16,699 | **12,974** |
| CodeSearchNet, 1,593 programs from 83 held-out repositories | 120,036 | 107,924 | **91,793** |
| Kern project, all 48 Python files at the repository root | 95,060 | **89,855** | 91,840 |
| Employee CRUD API | 534 | **520** | 609 |

These token measurements use the `63deb7c` snapshot, before the latest compiler
fixes. The repository and project runs disable the older dictionary. The project
files were used to diagnose compiler issues. Counts exclude dictionary installation,
prompt wrappers and instructions. [All 11 tokenizers](benchmark_results/adaptive/results.json) · [Full modules](benchmark_results/adaptive/project.json)

## Employee CRUD API

The editable Kern source for this single FastAPI and SQLite application uses
two fewer tokens with `cl100k_base` and two more with `o200k_base` than its
generated Python. The shared prototype saves 167 and 154 tokens, respectively,
with the dictionary installed.

| Representation | `cl100k_base` tokens | Savings vs. generated Python | `o200k_base` tokens | Savings vs. generated Python |
|---|---:|---:|---:|---:|
| Generated Python [`api.py`](examples/empleados/api.py) | 702 | 0% | 694 | 0% |
| Editable Kern [`api.kern`](examples/empleados/api.kern) | 700 | 0.28% | 696 | −0.29% |
| `transpile(source)` | 658 | 6.27% | 654 | 5.76% |
| `transpile(source, compact=True)` | 646 | 7.98% | 641 | 7.64% |
| `transpile(source, packed=True)` | 603 | 14.10% | 598 | 13.83% |
| Dec 17 · Local prototype | 550 | 21.65% | 553 | 20.32% |
| Dec 17 · Prototype with shared dictionary | 535 | 23.79% | 540 | 22.19% |
| Adaptive, local with compact enabled | 549 | 21.79% | 553 | 20.32% |
| Adaptive, original Kern preserved | 535 | 23.79% | 531 | 23.49% |
| Adaptive with optional compact mode | **534** | **23.93%** | **520** | **25.07%** |

All five [example tests](test_empleados.py) passed. The four HTTP tests also
passed on each of the six Kern representations after compilation, including
persistence across server restarts. The compact profile can rename local variables.
The [adaptive HTTP check](benchmark_results/adaptive/check_employees.py) also
passed all four tests for each of 33 profile and tokenizer combinations.

[Run the API](examples/empleados/README.md) · [Reproduce the counts and HTTP checks](examples/empleados/README.md#tokens-del-ejemplo)

## Project milestones and other benchmarks

| Date | Milestone | Measured result | Evidence |
|---|---|---|---|
| Mar 3, 2026 | **v0.2 · First benchmarked grammar** | 51,570 → 25,659 `cl100k_base` tokens (**50.24% fewer**) on the original 538-program HumanEval + MBPP sample. HumanEval functional checks passed on 164/164. | [First results](#key-results) · [Initial implementation](https://github.com/OscarCode9/kern/commit/8be2123) |
| Mar 5, 2026 | **Training corpus and first QLoRA run** | Built 20,000 CodeSearchNet pairs with transpile, compile and parse checks and published the first Qwen2.5-Coder-3B adapter. | [Training update](#training-update-march-5-2026) |
| Jul 23, 2026 | **v0.3 · Shorter returns, null checks and method receivers** | **49,337 / 46,196** fewer tokens than v0.2 on the 19,998 comparable CodeSearchNet programs. | [v0.3 audit](#grammar-v03-optimization-update-july-23-2026) |
| Jul 23, 2026 | **v0.4 · Shorter declarations, suites and keyword arguments** | **65,555 / 64,047** fewer tokens than v0.3 on 20,000 CodeSearchNet programs. All 20,000 transpiled, compiled and parsed. | [v0.4 audit](#grammar-v04-optimization-update-july-23-2026) |
| Jul–Aug 2026 | **Compact profile · Local aliases and guarded rewrites** | On 1,682 modern benchmark programs, compact used **28.25% fewer** `cl100k_base` tokens than Python and **6,497 / 6,167** fewer tokens than python-minifier. Both Kern profiles passed 541/542 EvalPlus tasks. | [Modern benchmark](#modern-benchmark-august-1-2026) |
| Jul–Aug 2026 | **Kern-16K · Lossless native tokenizer** | **2,788 vs 3,906** tokens on 60 equivalent public programs (**28.62% fewer** than Toke with equal 16K vocabularies). | [Native tokenizer audit](benchmark_results/native-tokenizer/README.md) |
| Aug 1, 2026 | **Executable comparison with Vyxal 3** | Kern compact used **91 / 92** tokens versus Vyxal's **151 / 147** on the same 14 programs. Both matched stdout on all 14. | [Vyxal audit](benchmark_results/vyxal/README.md) |
| Oct 5, 2026 | **v0.5 snapshot · Expression precedence** | Restored **151** AST matches in each profile on 20,000 local pairs. Reversible rose from **19,271 to 19,422** and compact from **19,256 to 19,407**, with zero new AST failures. | [Precedence audit](benchmark_results/precedence/README.md) |
| Dec 10, 2026 | **Adaptive separators and aliases · Prototype** | **10,485 / 11,895** fewer tokens in reversible mode; **21,744 / 23,286** fewer in compact mode on 20,000 local pairs. | [Adaptive experiment](benchmark_results/optimization-2026-12-10/README.md#results) |
| Dec 10, 2026 | **Reversible symbol tables · Prototype** | Improved packing saved **88,720 / 92,305** tokens (**4.72% / 4.83%**) on the 19,422 AST-matching reversible programs, including the header. That's **34,711 / 36,701** more than the first table. All 20,000 packed outputs round-tripped to the original Kern text. | [Symbol-table experiment](benchmark_results/optimization-2026-12-10/round2/symbols/README.md) |
| Dec 10, 2026 | **Grammar shorthand and compact control flow · Prototypes** | Per-program selection saved **7,347 / 7,167** tokens for reversible grammar shorthand and **1,268 / 1,651** for compact control flow on the same 20,000-pair corpus. | [Grammar](benchmark_results/optimization-2026-12-10/round2/grammar/README.md) · [Compact flow](benchmark_results/optimization-2026-12-10/round2/compact/README.md) |
| Dec 11, 2026 | **Reversible repeat compression · Prototype** | Saved an additional **54,247 / 56,641 tokens (3.03% / 3.11%)** over the Dec 10 symbol table on 19,422 AST-matching programs. Token counts fell on 6,060 programs and rose on zero with either tokenizer. | [Results and reproduction](benchmark_results/optimization-2026-12-11/README.md) |
| Dec 17, 2026 | **Local and shared compression · Prototypes** | Saved **127,154 / 129,739** tokens with local references and **252,238 / 263,886** with a shared dictionary compared with packed mode on 18,384 matched programs. | [Results and reproduction](benchmark_results/optimization-2026-12-17/README.md) |
| Dec 17, 2026 | **Adaptive selection and native vocabularies** | On 1,593 programs from 83 held-out repositories, adaptive Kern used 107,924 tokens with `o200k_base` and 91,793 with Kern 128K. The compiler recovered 451 standard and 462 compact AST matches on 20,000 programs with zero observed regressions. | [Experiments](benchmark_results/adaptive/README.md) · [Compiler audit](benchmark_results/adaptive/audit.json) |
| Dec 17, 2026 | **Compiler round trips** | Recovered the remaining **278 standard and 282 compact** matches on 20,000 CodeSearchNet programs. Both public packed variants recovered the exact Kern text. The audit checks compilation and normalized ASTs without executing external programs. | [Four-profile audit](benchmark_results/adaptive/roundtrip.json) · [Regression tests](test_optimizations.py) |

Paired counts use `cl100k_base` / `o200k_base` unless the row names a native
tokenizer. Each figure uses the corpus and baseline shown in its row. The
December figures measure token density and AST preservation on existing
programs. The linked reports cover selection rules and correctness checks.

Core idea:
- `Python -> Kern` for token-efficient reasoning/edit loops.
- `Kern -> Python` for execution and ecosystem compatibility.
- Deterministic round-trip to preserve semantics.
- Optional `compact=True` mode for BPE-aware local alpha-renaming and
  conservative semantic simplification while the default mode remains
  identifier-reversible.
- Project blog (live updates): `https://oscarcode9.github.io/kern-language.html`

## System architecture

```mermaid
flowchart LR
  subgraph Inputs
    A1[Python corpora<br/>HumanEval, MBPP, CodeSearchNet, repos]
    A2[Kern source]
  end

  subgraph Core
    B1[kern_transpiler.py<br/>Python -> Kern]
    B2[kern_compiler.py<br/>Kern -> Python]
    B3[kern_grammar_spec.md<br/>Grammar v0.4]
  end

  subgraph Validation and Benchmarks
    C1[test_transpiler.py]
    C2[test_roundtrip_full.py]
    C3[Benchmarks<br/>roundtrip, functional, multitokenizer, head-to-head]
    C4[Artifacts JSON/CSV]
  end

  subgraph Dataset Pipeline
    D1[prepare_finetune_dataset.py]
    D2[prepare_finetune_dataset_csn.py]
    D3[pairs.jsonl]
    D4[train_qwen_chat.jsonl]
  end

  subgraph Training
    E1[QLoRA SFT on Qwen]
    E2[Kern-tuned model]
  end

  subgraph Product Surface
    F1[backend/main.py<br/>FastAPI]
    F2[web/<br/>React + Monaco]
    F3[Conversion API<br/>Python <-> Kern]
  end

  A1 --> B1
  A2 --> B2
  B3 --> B1
  B3 --> B2
  B1 <--> B2

  B1 --> C1
  B1 --> C2
  B2 --> C2
  B1 --> C3
  C3 --> C4

  A1 --> D1
  A1 --> D2
  B1 --> D1
  B2 --> D1
  B1 --> D2
  B2 --> D2
  D1 --> D3
  D2 --> D3
  D2 --> D4

  D3 --> E1
  D4 --> E1
  E1 --> E2

  B1 --> F3
  B2 --> F3
  F1 --> F3
  F2 --> F1
```

## Current status (December 17, 2026)

The public toolchain supports these features.

- Grammar v0.4 (v0.2/v0.3 syntax remains accepted by the compiler)
- Transpiler: `kern_transpiler.py` (Python -> Kern)
- Optional compact profile: `kern_compact.py` (BPE-aware local renaming and
  conservative semantic simplification)
- Inverse compiler `kern_compiler.py` (Kern → Python)
- Reversible [packed mode](web/docs/04-toolchain/transpiler.md#packed-output) in `kern_packing.py`
- A [working employee CRUD example](examples/empleados/README.md) with generated Python and HTTP tests
- Round-trip and functional benchmarks on HumanEval
- Multi-tokenizer benchmark on HumanEval + MBPP
- Unified head-to-head harness vs external baselines (SimPy, Token Sugar)
- Large-scale dataset builder from CodeSearchNet Python (`prepare_finetune_dataset_csn.py`)

The [Dec 17 compression prototypes](benchmark_results/optimization-2026-12-17/README.md)
have a separate encoder and decoder. The `packed=True` option still uses the
Dec 11 format.

## Modern benchmark (August 1, 2026)

Kern v0.4, including its new optional compact profile, was evaluated on the current
[EvalPlus](https://github.com/evalplus/evalplus) HumanEval+ and MBPP+ suites
and [BigCodeBench](https://github.com/bigcode-project/bigcodebench) v0.1.4.
The reproducible market baseline is
[python-minifier 3.2.0](https://pypi.org/project/python-minifier/).

This benchmark transforms known canonical solutions. It measures
representation density and preservation through `Python -> Kern -> Python`;
it is **not** a model-generation Pass@1 result.

Two Kern contracts are reported:

- **Kern reversible** is the default `transpile(source)` path and preserves
  source identifiers.
- **Kern compact** is opt-in with `transpile(source, compact=True)`. It keeps
  module-level names, entry points, and function parameters stable, but
  alpha-renames eligible function, lambda, and comprehension locals using a
  tokenizer-friendly alias order. It also applies guarded assign-return,
  empty-return, and terminal-branch simplifications. Like a conventional
  minifier, it does not restore the original private identifiers. Renaming and
  rewrites are disabled wherever reflection, closure, exception, or binding
  behavior could make them observable.

### Protocol

- HumanEval+ `164`, MBPP+ `378`, BigCodeBench `1,140`;
- EvalPlus hashes: HumanEval+
  `fe585eb4df8c88d844eeb463ea4d0302`, MBPP+
  `ee43ecabebf20deef4bb776a405ac5b1`;
- BigCodeBench revision
  `b74c0d0bf70d2c0bc459be537895cca163007f1a`, split `v0.1.4`;
- Python `3.12.11`, EvalPlus `0.3.1`, python-minifier `3.2.0`,
  tiktoken `0.13.0`;
- Python references exclude benchmark prose and no-op docstrings while
  preserving the remaining source formatting;
- identical `cl100k_base` and `o200k_base` tokenizers for every local row;
- every task stays in the correctness denominator;
- EvalPlus runs the official base + extra tests; BigCodeBench is structural
  only because its 139-library suite requires an isolated execution sandbox.

![Token reduction on modern Python benchmarks](benchmark_results/modern/modern-token-efficiency.svg)

`cl100k_base` aggregate results:

| Dataset | Python | Kern compact | Compact saved | Kern reversible | Reversible saved | python-minifier | Minifier saved |
|---|---:|---:|---:|---:|---:|---:|---:|
| HumanEval+ | `10,571` | **`7,300`** | **`30.94%`** | `7,736` | `26.82%` | `7,813` | `26.09%` |
| MBPP+ | `15,183` | **`10,412`** | **`31.42%`** | `11,023` | `27.40%` | `11,565` | `23.83%` |
| BigCodeBench | `163,786` | **`118,278`** | **`27.79%`** | `128,909` | `21.29%` | `123,109` | `24.84%` |
| Combined | `189,540` | **`135,990`** | **`28.25%`** | `147,668` | `22.09%` | `142,487` | `24.82%` |

Kern compact uses `6,497` fewer tokens than python-minifier across the three
corpora (`4.56%` fewer relative to the minified output). It wins each dataset
individually: `513` tokens on HumanEval+, `1,153` on MBPP+, and `4,831` on
BigCodeBench. The same ordering holds under `o200k_base`, where Kern compact
uses `6,167` fewer tokens overall (`4.24%`).

![EvalPlus functional preservation](benchmark_results/modern/modern-evalplus-correctness.svg)

Official EvalPlus base + extra-test preservation:

| Dataset | Python reference | Kern compact | Kern reversible | python-minifier |
|---|---:|---:|---:|---:|
| HumanEval+ | `163/164` | `163/164` | `163/164` | `163/164` |
| MBPP+ | `377/378` | `378/378` | `378/378` | `378/378` |
| Combined | `540/542` | `541/542` | `541/542` | `541/542` |

All four representations fail the same `HumanEval/32` numeric oracle in the
local runtime. In the full concurrent run, the Python reference alone had one
additional MBPP+ extra-test miss; an isolated rerun of that exact pinned
reference passed `378/378`. Both Kern modes pass every MBPP+ task and introduce
no functional regression. The transient full-run discrepancy is retained in
the raw report rather than claimed as a language advantage.

On BigCodeBench, both Kern modes produced parseable Python for `1,129/1,140`
tasks and preserved their reference AST on `1,115/1,140` (`97.81%`). For
reversible mode the reference is the original normalized AST; for compact mode
it is the intentionally alpha-renamed compact AST. The 25 incompatibilities
remain explicit next targets: 16 attribute/call precedence cases, 8 f-string
cases, and 1 grouped-lambda case.

### `o200k_harmony` audit (August 1, 2026)

`o200k_harmony` sounds like a new density target, but the pinned
`tiktoken 0.13.0` constructor reuses the same ordinary-text pattern and merge
ranks as `o200k_base`; it adds special tokens for structured messages.

We verified this on every Python, reversible Kern, compact Kern, and
python-minifier representation in the same 1,682-program modern corpus:

| Representation | `o200k_base` | `o200k_harmony` | Delta |
|---|---:|---:|---:|
| Python | `192,065` | `192,065` | `0` |
| Kern reversible | `151,222` | `151,222` | `0` |
| **Kern compact** | **`139,278`** | **`139,278`** | **`0`** |
| python-minifier | `145,445` | `145,445` | `0` |

All `6,728/6,728` ordinary-source token streams have identical token IDs.
Kern therefore keeps its `6,167`-token (`4.24%`) advantage over
python-minifier under Harmony. Chat/message-envelope overhead is deliberately
excluded because it requires a separately pinned serialization protocol.

![o200k_harmony raw-source audit](benchmark_results/harmony/harmony-token-density.svg)

The complete [Harmony audit](benchmark_results/harmony/README.md) publishes
the per-program details, tokenizer-source hash, merge-rank hash, special-token
probes, graph, and reproduction command.

### Reproduced language-market results (July 29, 2026)

Kern now has a directly reproduced language-level comparison against the
public [Sigil 0.1.0](https://pypi.org/project/sigil-lang/) distribution. The
market harness uses the same 1,682 code-only programs, the same production
tokenizers, a full denominator, decoded-Python checks, and official EvalPlus
execution. The table and graph preserve that original pinned Sigil run; the
newer compact-language iteration is reported separately above at `135,990`
tokens and does not weaken this result.

| Combined result | Kern compact | Sigil 0.1.0 |
|---|---:|---:|
| `cl100k_base` tokens | **`136,202`** | `173,520` |
| Saved vs Python | **`28.14%`** | `8.45%` |
| Parseable round-trips | **`1,670/1,682`** | `224/1,682` |
| EvalPlus base + extra | **`541/542`** | `4/542` |

Kern uses `37,318` fewer `cl100k_base` tokens than Sigil (`21.51%` below its
encoded output) while matching Python's outcome on all EvalPlus tasks. This is
a bounded, reproducible win over Sigil 0.1.0—not yet a claim of superiority
over every language or over Toke's native tokenizer.

![Shared-tokenizer language market](benchmark_results/market/market-token-efficiency.svg)

![Language market functional preservation](benchmark_results/market/market-evalplus-correctness.svg)

The second reproduced rival is
[Toke](https://github.com/karwalski/toke). Because Toke has no public
Python-to-Toke converter, its pinned public evaluation corpus requires a
paired-program lane. On the 60 public Python/Toke pairs rendered as equivalent
JSON-CLI programs:

| `cl100k_base` paired result | Python | Kern compact | python-minifier | Toke |
|---|---:|---:|---:|---:|
| Tokens | `3,565` | **`3,012`** | `2,892` | `6,347` |
| Matches the public smoke oracle | `60/60` | **`60/60`** | `60/60` | `29/60` |

Kern uses **`52.54%` fewer tokens than Toke** under the same tokenizer. Toke's
native 16K BPE uses `3,906` tokens on those same sources, so Kern with cl100k
still uses `22.89%` fewer; that remains a cross-tokenizer observation, not the
final native-tokenizer contest. The current pinned Toke compiler accepts only
`430/1,000` published solutions, showing source/compiler drift after its
historical gate.

![Shared-tokenizer Kern vs Toke](benchmark_results/toke/toke-shared-tokenizer.svg)

The paired micro-corpus also identifies a remaining Kern target: python-minifier
uses `120` fewer tokens than Kern there, despite Kern beating it on the larger
1,682-program modern corpus.

The full protocols, structural graphs, limitations, remaining opponents, and
machine-readable registry are in the
[world-market report](benchmark_results/market/README.md) and the
[Toke public-pair audit](benchmark_results/toke/README.md).

### Native 16K tokenizer result (August 1, 2026)

Kern now has a lossless, purpose-built byte-level BPE with exactly `16,384`
vocabulary entries. It is trained on `25,953` valid Kern compact programs from
CodeSearchNet train, selected on repository-disjoint CodeSearchNet validation,
and evaluated only on explicitly excluded final suites.

On the same 60 equivalent public JSON-CLI pairs used in the Toke audit:

| Native-tokenizer system | Tokens |
|---|---:|
| **Kern compact + Kern‑16K** | **`2,788`** |
| python-minifier + cl100k | `2,892` |
| Python + cl100k | `3,565` |
| Toke + official Toke‑16K | `3,906` |

Kern is **28.62% smaller than Toke** with equal 16K vocabulary sizes, wins
`47/60` individual pairs, and exactly reconstructs all 60 Kern sources. On the
1,682 held-out modern programs, Kern‑16K uses `117,303` tokens versus
`189,540` for Python + cl100k—a `38.11%` system-level reduction. The refreshed
tokenizer is frozen, lossless, and selected on repository-disjoint validation.

![Native-tokenizer Kern versus Toke](benchmark_results/native-tokenizer/native-tokenizer-toke.svg)

The complete [native-tokenizer report](benchmark_results/native-tokenizer/README.md)
contains the training manifest, dataset hashes, leakage controls, exact
reproduction commands, modern results, and limitations.

### Reproduced KARN audit (July 29, 2026)

KARN v1.0.0's advertised 76% reduction is not reproducible from its public
artifacts: the approximate `47`-versus-`198` REST sources and tokenizer are not
published. On a new 46-program matched executable corpus derived from KARN's
public examples and conformance features:

| `cl100k_base` paired result | Python | Kern compact | python-minifier | KARN |
|---|---:|---:|---:|---:|
| Tokens | `813` | **`670`** | `674` | `685` |
| Exact output | `46/46` | **`46/46`** | `46/46` | **`46/46`** |

Kern is **2.19% smaller than KARN** under the same tokenizer. KARN's
interpreter is correct on all pairs, but its Python code-generation target
preserves only `22/46`. Kern‑16K uses `533` tokens in the complete-system lane,
`22.19%` below KARN + cl100k.

![Shared-tokenizer Kern versus KARN](benchmark_results/karn/karn-token-density.svg)

See the complete [KARN paired audit](benchmark_results/karn/README.md) for
sources, output oracles, compiler failures, claim evidence, and reproduction.

### Reproduced NERD audit (July 29, 2026)

NERD 3.0.0 advertises 50–70% fewer tokens, but its public `nerd tokens`
command counts compiler lexer tokens rather than LLM tokens. The exact Python
sources and a common tokenizer behind its table are not published. On all seven
deterministic local examples in pinned commit
`edeafd53c4282a322bfe882bab05e7890e4766fd`:

| `cl100k_base` paired result | Python | Kern compact | python-minifier | NERD |
|---|---:|---:|---:|---:|
| Tokens | `593` | **`436`** | `472` | `484` |
| Exact output | `7/7` | **`7/7`** | `7/7` | **`7/7`** |

Kern is **9.92% smaller than NERD** under the same tokenizer. NERD itself is
`18.38%` below the matched Python references, rather than the unqualified
50–70% headline. Kern‑16K uses `367` tokens in the complete-system lane,
`24.17%` below NERD + cl100k.

![Shared-tokenizer Kern versus NERD](benchmark_results/nerd/nerd-token-density.svg)

The complete [NERD audit](benchmark_results/nerd/README.md) includes the exact
pairs, compiler and stdout gates, claim-counter evidence, graphs, limitations,
and reproduction command.

### Executable compact-language frontier (August 1, 2026)

The latest adversarial screen adds pinned GNU APL 2.0, CJam 0.6.5, and Kona
K3 runtimes to the same fourteen-program registry used by the earlier compact,
golf, and array-language screens.

| Complete-source aggregate | Kern compact | CJam | Kona K3 | GNU APL |
|---|---:|---:|---:|---:|
| Shared `cl100k_base` | **`91`** | `93` | `115` | `142` |
| Shared `o200k_base` | **`92`** | `95` | `113` | `134` |
| Kern-native/system lane | `99` Kern-16K | **`93`** cl100k | `115` cl100k | `142` cl100k |
| UTF-8 bytes | `179` | **`164`** | `185` | `211` |
| Exact stdout | **`14/14`** | `14/14` | `14/14` | `14/14` |

Kern leads CJam by two shared `cl100k_base` tokens (`2.15%`) and is the
neutral aggregate leader across every competitor executed on the identical
registry so far. The claim is deliberately bounded: CJam wins the byte and
native-system lanes, Kern wins only `5/14` individual CJam pairs, and the
competitor sources are compact benchmark submissions rather than certified
global minima.

![Same-corpus executable market](benchmark_results/frontier-languages/frontier-language-market.svg)

![Current frontier token lanes](benchmark_results/frontier-languages/frontier-language-token-density.svg)

The complete [frontier report](benchmark_results/frontier-languages/README.md)
publishes every source and hash, exact stdout results, GNU APL source-archive
gate, CJam JAR hash, Kona commit and `1,101` passed, `0` failed (`33` skipped),
separate byte/native charts, sensitivity analysis, and reproduction command.
Nibbles and Dyalog remain explicit open runtime gates; no score is invented.

### Reproduced Vyxal 3 screen (August 1, 2026)

Vyxal 3.12.0 is now executed from the official release JAR and its 256-unit
one-byte code page on the same fourteen-program registry.

| Complete-source aggregate | Kern compact | Vyxal 3.12.0 |
|---|---:|---:|
| Shared `cl100k_base` | **`91`** | `151` |
| Shared `o200k_base` | **`92`** | `147` |
| Deployable tokenizer lane | **`99` Kern-16K** | `151` cl100k |
| UTF-8 bytes | **`179`** | `213` |
| Exact stdout | **`14/14`** | **`14/14`** |

Kern is `39.74%` below Vyxal in the neutral `cl100k_base` aggregate and
`37.41%` below it with `o200k_base`. Per-program results remain visible: Kern
wins `6/14`, Vyxal wins `5/14`, and `3/14` tie under cl100k.

![Kern versus Vyxal](benchmark_results/vyxal/vyxal-token-density.svg)

Vyxal's separate official code-page total is `177` one-byte units. It is
executed and published, but never substituted for LLM tokens. The complete
[Vyxal report](benchmark_results/vyxal/README.md) includes every source, hash,
raw-byte execution gate, category split, graph, limitation, and reproduction
command.

### Reproduced compact-language screen: K, GolfScript, and J

The current code.golf all-hole byte ranking identifies K, GolfScript, and J as
the strongest compact-language risk signals. Because its leading solutions are
private and the ranking measures bytes, Kern uses a separate fixed corpus of
fourteen complete matched programs with exact stdout oracles.

| Aggregate result | Kern compact | K | GolfScript | J |
|---|---:|---:|---:|---:|
| Shared `cl100k_base` | **`91`** | `206` | `169` | `163` |
| Deployable system lane | **`99`** | `206` | `169` | `163` |
| Exact outputs | **`14/14`** | `14/14` | `14/14` | `14/14` |

The current Kern rescore is `55.83%` below K, `46.15%` below GolfScript, and
`44.17%` below J in the neutral shared-tokenizer lane. With Kern-16K, those
bounded system advantages are `51.94%`, `41.42%`, and `39.26%`.

The current iteration adds compact decimal digit vectors and guarded adjacent
binding/output fusions. Those general rules also save `36` `cl100k_base`
tokens across the independent 1,682-program modern corpus.

The complete
[compact-language report](benchmark_results/compact-languages/README.md)
publishes every source, runtime pin, hash, category total, limitation, and
reproduction command for the pinned competitor execution. The August 1 harness
verifies registry equality before joining its current Kern score. Expert review
and corpus expansion remain gates.

### Reproduced Pyth and Jelly screen

The next adversarial round executes the same fourteen tasks in pinned Pyth and
Jelly runtimes. All complete sources pass the exact stdout oracle.

| Aggregate result | Kern compact | Pyth | Jelly |
|---|---:|---:|---:|
| Shared `cl100k_base` | **`91`** | `132` | `128` |
| Shared `o200k_base` | **`92`** | `130` | `115` |
| Deployable system lane | **`99`** | `132` | `128` |
| Exact outputs | **`14/14`** | `14/14` | `14/14` |

The current Kern grammar now beats both Pyth and Jelly in the shared and
separately labeled system aggregates. Kern also uses `179` UTF-8 bytes versus
Pyth's `193` and Jelly's `180`; Jelly's separate official code-page score
remains `145` one-byte units.

The complete
[Pyth/Jelly report](benchmark_results/golf-languages/README.md) publishes every
source, hash, runtime gate, code-page check, graph, limitation, and
reproduction command.

### Reproduced Uiua and BQN screen

The next gate runs the same fourteen stdout tasks in
[Uiua 0.18.1](https://github.com/uiua-lang/uiua/releases/tag/0.18.1) and
[BQN](https://mlochbaum.github.io/BQN/) through pinned
[CBQN 0.12.0](https://github.com/dzaima/CBQN/releases/tag/v0.12.0).

| Aggregate result | Kern compact | Uiua | BQN |
|---|---:|---:|---:|
| Shared `cl100k_base` | **`91`** | `209` | `230` |
| Shared `o200k_base` | **`92`** | `200` | `220` |
| UTF-8 bytes | **`179`** | `294` | `383` |
| Separately labelled system lane | **`99` Kern-16K** | `209` cl100k | `230` cl100k |
| Exact stdout | **`14/14`** | `14/14` | `14/14` |

Kern is `56.46%` below Uiua and `60.43%` below BQN under the neutral shared
tokenizer and wins every individual pair (`14/14`) against both. The
comparison led to two general reversible improvements: compact math primitives
now carry their exact leading `import math`, and literal scalar dot products
use the shorter `@#123:#456` form.

The complete
[Uiua/BQN report](benchmark_results/array-languages/README.md) publishes every
source, CBQN invocation mode, hash, runtime gate, graph, limitation, and next
competitor queue. It remains a bounded corpus result rather than a claim that
all array or golfing languages are closed.

### Market context

| Project / benchmark | Public position | Comparison used here |
|---|---|---|
| Kern v0.4 reversible | Identifier-reversible compact Python representation | Reproduced locally with shared tokenizers, AST checks, and EvalPlus tests |
| Kern v0.4 compact | Optional semantic-minifier profile over the Kern grammar | Beats python-minifier on all three shared corpora and both shared tokenizers while matching its EvalPlus outcomes |
| [Sigil 0.1.0](https://pypi.org/project/sigil-lang/) | Alpha compact language with a Python converter and compiler | Reproduced on all 1,682 programs; Kern is denser and preserves `541/542` EvalPlus tasks versus Sigil's `4/542` |
| [python-minifier 3.2.0](https://pypi.org/project/python-minifier/) | Python source-to-source minifier | Current PyPI release, reproduced on the same source, interpreter, and tokenizers |
| [Toke](https://www.tokelang.dev/) | Independent compiled language; its BPE package reports ~52% fewer tokens than cl100k on Toke source | Reproduced on all 60 public pairs: Kern is 52.54% below Toke with the shared tokenizer and 28.62% below it in the equal-16K native contest |
| [KARN](https://github.com/karn-lang/karn) | AI-agent language claiming 76% fewer tokens than Python | Public claim row lacks paired sources/tokenizer; on 46 executable pairs Kern is 2.19% smaller with cl100k and both interpreters pass 46/46 |
| [NERD](https://www.nerd-lang.org/) | LLVM-backed machine-authorship language claiming 50–70% fewer tokens | All 7 deterministic examples reproduced: Kern is 9.92% smaller under cl100k; NERD's public counter is lexical, not an LLM tokenizer |
| [Ax](https://github.com/axlanguage/axlang) | Compact AI-native compiled language | Monitored; no public token-density claim or matched token benchmark located yet |
| [zerolang](https://github.com/vercel-labs/zerolang) | Graph-first language for agents with token efficiency as a design goal | Newly identified direct contender; source, graph-inspection, and checked-edit token lanes remain to be reproduced |
| [K](https://codeberg.org/ngn/k), [GolfScript](https://golfscript.com/golfscript/), and [J](https://www.jsoftware.com/) | Current top three languages in code.golf's all-hole bytes ranking | Pinned 14/14 competitor executions joined to the current same-registry Kern score; Kern leads all three aggregates |
| [Pyth](https://github.com/isaacg1/pyth) and [Jelly](https://github.com/DennisMitchell/jellylanguage) | Dedicated procedural and Unicode golfing languages | Pinned 14/14 competitor executions; current Kern leads the shared, system, and UTF-8 aggregates, while Jelly's separate one-byte code-page score remains lower |
| [Uiua](https://github.com/uiua-lang/uiua) and [BQN](https://mlochbaum.github.io/BQN/) | Modern stack-array and array languages | Reproduced on 14 executable pairs: Kern wins all 14 shared-tokenizer pairs against both and leads aggregate tokens and UTF-8 bytes |
| [GNU APL](https://www.gnu.org/software/apl/), [CJam](https://sourceforge.net/p/cjam/code/ci/0.6.5/tree/), and [Kona](https://github.com/kevinlawler/kona) | APL, stack-golf, and K-family density adversaries | Pinned source/JAR/commit gates and 14/14 exact stdout; Kern leads the neutral aggregate at 91 vs CJam 93, but CJam leads bytes and the native-system lane |
| [Vyxal 3](https://github.com/Vyxal/Vyxal) | Modern stack-based array and code-golf language | Official v3.12.0 JAR and one-byte code page reproduced 14/14; Kern leads shared aggregates at 91 vs 151 cl100k, while Vyxal's separate code-page score is 177 units |
| [Nibbles](https://github.com/darrenks/nibbles) and [Dyalog APL](https://www.dyalog.com/dyalog/dyalog-versions/200.htm) | Strong functional-golf and commercial APL challengers | Investigated, but still open: no reliable Nibbles runtime was obtained and Dyalog requires a separate licensed system-install gate; no scores are fabricated |
| [LiveCodeBench](https://livecodebench.github.io/) | Continuously updated code-generation benchmark | Planned for the model-generation phase, not a transpiler-preservation test |
| [CodeGolf Bench](https://arxiv.org/abs/2605.30394) | Dynamic concise-code generation benchmark across 60 languages | Planned for the generation phase with identical model, prompt, correctness, and attempt budgets |
| [SWE-bench](https://www.swebench.com/) | Repository-level issue resolution | Requires the same agent/model in Python and Kern modes; gold-patch compression would not be a valid comparison |

The earlier SimPy and Token Sugar table below remains a legacy comparison.
No claim is made about code-generation models without a shared corpus,
tokenizer, model, prompt, and execution protocol.

The market registry is deliberately a living audit, not a declaration that
every language has already been defeated. K, GolfScript, J, Pyth, Jelly,
Uiua, BQN, GNU APL, CJam, Kona, and Vyxal now have first reproducible screens.
The next density frontier is expert review and corpus expansion followed by
Dyalog APL, Nibbles, 05AB1E, Husk, Brachylog, and q, plus the separate
source/graph/edit-loop audit of zerolang.

### Reproduce

```bash
python -m venv .venv
.venv/bin/pip install -r benchmark-requirements.txt
.venv/bin/python benchmark_modern.py --run-functional --parallel 8
```

Artifacts:

- [`modern-benchmark-summary.json`](benchmark_results/modern/modern-benchmark-summary.json)
- [`modern-benchmark-details.csv`](benchmark_results/modern/modern-benchmark-details.csv)
- [`modern-token-efficiency.svg`](benchmark_results/modern/modern-token-efficiency.svg)
- [`modern-evalplus-correctness.svg`](benchmark_results/modern/modern-evalplus-correctness.svg)
- [`mbpp-python-isolated-recheck-eval-results.json`](benchmark_results/modern/mbpp-python-isolated-recheck-eval-results.json)
- [`frontier-language-summary.json`](benchmark_results/frontier-languages/frontier-language-summary.json)
- [`frontier-language-market.svg`](benchmark_results/frontier-languages/frontier-language-market.svg)
- [`frontier-language-token-density.svg`](benchmark_results/frontier-languages/frontier-language-token-density.svg)
- [`vyxal-summary.json`](benchmark_results/vyxal/vyxal-summary.json)
- [`vyxal-token-density.svg`](benchmark_results/vyxal/vyxal-token-density.svg)
- [`native-tokenizer-summary.json`](benchmark_results/native-tokenizer/native-tokenizer-summary.json)
- [`harmony-summary.json`](benchmark_results/harmony/harmony-summary.json)
- [`harmony-token-density.svg`](benchmark_results/harmony/harmony-token-density.svg)
- [`optimization-discovery-2026-07-23.md`](benchmark_results/modern/optimization-discovery-2026-07-23.md):
  measured candidates for the next compression iteration

## Training update (March 5, 2026)

Training-data pipeline status:
- Built and validated a `20,000`-example Python -> Kern corpus from `code_search_net/python`.
- Scan stats: `21,825` scanned, `20,000` kept (`91.64%` keep rate), compile/parse validation enabled.
- Split: `19,000` train + `1,000` valid (`5%` validation ratio).
- Exported both pair format and chat format for Qwen SFT:
  - `data/finetune_csn20k/train/pairs.jsonl`
  - `data/finetune_csn20k/valid/pairs.jsonl`
  - `data/finetune_csn20k/train_qwen_chat.jsonl`
  - `data/finetune_csn20k/valid_qwen_chat.jsonl`
- Full run summary: `data/finetune_csn20k/summary.json`

Fine-tuning run #1 status (completed on March 5, 2026):
- Training completed on Colab `Tesla T4` with `Qwen/Qwen2.5-Coder-3B-Instruct` (QLoRA, T4-safe config).
- Run config: `5,000` train / `500` valid, `1` epoch, `313` steps, sequence length `512`.
- Final telemetry snapshot:
  - `train_runtime`: `5338s` (`~1h29m`)
  - `train_loss`: `5.313`
  - `eval_loss`: `8.483`
- Final adapter exported to:
  - `outputs/qwen-kern-qlora-t4/final_adapter`
- Published adapter (Hugging Face):
  - `https://huggingface.co/Oscarcode99/kern-qwen25-3b-lora-t4-run1`
- Next immediate step: evaluate `Pass@1` + round-trip/compile success against Python baseline.

## Grammar v0.4 optimization update (July 23, 2026)

The canonical emitter adds four more reversible compactions:

- function definitions omit `fn`: `build(x)=x`, `.method(x){...}`;
- final statement-block braces close implicitly at EOF;
- one-simple-statement suites use `:stmt`;
- same-name keyword arguments use `:x` for `x=x`.

Measured against v0.3 on all 20,000 examples in the original local
CodeSearchNet corpus:

| Tokenizer | Kern v0.3 | Kern v0.4 | Additional saving | Relative |
|---|---:|---:|---:|---:|
| `cl100k_base` | `1,977,185` | `1,911,630` | `65,555` | `3.32%` |
| `o200k_base` | `2,010,221` | `1,946,174` | `64,047` | `3.19%` |

Validation:

- v0.4 transpile/compile/parse success: `20,000/20,000`;
- no AST regressions against v0.3 on the independently audited v2 corpus;
- one pre-existing called-lambda precedence error is now corrected;
- HumanEval normalized AST and functional: `164/164`;
- HumanEval full prompt + canonical solution `cl100k_base`:
  `30,368 -> 7,908` (`73.96%` saved, including removed docstrings);
- `21/21` targeted v0.3/v0.4 regression tests and `13/13` executable
  round-trip cases pass.

The same iteration also hardens positional-only parameters, `async for/with`,
lambda defaults/call boundaries, dict/set expressions in headers, f-string
expression safety, and fail-fast handling for unmatched delimiters.

The optional compact profile adds guarded statement/expression rules
discovered by the compact-language screens:

- `print(value)` becomes `::value`;
- `print(*values)` becomes `$values`;
- `value[::-1]` becomes `value~`;
- eligible ranges become `!start:stop:step`, including exact stepped-range
  rewrites;
- exact sum, sort, distinct, square-map, factorial, GCD, count, dot-product,
  palindrome, and rotation shapes receive reversible sigils;
- `%value` and `&left:right` restore their exact leading `import math`
  automatically when compact mode can safely remove it;
- numeric literal dot products use `@#123:#456`, while the named
  `@a,b:left:right` form remains accepted;
- decimal digit vectors use `#012` for the exact list `[0,1,2]`; singleton,
  boolean, signed, decimal, and multi-digit elements retain ordinary list
  syntax;
- adjacent primitive bindings can fuse with their derived output as
  `::=~name=value` for integer palindromes and `$name=value<<<n` for left
  rotation, while the inverse compiler restores both original statements;
- seeded second-order additive recurrences can fuse assignment, loop, and
  starred output while preserving the final Python binding.

These rules are not emitted by the default reversible profile.

## Grammar v0.3 optimization update (July 23, 2026)

The canonical emitter now adds five reversible compactions:

- postfix null identity checks: `x?` / `x!`;
- compact returns and assign-return fusion: `>expr` / `>x=expr`;
- implicit method receivers: `fn .method(args){.attr...}`;
- separator elision after `}`-terminated compound statements;
- Python-safe expressions inside f-strings.

Measured against the previous emitter on the local CodeSearchNet 20k corpus
(19,998 cases where the v0.2 baseline also compiled):

| Tokenizer | Kern v0.2 | Kern v0.3 | Additional saving | Relative |
|---|---:|---:|---:|---:|
| `cl100k_base` | `2,026,215` | `1,976,878` | `49,337` | `2.43%` |
| `o200k_base` | `2,056,102` | `2,009,906` | `46,196` | `2.25%` |

Validation:

- v0.3 compile/parse success on the full corpus: `20,000/20,000`;
- v0.2-comparable compile/parse success: `19,998/19,998`;
- nested Boolean grouping, Ellipsis, and empty/single-tuple subscripts now
  reconstruct with their original AST shape;
- HumanEval normalized AST: `164/164`;
- HumanEval functional: `164/164`;
- HumanEval full prompt + canonical solution `cl100k_base`:
  `30,368 -> 8,245` (`72.85%` saved, including removed docstrings);
- cached HumanEval + MBPP normalized AST: `538/538`;
- cached HumanEval + MBPP corpus: `51,570 -> 24,416` (`52.66%` saved).

## Key results

### Correctness

| Metric | Result |
|---|---:|
| HumanEval round-trip parseable (`Python -> Kern -> Python`) | `164/164` |
| HumanEval AST equivalence (normalized) | `164/164` |
| HumanEval functional pass (`check(entry_point)`) | `164/164` |

### Token reduction

#### Grammar benchmark (synthetic, `cl100k_base`)

| Dataset | Python | Kern | Saved | Saved % |
|---|---:|---:|---:|---:|
| v0.2 grammar set (24 samples) | `464` | `349` | `115` | `24.8%` |

#### Large benchmark (538 samples total)

HumanEval (164) + MBPP train (374), all valid conversions (`538/538`):

| Tokenizer | Python | Kern | Saved | Saved % |
|---|---:|---:|---:|---:|
| `cl100k_base` | `51570` | `25659` | `25911` | `50.24%` |
| `o200k_base` | `51677` | `25906` | `25771` | `49.87%` |
| `llama_tinyllama` | `64311` | `32100` | `32211` | `50.09%` |
| `codegen_350m_mono` | `62157` | `32645` | `29512` | `47.48%` |

Per-dataset highlights:
- HumanEval + `cl100k_base`: `30368 -> 8873` (`70.78%` saved)
- MBPP train + `cl100k_base`: `21202 -> 16786` (`20.83%` saved)

### Head-to-head baseline comparison (official code adapters)

Run context:
- Datasets: HumanEval (164) + MBPP train (374) = 538
- Representations: `python`, `kern`, `simpy`, `token_sugar`
- Protocol: encode -> decode-to-python -> `ast.parse` + HumanEval functional check

`cl100k_base` overall results:

| Representation | Parse OK | HumanEval functional | Python tokens | Repr tokens | Saved % |
|---|---:|---:|---:|---:|---:|
| `kern` | `538/538` | `164/164` | `51570` | `25659` | `+50.24%` |
| `python` | `538/538` | `164/164` | `51570` | `51570` | `0.00%` |
| `simpy` | `526/538` | `156/164` | `49583`* | `59888` | `-20.78%` |
| `token_sugar` | `528/538` | `155/164` | `48592`* | `97481` | `-100.61%` |

*For baseline rows, token totals are computed on parse-valid samples only (same harness rule as all representations).

Statistical view (`overall`, `cl100k_base`, bootstrap 95% CI on saved %):
- `kern`: `50.244%` [`47.527`, `53.220`]
- `python`: `0.000%` [`0.000`, `0.000`]
- `simpy`: `-20.783%` [`-22.246`, `-19.384`]
- `token_sugar`: `-100.611%` [`-107.692`, `-94.196`]

Observed legacy-harness result:
- Across the evaluated HumanEval + MBPP train samples and four tokenizers,
  Kern preserved `538/538` parse results and `164/164` original HumanEval
  functional checks while reducing tokens by about `50%`. SimPy and Token
  Sugar were less robust and larger in this specific harness.

## Repository layout

- `kern_transpiler.py`: Python AST to Kern emitter
- `kern_compact.py`: optional BPE-aware local renaming and conservative
  semantic simplification pass
- `kern_compiler.py`: Kern parser/compiler to Python
- `test_compact.py`: compact-profile scope and behavior regressions
- `test_transpiler.py`: transpiler smoke tests
- `test_roundtrip_full.py`: executable round-trip checks
- `test_optimizations.py`: v0.3/v0.4 grammar and backward-compatibility regressions
- `benchmark_grammar.py`: grammar-level token benchmark
- `benchmark_humaneval_roundtrip.py`: AST/parse round-trip benchmark
- `benchmark_humaneval_functional.py`: HumanEval functional validation
- `benchmark_multitokenizer.py`: HumanEval + MBPP multi-tokenizer benchmark
- `benchmark_head_to_head.py`: unified head-to-head harness (`python`, `kern`, optional external baselines)
- `benchmark_market.py`: full-denominator shared-corpus market harness
- `benchmark_toke.py`: pinned paired-corpus Toke harness and compiler audit
- `benchmark_karn.py`: pinned paired-corpus KARN and code-target audit
- `benchmark_nerd.py`: complete deterministic public-example NERD audit
- `benchmark_compact_languages.py`: executable K, GolfScript, and J density screen
- `benchmark_golf_languages.py`: executable Pyth and Jelly density screen
- `benchmark_array_languages.py`: executable Uiua and BQN density screen
- `benchmark_frontier_languages.py`: GNU APL, CJam, Kona, and verified same-corpus market screen
- `benchmark_vyxal.py`: official Vyxal 3 JAR/code-page execution and density screen
- `benchmark_harmony.py`: full-corpus `o200k_base` / `o200k_harmony` equivalence audit
- `benchmark_native_tokenizer.py`: held-out Kern-16K and Toke-16K system comparison
- `market-benchmark-requirements.txt`: pinned optional market dependencies
- `benchmark_results/market/`: Sigil comparison, graphs, and world-market competitor registry
- `benchmark_results/toke/`: Toke pair results, integrity audit, and graphs
- `benchmark_results/karn/`: KARN pairs, compiler audit, claim evidence, and graphs
- `benchmark_results/nerd/`: NERD pairs, claim-counter audit, and graphs
- `benchmark_results/compact-languages/`: K/GolfScript/J sources, gates, results, and graphs
- `benchmark_results/golf-languages/`: Pyth/Jelly sources, code-page gates, results, and graphs
- `benchmark_results/array-languages/`: Uiua/BQN sources, runtime gates, results, and graphs
- `benchmark_results/frontier-languages/`: current frontier sources, exact executions, and cross-screen graphs
- `benchmark_results/vyxal/`: Vyxal sources, code-page gates, results, and graphs
- `benchmark_results/native-tokenizer/`: frozen Kern-16K artifact, manifest, held-out results, and graphs
- `benchmark_results/harmony/`: Harmony encoding contract, full-corpus details, and graph
- `analyze_head_to_head.py`: bootstrap confidence intervals over head-to-head metrics
- `test_baseline_adapters.py`: adapter sanity tests (`python`, `kern`, `simpy`, `token_sugar`)
- `prepare_finetune_dataset.py`: exports `.py` + `.kern` pairs and JSONL for fine-tuning
- `prepare_finetune_dataset_csn.py`: builds large filtered datasets from CodeSearchNet Python (streaming + Qwen chat export)

Generated benchmark artifacts:
- `humaneval_roundtrip_report.json`
- `humaneval_functional_report.json`
- `benchmark_multitokenizer_summary.csv`
- `benchmark_multitokenizer_summary.json`
- `benchmark_multitokenizer_details.json`
- `head_to_head_summary.csv`
- `head_to_head_summary.json`
- `head_to_head_details.json`
- `head_to_head_stats.csv`
- `head_to_head_stats.json`

## Quickstart

To try the [employee CRUD API](examples/empleados/README.md), install the
example dependencies and run its tests from the repository root.

```sh
python3 -m pip install -r examples/empleados/requirements.txt
python3 -m unittest -v test_empleados
python3 examples/empleados/api.py
```

Install dependencies:

```bash
python3 -m pip install tiktoken human-eval datasets transformers sentencepiece rope tree-sitter regex tqdm
```

Install web/API dependencies:

```bash
python3 -m pip install -r backend/requirements.txt
cd web && npm install
```

Run tests:

```bash
python3 test_transpiler.py
python3 test_roundtrip_full.py
python3 -m unittest -v test_compact.py test_optimizations.py
python3 test_baseline_adapters.py
```

Run benchmarks:

```bash
python3 benchmark_grammar.py
python3 benchmark_humaneval_roundtrip.py
python3 benchmark_humaneval_functional.py
python3 benchmark_multitokenizer.py
python3 benchmark_head_to_head.py --datasets humaneval mbpp_train --tokenizers cl100k_base o200k_harmony
python3 benchmark_vyxal.py
python3 analyze_head_to_head.py
```

Run head-to-head with SimPy and Token Sugar adapters:

```bash
python3 benchmark_head_to_head.py \
  --datasets humaneval mbpp_train \
  --tokenizers cl100k_base o200k_base o200k_harmony llama_tinyllama codegen_350m_mono \
  --include-simpy \
  --include-token-sugar
```

Build fine-tuning dataset (`.kern` + `.py` + JSONL):

```bash
python3 prepare_finetune_dataset.py \
  --datasets humaneval mbpp_train \
  --valid-ratio 0.05 \
  --seed 42 \
  --out-dir data/finetune_v1 \
  --overwrite
```

Build a larger, filtered `20k` dataset from CodeSearchNet Python (low disk usage via streaming):

```bash
python3 prepare_finetune_dataset_csn.py \
  --target-kept 20000 \
  --valid-ratio 0.05 \
  --out-dir data/finetune_csn20k \
  --overwrite
```

Output structure:

```text
data/finetune_v1/
  train/
    py/*.py
    kern/*.kern
    pairs.jsonl
  valid/
    py/*.py
    kern/*.kern
    pairs.jsonl
  summary.json
  rejected.jsonl
```

Large-run output structure (`data/finetune_csn20k`):

```text
data/finetune_csn20k/
  train/
    py/*.py
    kern/*.kern
    pairs.jsonl
  valid/
    py/*.py
    kern/*.kern
    pairs.jsonl
  train_qwen_chat.jsonl
  valid_qwen_chat.jsonl
  summary.json
  rejected_sample.jsonl
```

Run local web converter (React + FastAPI):

One-command mode (recommended):

```bash
./run_web_tool.sh
```

If `5173` or `8000` are busy, the script fails fast with the conflicting PID.
Free the port (or set `WEB_PORT` / `API_PORT`) and rerun.

From `web/` you can also run one command:

```bash
cd web
npm run dev
```

Manual mode:

Terminal 1 (API):

```bash
python3 -m uvicorn backend.main:app --reload --port 8000
```

Terminal 2 (frontend):

```bash
cd web
npm run dev:web
```

Open `http://localhost:5173` and use:
- `Python -> Kern` (`POST /api/convert/python-to-kern`)
- `Kern -> Python` (`POST /api/convert/kern-to-python`)
- `data/` sidebar explorer (`GET /api/files/list`, `GET /api/files/content?path=...`)
- Dark editor theme powered by Monaco (`@monaco-editor/react`, `vs-dark`)

## Notes

- `llama_tinyllama` is used as a practical tokenizer proxy for LLaMA-family tokenization.
- Benchmark scripts validate conversion before counting tokens (transpile, compile, and parse-back checks).
- `head_to_head_external_example.json` remains available if you want command-based custom adapters.
