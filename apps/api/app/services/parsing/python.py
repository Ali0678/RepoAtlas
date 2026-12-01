from io import BytesIO
from tokenize import detect_encoding

from tree_sitter import Node

from app.services.parsing.grammars import create_parser
from app.services.parsing.metrics import MetricsCounter
from app.services.parsing.types import ImportReference, ParsedFile, ParsedSymbol, SymbolKind

IMPORT_STATEMENTS = {"import_statement", "import_from_statement", "future_import_statement"}


def _text(source: bytes, node: Node) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8")


def _read_symbol(source: bytes, node: Node, kind: SymbolKind) -> ParsedSymbol | None:
    name = node.child_by_field_name("name")
    if name is None or name.is_missing:
        return None

    # A bad body can still have a valid declaration header.
    for child in node.children:
        if child.has_error or child.is_missing:
            return None
        if child.type == ":":
            signature = source[node.start_byte : child.end_byte].decode("utf-8")
            break
    else:
        return None

    parent = node.parent
    span = parent if parent is not None and parent.type == "decorated_definition" else node
    start_line = span.start_point.row + 1
    end = span.end_point
    # Tree-sitter end positions are exclusive.
    end_line = max(start_line, end.row + (1 if end.column else 0))
    return ParsedSymbol(_text(source, name), kind, start_line, end_line, signature)


def _import_name(source: bytes, node: Node) -> str:
    if node.type == "aliased_import":
        name = node.child_by_field_name("name")
        return _import_name(source, name) if name is not None else ""
    if node.type == "relative_import":
        return "".join(_import_name(source, child) for child in node.named_children)
    if node.type == "import_prefix":
        return "." * sum(child.type == "." for child in node.children)
    if node.type == "dotted_name":
        return ".".join(
            _text(source, child) for child in node.named_children if child.type == "identifier"
        )
    return ""


def _read_imports(source: bytes, node: Node) -> list[ImportReference]:
    if node.has_error:
        return []

    line = node.start_point.row + 1
    names = [
        name
        for child in node.children_by_field_name("name")
        if (name := _import_name(source, child))
    ]
    if node.type == "import_statement":
        return [{"module": module, "kind": "import", "line": line, "names": []} for module in names]

    if node.type == "future_import_statement":
        module = "__future__"
    else:
        module_node = node.child_by_field_name("module_name")
        if module_node is None:
            return []
        module = _import_name(source, module_node)

    if any(child.type == "wildcard_import" for child in node.named_children):
        names = ["*"]
    if not module or not names:
        return []
    return [{"module": module, "kind": "from", "line": line, "names": names}]


def parse_python(path: str, source: bytes) -> ParsedFile:
    source = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    try:
        encoding, _ = detect_encoding(BytesIO(source).readline)
        source = source.decode(encoding).encode("utf-8")
    except SyntaxError, UnicodeError, LookupError:
        return ParsedFile(symbols=[], imports=[], has_syntax_errors=True)
    if b"\0" in source:
        return ParsedFile(symbols=[], imports=[], has_syntax_errors=True)

    root = create_parser(path, "python").parse(source).root_node
    symbols: list[ParsedSymbol] = []
    imports: list[ImportReference] = []
    metrics = MetricsCounter(source, "python")
    pending = [(root, False)]

    while pending:
        node, in_class = pending.pop()
        metrics.visit(node)
        if node.type in {"function_definition", "class_definition"}:
            kind: SymbolKind
            if node.type == "class_definition":
                kind = "class"
            else:
                kind = "method" if in_class else "function"
            symbol = _read_symbol(source, node, kind)
            if symbol is not None:
                symbols.append(symbol)
            # Blocks and decorators inherit scope. A function or class starts a new scope.
            in_class = kind == "class"
        elif node.type in IMPORT_STATEMENTS:
            imports.extend(_read_imports(source, node))

        pending.extend((child, in_class) for child in reversed(node.named_children))

    return ParsedFile(
        symbols=symbols,
        imports=imports,
        has_syntax_errors=root.has_error,
        metrics=metrics.finish(),
    )
