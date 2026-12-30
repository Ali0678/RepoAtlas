from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from io import BytesIO, StringIO
from tokenize import detect_encoding

from app.services.parsing.types import ParsedSymbol

MAX_CHUNK_CHARS = 3000


@dataclass(frozen=True, slots=True)
class SourceChunk:
    start_line: int
    end_line: int
    content: str


def _decode(source: bytes, language: str) -> str:
    if language not in {"python", "javascript", "typescript"}:
        raise ValueError(f"Unsupported language: {language}")

    # Match the parser's line endings, Python encoding cookies and UTF-8 BOM handling.
    source = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    try:
        encoding = (
            detect_encoding(BytesIO(source).readline)[0] if language == "python" else "utf-8-sig"
        )
        text = source.decode(encoding)
    except SyntaxError, UnicodeError, LookupError:
        return ""
    return "" if "\0" in text else text


def chunk_source(
    source: bytes,
    language: str,
    symbols: Iterable[ParsedSymbol],
    *,
    max_chars: int = MAX_CHUNK_CHARS,
) -> Iterator[SourceChunk]:
    """Yield nonblank chunks in source order with inclusive, one-based line numbers."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")

    text = _decode(source, language)
    # Only LF advances a tree-sitter row. str.splitlines() recognizes extra separators.
    offsets = [0]
    for line in StringIO(text):
        offsets.append(offsets[-1] + len(line))

    boundaries = {0, len(offsets) - 1}
    covered_until = 0
    for symbol in sorted(symbols, key=lambda s: (s.start_line, -s.end_line)):
        start, stop = symbol.start_line - 1, symbol.end_line
        if not 0 <= start < stop < len(offsets):
            raise ValueError("Symbol outside source range")
        if start < covered_until:
            continue
        boundaries.update((start, stop))
        # For oversized parents, keep looking for smaller symbols inside them.
        if offsets[stop] - offsets[start] <= max_chars:
            covered_until = stop

    start = 0
    for row, end in enumerate(offsets[1:]):
        if row in boundaries or end - offsets[start] > max_chars:
            content = text[offsets[start] : offsets[row]]
            if content.strip():
                yield SourceChunk(start + 1, row, content)
            start = row

        # Even a single line can exceed the limit in minified JavaScript.
        if end - offsets[row] > max_chars:
            for pos in range(offsets[row], end, max_chars):
                content = text[pos : min(pos + max_chars, end)]
                if content.strip():
                    yield SourceChunk(row + 1, row + 1, content)
            start = row + 1

    content = text[offsets[start] :]
    if content.strip():
        yield SourceChunk(start + 1, len(offsets) - 1, content)
