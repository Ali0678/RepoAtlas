from tree_sitter import Node

from app.services.parsing.types import FileMetrics

PYTHON_DECISIONS = {
    "if_statement",
    "elif_clause",
    "for_statement",
    "while_statement",
    "except_clause",
    "conditional_expression",
    "boolean_operator",
    "case_clause",
    "for_in_clause",
    "if_clause",
}
JS_TS_DECISIONS = {
    "if_statement",
    "for_statement",
    "for_in_statement",
    "while_statement",
    "do_statement",
    "catch_clause",
    "ternary_expression",
    "switch_case",
}
SHORT_CIRCUIT_OPERATORS = {"&&", "||", "??"}
NON_CODE_NODES = {"comment", "hash_bang_line"}


class MetricsCounter:
    def __init__(self, source: bytes, language: str) -> None:
        self._source = source
        self._decision_nodes = PYTHON_DECISIONS if language == "python" else JS_TS_DECISIONS
        self._decisions = 0
        self._comments: list[tuple[int, int]] = []

    def visit(self, node: Node) -> None:
        if node.type in NON_CODE_NODES:
            self._comments.append((node.start_byte, node.end_byte))
        elif node.type in self._decision_nodes:
            self._decisions += 1
        elif node.type == "binary_expression":
            operator = node.child_by_field_name("operator")
            if operator is not None and operator.type in SHORT_CIRCUIT_OPERATORS:
                self._decisions += 1

    def finish(self) -> FileMetrics:
        parts: list[bytes] = []
        cursor = 0
        # Preserve line breaks inside block comments and code beside inline comments.
        for start, end in self._comments:
            parts.append(self._source[cursor:start])
            parts.append(b"\n" * self._source.count(b"\n", start, end))
            cursor = end
        parts.append(self._source[cursor:])

        code = b"".join(parts).decode("utf-8")
        loc = sum(bool(line.strip()) for line in code.split("\n"))
        return FileMetrics(loc=loc, complexity=1 + self._decisions if loc else 0)
