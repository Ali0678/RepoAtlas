import pytest

from app.services.chunking import SourceChunk, chunk_source
from app.services.parsing.javascript import parse_javascript
from app.services.parsing.python import parse_python


def test_python_keeps_module_code_and_decorators() -> None:
    source = b"import os\n\n@cache\ndef home():\n    return os.getcwd()\nLIMIT = 5"
    symbols = parse_python("config.py", source).symbols
    assert list(chunk_source(source, "python", symbols)) == [
        SourceChunk(1, 2, "import os\n\n"),
        SourceChunk(3, 5, "@cache\ndef home():\n    return os.getcwd()\n"),
        SourceChunk(6, 6, "LIMIT = 5"),
    ]


def test_nested_symbols_only_split_when_needed() -> None:
    source = b"class A:\n    def f(self):\n        return 1\n    def g(self):\n        return 2\n"
    symbols = parse_python("a.py", source).symbols
    assert list(chunk_source(source, "python", symbols)) == [SourceChunk(1, 5, source.decode())]
    chunks = list(chunk_source(source, "python", reversed(symbols), max_chars=36))
    assert [(c.start_line, c.end_line) for c in chunks] == [(1, 1), (2, 3), (4, 5)]
    assert "".join(c.content for c in chunks) == source.decode()


def test_typescript_preserves_parser_rows() -> None:
    source = b"\xef\xbb\xbftype ID = number;\r\nexport const id = (x: ID) => x;"
    symbols = parse_javascript("id.ts", "typescript", source).symbols
    assert list(chunk_source(source, "typescript", symbols)) == [
        SourceChunk(1, 1, "type ID = number;\n"),
        SourceChunk(2, 2, "export const id = (x: ID) => x;"),
    ]


def test_long_javascript_line_and_following_code() -> None:
    source = "const name = '🌍🌍🌍';\nrun();"
    chunks = list(chunk_source(source.encode(), "javascript", [], max_chars=8))
    assert all(len(c.content) <= 8 for c in chunks)
    assert all(c.start_line == c.end_line == 1 for c in chunks[:-1])
    assert chunks[-1] == SourceChunk(2, 2, "run();")
    assert "".join(c.content for c in chunks) == source


def test_python_encoding_and_line_limit_without_symbols() -> None:
    source = b"# coding: latin-1\rtitle = 'caf\xe9'\rprint(title)"
    assert list(chunk_source(source, "python", [], max_chars=18)) == [
        SourceChunk(1, 1, "# coding: latin-1\n"),
        SourceChunk(2, 2, "title = 'café'\n"),
        SourceChunk(3, 3, "print(title)"),
    ]


@pytest.mark.parametrize("source", [b"", b" \n\t", b"bad\0file", b"\xff"])
def test_skip_unusable_source(source: bytes) -> None:
    assert list(chunk_source(source, "python", [])) == []


def test_reject_invalid_limit() -> None:
    with pytest.raises(ValueError, match="max_chars"):
        list(chunk_source(b"x", "python", [], max_chars=0))


def test_oversized_function_splits_on_whole_lines() -> None:
    source = b"def f():\n    x = 1\n    return x\n"
    symbols = parse_python("f.py", source).symbols
    assert list(chunk_source(source, "python", symbols, max_chars=19)) == [
        SourceChunk(1, 2, "def f():\n    x = 1\n"),
        SourceChunk(3, 3, "    return x\n"),
    ]
