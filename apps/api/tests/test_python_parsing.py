from pathlib import Path

import pytest

from app.services.parsing.python import parse_python
from app.services.parsing.types import ParsedSymbol

FIXTURE = Path(__file__).parent / "fixtures" / "parsing" / "python_sample.py.txt"


def test_extracts_python_symbols_and_inclusive_line_ranges() -> None:
    result = parse_python("sample.py", FIXTURE.read_bytes())

    assert not result.has_syntax_errors
    assert result.symbols == [
        ParsedSymbol("Worker", "class", 11, 20, "class Worker:"),
        ParsedSymbol("run", "method", 13, 20, "async def run(item: str) -> str:"),
        ParsedSymbol("prefix", "function", 17, 18, "def prefix(text: str) -> str:"),
        ParsedSymbol("greet", "function", 23, 26, 'def greet(\n    name: str = ":",\n) -> str:'),
    ]


def test_extracts_python_imports_and_preserves_relative_prefixes() -> None:
    result = parse_python("sample.py", FIXTURE.read_bytes())

    assert result.imports == [
        {"module": "__future__", "kind": "from", "line": 1, "names": ["annotations"]},
        {"module": "os", "kind": "import", "line": 2, "names": []},
        {"module": "pkg.tools", "kind": "import", "line": 2, "names": []},
        {"module": ".", "kind": "from", "line": 3, "names": ["util"]},
        {"module": "..workers", "kind": "from", "line": 4, "names": ["start", "stop"]},
        {"module": "pkg", "kind": "from", "line": 8, "names": ["*"]},
        {"module": "time", "kind": "import", "line": 15, "names": []},
    ]


def test_recovers_after_a_broken_function_header() -> None:
    source = b"def broken(:\n    return 1\n\nimport os\n\ndef intact():\n    return 2\n"
    result = parse_python("broken.py", source)

    assert result.has_syntax_errors
    assert result.symbols == [ParsedSymbol("intact", "function", 6, 7, "def intact():")]
    assert result.imports == [{"module": "os", "kind": "import", "line": 4, "names": []}]


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
def test_reads_python_encoding_and_line_endings(newline: bytes) -> None:
    source = b"# coding: latin-1\ndef caf\xe9(): ...\n".replace(b"\n", newline)
    result = parse_python("encoded.py", source)

    assert not result.has_syntax_errors
    assert result.symbols == [ParsedSymbol("café", "function", 2, 2, "def café():")]


@pytest.mark.parametrize("source", [b"# coding: unknown\n", b"\xff\n", b"def name(): '\0'\n"])
def test_marks_unreadable_python_source(source: bytes) -> None:
    result = parse_python("unreadable.py", source)

    assert result.has_syntax_errors
    assert result.symbols == []
    assert result.imports == []
