from pathlib import Path

import pytest

from app.services.parsing.javascript import parse_javascript
from app.services.parsing.types import ParsedSymbol

FIXTURES = Path(__file__).parent / "fixtures" / "parsing"


def test_extracts_javascript_symbols_and_inclusive_line_ranges() -> None:
    result = parse_javascript(
        "sample.jsx", "javascript", (FIXTURES / "javascript_sample.jsx").read_bytes()
    )

    assert not result.has_syntax_errors
    assert result.symbols == [
        ParsedSymbol("rows", "function", 11, 13, "function* rows()"),
        ParsedSymbol("Panel", "class", 15, 24, "class Panel"),
        ParsedSymbol("#title", "method", 16, 18, "#title()"),
        ParsedSymbol("render", "method", 20, 23, "render()"),
        ParsedSymbol("label", "function", 21, 21, "function label()"),
        ParsedSymbol("Toolbar", "function", 26, 26, "Toolbar = () =>"),
    ]


def test_extracts_static_and_literal_javascript_imports() -> None:
    result = parse_javascript(
        "sample.jsx", "javascript", (FIXTURES / "javascript_sample.jsx").read_bytes()
    )

    assert result.imports == [
        {"module": "./view", "kind": "import", "line": 1, "names": ["default", "render"]},
        {"module": "./styles", "kind": "import", "line": 2, "names": []},
        {"module": "./helpers", "kind": "reexport", "line": 3, "names": ["*"]},
        {"module": "./data", "kind": "reexport", "line": 4, "names": ["read"]},
        {"module": "./legacy", "kind": "require", "line": 6, "names": []},
        {"module": "./lazy", "kind": "dynamic_import", "line": 7, "names": []},
    ]


def test_extracts_typescript_and_tsx_symbols_and_imports() -> None:
    result = parse_javascript(
        "sample.TSX", "typescript", (FIXTURES / "typescript_sample.tsx").read_bytes()
    )

    assert not result.has_syntax_errors
    assert result.symbols == [
        ParsedSymbol("Item", "interface", 5, 7, "interface Item"),
        ParsedSymbol("title", "method", 6, 6, "title(): string"),
        ParsedSymbol("ID", "type", 9, 9, "type ID = string | number;"),
        ParsedSymbol("Base", "class", 11, 13, "abstract class Base"),
        ParsedSymbol("load", "method", 12, 12, "abstract load(id: ID): Promise<Item>"),
        ParsedSymbol("Card", "function", 15, 15, "Card = (id: ID) =>"),
    ]
    assert result.imports == [
        {"module": "./types", "kind": "import", "line": 1, "names": ["Label"]},
        {"module": "./compat", "kind": "require", "line": 2, "names": []},
        {"module": "./types", "kind": "reexport", "line": 3, "names": ["Label"]},
    ]


def test_uses_plain_typescript_grammar_for_ts_files() -> None:
    result = parse_javascript(
        "sample.ts", "typescript", b"export function cast(x: unknown) { return <number>x; }"
    )

    assert not result.has_syntax_errors
    assert result.symbols == [ParsedSymbol("cast", "function", 1, 1, "function cast(x: unknown)")]


def test_decodes_literal_module_escapes() -> None:
    source = rb"""
import "./escape\x64";
require("./\u{1F4E6}");
import(`./\uD83D\uDCE6`, { with: {type: 'json'} });
require("./\uD800");
require("./\0");
require("./\u{FFFFFFFFFFFFFFFFFFFFFFFF}");
"""
    result = parse_javascript("sample.js", "javascript", source)

    assert not result.has_syntax_errors
    assert result.imports == [
        {"module": "./escaped", "kind": "import", "line": 2, "names": []},
        {"module": "./📦", "kind": "require", "line": 3, "names": []},
        {"module": "./📦", "kind": "dynamic_import", "line": 4, "names": []},
    ]


def test_recovers_symbols_after_malformed_source() -> None:
    source = b"const broken = ;\nimport './real';\nfunction intact() {}\n"
    result = parse_javascript("broken.js", "javascript", source)

    assert result.has_syntax_errors
    assert result.symbols == [ParsedSymbol("intact", "function", 3, 3, "function intact()")]
    assert result.imports == [{"module": "./real", "kind": "import", "line": 2, "names": []}]


@pytest.mark.parametrize("source", [b"\xff\n", b"import './bad\0module';\n"])
def test_marks_unreadable_javascript_source(source: bytes) -> None:
    result = parse_javascript("unreadable.js", "javascript", source)

    assert result.has_syntax_errors
    assert result.symbols == []
    assert result.imports == []
