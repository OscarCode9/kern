# Transpiler Guide (Python -> Kern)

## Scope

`kern_transpiler.py` converts Python source into compact Kern syntax.

## CLI

```bash
python3 kern_transpiler.py input.py
cat input.py | python3 kern_transpiler.py
```

## Packed output

Install `tiktoken` to encode packed programs. The first run loads the
`cl100k_base` and `o200k_base` vocabularies. The encoder counts the entire
output, including headers. It uses a packed representation when at least one
count drops and the other stays equal or drops. Short programs often keep
their ordinary spelling.

```bash
python3 -m pip install tiktoken
python3 kern_transpiler.py --packed input.py | python3 kern_compiler.py
```

```python
from kern_transpiler import transpile
from kern_compiler import compile_kern

packed = transpile("def f(frames): return frames.completed_count, frames.failed_count, frames.completed_count, frames.failed_count", packed=True)
restored_python = compile_kern(packed)
```

`packed=True` works with either setting of `compact`. Packing recovers the
exact text emitted by that setting. Kern Studio exposes it as **Pack repeated
text** in the Python editor. API clients can send `"packed": true` alongside
`"code"` to `POST /api/convert/python-to-kern`.

## Core Behavior

1. Parses Python with `ast.parse`.
2. Emits deterministic Kern syntax.
3. Removes non-semantic string expression statements (docstrings/no-op string literals).
4. Compacts whitespace around operators and commas.

## Key Output Conventions

- `def name(...)` -> `name(...)` (the definition shape makes `fn` unnecessary)
- `return` -> `>`
- `x=expr; return x` -> `>x=expr`
- Plain first parameter `self` -> implicit receiver marker (`.method`)
- Direct `self.attr` -> `.attr` inside an implicit-receiver function
- `is None` / `is not None` -> postfix `?` / `!`
- Same-name keyword argument `x=x` -> `:x`
- `class` -> `cls`
- `import` -> `imp`
- `except` -> `exc`
- `finally` -> `fin`
- Lambda -> `\params:expr`
- Boolean ops -> `&&` and `||`
- One-simple-statement suites -> `:stmt`
- Final statement-block braces -> implicit EOF closes
- Semicolons after structural block closes are omitted

## Supported Statement Families

- Functions and async functions
- Class definitions
- If/elif/else
- For/async for/while (with optional `else`)
- Try/except/else/finally
- Imports and `from ... import ...`
- With and async with statements
- Raise / del / assert
- pass / break / continue
- global / nonlocal
- yield / yield from

## Determinism Contract

For the same Python input, the transpiler should produce the same Kern output.
This is critical for stable dataset generation and model training.

## Known Limits

- `match/case` remains the principal unsupported statement family.
