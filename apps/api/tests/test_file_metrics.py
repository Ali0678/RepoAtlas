import pytest

from app.services.parsing.javascript import parse_javascript
from app.services.parsing.python import parse_python
from app.services.parsing.types import FileMetrics


def test_counts_python_lines_and_decisions() -> None:
    source = b"""# Heading

def score(values):
    # This line contains only a comment.
    if values and values[0]:
        return 1  # This line contains code.
    elif values:
        return 2
    return 0
"""
    result = parse_python("score.py", source)

    assert not result.has_syntax_errors
    assert result.metrics == FileMetrics(loc=6, complexity=4)


def test_python_import_comments_and_string_content() -> None:
    source = b'''from pkg import (
    # Ignore this line.
    value,
)
label = """
# This line is part of the string.
"""
'''
    result = parse_python("labels.py", source)

    assert not result.has_syntax_errors
    assert result.metrics == FileMetrics(loc=6, complexity=1)


def test_counts_python_comprehensions_and_exceptions() -> None:
    source = b"""def choose(items, ready):
    try:
        return [item for item in items if item] if ready else []
    except ValueError:
        return []
"""
    result = parse_python("choose.py", source)

    assert not result.has_syntax_errors
    assert result.metrics == FileMetrics(loc=5, complexity=5)


def test_counts_tsx_lines_and_decisions() -> None:
    source = b"""/* Heading
   A second comment line. */

function show(items: string[]) {
    for (const item of items) {
        if (item && visible) return ready ? <p>{item}</p> : null;
    }
    return fallback ?? null;
}
"""
    result = parse_javascript("show.tsx", "typescript", source)

    assert not result.has_syntax_errors
    assert result.metrics == FileMetrics(loc=6, complexity=6)


def test_javascript_preserves_code_on_either_side_of_comments() -> None:
    source = b"""const first = 1; /* start
    comment
*/ const second = 2; /* middle */ const third = 3;
const url = "https://example.com"; // Inline comment
"""
    result = parse_javascript("links.js", "javascript", source)

    assert not result.has_syntax_errors
    assert result.metrics == FileMetrics(loc=3, complexity=1)


@pytest.mark.parametrize(
    "source", [b"", b" \t\n", b"// Only a comment\n", b"#!/usr/bin/env node\n", b"\xff"]
)
def test_javascript_without_readable_code_has_zero_metrics(source: bytes) -> None:
    assert parse_javascript("empty.js", "javascript", source).metrics == FileMetrics()


@pytest.mark.parametrize("source", [b"", b" \t\n", b"# Only a comment\n", b"\xff"])
def test_python_without_readable_code_has_zero_metrics(source: bytes) -> None:
    assert parse_python("empty.py", source).metrics == FileMetrics()
