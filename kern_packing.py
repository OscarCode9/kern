"""Lossless token packing for Kern. Only encoding needs tiktoken."""

import re
from collections import Counter, defaultdict
from functools import lru_cache

from kern_compiler import DEFAULT_MAX_PACKED_CHARS, _TOK


TOKENIZERS = ("cl100k_base", "o200k_base")
ALPHABET = "xyzikqvjmnstuabcdefghlorwpABCDEFGHIJKLMNOPQRSTUVWXYZ"
PREFIX = "`!"
WORD = re.compile(r"\w+")
PATH = re.compile(r"\w+(?:\.\w+)*")
PATTERNS = {"w": WORD, "p": PATH}
REFERENCE = re.compile(r"`([1-9][0-9]*):([1-9][0-9]*)`")


def _check_size(size, limit):
    if limit is not None and size > limit:
        raise ValueError("Expanded Kern exceeds the configured character limit")


def _initials(text, mode, *, decode=False, limit=None):
    """Each capital letter recalls the last eligible word/path with that initial."""
    size = len(text)
    slots = {}
    pieces = []
    end = 0
    for match in PATTERNS[mode].finditer(text):
        term = match.group()
        value = term
        if term in slots:
            if not decode:
                # A literal capital would be read as a reference in this mode.
                return None
            value = slots[term]
            size += len(value) - len(term)
            _check_size(size, limit)
        elif len(term) >= 5:
            # Key paths by their last component so unrelated self.* paths can coexist.
            initial = term.rsplit(".", 1)[-1].lstrip("_")[:1].upper()
            if len(initial) == 1 and "A" <= initial <= "Z":
                if not decode and slots.get(initial) == term:
                    value = initial
                slots[initial] = term
        pieces.extend((text[end:match.start()], value))
        end = match.end()
    pieces.append(text[end:])
    return "".join(pieces)


def _pack_copies(text, counts):
    """Greedily copy earlier non-overlapping text. Offsets count Unicode code points."""
    positions = {}
    pieces = []
    literal_start = cursor = 0
    while cursor + 12 <= len(text):
        key = text[cursor:cursor + 6]
        length = 0
        distance = 0
        for start in reversed(positions.get(key, ())):
            limit = min(cursor - start, len(text) - cursor)
            # Only extend candidates that can beat the longest match so far.
            check = max(length + 1, len(key))
            if limit < check or text[start:start + check] != text[cursor:cursor + check]:
                continue
            size = check
            while size < limit and text[start + size] == text[cursor + size]:
                size += 1
            distance, length = cursor - start, size
        step = 1
        if length >= 12:
            ref = f"`{distance}:{length}`"
            literal = text[cursor:cursor + length]
            if sum(counts(ref)) < sum(counts(literal)):
                pieces.extend((text[literal_start:cursor].replace("`", "``"), ref))
                step = length
                literal_start = cursor + step
        for offset in range(cursor, cursor + step):
            prefix = text[offset:offset + 6]
            positions[prefix] = (*positions.get(prefix, ())[-7:], offset)
        cursor += step
    if not pieces:
        return None
    pieces.append(text[literal_start:].replace("`", "``"))
    return "".join(pieces)


def _unpack_copies(body, limit):
    restored = []
    cursor = 0
    while cursor < len(body):
        tick = body.find("`", cursor)
        if tick == -1:
            _check_size(len(restored) + len(body) - cursor, limit)
            restored.extend(body[cursor:])
            break
        _check_size(len(restored) + tick - cursor, limit)
        restored.extend(body[cursor:tick])
        if body.startswith("``", tick):
            _check_size(len(restored) + 1, limit)
            restored.append("`")
            cursor = tick + 2
            continue
        match = REFERENCE.match(body, tick)
        if match is None:
            raise ValueError("Malformed copy reference")
        distance, length = map(int, match.groups())
        start = len(restored) - distance
        if start < 0 or length > distance:
            raise ValueError("Copy extends outside previously decoded text")
        _check_size(len(restored) + length, limit)
        restored.extend(restored[start:start + length])
        cursor = match.end()
    return "".join(restored)


def _rewrite_names(text, mapping, matches=None, limit=None):
    if not mapping:
        return text
    if matches is None:
        matches = _TOK.finditer(text)
    size = len(text)
    parts = []
    last = 0
    for match in matches:
        if match.lastgroup == "NAME" and match.group() in mapping:
            term = mapping[match.group()]
            size += len(term) - len(match.group())
            _check_size(size, limit)
            parts.extend((text[last:match.start()], term))
            last = match.end()
    return "".join((*parts, text[last:]))


def _encode_equals_table(text, mapping, matches):
    if not mapping:
        return text
    header = ",".join(short + "=" + long for long, short in mapping.items())
    return "`" + header + "\n" + _rewrite_names(text, mapping, matches)


def unpack_kern(source: str, *, max_chars: int | None = DEFAULT_MAX_PACKED_CHARS) -> str:
    """Restore Kern text, accepting plain, symbol-table and repeat-packed files."""
    if not source.startswith("`"):
        return source
    _check_size(len(source), max_chars)
    # Text editors may translate the entire LF-based file, including copy offsets.
    newline = source.find("\n")
    if newline > 0 and source[newline - 1] == "\r":
        source = source.replace("\r\n", "\n")
    if source.startswith("`!r\n"):
        source = _unpack_copies(source[4:], max_chars)
    if source.startswith(("`!w\n", "`!p\n")):
        source = _initials(source[4:], source[2], decode=True, limit=max_chars)
    if not source.startswith("`"):
        return source
    header, separator, body = source[1:].partition("\n")
    if not separator or not header or header.startswith("!"):
        raise ValueError("Invalid Kern packing header or layer order")
    if "=" in header:
        if header.count(",") >= len(ALPHABET):
            raise ValueError("Too many Kern aliases")
        pairs = (entry.split("=", 1) for entry in header.split(","))
    else:
        fields = header.split(" ", 2 * len(ALPHABET))
        if len(fields) > 2 * len(ALPHABET):
            raise ValueError("Too many Kern aliases")
        pairs = zip(fields[::2], fields[1::2], strict=True)
    mapping = {}
    for alias, term in pairs:
        if (len(alias) != 1 or alias not in ALPHABET or alias in mapping
                or not all(part.isidentifier() for part in term.split("."))):
            raise ValueError("Invalid Kern symbol table")
        mapping[alias] = term
    return _rewrite_names(body, mapping, limit=max_chars)


def _improves(before, after):
    return before != after and all(old >= new for old, new in zip(before, after))


def _choose_equals_table(source, matches, frequencies, available, counts):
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
        candidate = _encode_equals_table(source, {**mapping, name: alias}, matches)
        candidate_counts = counts(candidate)
        if _improves(current, candidate_counts):
            mapping[name] = alias
            encoded = candidate
            current = candidate_counts
    return encoded, current, mapping


def _gather_spans(source, matches):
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


def _encode_space_table(source, mapping, spans):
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
    return "`" + header + "\n" + "".join((*pieces, source[last:]))


def _rank_terms(spans, counts, allow_paths):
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


def _choose_space_table(source, spans, ranked, available, counts, alias_width, initial=None):
    mapping = dict(initial or {})
    encoded = _encode_space_table(source, mapping, spans)
    current = counts(encoded)
    for _, term in ranked:
        if term in mapping:
            continue
        unused = (alias for alias in available if alias not in mapping.values())
        trials = []
        for _, alias in zip(range(alias_width), unused):
            candidate = _encode_space_table(source, {**mapping, term: alias}, spans)
            candidate_counts = counts(candidate)
            if _improves(current, candidate_counts):
                trials.append((sum(candidate_counts), candidate_counts, alias, candidate))
        if trials:
            _, current, alias, encoded = min(trials)
            mapping[term] = alias
    return encoded, current, mapping


def _symbol_table(raw, counts):
    matches = list(_TOK.finditer(raw))
    frequencies = Counter(match.group() for match in matches if match.lastgroup == "NAME")
    available = [alias for alias in ALPHABET if alias not in frequencies]
    original = _choose_equals_table(raw, matches, frequencies, available, counts)
    spans = _gather_spans(raw, matches)
    path_ranked = _rank_terms(spans, counts, allow_paths=True)
    candidates = {}
    identifier_ranked = _rank_terms(spans, counts, allow_paths=False)
    candidates["space_header"] = _choose_space_table(raw, spans, identifier_ranked, available, counts, 1)
    candidates["contextual"] = _choose_space_table(raw, spans, identifier_ranked, available, counts, 4)
    candidates["attribute_paths"] = _choose_space_table(raw, spans, path_ranked, available, counts, 4)

    seeded = _choose_space_table(raw, spans, path_ranked, available, counts, 4, original[2])
    candidates["seeded"] = seeded
    choices = [
        (sum(candidate[1]), candidate[1], name, candidate)
        for name, candidate in candidates.items()
        if _improves(original[1], candidate[1])
    ]
    return (min(choices)[-1] if choices else original)[0]


def _choose(baseline, candidates, counts):
    before = counts(baseline)
    best = baseline
    best_sum = sum(before)
    for candidate in candidates:
        after = counts(candidate)
        if all(a <= b for a, b in zip(after, before)) and sum(after) < best_sum:
            best = candidate
            best_sum = sum(after)
    return best


def pack_kern(raw: str) -> str:
    """Select a reversible representation that reduces cost across the two BPEs."""
    if len(raw) > DEFAULT_MAX_PACKED_CHARS:
        return raw
    try:
        import tiktoken
    except ModuleNotFoundError as exc:
        if exc.name != "tiktoken":
            raise
        raise ImportError("Packed Kern encoding requires tiktoken. Install it with 'python -m pip install tiktoken'.") from exc

    encodings = [tiktoken.get_encoding(name) for name in TOKENIZERS]

    def count_tokens(text):
        return tuple(len(enc.encode_ordinary(text)) for enc in encodings)

    count_short = lru_cache(maxsize=256)(count_tokens)

    def counts(text):
        return count_short(text) if len(text) <= 4096 else count_tokens(text)

    table = _symbol_table(raw, counts)
    names = []
    copies = []
    combined = []
    for base in dict.fromkeys((raw, table)):
        local_names = []
        for mode in ("w", "p"):
            body = _initials(base, mode)
            if body is not None and body != base:
                local_names.append(f"{PREFIX}{mode}\n{body}")
        names.extend(local_names)
        best_names = _choose(base, local_names, counts)
        for input_text in dict.fromkeys((base, best_names)):
            body = _pack_copies(input_text, counts)
            if body is not None:
                target = copies if input_text == base else combined
                target.append(f"{PREFIX}r\n{body}")
    selected = _choose(table, names + copies + combined, counts)
    # Lexical boundaries can change when a name becomes a single letter.
    # Publish a substitution only if it restores this exact input.
    try:
        restored = unpack_kern(selected)
    except ValueError:
        return raw
    return selected if restored == raw else raw
